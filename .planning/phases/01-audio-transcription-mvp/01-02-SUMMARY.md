---
phase: 01-audio-transcription-mvp
plan: 02
subsystem: api
tags: [fastapi, pydantic, async, job-state-machine, e2e-testing]

# Dependency graph
requires:
  - phase: 01-01
    provides: "FastAPI app factory, Settings, structured logging, API router, /health endpoint"
provides:
  - JobState enum with 4-state machine and validated transitions
  - Job Pydantic model with all 8 D-06 fields
  - RFC 7807 ProblemDetail error model
  - In-memory JobStore (plan 03 replaces with atomic JSON files)
  - Stub TranscriptionWorker (plan 03 replaces with real Whisper)
  - JobManager orchestrating async job lifecycle
  - POST /jobs/, GET /jobs/{id}, GET /jobs/{id}/result API endpoints
  - Passing E2E integration test covering full happy path
affects: ["01-03 (file persistence)", "01-04 (resilience + error handling)"]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "StrEnum + VALID_TRANSITIONS for type-safe state machines"
    - "in-memory dict JobStore implementing interface contract for future file-backed swap"
    - "asyncio.create_task + polling worker loop for background job processing"
    - "TestClient context manager for FastAPI lifespan-aware integration testing"
    - "UUID path parameter validation via FastAPI type hints (T-02-01 mitigation)"

key-files:
  created:
    - src/v2t2/models/job.py (Job, JobState, VALID_TRANSITIONS)
    - src/v2t2/models/errors.py (ProblemDetail)
    - src/v2t2/core/job_store.py (in-memory JobStore)
    - src/v2t2/core/worker.py (TranscriptionWorker stub)
    - src/v2t2/core/job_manager.py (JobManager with async worker loop)
    - src/v2t2/api/jobs.py (POST /jobs, GET /jobs/{id}, GET /jobs/{id}/result)
    - src/v2t2/transcription/engine.py (stub TranscriptionEngine)
    - src/v2t2/transcription/formats.py (format_text plain-text formatter)
    - tests/conftest.py (test fixtures)
    - tests/test_e2e_transcription.py (E2E happy-path test)
  modified:
    - src/v2t2/api/router.py (registered jobs_router)
    - src/v2t2/app.py (reattached lifespan to JobManager pipeline)

key-decisions:
  - "Used StrEnum (Python 3.11+) over (str, Enum) for idiomatic string enums per ruff UP042"
  - "Used datetime.UTC alias (Python 3.11+) over timezone.utc per ruff UP017"
  - "TestClient must be used as context manager to trigger FastAPI lifespan (critical finding for Task 3)"
  - "In-memory JobStore uses dict[str, Job] + dict[str, str] matching the interface Plan 03 will implement with JSON files"

patterns-established:
  - "StrEnum + VALID_TRANSITIONS: type-safe state machines for job lifecycle"
  - "In-memory stub implementing full interface: allows testing the pipeline before real persistence/transcription exist"
  - "asyncio.create_task worker loop: polls JobStore for pending jobs, processes via asyncio.to_thread"
  - "UUID path param validation: FastAPI auto-validates UUID format, rejecting non-UUID job_ids with 422"

requirements-completed: [JOBS-01, JOBS-03, JOBS-05]

# Metrics
duration: 7min
completed: 2026-05-31
---

# Phase 01 Plan 02: Transcription Pipeline MVP Summary

**Three-endpoint job API with in-memory store, stub worker, and passing E2E integration test covering the full submit→poll→retrieve happy path**

## Performance

- **Duration:** ~7 min
- **Started:** 2026-05-31T02:24:36Z
- **Completed:** 2026-05-31T02:31:37Z
- **Tasks:** 3
- **Files modified:** 12

## Accomplishments

- Job state machine with 4 states (pending, processing, completed, failed) and validated transitions per D-06
- Three REST endpoints: POST /jobs (202), GET /jobs/{id} (200/404), GET /jobs/{id}/result (200/404/422)
- Background worker loop running in an asyncio task, picking up pending jobs and processing them
- Stub worker returns placeholder text with simulated 0.5s delay — real Whisper integration in Plan 03
- In-memory JobStore (dict-backed) implementing the full interface Plan 03 will reimplement with atomic JSON files
- E2E integration test passes: generates a valid WAV, submits it, polls for completion, retrieves placeholder text
- All new code passes ruff linting with zero errors (fixed 7 initial lint issues: B008, B904, SIM105, UP042, UP017, I001)

## Task Commits

Each task was committed atomically:

1. **Task 1: Failing E2E Test** - `3660cc1` (test)
2. **Task 2: Job Model + Store + API Routes** - `fb53711` (feat)
3. **Task 3: Wire Everything, Make Test Pass** - `94cc462` (fix)

## Files Created/Modified

