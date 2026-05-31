# Project Research Summary

**Project:** v2t2 (async transcription server)
**Domain:** Async audio/video transcription — a CLI-driven web API server
**Researched:** 2026-05-30
**Confidence:** HIGH

## Executive Summary

v2t2 is an **async transcription server** — a command-line utility that starts a web API, accepts audio and video files, transcribes them using faster-whisper, and returns results via a submit-poll-retrieve job model. It fills a gap in the open-source ecosystem: no existing open-source Whisper server offers true async job submission with polling, webhook callbacks, and persistent job state. Every alternative is either synchronous request-response (whisper-asr-webservice, speaches) or folder-watching (TranscriptionStream).

The recommended approach is a **single-process FastAPI server** with an in-process background worker, file-based JSON job persistence, and zero external dependencies. This deliberately avoids the complexity of Redis/Celery for v1 while still delivering the full async job lifecycle — submit, poll status, retrieve results, crash recovery, and graceful shutdown. The architecture adapts the mature job-queue pattern into an in-process, file-backed implementation using `asyncio.create_task`, `asyncio.Semaphore` for concurrency control, and atomic write-to-temp-then-rename for crash-safe persistence.

**The number one risk is architectural**: using FastAPI's `BackgroundTasks` for ML inference. This seems natural ("just add a background task") but is catastrophic — no status polling, no crash recovery, no concurrency control. The research is unequivocal: a proper `JobManager` with state machine, thread-pool executor, and disk persistence must be built from day one. Eleven critical pitfalls are documented in PITFALLS.md; the three most destructive are BackgroundTasks misuse, blocking the async event loop with ML calls, and forgetting to materialize faster-whisper's lazy generator (which silently produces no transcription). All are Phase 1 concerns — they shape the core pipeline and are expensive to retrofit.

## Key Findings

### Recommended Stack

The stack is deliberately minimal: Python 3.12+ with uv for package management, FastAPI + Uvicorn for the async web server, faster-whisper (CTranslate2-backed) for 4x faster transcription with lower memory than openai-whisper, diskcache (SQLite-backed KV store) for job state persistence, and structlog + Rich for structured dual-output logging. No external databases, message brokers, or container orchestration — the server runs as `v2t2 serve` from a terminal.

**Core technologies:**
- **Python 3.12+ / uv**: Required by spec. Python 3.12 brings per-interpreter GIL improvements; uv is the fastest package manager (Rust-backed), replaces pip/poetry.
- **FastAPI 0.136.3 + Uvicorn 0.48.0**: De facto standard for async Python APIs. Auto-generated OpenAPI docs, Pydantic v2 validation, built-in `BackgroundTasks` (used correctly: for things like webhook delivery, not ML inference).
- **faster-whisper 1.2.1**: CTranslate2-backed Whisper. 4x faster than openai-whisper, 2-3x less memory. INT8 quantization for CPU (~3GB for large-v3), FP16 for GPU. Supports word timestamps, VAD filter, hotwords, language detection, translation mode — all for free.
- **diskcache 5.6.3**: File-based persistent cache (SQLite underneath, abstracted away). Thread/process-safe, TTL support, survives restarts. Dict-like API — perfect for job state (job_id → status/metadata/results). No SQL schema needed.
- **structlog 25.5.0 + Rich 15.0.0**: Structured logging with dual output — colored console via Rich's `ConsoleRenderer` + plain text/JSON to rotating file via `logging.config.dictConfig`.

**What was explicitly rejected:** openai-whisper (4x slower), Flask/Django (synchronous), Celery/Redis (external dependency overkill for v1), raw SQLite (overkill for simple KV state), `print()` + file handle (unstructured).

### Expected Features

**Must have (table stakes) — v1 launch:**
- Submit media file → get job ID (`POST /jobs`, multipart upload, returns 202 with UUID)
- Poll job status (`GET /jobs/{id}`, returns state + progress)
- Retrieve result as JSON (`GET /jobs/{id}/result?format=json`, full segments with timestamps)
- Retrieve result as plain text (`GET /jobs/{id}/result?format=text`)
- Server health endpoint (`GET /health`, model status, uptime, job counts)
- CLI startup (`v2t2 serve` via Typer)
- Structured logging (stdout + file, JSON-structured)
- Job persistence across restarts (file-based, crash-safe atomic writes)
- FFmpeg audio/video support (extract audio from mp4/mkv/mov before transcription)
- Error reporting on failed jobs (error detail in job status response)

