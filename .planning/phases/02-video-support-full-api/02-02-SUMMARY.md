---
phase: 02-video-support-full-api
plan: 02
subsystem: api
tags: [fastapi, faster-whisper, json, pydantic, structured-output, health-check]

# Dependency graph
requires:
  - phase: 02-video-support-full-api
    plan: 01
    provides: "Video format validation and e2e video pipeline (completed in 02-01)"

provides:
  - "Structured JSON result output with segments, word-level timestamps, and language metadata"
  - "Health endpoint extended with live job statistics (total, pending, processing, completed, failed)"
  - "Backward-compatible text result via result.json as canonical store with result.txt fallback"
  - "JobStore extended with JSON result persistence and stats query method"
  - "TranscribeResult Pydantic model encapsulating structured transcription output"

affects: []

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Canonical-on-read pattern: result.json is the single source of truth; result.txt derived for backward compatibility"
    - "Atomic write pattern reused for result.json (tempfile → os.fsync → os.replace)"
    - "Pydantic model (TranscribeResult) as internal boundary between worker and job manager"
    - "format parameter validation via whitelist (text, json) before any disk I/O"

key-files:
  created:
    - tests/test_json_result.py
    - tests/test_health_stats.py
  modified:
    - src/v2t2/transcription/engine.py
    - src/v2t2/transcription/formats.py
    - src/v2t2/core/worker.py
    - src/v2t2/core/job_store.py
    - src/v2t2/core/job_manager.py
    - src/v2t2/api/jobs.py
    - src/v2t2/api/health.py
    - src/v2t2/models/health.py
    - tests/test_e2e_transcription.py
    - tests/test_errors.py

key-decisions:
  - "D-37: word_timestamps=True enabled by default in TranscriptionEngine — negligible performance overhead, provides word-level data"
  - "D-30: JSON schema includes text, segments (with word-level timestamps), language, and language_probability"
  - "D-31: result.json is atomic-write canonical store; result.txt written alongside for backward compat"
  - "D-32: load_result() prefers result.json, falls back to result.txt for Phase 1 jobs"
  - "D-35: TranscribeResult Pydantic model encapsulates text, segments, language, language_probability"
  - "D-33: HealthResponse extended with job_stats dict — live counts from JobStore on each request"
  - "D-40: Unknown format param values return 400 with valid formats listed in detail"

patterns-established:
  - "Pattern 1: Canonical-on-read — load_result() tries JSON first, falls back to txt for Phase 1 compatibility"
  - "Pattern 2: format=json query param on existing GET /jobs/{id}/result endpoint (no new endpoint needed)"
  - "Pattern 3: job_stats computed live from directory scan on each health request (v1 scale adequate)"

requirements-completed:
  - JOBS-04
  - HLTH-01

# Metrics
duration: 30min
completed: 2026-05-30
---

# Phase 02 Plan 02: Structured JSON output with segments/timestamps and health job statistics

**format=json result with word-level timestamps, language metadata, and live job statistics on /health**

## Performance

- **Duration:** ~30 min
- **Started:** 2026-05-30 (approx)
- **Completed:** 2026-05-30
- **Tasks:** 7
- **Files modified:** 17

## Accomplishments

- TranscriptionEngine now passes `word_timestamps=True` to faster-whisper (D-37), enabling word-level timestamps in output
- `format_json()` formatter converts raw segments into structured JSON with per-segment text, timestamps, and per-word probability data
- `TranscribeResult` Pydantic model encapsulates both plain text and structured segment data from the worker
- JobStore extended with `save_json_result()`, `load_json_result()`, and `get_stats()` for JSON persistence and statistics
- JobManager writes `result.json` (canonical) and `result.txt` (backward compat) via new TranscribeResult interface
- GET /jobs/{id}/result?format=json returns `application/json` with segments, language, language_probability
- GET /jobs/{id}/result?format=text unchanged — text derived from canonical JSON store
- GET /health now includes `job_stats: {total, pending, processing, completed, failed}` computed live from JobStore
- Unknown format params (e.g. `?format=srt`) return 400 with valid formats listed

## Task Commits

1. **Task 1: Enable word_timestamps** - `4e15053` (feat)
2. **Task 2: add format_json() + TranscribeResult** - `cda43f6` (feat)
3. **Task 3: Extend JobStore with JSON + Stats** - `0563596` (feat)
4. **Task 4: Update JobManager interface** - `1744660` (feat)
5. **Task 5: Extend API with format=json + health stats** - `7426f4c` (feat)
6. **Task 6: Write tests** - `aa00c7d` (test)
7. **Task 7: Ruff + Mypy fixes** - `062a8af` (chore)

## Files Created/Modified

- `src/v2t2/transcription/engine.py` — word_timestamps=True in transcribe() call
- `src/v2t2/transcription/formats.py` — added format_json() for structured JSON output
- `src/v2t2/core/worker.py` — TranscribeResult Pydantic model, updated transcribe_and_format() return type
- `src/v2t2/core/job_store.py` — save_json_result(), load_json_result(), get_stats(), updated load_result()
- `src/v2t2/core/job_manager.py` — uses TranscribeResult, saves JSON result, get_json_result() method
- `src/v2t2/api/jobs.py` — format=json support, whitelist validation, JSONResponse
- `src/v2t2/api/health.py` — populates job_stats from JobStore
- `src/v2t2/models/health.py` — HealthResponse extended with job_stats field
- `tests/test_json_result.py` — JSON result structure, segment shape, text equivalence, bad format errors
- `tests/test_health_stats.py` — health stats presence, zero-count, pending count, post-completion count
- `tests/test_e2e_transcription.py` — added JSON result and health stats assertions
- `tests/test_errors.py` — added test_bad_format_param (400 for ?format=srt)

## Decisions Made

- Followed D-32 refinement from RESEARCH.md: store both `text` and `segments` in `result.json` for single-source-of-truth, with `result.txt` written alongside for backward compatibility
- Used `response_model=None` on the result endpoint since FastAPI cannot derive a Pydantic model from `PlainTextResponse | JSONResponse` union annotation
- Kept `save_result()` alongside `save_json_result()` for backward compatibility with Phase 1 job storage
- All type annotations use `dict[str, Any]` for JSON-compatible dicts, with `# type: ignore[no-any-return]` on `json.load()` since it always returns `Any`

## Deviations from Plan

None — plan executed exactly as written.

## Issues Encountered

- FastAPI raised `FastAPIError` on `PlainTextResponse | JSONResponse` union return type annotation — resolved by adding `response_model=None` to the route decorator since neither response type requires Pydantic serialization
- ruff `I001` import-sorting violations in `tests/test_errors.py` — auto-fixed
- ruff `F401` unused `os` import in `tests/test_recovery.py` — auto-fixed
- mypy reported 5 type errors (missing type args for `dict`, `no-any-return` from `json.load()`) — fixed with explicit `dict[str, Any]` annotations and `type: ignore` comment

## User Setup Required

None — no external service configuration required.

## Next Phase Readiness

- Plan 02-02 complete. All Phase 2 requirements (JOBS-02, JOBS-04, HLTH-01) now implemented.
- Phase 2 is complete — ready for phase verification.
- 25 tests pass, ruff clean, mypy clean.

---
*Phase: 02-video-support-full-api*
*Completed: 2026-05-30*
