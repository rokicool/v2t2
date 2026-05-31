"""Crash recovery and atomic write integrity tests.

Verifies that jobs interrupted by a server crash are correctly
recovered to PENDING on restart (D-07), and that atomic writes
leave no temporary artifacts.

Per D-05 (atomic writes), D-07 (crash recovery).
"""

import json
import os
import tempfile

from v2t2.core.job_store import JobStore
from v2t2.models.job import Job, JobState


def test_crash_recovery():
    """Simulate a crash: PROCESSING jobs are reset to PENDING.

    Creates a job in PROCESSING state, then calls recover_crashed_jobs.
    The job should be reset to PENDING with an error_message set.
    """
    with tempfile.TemporaryDirectory() as jobs_dir:
        store = JobStore(jobs_dir)

        # Create a job and force it to PROCESSING
        job = Job(file_path="/tmp/fake.mp3")
        job.status = JobState.PROCESSING
        job.error_message = None
        store.save_job(job)

        # Recover
        recovered = store.recover_crashed_jobs()

        assert len(recovered) == 1, (
            f"Expected 1 recovered job, got {len(recovered)}: {recovered}"
        )
        assert recovered[0] == job.job_id

        # Verify the job was reset
        reloaded = store.load_job(job.job_id)
        assert reloaded is not None
        assert reloaded.status == JobState.PENDING, (
            f"Expected PENDING, got {reloaded.status}"
        )
        assert reloaded.error_message == "Recovered after server restart", (
            f"Unexpected error_message: {reloaded.error_message}"
        )

        # COMPLETED and FAILED jobs should NOT be touched
        completed_job = Job(file_path="/tmp/done.mp3")
        completed_job.status = JobState.COMPLETED
        store.save_job(completed_job)

        failed_job = Job(file_path="/tmp/bad.mp3")
        failed_job.status = JobState.FAILED
        store.save_job(failed_job)

        # Second recovery should report 0 recovered
        recovered2 = store.recover_crashed_jobs()
        assert len(recovered2) == 0, (
            f"Expected 0 recovered, got {len(recovered2)}"
        )

        # COMPLETED/FAILED jobs should be untouched
        assert store.load_job(completed_job.job_id).status == JobState.COMPLETED
        assert store.load_job(failed_job.job_id).status == JobState.FAILED


def test_atomic_write_integrity():
    """Verify atomic writes produce clean job.json with no .tmp artifacts.

    Checks that:
    - job.json exists and contains valid JSON loadable as a Job model
    - No .tmp files are left behind
    - Overwriting a job with the same job_id works correctly
    """
    with tempfile.TemporaryDirectory() as jobs_dir:
        store = JobStore(jobs_dir)

        # Create and save a job
        job = Job(file_path="/tmp/sample.wav")
        store.save_job(job)

        job_dir = store.job_dir(job.job_id)
        job_path = job_dir / "job.json"

        # job.json must exist and be valid JSON
        assert job_path.exists(), f"Expected {job_path} to exist"
        raw = job_path.read_text()
        data = json.loads(raw)
        assert data["job_id"] == job.job_id
        assert data["status"] == "pending"

        # Reload through Pydantic — validates schema
        reloaded = Job(**data)
        assert reloaded.job_id == job.job_id

        # No .tmp files should remain
        tmp_files = list(job_dir.glob("*.tmp"))
        assert len(tmp_files) == 0, (
            f"Found unexpected .tmp files: {[str(p) for p in tmp_files]}"
        )

        # Overwrite the same job (simulating status update)
        job.transition_to(JobState.PROCESSING)
        store.save_job(job)

        # Verify overwrite worked
        reloaded2 = store.load_job(job.job_id)
        assert reloaded2 is not None
        assert reloaded2.status == JobState.PROCESSING

        # Still no .tmp files
        tmp_files_after = list(job_dir.glob("*.tmp"))
        assert len(tmp_files_after) == 0, (
            f"Found .tmp files after overwrite: "
            f"{[str(p) for p in tmp_files_after]}"
        )