**Should have (competitive differentiators) — v1.x:**
- Word-level timestamps in JSON (enables video subtitle editors, precise audio indexing)
- SRT and VTT subtitle output (essential for video workflows)
- Webhook callback on completion (SaaS-level feature, no open-source competitor has this)
- VAD filter option (reduces hallucinations on silent audio, built into faster-whisper)
- Prompt / hotword support (improves accuracy for domain-specific vocabulary)
- Model selection at job submission (tiny for speed, large-v3 for accuracy)
- GPU acceleration with auto-detect (4x+ speedup, transparent CPU fallback)
- Translation mode (any language → English, using Whisper's translate task)

**Defer to v2+:**
- Speaker diarization (requires WhisperX, complex pipeline, GPU memory pressure)
- Streaming partial results via SSE (different architecture entirely)
- Job TTL and automatic cleanup (premature without usage patterns)
- Rate limiting (v1 is single-user/single-tenant)

**Anti-features (explicitly out of scope):**
- Real-time/streaming transcription (WebSocket state machine, conflicts with file-based model)
- Built-in Web UI (doubles scope, PROJECT.md says API-only)
- User authentication / multi-tenancy (v1 is local/single-user; run behind reverse proxy)
- LLM-based intelligence (summarization, NER — different product category)
- Audio upload via URL (adds download failure modes, legal concerns)

### Architecture Approach

The architecture follows a **Job Queue / Task Dispatcher** pattern adapted for single-process, file-backed deployment — a deliberate simplification of the mature patterns used by Celery/RQ. The system has four layers:

1. **HTTP API Layer** (`api/`): Thin FastAPI routers — parse requests, call core services, return responses. No business logic. Four endpoints: submit job, status poll, result retrieve, health/stats.
2. **Job Manager Layer** (`core/job_manager.py`): The orchestration core. Creates jobs, enforces valid state transitions (PENDING → PROCESSING → COMPLETED/FAILED), dispatches to worker via thread pool executor, recovers crashed jobs on startup. Uses `asyncio.Semaphore` for concurrency control.
3. **Worker Layer** (`core/worker.py` + `transcription/engine.py`): Runs in a thread via `asyncio.to_thread()` — faster-whisper is CPU/GPU-bound and must not block the event loop. Decodes audio with PyAV/FFmpeg, runs inference, materializes the lazy generator (`list(segments)`), formats output.
4. **Persistence Layer** (`core/job_store.py`): File-based JSON with atomic writes (write to temp, `os.fsync`, `os.replace`). One directory per job, one `job.json` per job. No monolithic file, no write contention.

**Key architectural patterns:**
- **Job State Machine**: Explicit enum with validated transitions. Crashed PROCESSING jobs auto-recover to PENDING on startup.
- **Atomic File Persistence**: `tempfile.mkstemp` + `os.fsync` + `os.replace` — crash-safe, no partial writes.
- **In-Process Worker with Semaphore**: `asyncio.BoundedSemaphore` caps concurrent transcriptions (default 1 for CPU, 1-2 for GPU). Return 429 when exhausted.
- **Model-as-Singleton in Lifespan**: Whisper model loaded once at startup (FastAPI lifespan), shared across all requests. Model download happens before accepting connections.
- **Lazy Generator Materialization**: `segments = list(segments)` — never pass a live generator across function boundaries.

**Recommended project structure:**
```
src/v2t2/
├── main.py           # CLI entry, uvicorn.run()
├── app.py            # FastAPI app factory, lifespan, middleware
├── api/              # Thin routers (jobs, health)
├── models/           # Pydantic schemas (Job, Health, Stats)
├── core/             # Business logic (job_manager, job_store, worker)
├── transcription/    # Engine wrapper, output formatters
├── observability/    # Structured logging, metrics
└── config.py         # Single source of config (pydantic-settings)
```

### Critical Pitfalls

The research identified 11 critical pitfalls across four categories. Here are the 5 most destructive, ranked by recovery cost:

1. **Using FastAPI BackgroundTasks for ML inference** (recovery cost: HIGH — requires architectural rewrite). FastAPI's `BackgroundTasks` is designed for 5-second email notifications, not 10-minute Whisper transcriptions. No status polling, no crash recovery, no concurrency control. **Prevention:** Build a proper `JobManager` with state machine, thread pool, and disk persistence from day one. Never call `background_tasks.add_task()` wrapping `model.transcribe()`.

2. **Blocking the async event loop with ML calls** (recovery cost: MEDIUM). CTranslate2 releases the GIL but is not async-native. Calling `model.transcribe()` directly from an async handler blocks all other requests. **Prevention:** Always wrap transcription in `asyncio.to_thread()` or `loop.run_in_executor()`. The entire transcription job must live in a dedicated thread.

3. **Lazy generator never materialized** (recovery cost: LOW to fix, HIGH if undiscovered). `WhisperModel.transcribe()` returns a lazy generator `(segments, info)`. The `info` object is available immediately but segments are computed lazily. If you don't iterate, nothing transcribes — and the job appears to complete instantly. **Prevention:** Always `segments = list(segments)`. Never pass a live generator across function boundaries.

4. **File-based persistence corruption on crash** (recovery cost: LOW if caught early). `json.dump()` is not atomic. A crash mid-write produces truncated/corrupt JSON. **Prevention:** Atomic writes: write to temp file, `os.fsync`, `os.replace`. One file per job (not a monolithic `jobs.json`). Validate JSON on startup; move corrupt files to dead-letter directory.

5. **No concurrent job limiting → OOM death** (recovery cost: LOW to fix, catastrophic if undiscovered). faster-whisper large-v3 consumes 3GB RAM (int8 CPU). Three concurrent jobs = 10GB+, OOM killer terminates process. **Prevention:** `asyncio.BoundedSemaphore` capping concurrent transcriptions (default 1). Return HTTP 429 when exhausted. Monitor memory via `psutil`.

**Other pitfalls addressed in the research:** graceful shutdown without preserving in-progress jobs (Phase 2), model download on first request causing timeout (Phase 1), wrong `compute_type` for deployment target (Phase 1), OMP thread oversubscription killing CPU performance (Phase 3), no audio extraction from video files (Phase 1), and no output validation for hallucinated transcriptions (Phase 1).

## Implications for Roadmap

Based on combined research, a 5-phase roadmap is recommended. Phases 1-4 deliver v1/v1.x; Phase 5 is v2.

### Phase 1: Core Pipeline (v1 MVP)
**Rationale:** Every Phase 1 feature is a dependency for later phases. The job state machine, persistence layer, and worker loop are architectural foundations that are expensive to retrofit. Ten of the eleven critical pitfalls must be prevented in this phase. The build order is layered: config + models first, then persistence, then job manager + worker, then API routers as thin wiring.

**Delivers:** Submit audio/video → get job ID, poll status, retrieve results (JSON + text), health endpoint, CLI startup, structured logging, job persistence, FFmpeg media support, error reporting. The complete submit-poll-retrieve loop working end-to-end.

**Addresses features:** All 10 P1 table-stakes features (see Feature Prioritization Matrix in FEATURES.md).

**Avoids pitfalls:** #1 (BackgroundTasks misuse), #2 (event loop blocking), #3 (lazy generator), #5 (no concurrency limiting), #7 (model download on request), #8 (wrong compute_type), #10 (no audio extraction), #11 (no output validation).

**Build order (from dependency analysis):**
1. `config.py` + `models/` — zero dependencies, foundation for everything
2. `observability/logger.py` — config needed, everything above needs logging
3. `transcription/engine.py` + `formats.py` — testable in isolation
4. `core/job_store.py` — depends only on models, testable alone
5. `core/job_manager.py` + `worker.py` — ties everything together, most complex component
6. `api/jobs.py` + `health.py` — thin wiring, trivial once core works
7. `app.py` + `main.py` — assembles the app

### Phase 2: Output Enrichment (v1.1)
**Rationale:** Word-level timestamps, SRT, and VTT all flow from the same transcription output. They build on the JSON result already produced in Phase 1 — they're format transformations, not new infrastructure. Low implementation cost, high user value for video workflows.

**Delivers:** Word-level timestamps in JSON, SRT subtitle output, VTT subtitle output. Language detection metadata in results.

**Uses:** faster-whisper's `word_timestamps=True` (free), segment timestamps → SRT/VTT formatting logic in `transcription/formats.py`.

**Implements:** New output formatters in `transcription/formats.py`. New query parameter in result endpoint (`?format=srt`, `?format=vtt`).

**Avoids pitfalls:** #4 (file persistence corruption — ensure SRT/VTT files use same atomic write pattern).

### Phase 3: Quality & Developer Experience (v1.2)
**Rationale:** Webhooks, VAD filter, prompt/hotwords, and model selection are all enhancements to the core job pipeline — they add parameters to job submission and conditional behavior in the worker loop. They don't require architectural changes, just parameter plumbing and additional worker logic.

**Delivers:** Webhook callback on job completion (POST result to a registered URL with retry logic), VAD filter option (`vad_filter=True`), prompt/hotword support (`initial_prompt`, `hotwords`), model selection at job submission (load on demand, unload after idle timeout).

**Addresses features:** Three P2 differentiators (webhook, VAD, prompt/hotwords) plus model selection.

**Avoids pitfalls:** #6 (graceful shutdown — webhook delivery during shutdown needs special handling). #9 (OMP oversubscription — model switching may interact with OpenMP threads).

### Phase 4: Performance (v1.3)
**Rationale:** GPU acceleration and translation mode are compute optimizations — they change how faster-whisper is invoked (device, compute_type, task) but not the architecture. GPU support makes a 4x+ speed difference and is a differentiator vs. pure-CPU open-source servers.

**Delivers:** Auto-detect GPU at startup, use `device="cuda"` and `compute_type="float16"` when available, transparent CPU fallback. Translation mode (`task="translate"` at job submission).

**Uses:** `torch.cuda.is_available()` or `ctranslate2.get_supported_compute_types("cuda")` for detection.

**Avoids pitfalls:** #8 (wrong compute_type — detect and suggest optimal setting), #9 (OMP oversubscription — document interaction with GPU thread scheduling).

### Phase 5: Advanced Features (v2)
**Rationale:** Speaker diarization and streaming require fundamentally different architectures (WhisperX pipeline, WebSocket state machines). Job TTL and rate limiting are operational concerns with minimal user-facing value until the server has real usage. These are deferred until after v1 proves product-market fit.

**Delivers:** Speaker diarization (v2.0), streaming partial results via SSE (v2.1), job TTL/cleanup (v2.2), CLI batch mode `v2t2 transcribe *.mp4` (v2.3), rate limiting (v2.4).

### Phase Ordering Rationale

- **Phase 1 must come first** because every other phase depends on the job pipeline, persistence, and API surface established here. Architecture decisions made in Phase 1 (thread pool vs. BackgroundTasks, file layout, state machine) cascade into everything else.
- **Phase 2 follows naturally** because SRT/VTT/word timestamps are pure transformations of the JSON output already delivered in Phase 1 — zero new infrastructure, just new formatters.
- **Phase 3 extends the pipeline** with configuration-driven behavior (webhooks, VAD, prompts) that builds on the stable core from Phases 1-2.
- **Phase 4 optimizes the runtime** with GPU support and translation — worth doing after the pipeline is feature-complete, not before. Performance tuning a WIP API is wasted effort.
- **Phase 5 is v2** because diarization and streaming are architecturally different products. Build the async poll-based server first, validate it, then expand.

### Research Flags

**Phases likely needing deeper research during planning:**
- **Phase 3 (Webhooks):** Webhook delivery reliability (retry with exponential backoff, dead-letter queue, idempotency key generation) is a non-trivial distributed systems concern. Plan as a spike before implementation.
- **Phase 3 (Model Selection):** Dynamic model loading/unloading with TTL interacts with GPU memory management. Speaches does this; study their executor registry pattern during planning.
- **Phase 5 (Speaker Diarization):** WhisperX integration is complex (separate pipeline, GPU memory pressure, model versioning). Research exact integration pattern before committing to scope.

**Phases with well-documented, standard patterns (skip research-phase):**
- **Phase 1:** FastAPI patterns are exhaustively documented. faster-whisper's API is stable and well-tested. The job state machine and atomic file writes are standard patterns. No research spike needed — proceed directly to planning and implementation.
- **Phase 2:** SRT/VTT are well-defined text formats. Word timestamps are a boolean flag on faster-whisper. Trivial from a research perspective.
- **Phase 4:** GPU detection and compute_type selection are configuration concerns, not research problems. faster-whisper docs cover all device/compute_type combinations.

## Confidence Assessment

| Area | Confidence | Notes |
|------|------------|-------|
| Stack | HIGH | All recommended libraries verified through official PyPI releases and live Context7 documentation. fastapi 0.136.3, uvicorn 0.48.0, faster-whisper 1.2.1, diskcache 5.6.3, structlog 25.5.0 — all current-stable releases as of May 2026. Alternatives rigorously evaluated and rejected with rationale. |
| Features | HIGH | Competitor analysis across 6 commercial APIs (OpenAI, Gladia, AWS, Google, Deepgram, AssemblyAI) and 3 open-source servers (whisper-asr-webservice, speaches, TranscriptionStream). Features categorized by market expectation level. Anti-features identified from common "nice-to-have" requests that would derail v1 scope. MVP definition aligned with PROJECT.md requirements. |
| Architecture | HIGH | Architecture patterns adapted from well-established job queue systems (Celery, RQ) and validated against two reference implementations (Speaches executor registry, Whisper-FastAPI's synchronous model). Four patterns documented with implementation sketches. Anti-patterns identified from real-world mistakes (BackgroundTasks for ML, synchronous handlers, monolithic job files). Build order derived from component dependency analysis. |
| Pitfalls | HIGH | Eleven pitfalls documented with root causes, warning signs, prevention strategies, and recovery costs. Sourced from faster-whisper GitHub issues (#71 generator crash, #1179 batched quality, #424 hallucinations), FastAPI official caveats, and CTranslate2 documentation. Each pitfall mapped to a specific roadmap phase for verification. Technical debt catalog and integration gotchas complement the critical pitfalls. |

**Overall confidence:** HIGH — all research areas backed by official documentation, live source code analysis, and real-world issue reports.

### Gaps to Address

- **disk cache vs. raw JSON file store:** STACK.md recommends diskcache (SQLite-backed KV); ARCHITECTURE.md and PITFALLS.md assume raw JSON files with atomic writes. These are two different approaches to file-based persistence. **Resolution needed during Phase 1 planning:** choose one. Recommendation: raw JSON with atomic writes (simpler, no library dependency, directly inspectable, sufficient for v1 job count). diskcache adds SQLite abstraction without meaningful benefit for this use case.
- **ffmpeg integration method:** STACK.md doesn't specify whether to use `ffmpeg-python` (Python wrapper), PyAV (Python bindings), or subprocess call. PITFALLS.md suggests shelling out. **Resolution:** Phase 1 planning should research `ffmpeg-python` vs. `PyAV` vs. subprocess for audio extraction. Recommendation: subprocess call (zero dependencies, well-known CLI, easy to debug escape hatches).
- **Worker thread model vs. asyncio task model:** ARCHITECTURE.md's JobManager sketch uses `asyncio.create_task` with a worker loop, while PITFALLS.md recommends `ThreadPoolExecutor` for CTranslate2. These are compatible (the worker loop dispatches to threads), but the exact boundary needs explicit design. **Resolution:** Phase 1 planning should specify: asyncio worker loop picks up jobs, dispatches transcription to `ThreadPoolExecutor(max_workers=1)`, polls for completion. This keeps the event loop free and lets CTranslate2 use its own threading.
- **partial results on failure:** PITFALLS.md recommends streaming segments to disk as they're produced so partial results survive crashes. This is not addressed in FEATURES.md or ARCHITECTURE.md. **Resolution:** Phase 1 planning should decide: stream-to-disk (more complex, better UX) vs. all-at-once write (simpler, acceptable for v1). Recommendation for v1: all-at-once to keep the worker simple; add streaming in v1.x if crash-before-completion is a common issue.

## Sources

### Primary (HIGH confidence)
- **Context7 /fastapi/fastapi** — Official FastAPI docs: BackgroundTasks caveats, lifespan events, file uploads, dependency injection. All API patterns verified against live docs.
- **Context7 /systran/faster-whisper** — Official faster-whisper docs: model loading, transcribe() API, VAD filter, word_timestamps, hotwords, compute_type options, lazy generator behavior.
- **Context7 /opennmt/ctranslate2** — Thread safety guarantees, GIL release during computation, inter_threads/intra_threads, parallel execution docs.
- **faster-whisper GitHub** — Issues #71 (generator crash), #424 (segment repetition), #1179 (batched quality). Official README with benchmarks and memory usage tables.
- **Speaches source code** (github.com/speaches-ai/speaches) — Reference implementation: executor registry, dynamic model loading/offloading, OpenAI API compatibility layer.
- **whisper-asr-webservice source code** (github.com/ahmetoner/whisper-asr-webservice) — Reference implementation: multi-engine support, output format conversion, Swagger API docs.
- **TranscriptionStream source code** (github.com/transcriptionstream/transcriptionstream) — Reference implementation: file-based persistence via folder watching, diarization pipeline.

### Secondary (MEDIUM confidence)
- **Commercial API docs** (OpenAI, Gladia, AWS Transcribe, Google STT, Deepgram, AssemblyAI) — Feature catalogs used for competitive analysis. Some docs returned 404s during fetch; features confirmed via multiple sources where possible.
- **Whisper-FastAPI source code** (github.com/heimoshuiyu/whisper-fastapi) — Simple reference implementation. Its own README warns about synchronous-only limitation. Used as an anti-pattern example.

### Project Context (PRIMARY source)
- **.planning/PROJECT.md** — Canonical requirements: Python 3.12+, uv, FastAPI, faster-whisper, file-based persistence, CLI utility, no auth/UI/streaming for v1.

---

*Research completed: 2026-05-30*
*Ready for roadmap: yes*
