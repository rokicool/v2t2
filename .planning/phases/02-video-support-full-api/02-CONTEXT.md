# Phase 2: Video Support & Full API - Context

**Gathered:** 2026-05-30
**Status:** Ready for planning

## Phase Boundary

This phase extends the audio transcription MVP to accept video files (with automatic audio extraction), deliver structured JSON results with segments and timestamps, and provide an enhanced health endpoint with job statistics. All changes are additive — the existing text output path and audio-only submission path remain intact.

**Requirements covered:** JOBS-02, JOBS-04, HLTH-01 (3 requirements)

**Out of scope for this phase:** SRT/VTT subtitle output (v2/OUTP-01, OUTP-02), word-level timestamps in JSON (v2/OUTP-03), webhooks (v2/JOBS-08), VAD filter (v2/JOBS-09), model selection per job (v2/JOBS-11), GPU auto-detect (v2/PERF-01), streaming partials (v2/ADVC-02), TTL cleanup (v2/ADVC-03).

## Implementation Decisions

### Video Support
- **D-27:** Accept video file extensions alongside audio: `.mp4`, `.mkv`, `.mov`, `.avi`, `.webm`. These are the five most common video containers. The existing worker already strips video tracks via ffmpeg `-vn` (D-08) — no worker changes needed, just validation expansion.
- **D-28:** No separate video-specific job type or endpoint. POST /jobs handles both audio and video uniformly — the ffmpeg preprocessing step normalizes everything to 16kHz mono WAV. The job metadata does not need to record whether the input was audio or video; the pipeline is format-agnostic.

### JSON Structured Output
- **D-29:** Add `format=json` query parameter to `GET /jobs/{id}/result`. Default remains `format=text` for backward compatibility (D-15).
- **D-30:** JSON result schema: `{job_id, segments: [{text, start, end, words: [{word, start, end, probability}]}], language, language_probability}`. Segments include text and millisecond timestamps. Words are the raw word-level data from faster-whisper (when available — see model variance note below).
- **D-31:** Store structured result as `result.json` in the job directory, alongside the existing `result.txt`. Both are written atomically in a single step after transcription (extends D-26). The text file remains for `format=text` queries.
- **D-32:** Derive `format=text` output from the stored `result.json` segments (join segment texts), rather than storing separate text. Single source of truth. Remove `result.txt` storage. The `format_text()` function in `formats.py` becomes a consumer of segment data, not a standalone producer.

### Health Endpoint Enhancement
- **D-33:** Extend `GET /health` response to include `job_stats: {total, pending, processing, completed, failed}`. Stats are computed live from the JobStore (scanning job dirs) on each health request — no separate counter maintains state.
- **D-34:** Add a `get_stats()` method to `JobStore` that returns `dict[str, int]` with counts per status. The health endpoint calls `request.app.state.job_manager.store.get_stats()`.

### Worker Interface Change
- **D-35:** Change `TranscriptionWorker.transcribe_and_format()` to return a structured result object instead of a plain string. Return type: `TranscribeResult(text: str, segments: list[dict], language: str, language_probability: float)`. This encapsulates both the formatted text and the raw segment data needed for JSON output.
- **D-36:** The `JobManager._process_job()` writes both `result.txt` (plain text) and `result.json` (structured) to the job directory. Only `result.json` is the canonical store; `result.txt` is derived for convenience.

### Model Variance
- **D-37:** Word-level timestamps (`segment.words`) are only available with `word_timestamps=True` in `model.transcribe()`. Enable this by default — the performance overhead is negligible. If a model/configuration doesn't support it, `words` field is an empty list in the JSON output.

### API Compatibility
- **D-38:** The `GET /jobs/{id}/result?format=text` endpoint continues to return `text/plain` with 200 — no response shape change for existing clients.
- **D-39:** The `GET /jobs/{id}/result?format=json` endpoint returns `application/json` with the structured schema from D-30. Returns 200.
- **D-40:** Unknown `format` parameter values return 400 (RFC 7807 Problem Detail) with message listing valid formats.

