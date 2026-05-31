"""Job API endpoints.

POST /jobs/ — submit audio or video file for transcription, returns job_id (202)
GET  /jobs/{job_id} — poll job status
GET  /jobs/{job_id}/result — retrieve transcription result as text/plain or application/json

Per D-13, D-14, D-15, D-18, D-19, D-27, D-38, D-39, D-40.
"""

from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, PlainTextResponse

from v2t2.models.job import JobState

router = APIRouter(prefix="/jobs", tags=["jobs"])

# D-24, D-27: Supported media file extensions for format validation
SUPPORTED_MEDIA_EXTENSIONS: frozenset[str] = frozenset({
    # Audio (Phase 1)
    ".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aac", ".wma",
    ".opus", ".webm", ".aiff", ".au",
    # Video (Phase 2 — D-27)
    ".mp4", ".mkv", ".mov", ".avi",
})


@router.post("/", status_code=202)
async def submit_job(
    request: Request,
    file: UploadFile = File(...),  # noqa: B008 (FastAPI default pattern)
) -> dict[str, str]:
    """D-13: Submit an audio or video file for async transcription.

    Returns 202 Accepted with the assigned job_id.
    Returns 413 if the file exceeds the upload size limit.
    Returns 422 if the file format is unsupported.
    Returns 429 if the server is at capacity.
    """
    manager = request.app.state.job_manager
    settings = manager.settings

    # ── D-24, D-27: File format validation ───────────────────────
    if file.filename:
        ext = Path(file.filename).suffix.lower()
        if ext not in SUPPORTED_MEDIA_EXTENSIONS:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Unsupported media format: {ext or 'unknown'}. "
                    f"Supported: {', '.join(sorted(SUPPORTED_MEDIA_EXTENSIONS))}"
                ),
            )

    # ── D-24: File size validation ───────────────────────────────
    max_size_bytes = settings.max_upload_size_mb * 1024 * 1024
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > max_size_bytes:
                raise HTTPException(
                    status_code=413,
                    detail=(
                        f"File exceeds maximum upload size of "
                        f"{settings.max_upload_size_mb}MB"
                    ),
                )
        except ValueError:
            pass  # malformed header — fall through to spooled check

    # Spooled-file fallback when Content-Length is unavailable
    try:
        file.file.seek(0, 2)  # seek to end
        spooled_size = file.file.tell()
        file.file.seek(0)  # rewind
        if spooled_size > max_size_bytes:
            raise HTTPException(
                status_code=413,
                detail=(
                    f"File exceeds maximum upload size of "
                    f"{settings.max_upload_size_mb}MB"
                ),
            )
    except HTTPException:
        raise
    except Exception:
        pass  # if we can't determine the size, proceed optimistically

    if manager.is_at_capacity:
        raise HTTPException(
            status_code=429,
            detail="Server at capacity. Retry later.",
            headers={"Retry-After": "60"},
        )

    try:
        job = await manager.create_job(file)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e

    return {"job_id": job.job_id}


@router.get("/{job_id}")
async def get_job_status(request: Request, job_id: UUID) -> dict[str, object]:
    """D-14: Poll job status.

    Returns all D-14 fields: job_id, status, progress_pct,
    created_at, updated_at, error_message (D-19).
    Returns 404 if the job is not found.
    """
    manager = request.app.state.job_manager
    job = manager.get_job(str(job_id))

    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    return {
        "job_id": job.job_id,
        "status": job.status.value,
        "progress_pct": job.progress_pct,
        "created_at": job.created_at.isoformat(),
        "updated_at": job.updated_at.isoformat(),
        "error_message": job.error_message,
    }


@router.get("/{job_id}/result", response_model=None)
async def get_job_result(
    request: Request,
    job_id: UUID,
    format: str = "text",
) -> PlainTextResponse | JSONResponse:
    """D-15/D-38/D-39: Retrieve transcription result.

    format=text returns text/plain (D-38).
    format=json returns application/json with segments and timestamps (D-39).
    Unknown format values return 400 (D-40).
    """
    if format not in ("text", "json"):
        raise HTTPException(
            status_code=400,
            detail=f"Unknown format '{format}'. Valid formats: text, json",
        )

    manager = request.app.state.job_manager
    job = manager.get_job(str(job_id))

    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    if job.status in (JobState.PENDING, JobState.PROCESSING):
        raise HTTPException(status_code=404, detail="Result not yet available")

    if job.status == JobState.FAILED:
        raise HTTPException(
            status_code=422,
            detail=f"Job failed: {job.error_message}",
        )

    if format == "json":
        result_data = manager.get_json_result(str(job_id))
        if result_data is None:
            raise HTTPException(status_code=404, detail="Result not found")
        return JSONResponse(content=result_data)

    # format == "text"
    result = manager.get_result(str(job_id))
    if result is None:
        raise HTTPException(status_code=404, detail="Result not found")
    return PlainTextResponse(content=result, media_type="text/plain")
