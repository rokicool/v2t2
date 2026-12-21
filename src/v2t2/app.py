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
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from faster_whisper import WhisperModel  # type: ignore[import-untyped]
from starlette.exceptions import HTTPException as StarletteHTTPException

from v2t2 import __version__
from v2t2.api.router import api_router
from v2t2.config import Settings
from v2t2.core.job_manager import JobManager
from v2t2.core.job_store import JobStore
from v2t2.core.worker import TranscriptionWorker
from v2t2.models.errors import ProblemDetail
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

        app.state.model_name = settings.model_size
        app.state.job_manager = job_manager
        app.state.start_time = time.monotonic()

        await job_manager.start()
        logger.info("Job pipeline ready")

        yield  # Server runs here

        # Shutdown
        logger.info("Server shutting down")
        await job_manager.shutdown()

    # RFC 7807: Self-documenting HTTP title map
    http_title_map: dict[int, str] = {
        400: "Bad Request",
        404: "Not Found",
        413: "Payload Too Large",
        422: "Unprocessable Entity",
        429: "Too Many Requests",
        500: "Internal Server Error",
    }

    app = FastAPI(title="v2t2", version=__version__, lifespan=lifespan)
    app.include_router(api_router)

    # ── RFC 7807 Exception Handlers (D-18) ──────────────────────────

    @app.exception_handler(StarletteHTTPException)
    async def problem_detail_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        """Return RFC 7807 Problem Details for all HTTP exceptions."""
        status_code = exc.status_code
        headers = getattr(exc, "headers", None)
        return JSONResponse(
            status_code=status_code,
            content=ProblemDetail(
                type=f"https://v2t2.example.com/errors/{status_code}",
                title=http_title_map.get(status_code, "Error"),
                status=status_code,
                detail=str(exc.detail) if exc.detail else "An error occurred",
                instance=str(request.url),
            ).model_dump(),
            headers=headers,
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        """Catch-all handler for unhandled exceptions.

        Returns generic 500 Problem Detail — no stack traces per ASVS V7.
        """
        logger.error(
            "Unhandled exception",
            exc_info=True,
            path=str(request.url),
        )
        return JSONResponse(
            status_code=500,
            content=ProblemDetail(
                type="https://v2t2.example.com/errors/500",
                title="Internal Server Error",
                status=500,
                detail="An unexpected error occurred",
                instance=str(request.url),
            ).model_dump(),
        )

    return app
