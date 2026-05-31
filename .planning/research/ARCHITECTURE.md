# Architecture Research

**Domain:** Async transcription server (submit → poll → retrieve)
**Researched:** 2026-05-30
**Confidence:** HIGH

## Standard Architecture

The domain follows a well-established **Job Queue / Task Dispatcher** pattern, adapted for single-process deployment. Three reference architectures inform this design:

| Reference | Pattern | Persistence | Worker Model |
|-----------|---------|-------------|-------------|
| **Speaches** (3.3k ★) | Synchronous request-response, streaming | None (stateless) | In-request via executor registry |
| **Whisper-FastAPI** | Synchronous request-response | None (stateless) | In-request (single request at a time) |
| **Traditional job servers** (Celery, RQ) | Async submit-poll-retrieve | Redis/DB-backed broker | External workers in separate processes |
| **v2t2 (this project)** | Async submit-poll-retrieve, single-process | **File-based JSON** | In-process background worker (asyncio) |

v2t2 is unique: it needs the **job lifecycle management** of a full queue system but deployed as a **single CLI utility** without external infrastructure. This means we adapt the mature job-queue architectural pattern into an in-process, file-backed implementation.

### System Overview

```
┌─────────────────────────────────────────────────────────────┐
│                      HTTP API Layer                          │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐    │
│  │  Submit  │  │  Status  │  │ Retrieve │  │  Health  │    │
│  │ POST/jobs│  │GET/jobs/ │  │GET/jobs/ │  │GET/health│    │
│  │          │  │  {id}    │  │{id}/result│ │GET/stats │    │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘  └────┬─────┘    │
│       │             │             │             │           │
├───────┴─────────────┴─────────────┴─────────────┴───────────┤
│                    Job Manager Layer                          │
│  ┌──────────────────────────────────────────────────────┐    │
│  │                   JobManager                          │    │
│  │  ┌──────────┐  ┌──────────┐  ┌───────────────────┐   │    │
│  │  │  Create  │  │  Query   │  │  Worker Dispatcher │   │    │
│  │  │  Job     │  │  State   │  │  (asyncio.create_  │   │    │
│  │  │          │  │          │  │   task, semaphore) │   │    │
│  │  └──────────┘  └──────────┘  └─────────┬─────────┘   │    │
│  └────────────────────────────────────────┼─────────────┘    │
│                                            │                  │
├────────────────────────────────────────────┼──────────────────┤
│                    Worker Layer             │                  │
│  ┌─────────────────────────────────────────▼──────────────┐   │
│  │                   TranscriptionWorker                   │   │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  │   │
│  │  │ Audio Decode │→ │ Faster-Whisper│→ │ Result Format│  │   │
│  │  │ (PyAV/FFmpeg)│  │   Inference   │  │ (text/json)  │  │   │
│  │  └──────────────┘  └──────────────┘  └──────────────┘  │   │
│  └─────────────────────────────────────────────────────────┘   │
├───────────────────────────────────────────────────────────────┤
│                    Persistence Layer                           │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐     │
│  │ jobs/    │  │ job.json │  │ result.   │  │ input.   │     │
│  │ {uuid}/  │  │ (state)  │  │ json/txt  │  │ ext      │     │
│  └──────────┘  └──────────┘  └──────────┘  └──────────┘     │
├───────────────────────────────────────────────────────────────┤
│                    Observability Layer                         │
│  ┌──────────────────┐  ┌──────────────────┐  ┌────────────┐  │
│  │ Structured Logger│  │ Rotating File    │  │ Health/Stats│  │
│  │ (stdout, struct) │  │ Log              │  │ Endpoints   │  │
│  └──────────────────┘  └──────────────────┘  └────────────┘  │
└───────────────────────────────────────────────────────────────┘
```

### Component Responsibilities

| Component | Responsibility | Typical Implementation |
|-----------|----------------|------------------------|
| **API Router** | Accept uploads, return job IDs, serve status/results/stats | FastAPI APIRouter, dependency injection |
| **JobManager** | Create jobs, track state transitions, dispatch to worker, recover crashed jobs on startup | Singleton module with asyncio.Lock for thread safety |
| **JobStore** | Read/write job state to filesystem, atomic writes, directory enumeration for recovery | JSON files, `tempfile` + `os.rename` for atomicity |
| **TranscriptionWorker** | Decode audio, run faster-whisper inference, format results | Synchronous `def` wrapped in `run_in_executor` (whisper is CPU/GPU-bound) |
| **ModelManager** | Load whisper model once, manage model lifecycle, provide inference interface | Singleton, loaded in FastAPI lifespan startup |
| **Health/Stats** | Expose server health, job counts, queue depth, model info | Lightweight endpoints reading JobManager state |
| **StructuredLogger** | JSON-structured logs to stdout AND rotating file | Python `logging` with custom formatter, `logging.handlers.RotatingFileHandler` |

