# Phase 1: Audio Transcription MVP - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-05-30
**Phase:** 1-Audio Transcription MVP
**Areas discussed:** Project Structure, Configuration, Persistence, FFmpeg Integration, Worker Thread Model, CLI, API Shape, Error Responses, Logging, Model Loading, File Handling, Partial Results

---

## Project Structure

| Option | Description | Selected |
|--------|-------------|----------|
| `src/v2t2/` layered layout | `api/`, `core/`, `models/`, `transcription/`, `observability/`, `config.py`, `app.py`, `main.py` | ✓ |
| Flat module layout | Everything in a single package | |
| Namespace package | Multiple sub-packages installed separately | |

**Auto-selected:** Recommended — matches research ARCHITECTURE.md recommendation.
**Notes:** Standard FastAPI project layout. Clear separation of concerns with thin API layer, core business logic, and transcription engine wrapper.

## Configuration

| Option | Description | Selected |
|--------|-------------|----------|
| pydantic-settings + env vars | Typed settings, env var overrides, sensible defaults | ✓ |
| YAML/TOML config file | External config file, no env var support | |
| Hardcoded constants | No configuration, change code to change settings | |

**Auto-selected:** Recommended — standard FastAPI pattern with strong typing.

## Persistence

| Option | Description | Selected |
|--------|-------------|----------|
| Raw JSON with atomic writes | Write to temp + fsync + rename, one file per job | ✓ |
| diskcache (SQLite-backed) | Library abstraction, KV store with TTL support | |
| aiosqlite | Full SQL database, relational queries | |

**Auto-selected:** Recommended — research SUMMARY.md resolves the STACK.md vs ARCHITECTURE.md gap in favor of raw JSON. Simpler, directly inspectable, sufficient for v1.

## FFmpeg Integration

| Option | Description | Selected |
|--------|-------------|----------|
| Subprocess call | `subprocess.run(["ffmpeg", ...])`, zero dependencies | ✓ |
| ffmpeg-python | Python wrapper with fluent API | |
| PyAV | Python bindings to FFmpeg libraries | |

**Auto-selected:** Recommended — zero dependencies, well-known CLI, easy debugging. Research SUMMARY.md recommends this approach.

## Worker Thread Model

| Option | Description | Selected |
|--------|-------------|----------|
| asyncio.to_thread + ThreadPoolExecutor | CTranslate2 in thread, event loop free | ✓ |
| ProcessPoolExecutor | Separate processes for isolation | |
| Pure asyncio tasks | Transcription in event loop (blocks!) | |

**Auto-selected:** Recommended — CTranslate2 releases the GIL, thread-based is correct. PITFALLS.md warns against pure asyncio (blocks the event loop).

## CLI

| Option | Description | Selected |
|--------|-------------|----------|
| Typer | Type-hint-based CLI, Rich integration | ✓ |
| argparse (stdlib) | Standard library, no dependency | |
| Click | Raw Click, more verbose than Typer | |

**Auto-selected:** Recommended — STACK.md identifies Typer as the standard for new CLI tools. Built on Click, type hints for args, Rich integration.

## API Shape

| Option | Description | Selected |
|--------|-------------|----------|
| RESTful submit-poll-retrieve | POST /jobs, GET /jobs/{id}, GET /jobs/{id}/result | ✓ |
| OpenAI-compatible | Mimics OpenAI API surface for drop-in replacement | |
| GraphQL | Single endpoint, flexible queries | |

**Auto-selected:** Recommended — standard REST pattern, matches the async job model described in PROJECT.md and FEATURES.md.

## Error Responses

| Option | Description | Selected |
|--------|-------------|----------|
| RFC 7807 Problem Details | Structured JSON with type/title/status/detail/instance | ✓ |
| Simple {error: "message"} | Flat JSON with string message | |
| HTTP status only | No response body, just status code | |

**Auto-selected:** Recommended — standard API error format, machine-parseable, human-readable.

## Logging

| Option | Description | Selected |
|--------|-------------|----------|
| structlog dual output | Colored console (Rich) + JSON file (WatchedFileHandler) | ✓ |
| stdlib logging only | Plain text to both outputs | |
| loguru | Simpler setup, single output | |

**Auto-selected:** Recommended — STACK.md specifies structlog with dual output pattern for colored terminal + structured file.

## Model Loading

| Option | Description | Selected |
|--------|-------------|----------|
| FastAPI lifespan startup | Preload model before accepting connections | ✓ |
| Lazy first-request | Download and load on first transcription request | |
| Startup script | Separate setup step before running server | |

**Auto-selected:** Recommended — PITFALLS.md warns against lazy loading (first request timeout). Lifespan ensures model is ready before server starts.

## File Handling

| Option | Description | Selected |
|--------|-------------|----------|
| 500MB default + temp dir | Configurable max size, Python tempfile, cleanup on completion | ✓ |
| No limit | Accept any file size | |
| Small limit (25MB) | OpenAI-compatible cap | |

**Auto-selected:** Recommended — reasonable default for audio files. Configurable for different deployment scenarios.

## Partial Results

| Option | Description | Selected |
|--------|-------------|----------|
| All-at-once atomic write | Write full result after transcription completes | ✓ |
| Stream-to-disk | Write segments as they're produced | |

**Auto-selected:** Recommended — research SUMMARY.md recommends all-at-once for v1 simplicity. Stream-to-disk deferred to v1.x.

---

## the agent's Discretion

- Exact thread pool sizing and shutdown timeout values
- Internal error classification taxonomy for Problem Detail `type` URIs
- Specific chunking/beam_size parameters for faster-whisper (use library defaults initially)
- Job store directory layout structure (flat `jobs/{uuid}/` with `job.json` and `result.txt`)
- Log message format and field naming within structlog JSON output

## Deferred Ideas

None — all v2 features (SRT/VTT, webhooks, VAD, prompts, model selection, GPU, translation) are captured in REQUIREMENTS.md v2 section. Video support deferred to Phase 2.
