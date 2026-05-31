"""In-memory job store.

Plan 02: Uses dict[str, Job] for storage — no filesystem persistence.
Plan 03: Replaces with atomic JSON file store per D-05.

All methods match the interface contract defined in Plan 01-02 so Plan 03
can drop in a file-backed implementation without API changes.
"""

from v2t2.models.job import Job, JobState


class JobStore:
    """In-memory key-value store for Job records and results.

    Plan 02: Backed by Python dicts (lost on restart).
    Plan 03: Backed by atomic JSON files under jobs_dir.
    """

    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._results: dict[str, str] = {}

    def save_job(self, job: Job) -> None:
        """Upsert a job record into the store."""
        self._jobs[job.job_id] = job

    def load_job(self, job_id: str) -> Job | None:
        """Retrieve a job record by ID, or None if not found."""
        return self._jobs.get(job_id)

    def save_result(self, job_id: str, text: str) -> None:
        """Store transcription result text for a completed job."""
        self._results[job_id] = text

    def load_result(self, job_id: str) -> str | None:
        """Retrieve transcription result text, or None if not yet available."""
        return self._results.get(job_id)

    def job_dir(self, job_id: str) -> str:
        """Return the expected directory path for a job (stub — no dirs created)."""
        return f"./jobs/{job_id}"

    def get_next_pending(self) -> Job | None:
        """Return the first pending job (FIFO-ish), or None if none pending.

        Iterates over all jobs to find one in PENDING state.
        """
        for job in self._jobs.values():
            if job.status == JobState.PENDING:
                return job
        return None
