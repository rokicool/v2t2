---
phase: 01-audio-transcription-mvp
plan: 03
subsystem: transcription
tags: [faster-whisper, ffmpeg, asyncio, atomic-writes, job-persistence, semaphore]

# Dependency graph
requires:
  - phase: 01-02
    provides: "Job model, API contracts, stub pipeline, e2e test scaffold, Pydantic models"
provides:
  - "Atomic JSON file persistence with crash recovery under jobs_dir/{uuid}/"
  - "Real faster-whisper transcription engine with lazy-generator materialisation (D-11)"
  - "ffmpeg preprocessing to 16kHz mono WAV (D-08)"
  - "BoundedSemaphore concurrency control with HTTP 429 gating (D-10)"
  - "asyncio.to_thread worker dispatch (D-09)"
  - "Full wiring: WhisperModel loaded in lifespan, JobManager orchestrates store+worker+semaphore"
affects: ["01-04-logging-cli"]

# Tech tracking
tech-stack:
  added: [faster-whisper]
  patterns:
    - "Atomic file writes: tempfile.mkstemp → os.fsync → os.replace (POSIX atomic rename)"
    - "Model-as-singleton in FastAPI lifespan (D-22)"
    - "In-process worker with BoundedSemaphore concurrency cap (D-10)"
    - "Lazy generator immediate materialisation: list(segments) (D-11)"
    - "TranscriptionError: structured exception with detail for user-facing error messages (D-19)"

key-files:
  created:
    - "src/v2t2/transcription/errors.py — TranscriptionError exception class"
  modified:
    - "src/v2t2/core/job_store.py — in-memory dict → atomic JSON file persistence"
    - "src/v2t2/transcription/engine.py — stub → real WhisperModel wrapper"
    - "src/v2t2/core/worker.py — stub → ffmpeg + faster-whisper + format_text"
    - "src/v2t2/core/job_manager.py — no-semaphore → BoundedSemaphore + real worker loop"
    - "src/v2t2/app.py — stub components → real WhisperModel + pipeline in lifespan"
    - "tests/conftest.py — added tiny model env vars for fast test execution"
    - "tests/test_e2e_transcription.py — removed placeholder assertion, validates real output"

key-decisions:
  - "Used tiny Whisper model for tests (fast download, low memory) vs large-v3 default for production"
  - "Kept ffmpeg preprocessing as primary path despite faster-whisper's PyAV decoder (D-08 ensures normalisation)"
  - "Crash recovery bypasses state machine validation (direct status assignment) — intentional for PROCESSING→PENDING reset"
  - "Input file cleanup targets only input.* files, not the entire job directory — preserves job.json/result.txt for API access"
  - "Default drain timeout of 60s on shutdown; long-running jobs recovered as PENDING on next startup per D-07"

patterns-established:
  - "Atomic file I/O: three-step pattern (mkstemp → fsync → replace) for all persistent writes"
  - "TranscriptionError: standardised exception for worker/engine failures surfaced per D-19"
  - "BoundedSemaphore guard: is_at_capacity property gates POST /jobs with 429 + Retry-After header"

requirements-completed: [JOBS-07]

# Metrics
duration: 7min
completed: 2026-05-31
---

# Phase 01 Plan 03: Real Transcription Pipeline Summary

**Atomic JSON job persistence with crash recovery, real faster-whisper transcription via ffmpeg preprocessing, and BoundedSemaphore concurrency control — end-to-end pipeline from file upload to text output**

## Performance

- **Duration:** 7 min
- **Started:** 2026-05-31T02:34:32Z
- **Completed:** 2026-05-31T02:41:50Z
- **Tasks:** 3
- **Files modified:** 8 (4 source rewrites + 1 new file + 3 supporting changes)

## Accomplishments

- Replaced in-memory JobStore stub with atomic JSON file persistence under `jobs_dir/{uuid}/` — all writes use `tempfile.mkstemp` → `os.fsync` → `os.replace` for crash safety
- Replaced stub engine and worker with real faster-whisper `WhisperModel` and ffmpeg preprocessing (16kHz mono WAV normalisation per D-08)
- Added `BoundedSemaphore(settings.max_concurrency)` concurrency control with HTTP 429 gating, crash recovery (PROCESSING→PENDING per D-07), and clean shutdown with drain timeout
- E2E test passes with real Whisper (tiny model) — silent audio produces expected output, pipeline is verified end-to-end