## Recommended Project Structure

```
v2t2/
├── src/v2t2/
│   ├── __init__.py
│   ├── main.py              # Entry point: CLI args, create_app(), uvicorn.run()
│   ├── app.py               # FastAPI app factory, lifespan, middleware
│   │
│   ├── api/                 # HTTP layer (routers)
│   │   ├── __init__.py
│   │   ├── router.py        # Aggregates all routers
│   │   ├── jobs.py          # POST /jobs, GET /jobs/{id}, GET /jobs/{id}/result
│   │   └── health.py        # GET /health, GET /stats
│   │
│   ├── models/              # Pydantic models/schemas
│   │   ├── __init__.py
│   │   ├── job.py           # JobCreate, JobStatus, JobResult
│   │   └── health.py        # HealthResponse, StatsResponse
│   │
│   ├── core/                # Business logic
│   │   ├── __init__.py
│   │   ├── job_manager.py   # JobManager: create, get, list, state transitions
│   │   ├── job_store.py     # JobStore: atomic file I/O, recovery
│   │   └── worker.py        # TranscriptionWorker: run transcription
│   │
│   ├── transcription/       # Transcription-specific logic
│   │   ├── __init__.py
│   │   ├── engine.py        # WhisperModel wrapper, transcribe()
│   │   └── formats.py       # Output formatters (text, json, srt, vtt)
│   │
│   ├── observability/       # Logging and monitoring
│   │   ├── __init__.py
│   │   ├── logger.py        # Structured JSON logger setup
│   │   └── metrics.py       # Job counters, timing stats
│   │
│   └── config.py            # Settings via pydantic-settings (env vars, CLI args)
│
├── tests/
│   ├── test_api/            # HTTP integration tests (TestClient)
│   ├── test_core/           # Unit tests for JobManager, Worker, JobStore
│   └── conftest.py          # Fixtures: temp dirs, mock models
│
├── pyproject.toml           # uv project config
└── README.md
```

### Structure Rationale

- **`api/`:** Thin routers. They parse HTTP requests, call `core/` services, return responses. No business logic — that lives in `core/`.
- **`core/`:** All business logic. JobManager orchestrates everything. Worker runs transcription. JobStore handles persistence. This isolation makes testing trivial (mock JobStore for JobManager tests).
- **`transcription/`:** Transcription-specific concerns isolated from job management. Engine wraps faster-whisper; formats handles output conversion. If the model changes, only this module changes.
- **`models/`:** Pydantic schemas shared between API and core. API validates input with these, core uses them for internal communication.
- **`observability/`:** Logging and metrics separated so they can be used everywhere without circular imports.
- **`config.py`:** Single source of truth for all settings. Loaded from env vars and CLI args via pydantic-settings.

## Architectural Patterns

### Pattern 1: Job State Machine

**What:** Every job transitions through a fixed set of states. The JobManager enforces valid transitions.

**When to use:** Any async task with observable lifecycle.

**Trade-offs:** Simple and explicit, but adding new states requires updating all consumers. Worth it for correctness.

**States and transitions:**
```
PENDING ──→ PROCESSING ──→ COMPLETED
   │                        │
   └────────────────────────┘ (recovery: crashed PROCESSING → PENDING on restart)
   
   PENDING ──→ PROCESSING ──→ FAILED
   
   Any state: job can be queried, but only PROCESSING→COMPLETED or PROCESSING→FAILED
   are valid terminal transitions.
```

**Implementation sketch:**
```python
from enum import Enum
import datetime
from pydantic import BaseModel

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
    id: str
    state: JobState
    filename: str
    created_at: datetime.datetime
    started_at: datetime.datetime | None = None
    completed_at: datetime.datetime | None = None
    error: str | None = None
    result_path: str | None = None
    model: str | None = None

    def transition_to(self, new_state: JobState) -> None:
        if new_state not in VALID_TRANSITIONS.get(self.state, set()):
            raise ValueError(f"Invalid transition: {self.state} → {new_state}")
        self.state = new_state
```

### Pattern 2: Atomic File Persistence

**What:** All job state writes use write-to-temp-then-rename to prevent corruption on crash.

**When to use:** File-based persistence where crash safety matters.

**Trade-offs:** Simple and crash-safe. No concurrency guarantees for multiple processes (but v2t2 is single-process, so this is fine). Requires careful path management.

