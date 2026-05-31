# Roadmap: v2t2

## Overview

v2t2 delivers an async transcription server in two phases. Phase 1 establishes the core audio pipeline — users can start the server, submit audio files, poll for completion, and retrieve text transcriptions with full observability and crash-safe persistence. Phase 2 extends the pipeline to video files, adds structured JSON output with segments and timestamps, and delivers the health/stats monitoring endpoint. Each phase is a complete vertical slice: something a user can install, run, and get value from.

## Phases

- [ ] **Phase 1: Audio Transcription MVP** — Submit audio → poll status → get text transcription, with CLI, logging, and persistence
- [ ] **Phase 2: Video Support & Full API** — Video file support, JSON structured output, health/stats endpoint

## Phase Details

### Phase 1: Audio Transcription MVP
**Goal**: Users can start the server from the command line, submit audio files for async transcription, poll job status, retrieve text results, and have all jobs survive server restarts — with structured logging to terminal and file.
**Mode:** mvp
**Depends on**: Nothing (first phase)
**Requirements**: CLI-01, OBSV-01, JOBS-01, JOBS-03, JOBS-05, JOBS-06, JOBS-07
**Success Criteria** (what must be TRUE):
  1. User can start the server with `v2t2 serve`, see colored structured output on the terminal, and find all operations recorded in a rotating log file on disk
  2. User can submit an audio file (WAV, MP3, FLAC, etc.) via POST /jobs, receive a unique job ID with HTTP 202, and see the request logged
  3. User can poll GET /jobs/{id} and observe the job transition through statuses (pending → processing → completed, or error with details) with estimated completion
  4. User can retrieve a completed transcription as plain text via GET /jobs/{id}/result?format=text
  5. After restarting the server, previously submitted jobs and their results are still accessible and queryable
**Plans**: 4 plans

**Plan list:**
- [ ] 01-01-PLAN.md — Project scaffold + config + logging + CLI + health endpoint
- [ ] 01-02-PLAN.md — Transcription happy path: models + in-memory store + API routes + stub worker
- [ ] 01-03-PLAN.md — Real persistence (atomic JSON) + real engine (faster-whisper) + real worker (ffmpeg)
- [ ] 01-04-PLAN.md — Error handling (RFC 7807) + validation + crash recovery + integration tests

### Phase 2: Video Support & Full API
**Goal**: Users can submit video files for transcription (with automatic audio extraction), retrieve structured JSON results with segments and timestamps, and query server health with model status and job statistics.
**Mode:** mvp
**Depends on**: Phase 1
**Requirements**: JOBS-02, JOBS-04, HLTH-01
**Success Criteria** (what must be TRUE):
  1. User can submit a video file (MP4, MKV, MOV) via POST /jobs, the server extracts the audio track and transcribes it, returning a valid job ID
  2. User can retrieve a completed transcription as structured JSON with word segments and timestamps via GET /jobs/{id}/result?format=json
  3. User can query GET /health and see the server's model name, uptime, and job statistics (total submitted, completed, failed, in-progress)

**Plans**: TBD

## Progress

**Execution Order:**
Phases execute in numeric order: 1 → 2

| Phase | Plans Complete | Status | Completed |
|-------|----------------|--------|-----------|
| 1. Audio Transcription MVP | 0/0 | Not started | - |
| 2. Video Support & Full API | 0/0 | Not started | - |