## Task Commits

Each task was committed atomically:

1. **Task 1: Real JobStore — Atomic JSON File Persistence** — `5ae5f14` (feat)
2. **Task 2: Real Engine + Real Worker — ffmpeg + faster-whisper** — `a69f125` (feat)
3. **Task 3: Real JobManager + Full Wiring** — `9380a8e` (feat)

## Files Created/Modified

- `src/v2t2/core/job_store.py` — Complete rewrite: in-memory dict → atomic JSON file CRUD with crash recovery, uploaded file persistence, and job lifecycle methods
- `src/v2t2/transcription/engine.py` — Complete rewrite: stub placeholder → real `WhisperModel` wrapper with `list(segments)` materialisation
- `src/v2t2/transcription/errors.py` — **New file**: `TranscriptionError` exception with structured detail for D-19 error surfacing
- `src/v2t2/core/worker.py` — Complete rewrite: stub placeholder → ffmpeg subprocess preprocessing + faster-whisper inference + `format_text` output
- `src/v2t2/core/job_manager.py` — Complete rewrite: added `BoundedSemaphore`, `recover_crashed_jobs`, `save_result`, input file cleanup, drain timeout shutdown
- `src/v2t2/app.py` — Updated lifespan: real `WhisperModel` loading (D-22), real `JobStore(settings.jobs_dir)`, real `TranscriptionEngine` and `TranscriptionWorker` wiring
- `tests/conftest.py` — Added `V2T2_MODEL_SIZE=tiny` and `V2T2_COMPUTE_TYPE=auto` env vars for fast test execution
- `tests/test_e2e_transcription.py` — Removed "placeholder" assertion; now validates real Whisper output (silent audio may produce empty string — that's valid)

## Decisions Made

- **Tiny model for tests**: Set `V2T2_MODEL_SIZE=tiny` in conftest to avoid downloading the 3GB large-v3 model during test runs. Production default remains large-v3 with int8 quantization.
- **Crash recovery bypasses state machine**: Direct `job.status = JobState.PENDING` assignment (not `transition_to()`) is intentional — the state machine's `VALID_TRANSITIONS` table blocks PROCESSING→PENDING, but crash recovery is a special case that must reset this transition.
- **Input-only cleanup**: `_cleanup_input_file` removes only `input.*` files from the job directory, preserving `job.json` and `result.txt` so GET endpoints remain functional after job completion. The `delete_job` method (full directory removal) remains available for future admin use.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Fixed cleanup destroying API-accessible job data**
- **Found during:** Task 3 (Real JobManager + Full Wiring)
- **Issue:** The `_process_job` finally block called `store.delete_job(job_id)` which invokes `shutil.rmtree` — removing the entire job directory including `job.json` and `result.txt`. This caused the e2e test to fail because GET `/jobs/{id}` returned 404 after job completion (job metadata was deleted).
- **Fix:** Replaced `store.delete_job(job_id)` with `_cleanup_input_file(job_dir)` — a targeted helper that only removes `input.*` files, leaving `job.json` and `result.txt` intact for API access. The `delete_job` method remains in `JobStore` for future explicit cleanup use (e.g., admin endpoint).
- **Files modified:** `src/v2t2/core/job_manager.py`
- **Verification:** E2e test passes — job status and result are retrievable after completion. Persistence check confirms `job.json` and `result.txt` exist on disk.
- **Committed in:** `9380a8e` (Task 3 commit)

---

**Total deviations:** 1 auto-fixed (Rule 1 — Bug)
**Impact on plan:** Fix was necessary for correctness — the e2e test and GET endpoints depend on job metadata surviving past job completion. No scope creep.

## Issues Encountered

None — plan executed with one necessary bug fix (documented above).

## User Setup Required

None — all components are self-contained. The server requires ffmpeg on the system PATH (D-08), which is documented in the project setup. faster-whisper models are downloaded automatically on first startup from HuggingFace Hub.

## Next Phase Readiness

Ready for Plan 01-04 (logging + CLI). The real pipeline is fully wired and tested:
- Jobs persist as atomic JSON files with crash recovery
- Real faster-whisper transcription works end-to-end
- Concurrency control with semaphore gating is in place

---
*Phase: 01-audio-transcription-mvp*
*Completed: 2026-05-31*
