"""Job state machine and data model.

Defines the JobState enum, valid state transitions, and the canonical Job
Pydantic model used throughout the system.

Per D-06 (job schema), D-07 (crash recovery), Pattern 1 (RESEARCH.md lines 310-340).
"""

import uuid
from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class JobState(StrEnum):
    """Valid job states for the transcription lifecycle."""

    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


VALID_TRANSITIONS: dict[JobState, set[JobState]] = {
    JobState.PENDING: {JobState.PROCESSING},
    JobState.PROCESSING: {JobState.COMPLETED, JobState.FAILED},
}


class Job(BaseModel):
    """Canonical job record with all D-06 fields.

    Stored in-memory (JobStore dict) in Plan 02; persisted to JSON files
    in Plan 03. The JobManager enforces state transitions via transition_to().
    """

    job_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    status: JobState = JobState.PENDING
    file_path: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    result_path: str | None = None
    error_message: str | None = None
    progress_pct: int = 0

    def transition_to(self, new_state: JobState) -> None:
        """Transition the job to a new state, enforcing valid transitions.

        Raises ValueError if the transition is not allowed.

        Per D-07: on crash recovery, PROCESSING jobs are reset to PENDING.
        """
        allowed = VALID_TRANSITIONS.get(self.status, set())
        if new_state not in allowed:
            raise ValueError(
                f"Invalid transition: {self.status.value} → {new_state.value}"
            )
        self.status = new_state
        self.updated_at = datetime.now(UTC)
