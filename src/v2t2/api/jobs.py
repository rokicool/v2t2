"""Job API endpoints.

POST /jobs/ — submit audio file for transcription, returns job_id (202)
GET  /jobs/{job_id} — poll job status
GET  /jobs/{job_id}/result — retrieve transcription result as text/plain

Per D-13, D-14, D-15, D-18, D-19.
"""

from uuid import UUID

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import PlainTextResponse

from v2t2.models.job import JobState

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.post("/", status_code=202)
async def submit_job(
    request: Request,
    file: UploadFile = File(...),  # noqa: B008 (FastAPI default pattern)
) -> dict[str, str]:
    """D-13: Submit an audio file for async transcription.

    Returns 202 Accepted with the assigned job_id.
    Returns 429 if the server is at capacity.
    """
    manager = request.app.state.job_manager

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
async def get_job_status(request: Request, job_id: UUID) -> dict:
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


@router.get("/{job_id}/result")
async def get_job_result(
    request: Request,
    job_id: UUID,
    format: str = "text",
) -> PlainTextResponse:
    """D-15: Retrieve transcription result as plain text.

    Returns text/plain with the transcription content.
    Returns 404 if job not found or result not yet available.
    Returns 422 if the job failed (D-19).
    """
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

    result = manager.get_result(str(job_id))
    if result is None:
        raise HTTPException(status_code=404, detail="Result not found")

    return PlainTextResponse(content=result, media_type="text/plain")
