"""FastAPI application factory with lifespan event handling.

On startup: configures logging, checks ffmpeg, loads the whisper model,
and stores model metadata on app.state. On shutdown: graceful cleanup.

Per D-22 (model loaded in lifespan before accepting connections)
and D-23 (default model large-v3, cpu, int8).
"""

import shutil
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from faster_whisper import WhisperModel  # type: ignore[import-untyped]

from v2t2.api.router import api_router
from v2t2.config import Settings
from v2t2.observability.logger import setup_logging

logger = structlog.get_logger(__name__)


def create_app(settings: Settings) -> FastAPI:
    """Create and configure the FastAPI application.

    Sets up structured logging, defines the lifespan for model
    loading/shutdown, and registers API routes.
    """
    setup_logging(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """Startup: load model and store metadata. Shutdown: graceful cleanup."""
        # Startup
        logger.info("Server starting")

        # Check ffmpeg availability — warn but don't crash if missing
        has_ffmpeg = shutil.which("ffmpeg") is not None
        if not has_ffmpeg:
            logger.warning("ffmpeg not found on PATH — audio preprocessing will fail")

        # Load the whisper model (downloads on first run if not cached — D-22)
        logger.info(
            "Loading model", size=settings.model_size,
            device=settings.device, compute_type=settings.compute_type,
        )
        model = WhisperModel(
            settings.model_size,
            device=settings.device,
            compute_type=settings.compute_type,
        )

        # Store on app.state for endpoint access
        app.state.model = model
        app.state.model_name = settings.model_size
        app.state.start_time = time.monotonic()

        logger.info(
            "Model loaded",
            model=settings.model_size,
            ffmpeg_available=has_ffmpeg,
        )

        yield  # Server runs here

        # Shutdown
        logger.info("Server shutting down")

    app = FastAPI(title="v2t2", version="0.1.0", lifespan=lifespan)
    app.include_router(api_router)
    return app
