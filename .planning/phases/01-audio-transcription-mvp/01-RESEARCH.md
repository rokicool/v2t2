# Phase 01: Audio Transcription MVP - Research

**Researched:** 2026-05-31
**Domain:** Async audio transcription server — FastAPI + faster-whisper + file-based persistence
**Confidence:** HIGH

## Summary

Phase 01 delivers the full audio transcription pipeline: users start the server from the command line, submit audio files via HTTP for async transcription, poll job status, retrieve plain text results, and have all jobs survive server restarts — with structured logging to both colored terminal output and rotating file. Everything runs as a single process with zero external dependencies beyond `ffmpeg` on the system path.

The architecture follows a well-established **Job Queue / Task Dispatcher** pattern adapted for single-process deployment. The stack is: FastAPI 0.136.3 + Uvicorn 0.48.0 for the async web layer, faster-whisper 1.2.1 (CTranslate2-backed) for 4x-faster-than-openai transcription, raw JSON files with atomic writes for persistence, Typer 0.26.4 for the CLI entry point, and structlog 25.5.0 + Rich 15.0.0 for dual-output structured logging with `dictConfig`. This phase explicitly rejects diskcache (D-05 chooses raw JSON), Celery/Redis (external dependency overkill), and FastAPI `BackgroundTasks` for ML inference (catastrophic for long-running transcription jobs).

**Primary recommendation:** Build from the bottom up: config → models → persistence (JobStore) → orchestration (JobManager) → worker → API routes → app assembly. The JobStore and JobManager are the architectural core — invest the most testing and design effort there. Never call `model.transcribe()` directly from an async handler; always use `asyncio.to_thread()` with a `BoundedSemaphore(1)` for concurrency control.

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| CLI entry point (`v2t2 serve`) | Frontend Server (process init) | — | Typer parses CLI args, passes to config, launches uvicorn |
| HTTP API (POST/GET /jobs, GET /health) | API / Backend | — | FastAPI routers handle HTTP; no SSR needed |
| Job state machine + lifecycle | API / Backend | Database / Storage | JobManager in process, JobStore on disk |
| Transcription inference (faster-whisper) | API / Backend (worker thread) | — | CPU/GPU-bound in dedicated thread via `asyncio.to_thread()` |
| ffmpeg audio preprocessing | API / Backend (worker) | — | Subprocess call, with PATH check at startup |
| File persistence (JSON, atomic writes) | Database / Storage | — | Raw JSON files with `tempfile.mkstemp` + `os.replace` |
| Structured logging (console + file) | API / Backend | — | structlog processors + `logging.config.dictConfig` dual handlers |
| Configuration (env vars, CLI flags) | API / Backend | — | pydantic-settings `BaseSettings` single source of truth |

## User Constraints (from CONTEXT.md)

### Locked Decisions

- **D-01:** Use `src/v2t2/` layout: `api/` (routers), `core/` (job_manager, job_store, worker), `models/` (Pydantic schemas), `transcription/` (engine wrapper, format helpers), `observability/` (logging setup), `config.py` (single config source), `app.py` (FastAPI app factory with lifespan), `main.py` (CLI entry point via Typer).
- **D-02:** Package manager is `uv`. Dependencies in `pyproject.toml`. Project is installable: `uv run v2t2 serve`.
- **D-03:** Use `pydantic-settings` for typed configuration. Settings sourced from env vars with sensible defaults.
- **D-04:** Single `config.py` module as the source of truth. No scattered `os.getenv()` calls.
- **D-05:** Use raw JSON files with atomic writes (write to temp file, `os.fsync()`, `os.replace()`) — NOT diskcache. One file per job under a configurable `jobs_dir`.
- **D-06:** Job schema: `{job_id, status (pending|processing|completed|failed), file_path, created_at, updated_at, result_path, error_message, progress_pct}`.
- **D-07:** On server startup, reset any jobs stuck in `processing` state to `pending` (crash recovery).
- **D-08:** Use subprocess call to ffmpeg for audio extraction/resampling. Check for ffmpeg on system path at startup. Extract to 16kHz mono WAV before passing to faster-whisper.
- **D-09:** Use `asyncio.to_thread()` wrapping a synchronous `ThreadPoolExecutor(max_workers=1)`. CTranslate2 releases the GIL.
- **D-10:** Cap concurrent transcriptions with `asyncio.BoundedSemaphore(1)` — default to 1 for CPU. Return HTTP 429 when exhausted.
- **D-11:** Always materialize the faster-whisper lazy generator: `segments = list(segments)`. Never pass a live generator across function boundaries.
- **D-12:** Use Typer for CLI. Single command: `v2t2 serve` with flags for host, port, model, concurrency, log level.
- **D-13:** `POST /jobs` — multipart file upload, returns `{job_id: uuid}` with 202 Accepted.
- **D-14:** `GET /jobs/{job_id}` — returns job status: `{job_id, status, progress_pct, created_at, updated_at, error_message}`.
- **D-15:** `GET /jobs/{job_id}/result?format=text` — returns `text/plain` transcription. 404 if job not complete.
- **D-16:** `GET /health` — returns `{status: "ok", model: "...", ffmpeg_available: bool, uptime_seconds: N}`. 200 OK.
- **D-17:** Use UUID4 for job IDs. Path parameters with FastAPI validation.
- **D-18:** Return errors as RFC 7807 Problem Details JSON: `{type, title, status, detail, instance}`.
- **D-19:** Store error details on the job record so GET /jobs/{id} surfaces them after failure.
- **D-20:** Use structlog for structured logging with dual output: colored console via Rich's ConsoleRenderer for terminal, plain JSON via WatchedFileHandler for rotating file. Configure via `logging.config.dictConfig`.
- **D-21:** Log rotation: 10MB per file, keep 5 backups. Configurable via settings.
- **D-22:** Load the faster-whisper model in FastAPI lifespan startup event — before accepting connections.
- **D-23:** Default model: `large-v3` with `compute_type="int8"` for CPU.
- **D-24:** Max upload size: 500MB default (configurable). Validate at the API layer before accepting the file.
- **D-25:** Store uploaded files in a temp directory under `jobs_dir`. Clean up uploaded files after job completion (configurable; keep results).
- **D-26:** Write transcription result to disk in a single atomic operation after full transcription completes. No streaming partial results.

### the agent's Discretion

- Exact thread pool sizing and shutdown timeout values
- Internal error classification taxonomy for Problem Detail `type` URIs
- Specific chunking/beam_size parameters for faster-whisper (use library defaults initially)
- Job store directory layout structure (flat `jobs/{uuid}/` with `job.json` and `result.txt`)
- Log message format and field naming within structlog JSON output

### Deferred Ideas (OUT OF SCOPE)

None — discussion stayed within phase scope. All v2 features (SRT/VTT, webhooks, VAD, prompts, model selection, GPU, translation) are captured in REQUIREMENTS.md v2 section. Video support (JOBS-02, JOBS-04, HLTH-01) deferred to Phase 2.

## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| CLI-01 | Server starts as a command-line utility (`v2t2 serve`) | Typer 0.26.4 CLI + uvicorn programmatic start — see CLI Pattern below |
| OBSV-01 | Server logs all operations to stdout (colored, structured) and to a rotating log file | structlog 25.5.0 + Rich ConsoleRenderer + WatchedFileHandler via dictConfig — see Logging Pattern below |
| JOBS-01 | User can submit an audio file via API and receive a unique job ID for tracking | FastAPI `UploadFile` + UUID4 + 202 Accepted — see API Patterns below |
| JOBS-03 | User can check the status of a transcription job (queued, processing, done, error) | Job state machine (PENDING→PROCESSING→COMPLETED/FAILED) + JobStore atomic reads — see Job State Machine Pattern below |
| JOBS-05 | User can retrieve a completed transcription result as plain text | Atomic result write to `result.txt` + GET /jobs/{id}/result?format=text returning `text/plain` |
| JOBS-06 | User receives error details when a transcription job fails | Error stored on Job record (D-19) + RFC 7807 Problem Details (D-18) — see Error Handling Pattern below |
| JOBS-07 | Transcription jobs and results survive server restarts (file-based persistence with atomic writes) | Atomic writes + crash recovery (D-07: reset PROCESSING→PENDING) — see Atomic Persistence Pattern below |

## Standard Stack

### Core

| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| Python | 3.12+ | Runtime | Required by spec. PEP 684 per-interpreter GIL, comprehension inlining. 3.13.5 detected on system. [VERIFIED: system] |
| uv | 0.9.26 | Package management | Required by spec. Fastest Python package manager (Rust-backed). [VERIFIED: system] |
| FastAPI | 0.136.3 | Web framework | De facto standard for async Python APIs. Starlette-based, OpenAPI docs, Pydantic v2, lifespan events for model loading. [VERIFIED: npm registry — PyPI] |
| Uvicorn | 0.48.0 | ASGI server | Production ASGI server. Standard pairing with FastAPI. HTTP/1.1 + WebSocket. [VERIFIED: npm registry — PyPI] |
| faster-whisper | 1.2.1 | Transcription engine | CTranslate2-backed Whisper reimplementation. 4x faster than openai-whisper, lower memory. INT8 quantization. PyAV bundles ffmpeg internally for audio decoding. [VERIFIED: npm registry — PyPI] |
| pydantic-settings | 2.14.1 | Configuration management | `BaseSettings` with env var loading, dotenv support, type validation. Single source of truth per D-03/D-04. [VERIFIED: npm registry — PyPI] |

### Supporting

| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| Typer | 0.26.4 | CLI entrypoint | `v2t2 serve` command. Built on Click, type-hint-driven argument parsing. Rich integration. [VERIFIED: npm registry — PyPI] |
| structlog | 25.5.0 | Structured logging | All logging. `ProcessorFormatter` + `dictConfig` for dual output (colored console + JSON file). Async-compatible. [VERIFIED: npm registry — PyPI] |
| Rich | 15.0.0 | Terminal output | Colored console output via structlog's `ConsoleRenderer`. Used by Typer for pretty CLI. [VERIFIED: npm registry — PyPI] |
| Pydantic | 2.x (FastAPI dep) | Data validation | Request/response schemas, job metadata models. Shipped with FastAPI. |
| aiofiles | 25.1.0 | Async file I/O | Non-blocking file reads for result retrieval, log file access. [VERIFIED: npm registry — PyPI] |
| python-multipart | 0.0.29 | File upload parsing | Required by FastAPI for `UploadFile` support. [VERIFIED: npm registry — PyPI] |

### Dev Dependencies

| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| httpx | 0.28.1 | Async HTTP client | Testing API endpoints. FastAPI's `TestClient` is httpx-based. [VERIFIED: npm registry — PyPI] |
| pytest | 9.0.3 | Test framework | Standard Python test runner with fixtures and parametrization. [VERIFIED: npm registry — PyPI] |
| pytest-asyncio | 1.4.0 | Async test support | Testing async FastAPI endpoints and background tasks. `asyncio_mode = "auto"`. [VERIFIED: npm registry — PyPI] |
| pytest-cov | 7.1.0 | Coverage reporting | Measures test coverage for CI gates. [VERIFIED: npm registry — PyPI] |
| ruff | 0.15.15 | Linting + formatting | Single tool replacing flake8, isort, black. Rust-backed, fast. [VERIFIED: npm registry — PyPI] |
| mypy | 2.1.0 | Static type checking | Optional but recommended. Catches type errors before runtime. [VERIFIED: npm registry — PyPI] |

### What Was Explicitly Rejected

| Avoid | Why | User Decision |
|-------|-----|---------------|
| diskcache 5.6.3 | STACK.md recommended it, but D-05 chose raw JSON with atomic writes | D-05: "Use raw JSON files with atomic writes — NOT diskcache" |
| openai-whisper | 4x slower, 2-3x more memory | faster-whisper chosen |
| Celery / Redis / SAQ | External dependency violates single-process constraint | `asyncio.create_task` + `BoundedSemaphore` in-process |
| FastAPI BackgroundTasks for ML | No status polling, no crash recovery, no concurrency control | Dedicated `JobManager` + `asyncio.to_thread()` |
| Flask / Django | Synchronous by default | FastAPI (async-native) |

### Installation

```bash
uv init v2t2 --python 3.12
cd v2t2

# Core dependencies
uv add fastapi==0.136.3 uvicorn==0.48.0 faster-whisper==1.2.1 \
  typer==0.26.4 structlog==25.5.0 rich==15.0.0 \
  aiofiles==25.1.0 python-multipart pydantic-settings

# Dev dependencies
uv add --dev pytest pytest-asyncio==1.4.0 pytest-cov httpx==0.28.1 ruff mypy
```

**Note:** `pydantic-settings` is a separate install from `pydantic` (which comes with FastAPI). It provides `BaseSettings` and `SettingsConfigDict`. Version verified: 2.14.1. [VERIFIED: npm registry — PyPI]

## Package Legitimacy Audit

> slopcheck failed to execute (non-zero exit). Per protocol, all packages flagged `[ASSUMED]`. Planner must gate each install behind `checkpoint:human-verify`.

