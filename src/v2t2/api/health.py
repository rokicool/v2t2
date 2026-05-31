"""GET /health endpoint.

Returns server health: status, loaded model, ffmpeg availability, and uptime.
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

    Checks ffmpeg availability via shutil.which and calculates uptime
    from the server's start_time stored in app.state.
    """
    ffmpeg_available = shutil.which("ffmpeg") is not None
    uptime_seconds = time.monotonic() - request.app.state.start_time

    return HealthResponse(
        status="ok",
        model=request.app.state.model_name,
        ffmpeg_available=ffmpeg_available,
        uptime_seconds=round(uptime_seconds, 2),
    )
