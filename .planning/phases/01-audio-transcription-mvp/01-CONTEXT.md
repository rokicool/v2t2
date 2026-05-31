# Phase 1: Audio Transcription MVP - Context

**Gathered:** 2026-05-30
**Status:** Ready for planning

## Phase Boundary

This phase delivers the full audio transcription pipeline: users can start the server from the command line, submit audio files for async transcription, poll job status, retrieve plain text results, and have all jobs survive server restarts — with structured logging to both terminal and rotating file. Everything runs as a single process with zero external dependencies beyond ffmpeg on the system path.

**Requirements covered:** CLI-01, OBSV-01, JOBS-01, JOBS-03, JOBS-05, JOBS-06, JOBS-07 (7 requirements)

**Out of scope for this phase:** Video file support (Phase 2), JSON structured output with segments (Phase 2), health/stats endpoint (Phase 2), SRT/VTT output (v2), webhooks (v2), GPU acceleration (v2), model selection (v2).

## Implementation Decisions

### Project Structure
- **D-01:** Use `src/v2t2/` layout: `api/` (routers), `core/` (job_manager, job_store, worker), `models/` (Pydantic schemas), `transcription/` (engine wrapper, format helpers), `observability/` (logging setup), `config.py` (single config source), `app.py` (FastAPI app factory with lifespan), `main.py` (CLI entry point via Typer).
- **D-02:** Package manager is `uv`. Dependencies in `pyproject.toml`. Project is installable: `uv run v2t2 serve`.

### Configuration
- **D-03:** Use `pydantic-settings` for typed configuration. Settings sourced from env vars with sensible defaults (host, port, model size, concurrency limit, log level, temp directory, max upload size).
- **D-04:** Single `config.py` module as the source of truth. All other modules import settings from here. No scattered `os.getenv()` calls.

### Persistence
- **D-05:** Use raw JSON files with atomic writes (write to temp file, `os.fsync()`, `os.replace()`) — NOT diskcache. One file per job under a configurable `jobs_dir`. Simpler, directly inspectable, sufficient for v1 scale.
- **D-06:** Job schema: `{job_id, status (pending|processing|completed|failed), file_path, created_at, updated_at, result_path, error_message, progress_pct}`.
- **D-07:** On server startup, reset any jobs stuck in `processing` state to `pending` (crash recovery).

### FFmpeg Integration
- **D-08:** Use subprocess call to ffmpeg for audio extraction/resampling. Zero Python dependencies. Well-known CLI, easy to debug. Check for ffmpeg on system path at startup, fail with clear error if missing. Extract to 16kHz mono WAV before passing to faster-whisper.

### Worker Thread Model
- **D-09:** Use `asyncio.to_thread()` wrapping a synchronous `ThreadPoolExecutor(max_workers=1)`. CTranslate2 releases the GIL, so threads work correctly. The asyncio event loop stays free for API handling.
- **D-10:** Cap concurrent transcriptions with `asyncio.BoundedSemaphore(1)` — default to 1 for CPU. Return HTTP 429 when exhausted. Document how to increase for GPU setups.
- **D-11:** Always materialize the faster-whisper lazy generator: `segments, info = model.transcribe(...); segments = list(seggments)`. Never pass a live generator across function boundaries.

### CLI
- **D-12:** Use Typer for CLI. Single command: `v2t2 serve` with flags for host, port, model, concurrency, log level. Print startup banner with URL, model info, ffmpeg status.

### API Shape
- **D-13:** `POST /jobs` — multipart file upload, returns `{job_id: uuid}` with 202 Accepted.
- **D-14:** `GET /jobs/{job_id}` — returns job status: `{job_id, status, progress_pct, created_at, updated_at, error_message}`.
- **D-15:** `GET /jobs/{job_id}/result?format=text` — returns `text/plain` transcription. 404 if job not complete.
- **D-16:** `GET /health` — returns `{status: "ok", model: "...", ffmpeg_available: bool, uptime_seconds: N}`. 200 OK.
- **D-17:** Use UUID4 for job IDs. Path parameters with FastAPI validation.