**Implementation sketch:**
```python
import json
import os
import tempfile
from pathlib import Path

class JobStore:
    def __init__(self, jobs_dir: Path):
        self.jobs_dir = jobs_dir
        jobs_dir.mkdir(parents=True, exist_ok=True)

    def save_job(self, job: Job) -> None:
        job_dir = self.jobs_dir / job.id
        job_dir.mkdir(parents=True, exist_ok=True)
        job_path = job_dir / "job.json"
        
        # Atomic write: write to temp, then rename
        fd, tmp_path = tempfile.mkstemp(dir=job_dir, suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(job.model_dump(), f, indent=2, default=str)
            os.rename(tmp_path, job_path)
        except Exception:
            os.unlink(tmp_path)
            raise

    def load_job(self, job_id: str) -> Job | None:
        job_path = self.jobs_dir / job_id / "job.json"
        if not job_path.exists():
            return None
        with open(job_path) as f:
            return Job(**json.load(f))
```

### Pattern 3: In-Process Worker with Semaphore

**What:** A single background worker runs transcription jobs sequentially (or limited concurrency) using asyncio, within the same process as the API server.

**When to use:** CPU/GPU-bound work where the worker is the bottleneck, and you don't need external message brokers.

**Trade-offs:** Simplest possible deployment (no external dependencies). Limited to one process. If API request volume exceeds transcription throughput, jobs queue up in PENDING state on disk.

**Implementation sketch:**
```python
import asyncio

class JobManager:
    def __init__(self, store: JobStore, engine: TranscriptionEngine):
        self.store = store
        self.engine = engine
        self._semaphore = asyncio.Semaphore(1)  # One transcription at a time
        self._worker_task: asyncio.Task | None = None

    async def start(self):
        """Called in FastAPI lifespan startup."""
        await self._recover_incomplete_jobs()
        self._worker_task = asyncio.create_task(self._worker_loop())

    async def _worker_loop(self):
        """Continuously picks up PENDING jobs."""
        while True:
            job = self._get_next_pending()
            if job is None:
                await asyncio.sleep(0.5)  # No work, idle
                continue
            async with self._semaphore:
                await self._process_job(job)

    async def _process_job(self, job: Job):
        try:
            job.transition_to(JobState.PROCESSING)
            self.store.save_job(job)
            
            input_path = self.store.job_dir(job.id) / f"input{Path(job.filename).suffix}"
            result = await self.engine.transcribe(input_path, job.model)
            
            self.store.save_result(job.id, result)
            job.transition_to(JobState.COMPLETED)
        except Exception as e:
            job.error = str(e)
            job.transition_to(JobState.FAILED)
        finally:
            self.store.save_job(job)
```

### Pattern 4: Model-as-Singleton in Lifespan

**What:** The whisper model is loaded once at startup in the FastAPI lifespan and reused across all transcription requests.

**When to use:** ML model serving where model loading is expensive (seconds to minutes) and memory-heavy.

**Trade-offs:** Simple, efficient. Only one model at a time (fine for v1). Cannot hot-swap models (add in v2 if needed).

Learned from both Speaches (executor registry with TTL-based dynamic loading) and Whisper-FastAPI (model loaded at startup). v2t2 uses the simpler startup-load pattern since it doesn't need dynamic model switching or TTL-based unloading.

## Data Flow

### Job Submission Flow

```
Client                          API                          JobManager              JobStore
  │                              │                              │                      │
  │  POST /jobs (multipart file) │                              │                      │
  ├─────────────────────────────►│                              │                      │
  │                              │  save_uploaded_file()        │                      │
  │                              ├─────────────────────────────────────────────────────►
  │                              │                              │  create_job()        │
  │                              │                              ├─────────────────────►│
  │                              │                              │      job.json        │
  │                              │                              │◄─────────────────────┤
  │  202 {job_id, state:pending} │                              │                      │
  │◄─────────────────────────────┤                              │                      │
  │                              │                              │                      │
  │                              │                              │  _worker_loop picks  │
  │                              │                              │  up PENDING job      │
```

### Transcription Processing Flow

```
Worker                      JobStore              TranscriptionEngine
  │                            │                         │
  │  transition: PROCESSING    │                         │
  │───────────────────────────►│                         │
  │  load_job()               │                         │
  │───────────────────────────►│                         │
  │                            │                         │
  │                            │  engine.transcribe()    │
  │                            ├────────────────────────►│
  │                            │                         │ decode audio (PyAV)
  │                            │                         │ run inference (CTranslate2)
  │                            │                         │ collect segments
  │                            │◄────────────────────────┤
  │                            │                         │
  │  save_result(result)      │                         │
  │───────────────────────────►│                         │
  │  transition: COMPLETED     │                         │
  │───────────────────────────►│                         │
```

