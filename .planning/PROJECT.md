# v2t2

## What This Is

v2t2 is an async transcription server that accepts audio and video files, transcribes them using the best available open-source models, and returns the results via a web API. It runs as a command-line utility and is built with Python and uv.

## Core Value

Reliable, async transcription of audio and video using open models, with full observability of server state and job progress.

## Requirements

### Validated

(None yet — ship to validate)

### Active

- [ ] Users can submit audio files for async transcription and receive a job ID
- [ ] Users can submit video files for async transcription and receive a job ID
- [ ] Users can check the status of a transcription job
- [ ] Users can retrieve transcription results as text or JSON
- [ ] Users can query server health, status, and stats via a web API
- [ ] The server logs all operations to both stdout and a log file
- [ ] The server is started as a command-line utility

### Out of Scope

- Real-time/streaming transcription — v1 is async submit-and-poll
- User authentication or multi-tenancy
- GPU acceleration management (model selection handles this)
- Web UI / dashboard (API-only for v1)

## Context

The goal is a self-contained transcription server that can be run locally or on a server. Users submit media files, poll for completion, and retrieve results. The transcription engine uses the best available open model (e.g., Whisper via faster-whisper or whisper.cpp).

**Technical environment:**
- Python 3.12+ with uv for dependency management
- Async web framework (FastAPI or Litestar)
- Open-source transcription model (Whisper variants)
- File-based persistence for job state (no external database required for v1)
- Structured logging to stdout and rotating file

## Constraints

- **Tech stack**: Python only, uv for package management
- **Deployment**: Single-process CLI utility (no Docker required for v1)
- **Model**: Must use open-source transcription models (no proprietary APIs)
- **Persistence**: Jobs and results must survive server restarts (file-based)

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| Python + uv | User specified | — Pending |
| Async job model (submit → poll → retrieve) | Avoids blocking on long transcriptions, simpler than WebSockets | — Pending |
| File-based job persistence | No external DB dependency for v1, simpler deployment | — Pending |
| FastAPI for web layer | Ecosystem standard, async-native, auto-docs | — Pending |
| faster-whisper for transcription | CTranslate2-optimized Whisper, best performance for open models | — Pending |

## Evolution

This document evolves at phase transitions and milestone boundaries.

**After each phase transition** (via `/gsd-transition`):
1. Requirements invalidated? → Move to Out of Scope with reason
2. Requirements validated? → Move to Validated with phase reference
3. New requirements emerged? → Add to Active
4. Decisions to log? → Add to Key Decisions
5. "What This Is" still accurate? → Update if drifted

**After each milestone** (via `/gsd-complete-milestone`):
1. Full review of all sections
2. Core Value check — still the right priority?
3. Audit Out of Scope — reasons still valid?
4. Update Context with current state

---
*Last updated: 2026-05-30 after initialization*