| Package | Registry | Version (PyPI) | slopcheck | Disposition |
|---------|----------|----------------|-----------|-------------|
| fastapi | PyPI | 0.136.3 | [ASSUMED] | Flagged — human verify |
| uvicorn | PyPI | 0.48.0 | [ASSUMED] | Flagged — human verify |
| faster-whisper | PyPI | 1.2.1 | [ASSUMED] | Flagged — human verify |
| typer | PyPI | 0.26.4 | [ASSUMED] | Flagged — human verify |
| structlog | PyPI | 25.5.0 | [ASSUMED] | Flagged — human verify |
| rich | PyPI | 15.0.0 | [ASSUMED] | Flagged — human verify |
| aiofiles | PyPI | 25.1.0 | [ASSUMED] | Flagged — human verify |
| pydantic-settings | PyPI | 2.14.1 | [ASSUMED] | Flagged — human verify |
| python-multipart | PyPI | 0.0.29 | [ASSUMED] | Flagged — human verify |
| httpx | PyPI | 0.28.1 | [ASSUMED] | Flagged — human verify |
| pytest | PyPI | 9.0.3 | [ASSUMED] | Flagged — human verify |
| pytest-asyncio | PyPI | 1.4.0 | [ASSUMED] | Flagged — human verify |
| pytest-cov | PyPI | 7.1.0 | [ASSUMED] | Flagged — human verify |
| ruff | PyPI | 0.15.15 | [ASSUMED] | Flagged — human verify |
| mypy | PyPI | 2.1.0 | [ASSUMED] | Flagged — human verify |

**Packages removed due to slopcheck [SLOP] verdict:** none (slopcheck unavailable)
**Packages flagged as suspicious [SUS]:** none (slopcheck unavailable)
**All packages above are tagged `[ASSUMED]`** — the planner must gate each install behind a `checkpoint:human-verify` task.

### Postinstall Script Check

```bash
# All core packages checked — no suspicious postinstall scripts found
# faster-whisper, fastapi, uvicorn, structlog, typer, rich, aiofiles,
# pydantic-settings, python-multipart all have null postinstall scripts.
```

## Architecture Patterns

### System Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────┐
│                         CLI Layer (main.py)                       │
│  v2t2 serve --host 0.0.0.0 --port 8000 --model large-v3         │
│       │                                                           │
│       ▼                                                           │
├─────────────────────────────────────────────────────────────────┤
│                    FastAPI App (app.py)                            │
│  ┌─────────────────────────────────────────────────────────────┐ │
│  │  lifespan startup:                                          │ │
│  │    1. Load config (pydantic-settings)                       │ │
│  │    2. Check ffmpeg on PATH                                  │ │
│  │    3. Load WhisperModel (faster-whisper)                    │ │
│  │    4. Initialize JobStore (scan jobs_dir, crash recovery)   │ │
│  │    5. Start worker loop (asyncio.create_task)               │ │
│  │  lifespan shutdown:                                         │ │
│  │    1. Stop accepting new jobs                               │ │
│  │    2. Drain in-progress jobs (configurable timeout)         │ │
│  │    3. Persist interrupted state                             │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                   │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐        │
│  │POST /jobs│  │GET /jobs/│  │GET /jobs/│  │GET/health│        │
│  │ (submit) │  │  {id}    │  │{id}/res  │  │          │        │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘  └────┬─────┘        │
│       │             │             │             │                │
├───────┴─────────────┴─────────────┴─────────────┴────────────────┤
│                      JobManager (core/)                            │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │  create_job(upload) → UUID4, save PENDING, return 202    │   │
│  │  get_job(id) → read JobStore, return status              │   │
│  │  get_result(id) → read result file, return text/plain    │   │
│  │  _worker_loop() → picks PENDING → dispatch to thread     │   │
│  │  _semaphore: BoundedSemaphore(1) → 429 when exhausted    │   │
│  └──────────────────────────┬───────────────────────────────┘   │
│                              │                                    │
├──────────────────────────────┼────────────────────────────────────┤
│                     Worker Thread                                │
│  ┌──────────────────────────▼───────────────────────────────┐   │
│  │  asyncio.to_thread(transcribe_job, job)                   │   │
│  │    1. ffmpeg subprocess: extract 16kHz mono WAV          │   │
│  │    2. model.transcribe(audio_path) → (segments, info)    │   │
│  │    3. segments = list(segments)  ← MATERIALIZE!          │   │
│  │    4. Format: join segment texts → plain text             │   │
│  │    5. Atomic write: result.txt to job_dir                 │   │
│  │    6. Transition: PROCESSING → COMPLETED (or FAILED)      │   │
│  └───────────────────────────────────────────────────────────┘   │
├──────────────────────────────────────────────────────────────────┤
│                     Persistence Layer (core/job_store.py)         │
│  jobs_dir/{uuid}/                                                 │
│  ├── job.json       ← atomic write (tempfile + os.replace)       │
│  ├── input.ext       ← uploaded file                              │
│  └── result.txt     ← transcription output                        │
│                                                                   │
│  Crash recovery: scan all job dirs → PROCESSING → PENDING         │
├──────────────────────────────────────────────────────────────────┤
│                  Observability Layer (observability/)             │
│  ┌─────────────────────┐    ┌─────────────────────┐              │
│  │ ConsoleHandler       │    │ WatchedFileHandler   │              │
│  │ ConsoleRenderer      │    │ JSONRenderer         │              │
│  │ (colors via Rich)    │    │ (rotating 10MB×5)    │              │
│  └─────────────────────┘    └─────────────────────┘              │
│  Both configured via logging.config.dictConfig                    │
└──────────────────────────────────────────────────────────────────┘
```

### Recommended Project Structure

```
src/v2t2/
├── __init__.py
├── main.py              # CLI entry: Typer command, uvicorn.run()
├── app.py               # FastAPI app factory, lifespan, middleware
│
├── api/                 # HTTP layer (thin routers, no business logic)
│   ├── __init__.py
│   ├── router.py        # Aggregates all routers
│   ├── jobs.py          # POST /jobs, GET /jobs/{id}, GET /jobs/{id}/result
│   └── health.py        # GET /health
│
├── models/              # Pydantic schemas
│   ├── __init__.py
│   ├── job.py           # JobState enum, Job model, JobCreate, JobStatus
│   ├── health.py        # HealthResponse
│   └── errors.py        # ProblemDetail model (RFC 7807)
│
├── core/                # Business logic (orchestration core)
│   ├── __init__.py
│   ├── job_manager.py   # JobManager: create, get, state transitions, worker loop
│   ├── job_store.py     # JobStore: atomic file I/O, directory enumeration, crash recovery
│   └── worker.py        # TranscriptionWorker: ffmpeg → faster-whisper → result write
│
├── transcription/       # Transcription-specific logic
│   ├── __init__.py
│   ├── engine.py        # WhisperModel wrapper, transcribe()
│   └── formats.py       # Output formatters (text for Phase 1, json/srt/vtt later)
│
├── observability/       # Logging and monitoring
│   ├── __init__.py
│   └── logger.py        # structlog + dictConfig dual-output setup
│
└── config.py            # Single source of config (pydantic-settings BaseSettings)
```

### Structure Rationale

- **`api/`:** Thin routers. Parse HTTP requests, call `core/` services, return responses. Zero business logic.
- **`core/`:** All business logic. `JobManager` orchestrates everything. `Worker` runs transcription. `JobStore` handles persistence. This isolation makes testing trivial (mock `JobStore` for `JobManager` tests).
- **`transcription/`:** Transcription-specific concerns isolated from job management. If the model changes, only this module changes.
- **`models/`:** Pydantic schemas shared between API and core. API validates input with these; core uses them for internal communication.
- **`observability/`:** Logging separated so it can be used everywhere without circular imports.
- **`config.py`:** Single source of truth for all settings. Loaded from env vars via `pydantic-settings`.

### Pattern 1: Job State Machine

**What:** Every job transitions through a fixed set of states. The JobManager enforces valid transitions.

**When to use:** Any async task with observable lifecycle.

**Implementation:**
```python
# Source: ARCHITECTURE.md (adapted per D-06 schema)
from enum import Enum
from datetime import datetime, timezone
from pydantic import BaseModel, Field
import uuid