### the agent's Discretion
- Exact JSON field ordering in result schema
- Whether to use `round(timestamp, 3)` for millisecond precision in JSON
- Naming of the `TranscribeResult` dataclass/typeddict (or use Pydantic model)
- Whether health stats are computed via `JobStore` or `JobManager` (recommend JobStore.scan())
- Error message text for unknown format parameter
- Whether `result.txt` is kept or derived on-the-fly from `result.json`

## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Project-Level
- `.planning/PROJECT.md` — Project context, core value, constraints, key decisions
- `.planning/REQUIREMENTS.md` — All v1/v2 requirements with REQ-IDs and traceability

### Phase Definition
- `.planning/ROADMAP.md` — Phase 2 goal, success criteria, dependency chain

### Phase 1 Deliverables (this phase builds on)
- `.planning/phases/01-audio-transcription-mvp/01-CONTEXT.md` — D-01 through D-26 decisions
- `.planning/phases/01-audio-transcription-mvp/01-RESEARCH.md` — Architecture patterns used
- `src/v2t2/core/worker.py` — ffmpeg pipeline (already strips video with `-vn`)
- `src/v2t2/api/jobs.py` — existing submit/status/result endpoints
- `src/v2t2/api/health.py` — existing health endpoint (to extend)
- `src/v2t2/transcription/engine.py` — TranscriptionEngine (pass `word_timestamps=True`)
- `src/v2t2/transcription/formats.py` — format_text(), will add format_json()
- `src/v2t2/core/job_store.py` — atomic file persistence (extend with structured save)

### Research
- `.planning/research/PITFALLS.md` — Pitfall 10 (audio extraction from video), Pitfall 11 (output validation with language_probability)

### Config
- `.planning/config.json` — Granularity: coarse, mode: yolo, research/plan_check/verifier: enabled

## Existing Code Insights

### Reusable Assets
- **ffmpeg preprocessing (worker.py:62-105):** Already uses `-vn` flag which strips video tracks. The `_preprocess_audio` method works identically for audio and video input — no code changes needed for D-27.
- **faster-whisper segment data (engine.py:29-52):** segments already contain `.text`, `.start`, `.end`, `.words` attributes. Just need to serialize them.
- **JobStore scan capability:** `JobStore.recover_crashed_jobs()` already scans all job directories. A `get_stats()` method follows the same pattern.
- **format_text (formats.py:11-17):** 17-line function that joins segment texts. Will be adapted to accept structured data.

### Established Patterns
- **Atomic writes:** `JobStore.save_result()` writes to temp file then `os.replace()`. D-31 extends this to write `result.json` alongside `result.txt`.
- **RFC 7807 errors:** `app.py` exception handlers. D-40 adds a new 400 case for bad format parameter.
- **JobStore method style:** Methods like `load_job()`, `save_job()`, `save_result()` follow consistent error handling. `get_stats()` follows the same style.
- **API router pattern:** `api/jobs.py` uses FastAPI APIRouter with typed path/query params. New `format=json` is a query param addition.

### Integration Points
- **worker.py → formats.py:** Currently calls `format_text(segments)`. D-35/D-36 changes this to return structured data; formats.py becomes a consumer that both `format_text` and `format_json` operate on the same structured segments.
- **jobs.py → job_manager.py → job_store.py:** Currently `GET /jobs/{id}/result` calls `manager.get_result()` → `store.load_result()`. For `format=json`, a parallel path: `manager.get_json_result()` → `store.load_json_result()`.
- **health.py → app.state.job_manager:** Currently reads `model_name`, ffmpeg, uptime. D-33/D-34 adds `request.app.state.job_manager.store.get_stats()`.

## Specific Ideas

The user specified: video file upload, JSON output with segments/timestamps, health stats. The Phase 1 worker already handles video extraction via ffmpeg `-vn` — the primary Phase 2 work is API surface expansion, not pipeline changes.

## Deferred Ideas

All v2 features (SRT/VTT, per-job model selection, GPU auto-detect, webhooks, VAD, prompts) are captured in REQUIREMENTS.md v2 section. Word-level timestamps are included in Phase 2 JSON output per D-37 (they're a faster-whisper built-in feature, not a separate requirement).

---

*Phase: 2-Video Support & Full API*
*Context gathered: 2026-05-30*