### Status Polling Flow

```
Client                          API                          JobManager              JobStore
  │                              │                              │                      │
  │  GET /jobs/{id}              │                              │                      │
  ├─────────────────────────────►│                              │                      │
  │                              │  get_job(id)                 │                      │
  │                              ├─────────────────────────────►│                      │
  │                              │                              │  load_job(id)        │
  │                              │                              ├─────────────────────►│
  │                              │                              │      job.json        │
  │                              │                              │◄─────────────────────┤
  │  200 {state, progress,...}   │                              │                      │
  │◄─────────────────────────────┤                              │                      │
```

### Result Retrieval Flow

```
Client                          API                          JobManager              JobStore
  │                              │                              │                      │
  │  GET /jobs/{id}/result       │                              │                      │
  ├─────────────────────────────►│                              │                      │
  │                              │  get_job(id)                 │                      │
  │                              ├─────────────────────────────►│                      │
  │                              │                              │  if COMPLETED:       │
  │                              │                              │  load result         │
  │                              │                              ├─────────────────────►│
  │                              │                              │   result.json/txt    │
  │                              │                              │◄─────────────────────┤
  │  200 {transcript}            │                              │                      │
  │◄─────────────────────────────┤                              │                      │
  │                              │                              │                      │
  │  (if PENDING/PROCESSING: 409 Conflict)                     │                      │
  │  (if FAILED: 422 with error)                               │                      │
```

### State Management

All job state lives on disk. The JobManager holds an in-memory cache for fast status queries, but the disk is the source of truth. On startup, the JobManager scans the jobs directory and rebuilds its state.

```
Startup Recovery:
  jobs_dir/              JobManager (in-memory)      API
  ├── abc123/job.json →  job[abc123] = PENDING    →  GET /jobs/abc123 returns instantly
  ├── def456/job.json →  job[def456] = PROCESSING →  Re-queue: set to PENDING, retry
  ├── ghi789/job.json →  job[ghi789] = COMPLETED  →  GET /jobs/ghi789/result returns result
  └── jkl012/job.json →  job[jkl012] = FAILED     →  GET /jobs/jkl012 returns error state
```

## Scaling Considerations

Since v2t2 is a single-process CLI utility, scaling is intentionally limited. Here's the honest picture:

| Scale | Architecture Adjustments |
|-------|--------------------------|
| 0-10 concurrent jobs/day | Single process, no changes needed. Disk persistence handles everything. |
| 10-100 concurrent jobs/day | Add optional worker count (e.g., 2 concurrent transcriptions with semaphore(2)). Still single process. |
| 100+ concurrent jobs/day | **Architecture boundary.** Need external queue (Redis/RabbitMQ) + multiple worker processes. Out of scope for v1. |

### Scaling Priorities

1. **First bottleneck: GPU/CPU saturation.** faster-whisper inference dominates time. No amount of API concurrency helps if the model is the bottleneck. **Fix:** Nothing in v1 — accept that transcription is the rate limiter.
2. **Second bottleneck: Disk I/O for concurrent jobs.** If we add concurrent workers, simultaneous reads/writes to the same jobs directory could cause conflicts. **Fix:** Job-level directory isolation already prevents this; `semaphore` controls write contention.
3. **Third bottleneck: API request volume under load.** FastAPI + uvicorn handles many concurrent HTTP connections fine. The 202 Accepted pattern means API never blocks on transcription. **Fix:** Not a concern for v1 scope.

## Anti-Patterns

### Anti-Pattern 1: Synchronous Transcription in Request Handler

**What people do:** Call `model.transcribe()` directly inside the FastAPI route handler and return the result.

**Why it's wrong:** Transcription can take minutes for long files. The HTTP connection times out, the client blocks, the server can only handle one request at a time. This is what Whisper-FastAPI's README explicitly warns about: "Due to the synchronous nature of inference, this API can actually only handle one request at a time."

**Do this instead:** Always return 202 Accepted immediately. Process in a background worker. Let clients poll for results.

### Anti-Pattern 2: Database Dependency for Simple State

**What people do:** Add PostgreSQL/SQLite to store job state for a single-process server.

**Why it's wrong:** Adds deployment complexity (database setup, migrations, connection pooling) for data that is trivially managed with JSON files. A single-process server doesn't need concurrent-write safety from a database.

