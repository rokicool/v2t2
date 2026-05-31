"""Job manager — orchestrates job lifecycle.

Creates jobs, queries status, manages the async worker loop that
picks up pending jobs and processes them to completion.

All public methods are called from API routes; _worker_loop runs
as a background asyncio task started from the FastAPI lifespan.
"""

import asyncio
import contextlib
import os
import tempfile
from pathlib import Path

import structlog
from fastapi import UploadFile

from v2t2.config import Settings
from v2t2.core.job_store import JobStore
from v2t2.core.worker import TranscriptionWorker
from v2t2.models.job import Job, JobState

logger = structlog.get_logger(__name__)


class JobManager:
    """Manages the full job lifecycle from creation through completion.

    Holds references to the JobStore (persistence), TranscriptionWorker
    (processing), and an asyncio.Task for the background worker loop.
    """

    def __init__(
        self,
        store: JobStore,
        worker: TranscriptionWorker,
        settings: Settings,
    ) -> None:
        self.store = store
        self.worker = worker
        self.settings = settings
        self._worker_task: asyncio.Task[None] | None = None
        self._running = False

    async def create_job(self, file: UploadFile) -> Job:
        """Create a new transcription job from an uploaded file.

        Saves the uploaded file to a temporary location so the worker
        can process it later.
        """
        # Save uploaded file to a temp path
        suffix = Path(file.filename or "upload").suffix or ".bin"
        fd, temp_path = tempfile.mkstemp(suffix=suffix, prefix="v2t2_")
        os.close(fd)

        content = await file.read()
        with open(temp_path, "wb") as f:
            f.write(content)

        job = Job(file_path=temp_path)
        self.store.save_job(job)
        logger.info("Job created", job_id=job.job_id)
        return job

    def get_job(self, job_id: str) -> Job | None:
        """Return the job record for the given ID, or None."""
        return self.store.load_job(job_id)

    def get_result(self, job_id: str) -> str | None:
        """Return the transcription result text, or None."""
        return self.store.load_result(job_id)

    @property
    def is_at_capacity(self) -> bool:
        """Check if the server is at concurrent processing capacity.

        Plan 02: Always returns False (stub — no real concurrency limit).
        Plan 03: Checks asyncio.BoundedSemaphore per D-10.
        """
        return False

    async def start(self) -> None:
        """Start the background worker loop as an asyncio task."""
        self._running = True
        self._worker_task = asyncio.create_task(self._worker_loop())
        logger.info("JobManager worker loop started")

    async def shutdown(self) -> None:
        """Gracefully stop the worker loop and cancel any pending work."""
        self._running = False
        if self._worker_task and not self._worker_task.done():
            self._worker_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._worker_task
        logger.info("JobManager shutdown complete")

    async def _worker_loop(self) -> None:
        """Main worker loop: polls for pending jobs and processes them.

        Runs continuously while the server is active. On shutdown,
        the loop is cancelled via the _worker_task.
        """
        while self._running:
            job = self.store.get_next_pending()
            if job is not None:
                await self._process_job(job)
            await asyncio.sleep(0.1)

    async def _process_job(self, job: Job) -> None:
        """Process a single job through the transcription pipeline.

        Transitions the job through PROCESSING → COMPLETED (or FAILED),
        calling the worker in a background thread via asyncio.to_thread.
        """
        try:
            job.transition_to(JobState.PROCESSING)
            self.store.save_job(job)
            logger.info("Job processing started", job_id=job.job_id)

            # Run transcription in a thread (D-09)
            result = await asyncio.to_thread(
                self.worker.transcribe_and_format, job.file_path
            )

            self.store.save_result(job.job_id, result)
            job.result_path = self.store.job_dir(job.job_id) + "/result.txt"
            job.progress_pct = 100
            job.transition_to(JobState.COMPLETED)
            self.store.save_job(job)
            logger.info("Job completed", job_id=job.job_id)

        except Exception as exc:
            job.error_message = str(exc)
            try:
                job.transition_to(JobState.FAILED)
            except ValueError:
                # If already in a terminal state, just record the error
                job.status = JobState.FAILED
            self.store.save_job(job)
            logger.error(
                "Job failed",
                job_id=job.job_id,
                error=str(exc),
                exc_info=True,
            )
