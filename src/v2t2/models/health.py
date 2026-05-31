"""Health endpoint response model.

Per D-16, D-33: GET /health returns status, model name, ffmpeg availability,
uptime, and job statistics.
"""

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Response model for the GET /health endpoint."""

    status: str
    model: str
    ffmpeg_available: bool
    uptime_seconds: float
    job_stats: dict[str, int] = Field(default_factory=dict)
