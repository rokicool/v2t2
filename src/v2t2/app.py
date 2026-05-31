"""FastAPI application factory with lifespan event handling.

On startup: configures logging and starts the background job manager
worker loop. On shutdown: graceful cleanup.

Plan 02 (stub pipeline): in-memory JobStore + stub TranscriptionEngine.
Plan 03 (real pipeline): JSON file persistence + faster-whisper engine.
"""

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI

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

    Sets up structured logging, defines the lifespan for job manager
    startup/shutdown, and registers API routes.
    """
    setup_logging(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """Startup: create job pipeline components and start worker loop.
        Shutdown: graceful cleanup of worker loop.
        """
        # Startup
        logger.info("Server starting")

        # Build the job pipeline (Plan 02: stubs for store + engine)
        job_store = JobStore()
        engine = TranscriptionEngine(model=None)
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
