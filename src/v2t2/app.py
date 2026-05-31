"""FastAPI application factory with lifespan event handling.

On startup: loads the whisper model (D-22), configures logging, performs
crash recovery (D-07), and starts the background job manager worker loop.
On shutdown: graceful cleanup with drain timeout.

Plan 02 (stub pipeline): in-memory JobStore + stub TranscriptionEngine.
Plan 03 (real pipeline): JSON file persistence + faster-whisper engine.
"""

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from faster_whisper import WhisperModel

from v2t2.api.router import api_router
from v2t2.config import Settings
from v2t2.core.job_manager import JobManager
from v2t2.core.job_store import JobStore
from v2t2.core.worker import TranscriptionWorker
from v2t2.observability.logger import setup_logging
from v2t2.transcription.engine import TranscriptionEngine

logger = structlog.get_logger(__name__)


def create_app(settings: Settings) -> FastAPI:
    """Create and configure the FastAPI application.

    Sets up structured logging, defines the lifespan for model loading
    and job manager startup/shutdown, and registers API routes.
    """
    setup_logging(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """Startup: load model, build job pipeline, start worker loop.
        Shutdown: graceful cleanup of worker loop.
        """
        # Startup
        logger.info("Server starting")

        # D-22: load model before accepting connections.
        # First call downloads from HuggingFace if not cached.
        model = WhisperModel(
            settings.model_size,
            device=settings.device,
            compute_type=settings.compute_type,
        )

        # Build the real job pipeline (Plan 03)
        job_store = JobStore(settings.jobs_dir)
        engine = TranscriptionEngine(model=model)
        worker = TranscriptionWorker(engine=engine)
        job_manager = JobManager(
            store=job_store,
            worker=worker,
            settings=settings,
        )

        app.state.job_manager = job_manager
        app.state.start_time = time.monotonic()

        await job_manager.start()
        logger.info("Job pipeline ready")

        yield  # Server runs here

        # Shutdown
        logger.info("Server shutting down")
        await job_manager.shutdown()

    app = FastAPI(title="v2t2", version="0.1.0", lifespan=lifespan)
    app.include_router(api_router)
    return app