**Do this instead:** File-based JSON persistence with atomic writes. Jobs are independent (one file per job), so there's no contention. Migrate to SQLite only if you need rich queries across jobs (e.g., "show all failed jobs from last week").

### Anti-Pattern 3: Forgetting Crash Recovery

**What people do:** On server restart, all in-flight jobs are lost. CLIENTs poll for status and get 404.

**Why it's wrong:** Jobs that were PROCESSING at crash time are orphaned. The uploaded file exists on disk but no process will ever complete it.

**Do this instead:** On startup, scan all job directories. Any job in PROCESSING state is crashed — reset to PENDING so the worker picks it up again. This is trivially done by checking `state == "processing"` during the directory scan.

### Anti-Pattern 4: Storing Uploaded Files in /tmp

**What people do:** Save uploaded files to `/tmp` without a permanent jobs directory.

**Why it's wrong:** `/tmp` is routinely cleaned by the OS. On reboot, all uploaded files disappear but job state might still reference them. Also, `/tmp` is often RAM-backed (tmpfs) and large video files will exhaust RAM.

**Do this instead:** Store files in a configurable `JOBS_DIR` (default: `./jobs` or `~/.v2t2/jobs`). Each job gets its own subdirectory. This persists across restarts and doesn't consume RAM.

## Integration Points

### External Services

v2t2 has **zero external service dependencies** for v1. This is a deliberate design choice:

| Service | Integration Pattern | Notes |
|---------|---------------------|-------|
| faster-whisper (local) | Python library import | Loaded in-process. Model files auto-downloaded from HuggingFace Hub on first run. |
| HuggingFace Hub | HTTP download (one-time) | Model weights pulled on first startup if not cached locally. |
| PyAV (FFmpeg) | Python library import | Bundled FFmpeg libraries, no system dependency. |

### Internal Boundaries

| Boundary | Communication | Notes |
|----------|---------------|-------|
| API → JobManager | Direct Python calls | Routers call JobManager.create_job(), .get_job(), .get_result() |
| JobManager → JobStore | Direct Python calls | Synchronous file I/O (fast enough for JSON) |
| Worker → TranscriptionEngine | Async/await | Worker runs in asyncio task, engine run via run_in_executor (CPU-bound) |
| JobState → API responses | In-memory + disk | JobManager caches state in memory, JobStore is source of truth |

## Build Order Implications

Based on dependency analysis, the recommended component build order:

```
1. config.py + models/         ← No dependencies. Foundation for all other components.
       ↓
2. observability/logger.py     ← Config needed. Everything above needs logging.
       ↓
3. transcription/engine.py     ← Config for model settings. Can test in isolation.
   transcription/formats.py    ← Independent of everything else.
       ↓
4. core/job_store.py           ← Only depends on models/ (Job schema). Testable alone.
       ↓
5. core/job_manager.py         ← Depends on JobStore + TranscriptionEngine.
       ↓                          Ties everything together. Most complex component.
6. core/worker.py              ← Depends on JobManager. The background processing loop.
       ↓
7. api/jobs.py                 ← Depends on JobManager. Exposes it via HTTP.
   api/health.py               ← Depends on JobManager for stats.
       ↓
8. app.py                      ← Depends on api/routers. Assembles the FastAPI app.
   main.py                     ← Depends on app.py. CLI entry point.
```

**Rationale for ordering:**
- Layers 1-3 can be built and tested in parallel
- Layer 4 (JobStore) is the foundation for everything stateful — build it next and test with real file I/O
- Layer 5 (JobManager) is the orchestration core — it deserves the most attention and testing
- Layers 7-8 are thin wiring that becomes trivial once the core works

## Sources

- [FastAPI Background Tasks](https://fastapi.tiangolo.com/tutorial/background-tasks/) — HIGH confidence. Official docs.
- [FastAPI Lifespan Events](https://fastapi.tiangolo.com/advanced/events/) — HIGH confidence. Official docs.
- [faster-whisper README](https://github.com/SYSTRAN/faster-whisper) — HIGH confidence. Official project docs, v1.2.1.
- [Speaches source code](https://github.com/speaches-ai/speaches) — HIGH confidence. Reference open-source transcription server using faster-whisper. 3.3k stars, MIT licensed.
- [Whisper-FastAPI source code](https://github.com/heimoshuiyu/whisper-fastapi) — MEDIUM confidence. Simple reference implementation. Noted as synchronous-only in its own README.
- Job queue patterns (Celery, RQ, traditional) — MEDIUM confidence. Well-established industry patterns adapted for single-process use.

---

*Architecture research for: v2t2 async transcription server*
*Researched: 2026-05-30*