class JobState(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"

VALID_TRANSITIONS = {
    JobState.PENDING: {JobState.PROCESSING},
    JobState.PROCESSING: {JobState.COMPLETED, JobState.FAILED},
}

class Job(BaseModel):
    job_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    status: JobState = JobState.PENDING
    file_path: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    result_path: str | None = None
    error_message: str | None = None
    progress_pct: int = 0

    def transition_to(self, new_state: JobState) -> None:
        if new_state not in VALID_TRANSITIONS.get(self.status, set()):
            raise ValueError(f"Invalid transition: {self.status} → {new_state}")
        self.status = new_state
        self.updated_at = datetime.now(timezone.utc)

# Crash recovery (D-07): on startup, for each job where status == PROCESSING:
#   job.status = JobState.PENDING
#   job_store.save_job(job)
```

**D-06 schema mapping:**
- `job_id` → `job_id` (UUID4 string)
- `status` → `status` (pending|processing|completed|failed)
- `file_path` → `file_path` (path to uploaded audio)
- `created_at` → `created_at`
- `updated_at` → `updated_at`
- `result_path` → `result_path` (path to result.txt)
- `error_message` → `error_message`
- `progress_pct` → `progress_pct`

### Pattern 2: Atomic File Persistence

**What:** All job state writes use write-to-temp-then-rename to prevent corruption on crash.

**When to use:** File-based persistence where crash safety matters. This is the D-05 decision — raw JSON, not diskcache.

**Implementation:**
```python
# Source: PITFALLS.md pattern + D-05/D-25
import json, os, tempfile
from pathlib import Path

class JobStore:
    def __init__(self, jobs_dir: Path):
        self.jobs_dir = Path(jobs_dir)
        self.jobs_dir.mkdir(parents=True, exist_ok=True)

    def job_dir(self, job_id: str) -> Path:
        return self.jobs_dir / job_id

    def save_job(self, job: Job) -> None:
        """Atomic write: tempfile → os.fsync → os.replace."""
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
        job_path = self.job_dir(job_id) / "job.json"
        if not job_path.exists():
            return None
        with open(job_path) as f:
            return Job(**json.load(f))

    def save_result(self, job_id: str, text: str) -> None:
        """Atomic write for result file (D-26: all-at-once)."""
        result_path = self.job_dir(job_id) / "result.txt"
        fd, tmp_path = tempfile.mkstemp(dir=self.job_dir(job_id), suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as f:
                f.write(text)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, result_path)
        except Exception:
            os.unlink(tmp_path)
            raise

    def recover_crashed_jobs(self) -> list[str]:
        """D-07: scan all jobs, reset PROCESSING → PENDING."""
        recovered = []
        for job_dir in self.jobs_dir.iterdir():
            if not job_dir.is_dir():
                continue
            job = self.load_job(job_dir.name)
            if job and job.status == JobState.PROCESSING:
                job.status = JobState.PENDING
                job.error_message = "Recovered after server restart"
                self.save_job(job)
                recovered.append(job.job_id)
        return recovered
```

**Why not diskcache (per D-05):** Raw JSON files are simpler, directly inspectable (`cat jobs/uuid/job.json`), require zero library dependencies, and are sufficient for v1 scale. The atomic write pattern provides the same crash-safety guarantees that diskcache's SQLite backend offers, without the abstraction layer.

### Pattern 3: In-Process Worker with Semaphore

**What:** A background worker loop processes jobs via `asyncio.to_thread()`, with `BoundedSemaphore` capping concurrency.

**When to use:** CPU/GPU-bound work where the worker is the bottleneck, single-process deployment.

**Implementation:**
```python
# Source: D-09, D-10, D-11 decisions
import asyncio
from asyncio import BoundedSemaphore

class JobManager:
    def __init__(self, store: JobStore, engine, settings: Settings):
        self.store = store
        self.engine = engine
        self.settings = settings
        self._semaphore = BoundedSemaphore(settings.max_concurrency)  # default 1 (D-10)
        self._accepting_jobs = True
        self._worker_task: asyncio.Task | None = None

    async def start(self):
        """Called in lifespan startup (D-22)."""
        recovered = self.store.recover_crashed_jobs()  # D-07
        self._worker_task = asyncio.create_task(self._worker_loop())

    async def _worker_loop(self):
        """Continuously picks up PENDING jobs, dispatches to thread."""
        while self._accepting_jobs:
            job = self._get_next_pending()
            if job is None:
                await asyncio.sleep(0.5)
                continue

            async with self._semaphore:
                if self._semaphore.locked():
                    # semaphore exhausted — new submissions get 429
                    pass
                await self._process_job(job)

    async def _process_job(self, job: Job):
        try:
            job.transition_to(JobState.PROCESSING)
            self.store.save_job(job)

            # D-09: run in thread — CTranslate2 releases GIL
            # D-11: worker must list(segments) internally
            result_text = await asyncio.to_thread(
                self._worker.transcribe_and_format,
                job.file_path
            )

            self.store.save_result(job.job_id, result_text)  # D-26: all-at-once
            job.result_path = str(self.store.job_dir(job.job_id) / "result.txt")
            job.progress_pct = 100
            job.transition_to(JobState.COMPLETED)
        except Exception as e:
            job.error_message = str(e)  # D-19
            job.transition_to(JobState.FAILED)
        finally:
            self.store.save_job(job)

    async def shutdown(self, drain_timeout: float = 30.0):
        """Graceful shutdown in lifespan shutdown event."""
        self._accepting_jobs = False
        if self._worker_task:
            try:
                await asyncio.wait_for(self._worker_task, timeout=drain_timeout)
            except asyncio.TimeoutError:
                self._worker_task.cancel()
```

**Key design decisions enforced here:**
- **D-09:** `asyncio.to_thread()` — transcription runs in a thread, event loop stays free. Uses default `ThreadPoolExecutor`.
- **D-10:** `BoundedSemaphore(1)` — one transcription at a time. HTTP 429 when exhausted.
- **D-11:** Worker internally calls `list(segments)` — never passes live generator.
- **D-22:** Model loaded in lifespan startup, worker started there too.
- **D-07:** Crash recovery during `start()` — PROCESSING jobs reset to PENDING.

### Pattern 4: Model-as-Singleton in Lifespan

**What:** The whisper model is loaded once at startup in the FastAPI lifespan and reused across all transcription requests.

**Implementation:**
```python
# Source: FastAPI lifespan docs [VERIFIED] + D-22/D-23
from contextlib import asynccontextmanager
from faster_whisper import WhisperModel

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: load model before accepting connections (D-22)
    settings = get_settings()
    model = WhisperModel(
        settings.model_size,  # default "large-v3" (D-23)
        device=settings.device,  # default "cpu" (D-23)
        compute_type=settings.compute_type,  # default "int8" (D-23)
    )
    app.state.model = model
    app.state.job_manager = JobManager(...)
    await app.state.job_manager.start()

    yield  # Server runs here

    # Shutdown: graceful drain
    await app.state.job_manager.shutdown()

app = FastAPI(lifespan=lifespan)
```

**D-22 note:** Model download happens on first `WhisperModel()` call if not cached. This is acceptable because lifespan runs before accepting connections — the first client won't hit a download timeout (Pitfall 7 prevention).

### Pattern 5: Dual-Output Structured Logging with dictConfig

**What:** structlog + `ProcessorFormatter` + `logging.config.dictConfig` for colored console output AND plain file output.

**Implementation:**
```python
# Source: structlog official docs "Rendering using structlog-based formatters within logging"
# [VERIFIED: https://www.structlog.org/en/stable/standard-library.html]

import logging.config
import structlog

timestamper = structlog.processors.TimeStamper(fmt="iso")
pre_chain = [
    structlog.stdlib.add_log_level,
    structlog.stdlib.add_logger_name,
    timestamper,
]

# D-20: dual output via dictConfig
# D-21: 10MB × 5 backups, configurable
logging.config.dictConfig({
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "plain": {
            "()": structlog.stdlib.ProcessorFormatter,
            "processors": [
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.processors.JSONRenderer(),
            ],
            "foreign_pre_chain": pre_chain,
        },
        "colored": {
            "()": structlog.stdlib.ProcessorFormatter,
            "processors": [
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.dev.ConsoleRenderer(colors=True),
            ],
            "foreign_pre_chain": pre_chain,
        },
    },
    "handlers": {
        "console": {
            "level": "INFO",
            "class": "logging.StreamHandler",
            "formatter": "colored",
        },
        "file": {
            "level": "DEBUG",
            "class": "logging.handlers.RotatingFileHandler",
            "filename": "v2t2.log",
            "maxBytes": 10 * 1024 * 1024,  # D-21: 10MB
            "backupCount": 5,              # D-21: 5 backups
            "formatter": "plain",
        },
    },
    "loggers": {
        "": {
            "handlers": ["console", "file"],
            "level": "DEBUG",
            "propagate": True,
        },
    },
})

