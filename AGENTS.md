<!-- GSD:project-start source:PROJECT.md -->
## Project

**v2t2**

v2t2 is an async transcription server that accepts audio and video files, transcribes them using the best available open-source models, and returns the results via a web API. It runs as a command-line utility and is built with Python and uv.

**Core Value:** Reliable, async transcription of audio and video using open models, with full observability of server state and job progress.

### Constraints

- **Tech stack**: Python only, uv for package management
- **Deployment**: Single-process CLI utility (no Docker required for v1)
- **Model**: Must use open-source transcription models (no proprietary APIs)
- **Persistence**: Jobs and results must survive server restarts (file-based)
<!-- GSD:project-end -->

<!-- GSD:stack-start source:research/STACK.md -->
## Technology Stack

## Recommended Stack
### Core Technologies
| Technology | Version | Purpose | Why Recommended |
|------------|---------|---------|-----------------|
| Python | 3.12+ | Runtime | Required by spec. 3.12 brings significant perf improvements (PEP 684 per-interpreter GIL, comprehension inlining). 3.13 also acceptable but 3.12 is the current floor. |
| uv | latest | Package management | Required by spec. Fastest Python package manager (Rust-backed), replaces pip/poetry/pipenv. Resolves and installs in seconds. |
| FastAPI | 0.136.3 | Web framework | De facto standard for async Python APIs. Starlette-based (proven ASGI core), auto-generated OpenAPI docs via Swagger UI/ReDoc, Pydantic v2 validation, built-in `BackgroundTasks` for fire-and-forget async work. Massive ecosystem, best documentation of any Python web framework. |
| Uvicorn | 0.48.0 | ASGI server | Production ASGI server. uvloop integration for Linux, HTTP/1.1 + WebSocket support, worker management. The standard pairing with FastAPI. |
| faster-whisper | 1.2.1 | Transcription engine | CTranslate2-backed Whisper reimplementation. 4x faster than openai-whisper with lower memory. INT8 quantization for CPU (2-3GB RAM for large-v3), FP16 for GPU. Auto-downloads models from Hugging Face. Supports all sizes: tiny, base, small, medium, large-v1/v2/v3, turbo. Active maintenance by Systran. |
| diskcache | 5.6.3 | Job state persistence | Pure-Python, file-based persistent cache (SQLite underneath, abstracted away). Thread/process-safe, supports TTL expiration, survives restarts. No external DB required — meets the v1 constraint perfectly. API is a dict-like `Cache` / `FanoutCache`. |
### Supporting Libraries
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| Typer | 0.26.4 | CLI entrypoint | Building the `v2t2 serve` command. Built on Click, uses type hints for argument parsing. Rich integration for pretty terminal output. |
| structlog | 25.5.0 | Structured logging | All logging. Wraps stdlib `logging` for broad compatibility. Supports dual output: colored `ConsoleRenderer` (terminal) + plain text/JSON (file). Async-compatible with `ainfo()`/`awarning()` methods. Configure via `logging.config.dictConfig` for multi-handler setups. |
| Rich | 15.0.0 | Terminal output | Pretty-printed CLI output, tables, progress bars. Used by both Typer and structlog's `ConsoleRenderer` for colored log output. |
| Pydantic | 2.x (FastAPI dep) | Data validation | Request/response schemas, job metadata models, configuration validation. Shipped with FastAPI, no separate install needed for models. |
| aiofiles | 25.1.0 | Async file I/O | Non-blocking file reads/writes for uploaded media, log file rotation, result file generation. Standard companion to any asyncio project. |
| python-multipart | latest | File upload parsing | Required by FastAPI for `UploadFile` support (multipart/form-data parsing). Not bundled with FastAPI, must be listed explicitly. |
| httpx | 0.28.1 | Async HTTP client | Testing the API endpoints. Async-native, works with `pytest-asyncio`. FastAPI's `TestClient` (based on httpx) for integration tests. |
| pytest | 8.x | Test framework | Standard Python test runner. Fixture system, parametrization, plugin ecosystem. |
| pytest-asyncio | 1.4.0 | Async test support | Required for testing async FastAPI endpoints and background tasks. Auto-detects async test functions. |
| pytest-cov | latest | Coverage reporting | Measures test coverage. Useful for CI gates. |
### Development Tools
| Tool | Purpose | Notes |
|------|---------|-------|
| uv | Dependency management + venv | `uv sync`, `uv run`, `uv add`. Lockfile at `uv.lock`. |
| ruff | Linting + formatting | Single tool replacing flake8, isort, black. Fast (Rust-backed). Configure in `pyproject.toml`. |
| mypy | Static type checking | Optional but recommended. Catches type errors before runtime. Strict mode for new projects. |
## Installation
# Create project with uv
# Core dependencies
# Dev dependencies
## Alternatives Considered
| Recommended | Alternative | When to Use Alternative |
|-------------|-------------|-------------------------|
| FastAPI 0.136.3 | Litestar 2.23.0 | If you need advanced DI patterns, plugin architecture, or stricter typing. Litestar has a stronger DI system and plugin model, but smaller community and fewer examples. FastAPI's `BackgroundTasks` is sufficient for this project's submit-and-poll model. |
| faster-whisper 1.2.1 | openai-whisper 20250625 | If you need the absolute reference implementation for validation or have a GPU with 12GB+ VRAM (openai-whisper uses more memory and is 4x slower). |
| faster-whisper 1.2.1 | whisper.cpp (pywhispercpp 1.5.0) | If deploying to CPU-only edge devices with no Python CTranslate2 support. whisper.cpp is extremely optimized for CPU but requires C++ compilation and has a more complex setup. |
| diskcache 5.6.3 | JSON file per job | If you need human-readable, directly-inspectable job state with no library dependency. diskcache uses SQLite internally (still file-based) but provides safety guarantees (atomic writes, thread safety) that raw JSON files lack. |
| diskcache 5.6.3 | aiosqlite | If you need relational queries on job state (e.g., "all failed jobs in the last hour"). diskcache is a simpler KV store that matches the job state model better for v1. |
| structlog 25.5.0 | loguru 0.7.3 | If quick setup and simpler API is preferred over structured output. loguru is excellent for single-output logging but structlog's dual-output pattern (colored console + plain file) with dictConfig is the standard for server applications. |
| Typer 0.26.4 | Click 8.x | If you need maximum control over CLI output formatting. Typer is Click with type hints — same underlying engine, more Pythonic API. Only use raw Click if Typer's type inference causes issues. |
| Typer 0.26.4 | argparse (stdlib) | Never. argparse is verbose and error-prone for multi-command CLIs. |
## What NOT to Use
| Avoid | Why | Use Instead |
|-------|-----|-------------|
| openai-whisper | 4x slower, 2-3x more memory than faster-whisper. Reference implementation, not optimized for production. | faster-whisper 1.2.1 |
| Flask / Django | Synchronous by default. Not designed for async background transcription jobs. Adding async support requires workarounds (Flask-Quart, Django Channels). | FastAPI (async-native) |
| SQLite directly (aiosqlite) | Overkill for v1. Job state is simple KV (job_id → status/metadata/results). Don't design a schema for what a cache solves. | diskcache 5.6.3 |
| Redis (SAQ, ARQ, Celery) | External dependency violates "no external database" constraint. Adds operational complexity (Redis server management, connection handling, serialization). | asyncio.create_task + diskcache |
| Celery | Heavyweight, requires message broker (Redis/RabbitMQ), complex configuration, overkill for single-process server. | asyncio.create_task (v1) |
| print() + file handle | Not structured, no log levels, no timestamps, no caller info. Produces unparseable output. | structlog with JSON file output |
| pip / poetry | Slower than uv, no lockfile parity. Spec requires uv. | uv |
| whisper (PyPI `whisper` package) | Outdated wrapper (v1.1.10). Not the official OpenAI package. Confusing package name. | faster-whisper |
## Stack Patterns by Variant
- Use `faster-whisper` with `device="cpu"` and `compute_type="int8"`
- Model: `large-v3` (best accuracy) or `turbo` (faster, slightly less accurate)
- Expect 2-4GB RAM usage for large-v3 with INT8
- Use `faster-whisper` with `device="cuda"` and `compute_type="float16"`
- Model: `large-v3` (full precision)
- Expect 2-4x faster transcription than CPU
- Use `tiny` or `base` model size — fast downloads, low memory, quick iterations
- Switch to `large-v3` for production
- structlog + `logging.handlers.RotatingFileHandler` or `WatchedFileHandler` via `logging.config.dictConfig`
- Two handlers: `StreamHandler` (colored console) + `WatchedFileHandler` (plain file)
## Version Compatibility
| Package A | Compatible With | Notes |
|-----------|-----------------|-------|
| fastapi 0.136.3 | pydantic >=2.0.0 | Pydantic v1 support dropped in FastAPI 0.100+. v2 is stable. |
| faster-whisper 1.2.1 | ctranslate2 >=4.5.0 | ctranslate2 is a hard dependency, auto-installed with faster-whisper. |
| structlog 25.5.0 | rich >=13.0.0 | Rich is optional for ConsoleRenderer but strongly recommended. |
| uvicorn 0.48.0 | fastapi 0.136.3 | Uvicorn is the reference ASGI server for FastAPI. Guaranteed compatible. |
| diskcache 5.6.3 | Python 3.12+ | Pure Python, no compiled extensions. No compatibility issues. |
| pytest-asyncio 1.4.0 | pytest >=8.0.0 | asyncio_mode = "auto" is the recommended configuration. |
| httpx 0.28.1 | fastapi 0.136.3 | Used by FastAPI's TestClient internally. Explicit pin recommended for test deps. |
## Architecture Notes
### Async Job Model (no external queue)
- `asyncio.Semaphore` caps concurrent transcription jobs (prevents memory exhaustion)
- `diskcache.Cache` stores job state: `{job_id: {"status": "pending|running|done|failed", "progress": 0-100, "result": ...}}`
- Server restart: diskcache reads existing state from disk, resumes pending jobs (or marks them failed)
### Why not SAQ/ARQ/Celery for v1
## Sources
- FastAPI 0.136.3: [PyPI](https://pypi.org/project/fastapi/0.136.3/), [Context7 /fastapi/fastapi](https://context7.com/fastapi/fastapi) — HIGH confidence (official PyPI + live docs)
- Uvicorn 0.48.0: [PyPI](https://pypi.org/project/uvicorn/0.48.0/) — HIGH confidence (official release)
- faster-whisper 1.2.1: [PyPI](https://pypi.org/project/faster-whisper/1.2.1/), [Context7 /systran/faster-whisper](https://context7.com/systran/faster-whisper) — HIGH confidence (official PyPI + README)
- diskcache 5.6.3: [PyPI](https://pypi.org/project/diskcache/5.6.3/) — HIGH confidence (official release)
- Typer 0.26.4: [PyPI](https://pypi.org/project/typer/0.26.4/), [Context7 /fastapi/typer](https://context7.com/fastapi/typer) — HIGH confidence (official PyPI + docs)
- structlog 25.5.0: [PyPI](https://pypi.org/project/structlog/25.5.0/), [Official docs](https://www.structlog.org/en/stable/) — HIGH confidence (official docs show dual output with dictConfig, Rich integration, asyncio support)
- Rich 15.0.0: [PyPI](https://pypi.org/project/rich/15.0.0/) — HIGH confidence (official release)
- aiofiles 25.1.0: [PyPI](https://pypi.org/project/aiofiles/25.1.0/) — HIGH confidence (official release)
- pytest-asyncio 1.4.0: [PyPI](https://pypi.org/project/pytest-asyncio/1.4.0/) — HIGH confidence (official release)
- httpx 0.28.1: [PyPI](https://pypi.org/project/httpx/0.28.1/) — HIGH confidence (official release)
- Litestar 2.23.0: [Context7 /litestar-org/litestar](https://context7.com/litestar-org/litestar) — HIGH confidence (live docs, evaluated and not chosen)
- openai-whisper 20250625: [PyPI](https://pypi.org/project/openai-whisper/20250625/) — MEDIUM confidence (reference implementation, evaluated)
<!-- GSD:stack-end -->

<!-- GSD:conventions-start source:CONVENTIONS.md -->
## Conventions

Conventions not yet established. Will populate as patterns emerge during development.
<!-- GSD:conventions-end -->

<!-- GSD:architecture-start source:ARCHITECTURE.md -->
## Architecture

Architecture not yet mapped. Follow existing patterns found in the codebase.
<!-- GSD:architecture-end -->

<!-- GSD:skills-start source:skills/ -->
## Project Skills

No project skills found. Add skills to any of: `.claude/skills/`, `.agents/skills/`, `.cursor/skills/`, `.github/skills/`, or `.codex/skills/` with a `SKILL.md` index file.
<!-- GSD:skills-end -->

<!-- GSD:workflow-start source:GSD defaults -->
## GSD Workflow Enforcement

Before using Edit, Write, or other file-changing tools, start work through a GSD command so planning artifacts and execution context stay in sync.

Use these entry points:
- `/gsd-quick` for small fixes, doc updates, and ad-hoc tasks
- `/gsd-debug` for investigation and bug fixing
- `/gsd-execute-phase` for planned phase work

Do not make direct repo edits outside a GSD workflow unless the user explicitly asks to bypass it.
<!-- GSD:workflow-end -->



<!-- GSD:profile-start -->
## Developer Profile

> Profile not yet configured. Run `/gsd-profile-user` to generate your developer profile.
> This section is managed by `generate-claude-profile` -- do not edit manually.
<!-- GSD:profile-end -->
