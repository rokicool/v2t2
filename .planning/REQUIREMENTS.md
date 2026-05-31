# Requirements: v2t2

**Defined:** 2026-05-30
**Core Value:** Reliable, async transcription of audio and video using open models, with full observability of server state and job progress.

## v1 Requirements

Requirements for initial release. Each maps to roadmap phases.

### Jobs

- [x] **JOBS-01**: User can submit an audio file via API and receive a unique job ID for tracking
- [ ] **JOBS-02**: User can submit a video file via API (any common format) and receive a unique job ID
- [x] **JOBS-03**: User can check the status of a transcription job (queued, processing, done, error)
- [ ] **JOBS-04**: User can retrieve a completed transcription result as structured JSON with segments and timestamps
- [x] **JOBS-05**: User can retrieve a completed transcription result as plain text
- [x] **JOBS-06**: User receives error details when a transcription job fails (corrupt file, unsupported format, etc.)
- [x] **JOBS-07**: Transcription jobs and results survive server restarts (file-based persistence with atomic writes)

### Health & Stats

- [ ] **HLTH-01**: User can query server health, model status, uptime, and job statistics via API

### Observability

- [x] **OBSV-01**: Server logs all operations to stdout (colored, structured) and to a rotating log file

### CLI

- [x] **CLI-01**: Server starts as a command-line utility (e.g., `v2t2 serve`)

## v2 Requirements

Deferred to future release. Tracked but not in current roadmap.

### Output Enrichment

- **OUTP-01**: User can retrieve transcription result as SRT subtitle format
- **OUTP-02**: User can retrieve transcription result as VTT subtitle format
- **OUTP-03**: User can retrieve word-level timestamps in JSON result

### Job Features

- **JOBS-08**: User can register a webhook URL to receive callback on job completion
- **JOBS-09**: User can enable VAD filter to reduce hallucination on silent audio
- **JOBS-10**: User can provide a prompt or hotwords for domain-specific vocabulary
- **JOBS-11**: User can select transcription model per job (tiny, small, medium, large-v3)

### Performance

- **PERF-01**: Server auto-detects GPU and uses it for transcription with transparent CPU fallback
- **PERF-02**: User can request translation mode (any language → English transcription)

### Advanced (v2+)

- **ADVC-01**: User can get speaker diarization (who said what) for multi-speaker audio
- **ADVC-02**: User can receive streaming partial results during transcription
- **ADVC-03**: Completed jobs automatically expire and are cleaned up after configurable TTL
- **ADVC-04**: Server enforces rate limiting for multi-user deployments

## Out of Scope

| Feature | Reason |
|---------|--------|
| Real-time / streaming transcription | Different architecture (WebSocket), conflicts with file-based job model. Out of scope per PROJECT.md. |
| Built-in Web UI / dashboard | API-only for v1. A UI can be built as a separate frontend consuming the API. |
| User authentication / multi-tenancy | v1 is local/single-user. Run behind reverse proxy for auth. |
| LLM-based audio intelligence (summarization, NER) | Different product category. Users pipe transcript to an LLM themselves. |
| Audio upload via URL | Adds download failure modes, timeout complexity, and legal concerns. File upload only. |
| Batch submission of multiple files | Users can script it. CLI batch mode deferred to v2. |
| Custom vocabulary / model fine-tuning | The prompt/hotword feature (v2) handles 90% of this use case at lower complexity. |

## Traceability

Which phases cover which requirements. Updated during roadmap creation.

| Requirement | Phase | Status |
|-------------|-------|--------|
| CLI-01 | Phase 1 | Satisfied |
| OBSV-01 | Phase 1 | Satisfied |
| JOBS-01 | Phase 1 | Satisfied |
| JOBS-03 | Phase 1 | Satisfied |
| JOBS-05 | Phase 1 | Satisfied |
| JOBS-06 | Phase 1 | Satisfied |
| JOBS-07 | Phase 1 | Satisfied |
| JOBS-02 | Phase 2 | Planned |
| JOBS-04 | Phase 2 | Planned |
| HLTH-01 | Phase 2 | Planned |

**Coverage:**
- v1 requirements: 10 total
- Mapped to phases: 10
- Unmapped: 0 ✓

---
*Requirements defined: 2026-05-30*
*Last updated: 2026-05-30 after initial definition*
