"""Health endpoint response model.

Per D-16: GET /health returns status, model name, ffmpeg availability, and uptime.
"""

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Response model for the GET /health endpoint."""

    status: str
    model: str
    ffmpeg_available: bool
    uptime_seconds: float