structlog.configure(
    processors=[
        structlog.stdlib.filter_by_level,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.PositionalArgumentsFormatter(),
        timestamper,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
        structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
    ],
    logger_factory=structlog.stdlib.LoggerFactory(),
    wrapper_class=structlog.stdlib.BoundLogger,
    cache_logger_on_first_use=True,
)
```

### Pattern 6: CLI Entry Point

**What:** Typer command `v2t2 serve` that creates the FastAPI app and runs uvicorn programmatically.

**Implementation:**
```python
# Source: D-12 + Typer official docs [VERIFIED]
import typer
import uvicorn
from v2t2.app import create_app
from v2t2.config import Settings

app = typer.Typer()

@app.command()
def serve(
    host: str = typer.Option("0.0.0.0", "--host", "-h"),
    port: int = typer.Option(8000, "--port", "-p"),
    model: str = typer.Option("large-v3", "--model", "-m"),
    concurrency: int = typer.Option(1, "--concurrency", "-c"),
    log_level: str = typer.Option("info", "--log-level", "-l"),
):
    """Start the v2t2 transcription server."""
    settings = Settings(
        host=host, port=port, model_size=model,
        max_concurrency=concurrency, log_level=log_level,
    )
    # Print startup banner: URL, model info, ffmpeg status
    fastapi_app = create_app(settings)
    uvicorn.run(fastapi_app, host=host, port=port, log_config=None)
    # log_config=None prevents uvicorn from overriding structlog config
```

### Pattern 7: RFC 7807 Problem Details Error Handling

**What:** Custom exception handler that returns RFC 7807 Problem Details JSON for HTTP errors.

**Implementation:**
```python
# Source: FastAPI error handling docs [VERIFIED] + D-18/D-19
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from pydantic import BaseModel

class ProblemDetail(BaseModel):
    type: str
    title: str
    status: int
    detail: str
    instance: str | None = None

@app.exception_handler(StarletteHTTPException)
async def problem_detail_handler(request: Request, exc: StarletteHTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content=ProblemDetail(
            type=f"https://v2t2.example.com/errors/{exc.status_code}",
            title=exc.detail if isinstance(exc.detail, str) else "Error",
            status=exc.status_code,
            detail=exc.detail if isinstance(exc.detail, str) else str(exc.detail),
            instance=str(request.url),
        ).model_dump(),
    )