### Error Responses
- **D-18:** Return errors as RFC 7807 Problem Details JSON: `{type, title, status, detail, instance}`. Examples: 413 for file too large, 429 for server busy, 422 for unsupported format, 404 for unknown job.
- **D-19:** Store error details on the job record so GET /jobs/{id} surfaces them after failure.

### Logging
- **D-20:** Use structlog for structured logging with dual output: colored console via Rich's ConsoleRenderer for terminal, plain JSON via WatchedFileHandler for rotating file. Configure via `logging.config.dictConfig`.
- **D-21:** Log rotation: 10MB per file, keep 5 backups. Configurable via settings.

### Model Loading
- **D-22:** Load the faster-whisper model in FastAPI lifespan startup event — before accepting connections. First request is fast. Model download happens on first startup if not cached; document this.
- **D-23:** Default model: `large-v3` with `compute_type="int8"` for CPU. Accept `--model` and `--compute-type` CLI flags.

### File Handling
- **D-24:** Max upload size: 500MB default (configurable). Validate at the API layer before accepting the file.
- **D-25:** Store uploaded files in a temp directory under `jobs_dir`. Clean up uploaded files after job completion (configurable; keep results). Use Python `tempfile` for safe handling.

### Partial Results
- **D-26:** Write transcription result to disk in a single atomic operation after the full transcription completes. Simpler for v1. No streaming partial results.

### the agent's Discretion
- Exact thread pool sizing and shutdown timeout values
- Internal error classification taxonomy for Problem Detail `type` URIs
- Specific chunking/beam_size parameters for faster-whisper (use library defaults initially)
- Job store directory layout structure (flat `jobs/{uuid}/` with `job.json` and `result.txt`)
- Log message format and field naming within structlog JSON output

## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Project-Level
- `.planning/PROJECT.md` — Project context, core value, constraints, key decisions
- `.planning/REQUIREMENTS.md` — All v1/v2 requirements with REQ-IDs and traceability

### Phase Definition
- `.planning/ROADMAP.md` — Phase 1 goal, success criteria, dependency chain

### Research (Phase 1 Planning)
- `.planning/research/STACK.md` — Recommended libraries with versions and rationale
- `.planning/research/ARCHITECTURE.md` — Component boundaries, data flow, build order
- `.planning/research/PITFALLS.md` — 11 critical pitfalls with prevention strategies (MUST READ before planning)
- `.planning/research/FEATURES.md` — Feature landscape, competitor analysis, dependency graph
- `.planning/research/SUMMARY.md` — Research synthesis, gap resolution recommendations, phase implications

### Config
- `.planning/config.json` — Granularity: coarse, mode: yolo, research/plan_check/verifier: enabled

## Existing Code Insights

### Reusable Assets
- None — greenfield project, no existing codebase.

### Established Patterns
- None — this phase establishes all patterns. Follow the architecture from ARCHITECTURE.md: layered structure (config → models → store → manager → worker → api → app).

### Integration Points
- `ffmpeg` must be on system PATH (runtime dependency, not Python package).
- faster-whisper model cache lives in the default HuggingFace cache directory (`~/.cache/huggingface/`).

## Specific Ideas

The user specified: Python with uv, CLI startup, async job submission for audio transcription, polling for status, text result retrieval, screen + file logging, open-source models.

## Deferred Ideas

None — discussion stayed within phase scope. All v2 features (SRT/VTT, webhooks, VAD, prompts, model selection, GPU, translation) are captured in REQUIREMENTS.md v2 section. Video support (JOBS-02, JOBS-04, HLTH-01) deferred to Phase 2.

---

*Phase: 1-Audio Transcription MVP*
*Context gathered: 2026-05-30*