- `src/v2t2/models/job.py` - JobState (StrEnum), VALID_TRANSITIONS, Job model with 8 D-06 fields and transition_to()
- `src/v2t2/models/errors.py` - RFC 7807 ProblemDetail with type, title, status, detail, instance
- `src/v2t2/core/job_store.py` - In-memory JobStore (dict-based) with save/load job and result, get_next_pending
- `src/v2t2/core/worker.py` - TranscriptionWorker.transcribe_and_format() returning placeholder with 0.5s delay
- `src/v2t2/core/job_manager.py` - JobManager with create_job, get_job, get_result, async worker loop, start/shutdown
- `src/v2t2/api/jobs.py` - POST /jobs/ (202), GET /jobs/{job_id} (200/404), GET /jobs/{job_id}/result (200/404/422)
- `src/v2t2/transcription/engine.py` - Stub TranscriptionEngine with SegmentStub placeholder
- `src/v2t2/transcription/formats.py` - format_text() joining segment.text with spaces
- `src/v2t2/api/router.py` - Registered jobs_router alongside existing health_router
- `src/v2t2/app.py` - Replaced WhisperModel lifespan with JobManager pipeline (JobStore → Engine → Worker → Manager)
- `tests/conftest.py` - Test fixtures with temp dir and TestClient context manager
- `tests/test_e2e_transcription.py` - E2E happy-path test with in-memory WAV generation and polling loop

## Decisions Made

- **StrEnum + VALID_TRANSITIONS** for type-safe state machines instead of plain Enum + external validation
- **TestClient context manager** required to trigger FastAPI lifespan events (critical finding — without it, app.state is empty)
- **datetime.UTC** over timezone.utc per Python 3.11+ idiom, matching project's 3.12+ floor
- **In-memory dict store** implementing the exact same interface Plan 03 will use for JSON files — zero API changes needed for the swap
- Used `contextlib.suppress` for CancelledError handling in shutdown per ruff SIM105

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] TestClient context manager required for lifespan**
- **Found during:** Task 3
- **Issue:** TestClient(app) without context manager doesn't trigger FastAPI lifespan events — app.state.job_manager was missing, causing `AttributeError: 'State' object has no attribute 'job_manager'`
- **Fix:** Wrapped TestClient(app) in `with` context manager in conftest.py
- **Files modified:** tests/conftest.py
- **Verification:** Test passes, startup logs show "JobManager worker loop started" and "Job pipeline ready"
- **Committed in:** 94cc462

**2. [Rule 1 - Bug] 7 ruff linting violations in initial implementation**
- **Found during:** Task 2 verification
- **Issue:** B008 (File() default), B904 (missing from e), SIM105 (try/except/pass), UP042 (str+Enum→StrEnum), UP017 (timezone.utc→UTC), I001 (import order)
- **Fix:** Applied all fixes: noqa comment for FastAPI File() pattern, added `from e` to HTTPException re-raise, used contextlib.suppress for CancelledError, switched to StrEnum and datetime.UTC, auto-fixed import order
- **Files modified:** src/v2t2/models/job.py, src/v2t2/api/jobs.py, src/v2t2/core/job_manager.py, tests/test_e2e_transcription.py
- **Verification:** `uv run ruff check src/ tests/` reports "All checks passed!"
- **Committed in:** fb53711

---

**Total deviations:** 2 auto-fixed (1 blocking, 1 bug)
**Impact on plan:** Both fixes essential for correctness and code quality. No scope creep. The context manager fix was a known Starlette/FastAPI behavior — the test fixture needed to enter the lifespan context.

## Issues Encountered

- TestClient context manager requirement: Starlette's TestClient only executes lifespan events when used with `with TestClient(app) as client:`. Without it, `app.state` is empty. This is documented Starlette behavior but easy to miss.

## User Setup Required

None — no external service configuration required.

## THREAT SURFACE NOTE

Threats T-02-01 through T-02-05 are all mitigated or accepted per the plan's threat model:
- **T-02-01 (UUID tampering):** MITIGATED — FastAPI UUID path param auto-rejects non-UUID job_ids with 422
- **T-02-02 (DoS file upload):** ACCEPTED — No size validation in stub phase; Plan 04 adds 500MB limit
- **T-02-03 (Info disclosure via error_message):** MITIGATED — error_message only exposed in GET /jobs/{id}; stub worker errors contain no system paths
- **T-02-04 (Path traversal):** MITIGATED — In-memory dict lookup (no filesystem paths in this phase)
- **T-02-05 (Repudiation):** ACCEPTED — No auth in v1 single-user deployment

## Next Phase Readiness

- Plan 02 delivers the working API contract — POST /jobs, GET status, GET result all function correctly
- Ready for Plan 03: replace in-memory JobStore with atomic JSON file persistence (D-05, D-07)
- Ready for Plan 04: add real faster-whisper engine, ffmpeg preprocessing, error taxonomy, resilience
- The interface contracts (JobStore methods, JobManager API, engine.transcribe signature) are stable and Plan 03/04 will implement the existing interfaces without API changes

---

*Phase: 01-audio-transcription-mvp*
*Plan: 02*
*Completed: 2026-05-31*

## Self-Check: PASSED

- All 10 created files exist on disk
- All 3 commits (3660cc1, fb53711, 94cc462) verified in git log
- E2E test passes: `uv run pytest tests/test_e2e_transcription.py -x -v`
- Ruff linting passes on all source and test files: `uv run ruff check src/ tests/`