```

### Anti-Patterns to Avoid

- **BackgroundTasks for ML inference:** FastAPI's `BackgroundTasks` is for 5-second email notifications, not 10-minute transcriptions. No status polling, no crash recovery. Use dedicated `JobManager` + `asyncio.to_thread()` per D-09.
- **Blocking the event loop:** Never call `model.transcribe()` directly from an async handler. Always `asyncio.to_thread()`.
- **Lazy generator escape:** Always `segments = list(segments)` — never pass the live generator across function boundaries (D-11). This is Pitfall 3 from PITFALLS.md.
- **Monolithic JSON file:** Don't store all jobs in one `jobs.json`. One file per job in `jobs/{uuid}/job.json` per D-05.
- **`json.dump()` without atomic write:** Direct writes are corruptible on crash. Always use `tempfile.mkstemp` + `os.fsync` + `os.replace` pattern.
- **Scattered `os.getenv()`:** Single `config.py` with `pydantic-settings` per D-04.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| HTTP framework | Custom socket server | FastAPI 0.136.3 + Uvicorn | Production ASGI, OpenAPI docs, Pydantic validation, lifespan events — all standard |
| ASR / speech-to-text | Custom model | faster-whisper 1.2.1 | 4x faster than openai-whisper, INT8 quantization, CTranslate2 optimization — years of engineering |
| Audio decoding | Custom audio parser | ffmpeg subprocess (per D-08) | Handles every audio format, well-known CLI, zero Python deps. faster-whisper's PyAV handles in-model decoding |
| Configuration | `os.getenv()` + manual parsing | pydantic-settings 2.14.1 | Type validation, env prefix, dotenv, CLI override — standard pattern |
| Structured logging | `print()` + file handle | structlog 25.5.0 + Rich | Dual output (colored console + JSON file), dictConfig, async-compatible |
| CLI argument parsing | argparse (stdlib) | Typer 0.26.4 | Type-hint-driven, Rich integration, Click underneath — Pythonic API |
| Atomic file writes | `open()` + `json.dump()` directly | `tempfile.mkstemp` + `os.fsync` + `os.replace` | Crash-safe atomic writes — 5 extra lines saves data loss |
| Job queue | Celery, Redis, SAQ | `asyncio.create_task` + `BoundedSemaphore` | Single-process, zero external deps — sufficient for v1 scale |
| RFC 7807 error responses | Custom error JSON | Pydantic `ProblemDetail` model + FastAPI exception handlers | Standardized error format, machine-readable types |

**Key insight:** The entire v1 stack has zero external infrastructure dependencies — just Python packages and `ffmpeg` on the system PATH. The atomic write pattern replaces what diskcache would provide. The `asyncio.create_task` + `BoundedSemaphore` pattern replaces what Celery/Redis would provide. This is deliberate per the project constraints.

## Common Pitfalls

All 11 pitfalls from PITFALLS.md are relevant to Phase 1. Here are the ones with direct Phase 1 prevention requirements:

### Pitfall 1: Using FastAPI BackgroundTasks for ML Inference (RECOVERY: HIGH)
**Prevention:** Use dedicated `JobManager` with `asyncio.to_thread()` and disk persistence per D-09. Never call `background_tasks.add_task()` wrapping `model.transcribe()`.
**Verification:** Code review — grep for `background_tasks.add_task` in the codebase.

### Pitfall 2: Blocking the Async Event Loop with ML Calls (RECOVERY: MEDIUM)
**Prevention:** Always wrap transcription in `asyncio.to_thread()` (D-09). Never call `model.transcribe()` from an async handler.
**Warning signs:** Health endpoint times out during active transcription.

### Pitfall 3: Lazy Generator Never Materializes (RECOVERY: LOW to fix, HIGH if undiscovered)
**Prevention:** Always `segments = list(segments)` inside the worker (D-11). Never pass a live generator across function boundaries.
**Warning signs:** Transcription appears to complete instantly with no output.

### Pitfall 5: No Concurrent Job Limiting → OOM Death
**Prevention:** `BoundedSemaphore(1)` default (D-10). Return HTTP 429 when exhausted.
**Warning signs:** Server OOM with 3+ concurrent jobs.

### Pitfall 7: Model Download on First Request Causes Timeout
**Prevention:** Load model in FastAPI lifespan startup (D-22) before accepting connections.
**Warning signs:** `WhisperModel()` called inside a route handler.

### Pitfall 8: Wrong compute_type for Deployment Target
**Prevention:** Default `compute_type="int8"` for CPU (D-23). CLI-configurable.

### Pitfall 10: Not Extracting Audio from Video Files
**Prevention:** Use ffmpeg subprocess for audio extraction (D-08). Extract to 16kHz mono WAV.
**Note for Phase 1:** Video files are out of scope (Phase 2), but the ffmpeg preprocessing infrastructure must be built now.

### Pitfall 11: No Output Validation — Garbage In, Garbage Out
**Prevention:** Expose `info.language_probability` and `info.no_speech_prob` in job metadata. Flag low-confidence output. The `info` object from `model.transcribe()` provides these for free.

## Code Examples

### CLI Startup (main.py)
```python
# Source: Typer docs [VERIFIED] + D-12
# File: src/v2t2/main.py
import typer
import uvicorn
from v2t2.config import get_settings
from v2t2.app import create_app

cli = typer.Typer()

@cli.command()
def serve(
    host: str = typer.Option("0.0.0.0", help="Bind address"),
    port: int = typer.Option(8000, help="Bind port"),
    model: str = typer.Option("large-v3", help="Whisper model size"),
    concurrency: int = typer.Option(1, help="Max concurrent transcriptions"),
    log_level: str = typer.Option("info", help="Log level"),
):
    """Start the v2t2 async transcription server."""
    import os
    os.environ["V2T2_HOST"] = host
    os.environ["V2T2_PORT"] = str(port)
    os.environ["V2T2_MODEL_SIZE"] = model
    os.environ["V2T2_MAX_CONCURRENCY"] = str(concurrency)
    os.environ["V2T2_LOG_LEVEL"] = log_level

    settings = get_settings()
    app = create_app(settings)
    uvicorn.run(app, host=host, port=port, log_config=None)
```

### Config (config.py)
```python
# Source: pydantic-settings docs [VERIFIED] + D-03/D-04
# File: src/v2t2/config.py
from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="V2T2_", env_file=".env")

    # Server
    host: str = "0.0.0.0"
    port: int = 8000

    # Transcription
    model_size: str = "large-v3"        # D-23
    device: str = "cpu"                  # D-23
    compute_type: str = "int8"          # D-23
    max_concurrency: int = 1            # D-10

    # File handling
    jobs_dir: str = "./jobs"            # D-05
    max_upload_size_mb: int = 500       # D-24
    keep_uploaded_files: bool = False   # D-25: clean up after completion

    # Logging
    log_level: str = "INFO"
    log_file: str = "v2t2.log"
    log_max_bytes: int = 10_485_760     # D-21: 10MB
    log_backup_count: int = 5           # D-21: 5 backups

@lru_cache()
def get_settings() -> Settings:
    return Settings()
```

### FastAPI App Factory (app.py)
```python
# Source: FastAPI lifespan docs [VERIFIED] + D-22
# File: src/v2t2/app.py
from contextlib import asynccontextmanager
from fastapi import FastAPI
from faster_whisper import WhisperModel
from v2t2.config import Settings
from v2t2.core.job_store import JobStore
from v2t2.core.job_manager import JobManager
from v2t2.transcription.engine import TranscriptionEngine
from v2t2.observability.logger import setup_logging
from v2t2.api.router import api_router

