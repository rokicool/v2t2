"""Atomic JSON file job store.

Plan 02: Uses dict[str, Job] for storage — no filesystem persistence.
Plan 03: Replaced with atomic JSON file store per D-05.

All methods match the interface contract defined in Plan 01-02 so
downstream code requires no API changes.
"""

import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

from fastapi import UploadFile

from v2t2.models.job import Job, JobState


class JobStore:
    """File-backed key-value store for Job records and transcription results.

    Each job lives under jobs_dir/{uuid}/ with:
      - job.json     (atomic write via tempfile → os.fsync → os.replace)
      - result.txt   (atomic write, same pattern)
      - input.ext    (uploaded file, atomic write)

    Crash safety: partial writes during a crash leave only .tmp files;
    os.replace guarantees either the old or new file exists on POSIX.
    """

    def __init__(self, jobs_dir: str | Path) -> None:
        """Initialise the store, creating the jobs directory if needed."""
        self.jobs_dir = Path(jobs_dir)
        self.jobs_dir.mkdir(parents=True, exist_ok=True)

    # ── path helpers ──────────────────────────────────────────────────

    def job_dir(self, job_id: str) -> Path:
        """Return the per-job subdirectory path."""
        return self.jobs_dir / job_id

    # ── job persistence ───────────────────────────────────────────────

    def save_job(self, job: Job) -> None:
        """Atomic write of job metadata to job.json.

        Per D-05: write to tempfile → os.fsync → os.replace.
        Crash during write leaves only a .tmp file — no corruption.
        """
        job_dir = self.job_dir(job.job_id)
        job_dir.mkdir(parents=True, exist_ok=True)
        job_path = job_dir / "job.json"

        fd, tmp_path = tempfile.mkstemp(dir=job_dir, suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(job.model_dump(), f, indent=2, default=str)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, job_path)  # atomic on POSIX
        except Exception:
            os.unlink(tmp_path)
            raise

    def load_job(self, job_id: str) -> Job | None:
        """Load a job record from disk, or return None if not found."""
        job_path = self.job_dir(job_id) / "job.json"
        if not job_path.exists():
            return None
        with open(job_path) as f:
            return Job(**json.load(f))

    # ── result persistence ────────────────────────────────────────────

    def save_result(self, job_id: str, text: str) -> None:
        """Atomic write of transcription result to result.txt (D-26)."""
        job_dir = self.job_dir(job_id)
        job_dir.mkdir(parents=True, exist_ok=True)
        result_path = job_dir / "result.txt"

        fd, tmp_path = tempfile.mkstemp(dir=job_dir, suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as f:
                f.write(text)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, result_path)
        except Exception:
            os.unlink(tmp_path)
            raise

    def load_result(self, job_id: str) -> str | None:
        """Load transcription result as plain text.

        Prefers result.json (Phase 2), falls back to result.txt (Phase 1).
        """
        data = self.load_json_result(job_id)
        if data is not None:
            return str(data.get("text", ""))
        # Fallback: Phase 1 jobs only have result.txt
        result_path = self.job_dir(job_id) / "result.txt"
        if not result_path.exists():
            return None
        try:
            return result_path.read_text()
        except OSError:
            return None

    def save_json_result(self, job_id: str, result: dict[str, Any]) -> None:
        """Atomic write of structured transcription result to result.json (D-31)."""
        job_dir = self.job_dir(job_id)
        job_dir.mkdir(parents=True, exist_ok=True)
        result_path = job_dir / "result.json"
        tmp_path = result_path.with_suffix(".json.tmp")
        with open(tmp_path, "w") as f:
            json.dump(result, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, result_path)

    def load_json_result(self, job_id: str) -> dict[str, Any] | None:
        """Load structured transcription result from result.json."""
        result_path = self.job_dir(job_id) / "result.json"
        if not result_path.exists():
            return None
        try:
            with open(result_path) as f:
                return json.load(f)  # type: ignore[no-any-return]
        except (json.JSONDecodeError, OSError):
            return None

    def get_stats(self) -> dict[str, int]:
        """Return job counts by status: total, pending, processing, completed, failed (D-34)."""
        stats: dict[str, int] = {
            "total": 0,
            "pending": 0,
            "processing": 0,
            "completed": 0,
            "failed": 0,
        }
        if not self.jobs_dir.exists():
            return stats
        for entry in self.jobs_dir.iterdir():
            if not entry.is_dir():
                continue
            job = self.load_job(entry.name)
            if job is None:
                continue
            stats["total"] += 1
            status_key = job.status.value
            if status_key in stats:
                stats[status_key] += 1
        return stats

    # ── uploaded file handling ────────────────────────────────────────

    def save_uploaded_file(self, job_id: str, file: UploadFile) -> Path:
        """Persist the uploaded file inside the job directory (D-25).

        Called from the async JobManager.create_job which has already
        spooled the file data — we read synchronously from the underlying
        file handle.
        """
        job_dir = self.job_dir(job_id)
        job_dir.mkdir(parents=True, exist_ok=True)

        suffix = Path(file.filename or "upload").suffix or ".bin"
        dest_path = job_dir / f"input{suffix}"

        content = file.file.read()
        file.file.seek(0)  # rewind for any downstream re-read

        fd, tmp_path = tempfile.mkstemp(dir=job_dir, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(content)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, dest_path)
        except Exception:
            os.unlink(tmp_path)
            raise

        return dest_path

    # ── job lifecycle ─────────────────────────────────────────────────

    def get_next_pending(self) -> Job | None:
        """Return the oldest pending job (FIFO), or None.

        Scans all job directories, loads their metadata, and returns
        the first PENDING job sorted by created_at ascending.
        """
        pending: list[Job] = []
        for entry in self.jobs_dir.iterdir():
            if not entry.is_dir():
                continue
            job = self.load_job(entry.name)
            if job is not None and job.status == JobState.PENDING:
                pending.append(job)

        if not pending:
            return None

        pending.sort(key=lambda j: j.created_at)
        return pending[0]

    def recover_crashed_jobs(self) -> list[str]:
        """Crash recovery per D-07.

        Scans all jobs; any stuck in PROCESSING are reset to PENDING
        with an error message indicating they were recovered.
        Returns the list of recovered job IDs.
        """
        recovered: list[str] = []
        for entry in self.jobs_dir.iterdir():
            if not entry.is_dir():
                continue
            job = self.load_job(entry.name)
            if job is not None and job.status == JobState.PROCESSING:
                # Direct assignment bypasses state machine — intentional
                # for crash recovery (VALID_TRANSITIONS blocks PENDING→PENDING).
                job.status = JobState.PENDING
                job.error_message = "Recovered after server restart"
                self.save_job(job)
                recovered.append(job.job_id)
        return recovered

    def delete_job(self, job_id: str) -> None:
        """Remove the entire job directory including all artifacts."""
        job_dir = self.job_dir(job_id)
        if job_dir.exists():
            shutil.rmtree(job_dir)
