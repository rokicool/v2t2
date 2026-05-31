"""GET /health endpoint.

Returns server health: status, loaded model, ffmpeg availability, uptime,
and job statistics (D-33).
Per D-16.
"""

import shutil
import time

from fastapi import APIRouter, Request

from v2t2.models.health import HealthResponse

router = APIRouter(prefix="", tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    """Return server health information.

    Checks ffmpeg availability via shutil.which, calculates uptime from
    the server's start_time stored in app.state, and queries live job
    statistics from the JobStore (D-34).
    """
    ffmpeg_available = shutil.which("ffmpeg") is not None
    uptime_seconds = time.monotonic() - request.app.state.start_time
    job_manager = request.app.state.job_manager
    job_stats = job_manager.store.get_stats()

    return HealthResponse(
        status="ok",
        model=request.app.state.model_name,
        ffmpeg_available=ffmpeg_available,
        uptime_seconds=round(uptime_seconds, 2),
        job_stats=job_stats,
    )