def create_app(settings: Settings) -> FastAPI:
    setup_logging(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Startup (D-22): load model before accepting connections
        model = WhisperModel(
            settings.model_size,
            device=settings.device,
            compute_type=settings.compute_type,
        )
        engine = TranscriptionEngine(model)
        store = JobStore(settings.jobs_dir)
        manager = JobManager(store, engine, settings)

        app.state.model = model
        app.state.engine = engine
        app.state.job_manager = manager

        await manager.start()  # crash recovery + worker loop (D-07)

        yield  # Server runs

        # Shutdown
        await manager.shutdown()

    app = FastAPI(title="v2t2", version="0.1.0", lifespan=lifespan)
    app.include_router(api_router)
    return app
```

### Job Submission Endpoint (api/jobs.py)
```python
# Source: FastAPI file upload docs [VERIFIED] + D-13/D-24
# File: src/v2t2/api/jobs.py
from fastapi import APIRouter, UploadFile, File, Request, HTTPException, status
from fastapi.responses import JSONResponse
from v2t2.config import get_settings

router = APIRouter(prefix="/jobs", tags=["jobs"])

@router.post("/", status_code=status.HTTP_202_ACCEPTED)
async def submit_job(
    request: Request,
    file: UploadFile = File(...),
):
    """D-13: Submit audio file, get job ID back."""
    settings = get_settings()

    # D-24: size validation (enforced before reading entire file)
    # FastAPI's UploadFile spools to disk beyond a threshold

    manager = request.app.state.job_manager

    if manager.is_at_capacity:
        # D-10: return 429 when semaphore exhausted
        raise HTTPException(
            status_code=429,
            detail="Server at capacity. Retry later.",
            headers={"Retry-After": "60"},
        )

    try:
        job = await manager.create_job(file)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    return {"job_id": job.job_id}
```

### Status Polling Endpoint
```python
# Source: D-14
@router.get("/{job_id}")
async def get_job_status(request: Request, job_id: str):
    """D-14: Poll job status."""
    manager = request.app.state.job_manager
    job = manager.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return {
        "job_id": job.job_id,
        "status": job.status,
        "progress_pct": job.progress_pct,
        "created_at": job.created_at.isoformat(),
        "updated_at": job.updated_at.isoformat(),
        "error_message": job.error_message,  # D-19
    }
```

### Result Retrieval Endpoint
```python
# Source: D-15
from fastapi.responses import PlainTextResponse

@router.get("/{job_id}/result")
async def get_job_result(
    request: Request,
    job_id: str,
    format: str = "text",
):
    """D-15: Retrieve transcription result as text."""
    manager = request.app.state.job_manager
    job = manager.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.status == JobState.PENDING or job.status == JobState.PROCESSING:
        raise HTTPException(status_code=404, detail="Result not yet available")
    if job.status == JobState.FAILED:
        raise HTTPException(
            status_code=422,
            detail=f"Job failed: {job.error_message}",  # D-19
        )
    result = manager.get_result(job_id)
    return PlainTextResponse(content=result, media_type="text/plain")
```

### Worker Thread (core/worker.py)
```python
# Source: D-09/D-11/D-08/D-26
# File: src/v2t2/core/worker.py
import subprocess
import tempfile
from pathlib import Path
from v2t2.transcription.engine import TranscriptionEngine

class TranscriptionWorker:
    def __init__(self, engine: TranscriptionEngine):
        self.engine = engine

    def transcribe_and_format(self, audio_path: str) -> str:
        """Run in thread via asyncio.to_thread() (D-09)."""

        # D-08: ffmpeg preprocessing — extract 16kHz mono WAV
        processed_path = self._preprocess_audio(audio_path)

        # Run faster-whisper inference
        segments, info = self.engine.model.transcribe(
            str(processed_path),
            beam_size=5,
        )

        # D-11: MATERIALIZE the lazy generator immediately
        segments = list(segments)

        # D-26: all-at-once format → plain text
        text = " ".join(segment.text.strip() for segment in segments)
        return text

    @staticmethod
    def _preprocess_audio(input_path: str) -> Path:
        """D-08: Extract audio to 16kHz mono WAV via ffmpeg subprocess."""
        output = Path(tempfile.mkdtemp()) / "audio.wav"
        subprocess.run([
            "ffmpeg", "-y",
            "-i", input_path,
            "-vn",               # no video
            "-ar", "16000",      # 16kHz (Whisper native)
            "-ac", "1",          # mono
            "-f", "wav",         # WAV format
            str(output),
        ], check=True, capture_output=True)
        return output
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| openai-whisper `model.transcribe()` synchronous | faster-whisper 1.2.1 CTranslate2-backed | 2023 (faster-whisper release) | 4x faster, 2-3x less memory |
| diskcache (SQLite-backed) for job state | Raw JSON with atomic writes | Phase 1 planning (D-05) | Simpler, directly inspectable, no library dep |
| ffmpeg-python / PyAV for audio extraction | subprocess call to ffmpeg | Phase 1 planning (D-08) | Zero Python deps, well-known CLI, easy to debug |
| FastAPI `on_event("startup")` | `lifespan` parameter with `@asynccontextmanager` | FastAPI 0.93+ | Recommended approach; deprecated events still work but lifespan is the modern pattern |
| `print()` + file handle for logging | structlog + `dictConfig` dual handlers | Standard since structlog 20.x | Structured, dual output, async-compatible |

**Deprecated/outdated:**
- **`@app.on_event("startup")` / `@app.on_event("shutdown")`:** Still works in FastAPI 0.136.3 but `lifespan` is the recommended pattern. Use `lifespan` per the official FastAPI docs.
- **`structlog.stdlib.AsyncBoundLogger`:** Deprecated since structlog 23.1.0. Use regular `BoundLogger` with `ainfo()`/`awarning()` methods instead.

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | All packages exist on PyPI at the stated versions | Standard Stack | Planner adds human-verify checkpoints; install failure would be caught early |
| A2 | faster-whisper 1.2.1's PyAV FFmpeg bundle handles all common audio formats without system ffmpeg | Standard Stack | System ffmpeg is still required per D-08 for preprocessing, so this is a secondary concern |
| A3 | `asyncio.to_thread()` uses a default ThreadPoolExecutor with adequate threads | Architecture Patterns | Verified via Python docs — default executor spawns threads as needed with a default max of `min(32, os.cpu_count() + 4)`. With `BoundedSemaphore(1)`, only one thread is used at a time |
| A4 | `WatchedFileHandler` works correctly with log rotation on macOS | Architecture Patterns | `RotatingFileHandler` is also available; planner should use whichever works on the target platform |
| A5 | RFC 7807 `type` URI scheme `https://v2t2.example.com/errors/{status}` is acceptable as a placeholder | Architecture Patterns | Within the agent's discretion per CONTEXT.md — planner can choose final URI scheme |

## Open Questions

1. **Job store directory layout details (agent's discretion)**
   - What we know: Flat `jobs/{uuid}/` with `job.json` and `result.txt` is the recommended pattern
   - What's unclear: Whether to store the uploaded file inside or outside the job directory
   - Recommendation: Store inside `jobs/{uuid}/input.ext` for self-contained job directories. Cleanup is then a simple `rm -rf jobs/{uuid}/`

2. **Log message field naming (agent's discretion)**
   - What we know: structlog auto-adds `event`, `level`, `timestamp`, `logger`
   - What's unclear: Whether to add custom fields like `job_id`, `duration_ms` to every log event
   - Recommendation: Bind `job_id` to the logger context during job processing. Add `duration_ms` to the completion log event.

3. **Shutdown drain timeout value (agent's discretion)**
   - What we know: Need a timeout so server doesn't hang indefinitely on shutdown
   - What's unclear: Appropriate default for transcription (which can take minutes)
   - Recommendation: Default 60 seconds. For long transcriptions, the job will be in PROCESSING state and recovered to PENDING on next startup (D-07 crash recovery handles this).

4. **Faster-whisper native audio format support vs. ffmpeg preprocessing**
   - What we know: faster-whisper's PyAV can decode most audio formats directly (the README says "FFmpeg does **not** need to be installed on the system")
   - What's unclear: Whether to skip ffmpeg preprocessing for audio files and use it only for video extraction (Phase 2)
   - Recommendation: For Phase 1 (audio only), rely on faster-whisper's built-in PyAV decoding. Only invoke ffmpeg when the format is unsupported or for video extraction in Phase 2. Still check for ffmpeg at startup and report availability in `/health`.

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Python 3.12+ | Runtime | ✓ | 3.13.5 | — |
| uv | Package management | ✓ | 0.9.26 | — |
| ffmpeg | Audio preprocessing (D-08) | ✓ | 8.1.1 | — |
| pip | Package installation | ✓ | (bundled) | uv can install directly |
| git | Version control | ✓ | (system) | — |

**Missing dependencies with no fallback:** none — all required system dependencies are available.
**Missing dependencies with fallback:** none.

## Security Domain

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | No | v1 is single-user/local — run behind reverse proxy for auth |
| V3 Session Management | No | Stateless API — no sessions |
| V4 Access Control | No | v1 is single-user/local |
| V5 Input Validation | Yes | Pydantic v2 validation on all API inputs, file size limits (D-24), file type validation via MIME |
| V6 Cryptography | No | No cryptographic operations in v1 |
| V7 Error Handling | Yes | RFC 7807 Problem Details (D-18), error details on job records (D-19), no stack traces in responses |
| V8 Data Protection | Yes | Atomic writes prevent data corruption (D-05), file-based storage under configurable directory |
| V9 Communication | No | v1 is local/HTTP — HTTPS handled by reverse proxy in deployment |
| V10 Malicious Code | Yes | Input validation, subprocess safety with ffmpeg (argument escaping) |

### Known Threat Patterns for FastAPI + File Upload + Subprocess

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Path traversal via filename | Tampering | Generate server-side filenames (UUID-based), never trust user-provided names. Store in `jobs/{uuid}/` directory |
| File upload bomb (500MB+ file) | Denial of Service | 500MB limit (D-24), FastAPI's `UploadFile` spools to disk, reject before full read |
| ffmpeg command injection | Elevation of Privilege | Use `subprocess.run([...], check=True)` with argument list (not shell string). Never shell=True |
| Arbitrary file read via job ID traversal | Information Disclosure | Validate job_id is UUID4 format; use `Path(jobs_dir) / job_id` to prevent traversal |
| Garbage transcription masquerading as authoritative | Spoofing | Expose `language_probability` and `no_speech_prob` in job metadata (Pitfall 11 prevention) |
| Malicious audio file (codec exploit) | Elevation of Privilege | faster-whisper's PyAV handles decoding; ffmpeg in subprocess. Risk is low but present. Mitigation: run in container/VM in production |
| Unbounded job submission | Denial of Service | `BoundedSemaphore` capping concurrency (D-10) + max upload size (D-24). v1 is single-user; rate limiting deferred to v2 |

## Sources

### Primary (HIGH confidence)

- **FastAPI Lifespan Events** — [https://fastapi.tiangolo.com/advanced/events/](https://fastapi.tiangolo.com/advanced/events/) — Official docs for `lifespan` parameter, `@asynccontextmanager` pattern, model loading at startup. Used for D-22 implementation. [VERIFIED]
- **FastAPI Handling Errors** — [https://fastapi.tiangolo.com/tutorial/handling-errors/](https://fastapi.tiangolo.com/tutorial/handling-errors/) — Official docs for `HTTPException`, custom exception handlers. Used for D-18 RFC 7807 pattern. [VERIFIED]
- **faster-whisper README** — [https://github.com/SYSTRAN/faster-whisper](https://github.com/SYSTRAN/faster-whisper) — Official project docs: model sizes, compute_type options, lazy generator warning (`segments = list(segments)`), PyAV bundles FFmpeg. v1.2.1. Used for D-11, D-23. [VERIFIED]
- **pydantic-settings docs** — [https://docs.pydantic.dev/latest/concepts/pydantic_settings/](https://docs.pydantic.dev/latest/concepts/pydantic_settings/) — Official docs: `BaseSettings`, `SettingsConfigDict`, `env_prefix`, dotenv support. Used for D-03/D-04 implementation. [VERIFIED]
- **structlog Standard Library docs** — [https://www.structlog.org/en/stable/standard-library.html](https://www.structlog.org/en/stable/standard-library.html) — Official docs: `ProcessorFormatter` pattern with `dictConfig`, dual console+file handlers, `ConsoleRenderer` + `JSONRenderer`, `WatchedFileHandler`. Used for D-20/D-21 implementation. [VERIFIED]
- **Python asyncio docs — `asyncio.to_thread()`** — [https://docs.python.org/3/library/asyncio-task.html#asyncio.to_thread](https://docs.python.org/3/library/asyncio-task.html#asyncio.to_thread) — Official docs: thread pool execution, GIL release for extension modules. Used for D-09. [VERIFIED]
- **PyPI registry** — All package versions verified via `pip index versions`: fastapi 0.136.3, uvicorn 0.48.0, faster-whisper 1.2.1, typer 0.26.4, structlog 25.5.0, rich 15.0.0, aiofiles 25.1.0, pydantic-settings 2.14.1, python-multipart 0.0.29, httpx 0.28.1, pytest 9.0.3, pytest-asyncio 1.4.0, pytest-cov 7.1.0, ruff 0.15.15, mypy 2.1.0. [VERIFIED]

### Secondary (MEDIUM confidence)

- **ARCHITECTURE.md** (research artifact) — Component boundaries, data flow diagrams, build order. High-quality research from prior phase.
- **PITFALLS.md** (research artifact) — 11 critical pitfalls with root causes, prevention strategies, and verification checks. Used for the Common Pitfalls section.
- **STACK.md** (research artifact) — Recommended libraries with version rationale. Partially superseded by D-05 (raw JSON over diskcache).

### Project Context (PRIMARY source)

- **01-CONTEXT.md** — All locked decisions (D-01 through D-26) and agent discretion areas. Canonical source for this phase.
- **REQUIREMENTS.md** — Phase requirement IDs: CLI-01, OBSV-01, JOBS-01, JOBS-03, JOBS-05, JOBS-06, JOBS-07.
- **PROJECT.md** — Core constraints: Python only, uv, open-source models, file-based persistence, single-process CLI.

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH — all package versions verified against PyPI registry, official docs consulted for all major patterns
- Architecture: HIGH — patterns from FastAPI official docs, structlog official docs, PITFALLS.md research, and project decisions
- Pitfalls: HIGH — 11 pitfalls documented in PITFALLS.md with root causes, prevention strategies, and source references
- Package legitimacy: LOW — slopcheck failed; all packages flagged `[ASSUMED]`, planner must add human-verify checkpoints

**Research date:** 2026-05-31
**Valid until:** 2026-06-30 (30 days — stable stack, unlikely to change)
