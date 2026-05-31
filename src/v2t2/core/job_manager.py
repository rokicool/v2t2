"""Job manager — orchestrates job lifecycle with concurrency control.

Creates jobs, queries status, manages the async worker loop that
picks up pending jobs and processes them through the transcription
pipeline with BoundedSemaphore concurrency gating (D-10).

All public methods are called from API routes; _worker_loop runs
as a background asyncio task started from the FastAPI lifespan.
"""

import asyncio
import contextlib
from pathlib import Path
from typing import Any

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
    Concurrency is capped by an asyncio.BoundedSemaphore (D-10).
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
        self._semaphore = asyncio.BoundedSemaphore(settings.max_concurrency)
        self._accepting_jobs = True
        self._worker_task: asyncio.Task[None] | None = None

    # ── public API (called from routes) ──────────────────────────────

    async def create_job(self, file: UploadFile) -> Job:
        """Create a new transcription job from an uploaded file.

        Persists the uploaded file inside the job directory via the
        store (D-25), then records the job metadata.
        """
        job = Job(file_path="")  # real path set below after save_uploaded_file

        # D-25: persist uploaded file under jobs_dir/{uuid}/input.ext
        saved_path = self.store.save_uploaded_file(job.job_id, file)
        job.file_path = str(saved_path)

        self.store.save_job(job)
        logger.info("Job created", job_id=job.job_id)
        return job

    def get_job(self, job_id: str) -> Job | None:
        """Return the job record for the given ID, or None."""
        return self.store.load_job(job_id)

    def get_result(self, job_id: str) -> str | None:
        """Return the transcription result text, or None."""
        return self.store.load_result(job_id)

    def get_json_result(self, job_id: str) -> dict[str, Any] | None:
        """Return the structured transcription result, or None (D-39)."""
        return self.store.load_json_result(job_id)

    @property
    def is_at_capacity(self) -> bool:
        """True when the semaphore is fully acquired (at concurrency limit).

        D-10: POST /jobs returns 429 when this is True.
        """
        return self._semaphore.locked()

    # ── lifecycle (called from lifespan) ─────────────────────────────

    async def start(self) -> None:
        """Start the background worker loop (D-07 + D-22).

        Recovers any jobs stuck in PROCESSING from a prior crash,
        then launches the worker loop as an asyncio task.
        """
        recovered = self.store.recover_crashed_jobs()
        if recovered:
            logger.info(
                "Recovered crashed jobs",
                count=len(recovered),
                job_ids=recovered,
            )

        self._worker_task = asyncio.create_task(self._worker_loop())
        logger.info("JobManager worker loop started")

    async def shutdown(self, drain_timeout: float = 60.0) -> None:
        """Gracefully stop accepting jobs and drain the worker loop.

        Waits up to *drain_timeout* seconds for the current job to
        finish. On timeout the worker task is cancelled and the
        running job will be recovered as PENDING on next startup.
        """
        self._accepting_jobs = False

        if self._worker_task and not self._worker_task.done():
            try:
                await asyncio.wait_for(
                    self._worker_task,
                    timeout=drain_timeout,
                )
            except TimeoutError:
                self._worker_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await self._worker_task

        logger.info("JobManager shutdown complete")

    # ── worker loop ──────────────────────────────────────────────────

    async def _worker_loop(self) -> None:
        """Main worker loop: polls for pending jobs and processes them.

        D-10: uses BoundedSemaphore to cap concurrent transcriptions.
        Runs continuously while the server is accepting jobs.
        """
        while self._accepting_jobs:
            job = self.store.get_next_pending()
            if job is None:
                await asyncio.sleep(0.5)
                continue

            async with self._semaphore:
                if not self._accepting_jobs:
                    break
                await self._process_job(job)

    async def _process_job(self, job: Job) -> None:
        """Process a single job through the transcription pipeline.

        Transitions the job through PROCESSING → COMPLETED (or FAILED),
        calling the worker in a background thread via asyncio.to_thread
        (D-09). On completion the structured result is atomically written
        as result.json, and plain text is written as result.txt for
        backward compatibility (D-31, D-35). On failure the error is
        stored on the job record (D-19).
        """
        try:
            job.transition_to(JobState.PROCESSING)
            self.store.save_job(job)
            logger.info("Job processing started", job_id=job.job_id)

            # D-09: run transcription in a thread (CTranslate2 releases GIL)
            result = await asyncio.to_thread(
                self.worker.transcribe_and_format,
                job.file_path,
            )
            # result is now TranscribeResult (D-35)

            # D-31: store structured JSON result
            self.store.save_json_result(
                job.job_id,
                {
                    "job_id": job.job_id,
                    "text": result.text,
                    "language": result.language,
                    "language_probability": result.language_probability,
                    "segments": result.segments,
                },
            )
            # Also store plain text for backward compatibility
            self.store.save_result(job.job_id, result.text)

            job.result_path = str(self.store.job_dir(job.job_id) / "result.json")
            job.progress_pct = 100
            job.transition_to(JobState.COMPLETED)
            logger.info("Job completed", job_id=job.job_id)

        except Exception as exc:
            job.error_message = str(exc)  # D-19
            try:
                job.transition_to(JobState.FAILED)
            except ValueError:
                # Already in a terminal state — force the status
                job.status = JobState.FAILED
            logger.error(
                "Job failed",
                job_id=job.job_id,
                error=str(exc),
                exc_info=True,
            )

        finally:
            self.store.save_job(job)

            # D-25: clean up uploaded input file when keep_uploaded_files is
            # False. We only remove the input file, not the job metadata or
            # result — those must persist for GET /jobs/{id} and result retrieval.
            if not self.settings.keep_uploaded_files:
                _cleanup_input_file(self.store.job_dir(job.job_id))


# ── helpers ───────────────────────────────────────────────────────────


def _cleanup_input_file(job_dir: Path) -> None:
    """Remove input files from the job directory, keeping metadata/results.

    Only files starting with 'input' are removed — job.json and result.txt
    are preserved so the API can still serve status and result queries.
    """
    if not job_dir.exists():
        return
    for entry in job_dir.iterdir():
        if entry.is_file() and entry.name.startswith("input"):
            try:
                entry.unlink()
            except OSError:
                logger.debug("Could not remove input file %s", entry)
