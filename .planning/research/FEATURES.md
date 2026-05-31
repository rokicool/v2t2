# Feature Research: v2t2

**Domain:** Async transcription web server (Whisper-based, open-source)
**Researched:** 2026-05-30
**Confidence:** HIGH

## Feature Landscape

### Table Stakes (Users Expect These)

Features users assume exist. Missing any of these = product feels broken, no one adopts it.

| Feature | Why Expected | Complexity | Notes |
|---------|--------------|------------|-------|
| **Submit audio/video → get job ID** | Core of any async job API. Every competitor has this (AssemblyAI, Gladia, Deepgram, OpenAI, AWS Transcribe, Google STT, whisper-asr-webservice, speaches). | LOW | `POST /jobs` with multipart file upload. Return `{ "job_id": "uuid" }`. |
| **Poll job status** | Users need to know when transcription is done. Standard pattern across all async APIs. | LOW | `GET /jobs/{id}` returns `status: "queued" \| "processing" \| "done" \| "error"`. |
| **Retrieve result as JSON** | Structured output for programmatic consumption. Open-source servers (whisper-asr-webservice, speaches) and all commercial APIs return JSON. | LOW | Full transcript with segments, timestamps, language info. |
| **Retrieve result as plain text** | Simplest format for copy-paste, piping to other tools, or non-technical users. OpenAI, Google, AWS, whisper-asr-webservice all support it. | LOW | `GET /jobs/{id}/result?format=text`. |
| **Server health endpoint** | Required for operational readiness. Every server has `/health` or equivalent. Explicit requirement in PROJECT.md. | LOW | `GET /health` returns server status, model loaded, uptime. |
| **Server starts via CLI** | Explicit PROJECT.md requirement. Users run `v2t2` from terminal. | LOW | Argparse or click-based CLI entry point. |
| **Structured logging (stdout + file)** | Explicit PROJECT.md requirement. Debugging without logs is impossible for an async server. | LOW | Python `logging` with JSON formatter for stdout, rotating file handler. |
| **Job persistence across restarts** | Explicit PROJECT.md requirement. Users won't tolerate lost jobs on crash/restart. | MEDIUM | File-based job store (JSON files in `~/.v2t2/jobs/`). Write on state transitions. |
| **FFmpeg-based media format support** | Users submit video files (mp4, mov, mkv), various audio codecs. Whisper only accepts 16kHz mono WAV. Every competitor (whisper-asr-webservice, speaches, TranscriptionStream) uses FFmpeg. | LOW | Shell out or use `ffmpeg-python` to extract/resample audio before transcription. |
| **Error reporting on failed jobs** | Jobs fail (corrupt file, unsupported codec, OOM). Users need to know why. All APIs return error messages. | LOW | Store error detail on job record; return in status response. |

### Differentiators (Competitive Advantage)

Features that set v2t2 apart from other open-source Whisper servers. Not strictly required, but drive adoption.

| Feature | Value Proposition | Complexity | Notes |
|---------|-------------------|------------|-------|
| **Word-level timestamps** | Precision that enables video subtitle editors, transcript-based search, and audio indexing. Supported natively by faster-whisper (`word_timestamps=True`). Most open-source servers offer this; commercial APIs charge extra for it. | LOW | faster-whisper provides this for free. Add `include_word_timestamps` option to job submission. |
| **Subtitle output (SRT, VTT)** | Essential for video workflows. Every major player supports SRT/VTT (OpenAI, Gladia, Google, AWS, whisper-asr-webservice). Not having this is a gap. | LOW | Generate from segment timestamps. SRT = index-based, VTT = time-based with header. |
| **Webhook / callback URL on completion** | Eliminates polling. Users register a URL, server POSTs result when job finishes. Gladia, AssemblyAI, Deepgram, and AWS Transcribe all offer this. No open-source Whisper server has this built-in. | MEDIUM | Store `callback_url` on job. On state transition to `done` or `error`, POST JSON payload with job_id and status to the callback URL. Needs retry logic for failed deliveries. |
| **VAD filter for cleaner transcripts** | Removes silence and non-speech segments before transcription. Reduces hallucinations on quiet audio. Supported by faster-whisper (`vad_filter=True`). whisper-asr-webservice and speaches don't expose this as a user-facing option. | LOW | Expose `vad_filter` boolean on job submission. faster-whisper handles the rest. Configurable `vad_parameters` for advanced users. |
| **Prompt / hotword support** | Improves accuracy for domain-specific vocabulary (product names, acronyms, technical jargon). OpenAI and Gladia offer this. faster-whisper supports `initial_prompt` and `hotwords`. | LOW | Accept optional `prompt` string at job submission. Pass to faster-whisper `transcribe()`. |
| **Model selection at job submission** | Different jobs need different accuracy/speed tradeoffs. tiny for quick draft, large-v3 for publication quality. speaches does this dynamically. | LOW | Accept optional `model` parameter. Load model on demand, unload after idle timeout. |
| **GPU acceleration with transparent CPU fallback** | 4x+ speedup on GPU. Users with GPUs should get it automatically. | MEDIUM | Detect CUDA availability at startup. If GPU present, use `device="cuda"` and `compute_type="float16"`, else CPU. |
| **Translation mode (any language → English)** | Whisper's translate task outputs English regardless of source language. Useful for multilingual content. OpenAI and Google STT offer this. | LOW | Accept `task="translate"` at job submission. Pass to faster-whisper. |

### Features to Defer (v2 Candidates)

Valuable but not for v1 — complexity, dependencies, or scope reasons.

| Feature | Value | Why Defer |
|---------|-------|-----------|
| **Speaker diarization** | "Who said what" for meetings/interviews. All commercial APIs offer it. | Requires WhisperX integration (separate dependency, complex pipeline, GPU memory pressure). v1 focuses on pure transcription. |
| **Streaming partial results via SSE** | Results streamed as they're generated. speaches offers this. | Adds significant complexity to the job pipeline (chunked transcription + event streaming). v1 is poll-based. |
| **Job TTL and automatic cleanup** | Auto-delete old jobs/results to manage disk space. | Premature without understanding usage patterns. v1 keeps all jobs; add cleanup in v1.x after observing real usage. |
| **Multiple model engines** | Support for whisper.cpp, whisperX, etc. whisper-asr-webservice does this. | Adds configuration complexity. faster-whisper is the best engine for most use cases. Add alternate engines if user demand emerges. |
| **Configurable chunking / segment length** | Control how long audio segments are. | faster-whisper handles chunking automatically. Expose if needed. |
| **Rate limiting** | Protect server from overload. | v1 is single-user/single-tenant — rate limiting adds complexity without clear need. Add in v2 when multi-user emerges. |

### Anti-Features (Commonly Requested, Often Problematic)

Features that seem good but create problems for v2t2 specifically.

| Anti-Feature | Why Requested | Why Problematic | What to Do Instead |
|--------------|---------------|-----------------|-------------------|
| **Real-time / streaming transcription** | Users think "streaming = faster." | Different architecture entirely (WebSocket state machine, audio buffer management, chunk-based VAD). Explicitly out of scope per PROJECT.md. Conflicts with file-based persistence. | Document as out of scope. Point users to speaches or whisper-asr-webservice's streaming endpoints. |
| **Built-in Web UI / dashboard** | Users want a visual interface to upload and view results. | Doubles development scope (frontend + backend). PROJECT.md explicitly says "API-only for v1." Competes with Git-based UIs like TranscriptionStream. | Ship a curl-able API with excellent docs. A UI can be a separate frontend that calls the API. Document example curl commands. |
| **User authentication and multi-tenancy** | "How do I share this server with my team?" | Auth adds security surface, token management, rate-limit-per-user complexity. PROJECT.md out of scope. v1 is local/single-user. | Run behind reverse proxy with auth (nginx + basic auth, Tailscale, Cloudflare Tunnel). Document this pattern. |
| **LLM-based audio intelligence (summarization, NER, sentiment)** | "Can you tell me what the meeting was about?" | Adds LLM dependency (GPU memory, API keys, prompt engineering), multiplies failure modes, and transforms the product from "reliable transcription" into an AI pipeline. Gladia, TranscriptionStream, and AssemblyAI offer this — but they're different products. | Keep v2t2 focused: reliable transcription, nothing else. Users can pipe the transcript to an LLM themselves. |
| **Custom vocabulary / model fine-tuning** | "I need it to recognize my company's product names." | Requires training infrastructure, model persistence/versioning, evaluation. The `prompt` parameter handles 90% of this use case at 1% of the complexity. | Use the `prompt` / `hotwords` feature for domain adaptation. |
| **Multi-language transcription in a single audio** | "This meeting has English and Spanish." | faster-whisper language detection picks the dominant language. Code-switching transcription is an unsolved research problem. Whisper performs poorly on mixed-language audio. | Auto-detect language, transcribe in the detected language. Document this limitation. |
| **Batch submission of multiple files** | "I have 100 files to transcribe." | Batch orchestration (queuing, prioritization, concurrency limits) is a job scheduler problem, not a transcription problem. Adds infrastructure complexity. | Users script it: `for f in *.mp3; do curl -F file=@$f ... ; done`. Provide a CLI batch mode in v2. |
| **Audio upload via URL (not just file upload)** | "Can I send a YouTube URL?" | URL fetching adds download failure modes, timeouts, auth for private URLs, and legal/copyright concerns. | Accept only uploaded files. Users download files themselves. |

## Feature Dependencies

```
[Submit Job]
    └──requires──> [FFmpeg media processing]
                        └──requires──> [FFmpeg installed on system]

[Retrieve Result (JSON)]
    └──requires──> [Job persistence]

[Retrieve Result (text/SRT/VTT)]
    └──enhances──> [Retrieve Result (JSON)]

[Word-level timestamps]
    └──requires──> [Retrieve Result (JSON)]  (timestamps are part of JSON segments)

[SRT/VTT subtitle output]
    └──requires──> [Segment-level timestamps]  (from transcription)
    └──requires──> [Retrieve Result (JSON)]

[Webhook/callback]
    └──requires──> [Job persistence]  (need job state + callback_url)

[VAD filter]
    └──requires──> [faster-whisper 1.0+]  (VAD built into faster-whisper)

[Prompt/hotwords]
    └──requires──> [Submit Job]  (prompt passed at submission)

[Model selection]
    └──requires──> [Model loading infrastructure]  (download, cache, idle unload)

[GPU acceleration]
    └──enhances──> [Model selection]  (device parameter)
```

### Critical Dependency Notes

- **FFmpeg must be available on the system.** This is a runtime dependency, not a Python package. Detection at startup with a clear error message if missing is essential.
- **Job persistence is the backbone.** Every feature that touches job state (polling, result retrieval, webhooks, error handling) depends on a reliable job store.
- **faster-whisper model download happens on first use.** First transcription will be slow while the model downloads. Consider pre-downloading the default model during setup or documenting this upfront.
- **Word-level timestamps, SRT, and VTT all flow from the same transcription output.** Build the JSON result first with timestamps; text/SRT/VTT are transformations of that data.

## MVP Definition

### Launch With (v1 — Minimum Viable Product)

What's needed to validate that a self-hosted async Whisper server is useful. Aligned with PROJECT.md requirements.

- [x] **Submit media file → get job ID** — Core API, no product without it
- [x] **Poll job status** — Users need to know when transcription is done
- [x] **Retrieve result as JSON** — Programmatic consumption
- [x] **Retrieve result as plain text** — Basic consumption for copy-paste
- [x] **Server health endpoint** — Operational requirement
- [x] **CLI startup** — v2t2 is a CLI utility
- [x] **Structured logging** — Debugability, explicit requirement
- [x] **Job persistence across restarts** — Explicit requirement
- [x] **FFmpeg audio/video support** — Without this, users can only submit WAV
- [x] **Error reporting on failed jobs** — Users need to know why something failed

### Add After Validation (v1.x)

Features that make the product feel complete and competitive, added once core loop works end-to-end.

- [ ] **SRT and VTT subtitle output** — Low complexity, high value for video workflows
- [ ] **Word-level timestamps in JSON** — Enable precise editing tools
- [ ] **Webhook callback on completion** — Key differentiator vs other open-source servers
- [ ] **VAD filter option** — Reduces hallucinations on quiet/silent audio
- [ ] **Prompt / hotword support** — Accuracy improvement for domain terms
- [ ] **Model selection at job time** — tiny for speed, large for accuracy
- [ ] **GPU acceleration with auto-detect** — Dramatic speed improvement
- [ ] **Translation mode** — Leverage Whisper's translate task

### Future Consideration (v2+)

Defer until product-market fit is established and real usage data exists.

- [ ] Speaker diarization via WhisperX — Most requested advanced feature
- [ ] Streaming partial results via SSE — For real-time-ish feedback
- [ ] Job TTL and automatic cleanup — Disk management for long-running servers
- [ ] CLI batch mode — `v2t2 transcribe *.mp4`
- [ ] Custom model paths / fine-tuned model support — For power users
- [ ] Rate limiting and concurrency controls — For multi-user deployment

## Feature Prioritization Matrix

| Feature | User Value | Implementation Cost | Priority |
|---------|------------|---------------------|----------|
| Submit media → job ID | HIGH | LOW | P1 |
| Poll job status | HIGH | LOW | P1 |
| Retrieve result (JSON) | HIGH | LOW | P1 |
| Retrieve result (text) | MEDIUM | LOW | P1 |
| Server health endpoint | MEDIUM | LOW | P1 |
| CLI startup | HIGH | LOW | P1 |
| Structured logging | MEDIUM | LOW | P1 |
| Job persistence | HIGH | MEDIUM | P1 |
| FFmpeg media support | HIGH | LOW | P1 |
| Error reporting | HIGH | LOW | P1 |
| SRT/VTT subtitle output | HIGH | LOW | P2 |
| Word-level timestamps | HIGH | LOW | P2 |
| Webhook callback | HIGH | MEDIUM | P2 |
| VAD filter | MEDIUM | LOW | P2 |
| Prompt/hotwords | MEDIUM | LOW | P2 |
| Model selection | MEDIUM | MEDIUM | P2 |
| GPU acceleration | HIGH | MEDIUM | P2 |
| Translation mode | MEDIUM | LOW | P2 |
| Speaker diarization | HIGH | HIGH | P3 |
| Streaming partial results | MEDIUM | HIGH | P3 |
| Job TTL / cleanup | LOW | LOW | P3 |
| Rate limiting | LOW | MEDIUM | P3 |
| CLI batch mode | MEDIUM | MEDIUM | P3 |

## Competitor Feature Comparison

Analysis of major async transcription servers (commercial and open-source) as of May 2026.

### Commercial APIs

| Feature | OpenAI Audio | Gladia | AWS Transcribe | Google STT | Deepgram | AssemblyAI |
|---------|-------------|--------|---------------|------------|----------|------------|
| Async (batch) transcription | Yes | Yes | Yes ("batch") | Yes ("long audio") | Yes | Yes |
| Polling | Yes | Yes | Yes | Yes | Yes | Yes |
| Webhook callback | No (streaming only) | Yes | Yes (SNS) | Yes (Pub/Sub) | Yes | Yes |
| Word timestamps | Yes (verbose_json) | Yes | Yes | Yes | Yes | Yes |
| SRT/VTT output | Yes | Yes | Yes | Yes | Yes | Yes |
| Language detection | Yes | Yes | Yes | Yes | Yes | Yes |
| Speaker diarization | Yes (gpt-4o-transcribe-diarize) | Yes | Yes | Yes | Yes | Yes |
| Custom vocabulary | Prompt only | Yes (phoneme-based) | Yes | Yes (model adaptation) | Yes | Yes |
| Translation | Yes (→English) | Yes (100+ languages) | No | No | No | No |
| PII redaction | No | Yes | Yes | No | Yes | Yes |
| Summarization / NER | No | Yes | No | No | Yes | Yes |
| Sentiment analysis | No | Yes | No | No | Yes | Yes |
| GPU (self-hosted) | N/A (SaaS) | N/A (SaaS) | N/A (SaaS) | N/A (SaaS) | N/A (SaaS) | N/A (SaaS) |

### Open-Source Whisper Servers

| Feature | whisper-asr-webservice | speaches | TranscriptionStream | **v2t2 (planned v1)** | **v2t2 (planned v1.x)** |
|---------|----------------------|----------|-------------------|----------------------|------------------------|
| Async job submission | No (sync) | No (sync/streaming) | Yes (SSH + web) | **Yes** | Yes |
| Polling | No | No | Implicit (watch folder) | **Yes** | Yes |
| Webhook callback | No | No | No | **No (v2)** | **Yes** |
| Word timestamps | Yes | No | Via whisperX | **Yes** | Yes |
| SRT/VTT output | Yes | No | Yes | **No (v1.1)** | **Yes** |
| FFmpeg support | Yes | No | Yes | **Yes** | Yes |
| VAD filter | Yes (internal) | No | Via whisperX | **Yes (v1.1)** | **Yes** |
| Prompt/hotwords | No (engines support) | No | No | **No (v1.1)** | **Yes** |
| GPU acceleration | Yes | Yes | Yes | **Yes (v1.1)** | **Yes** |
| Speaker diarization | Yes (WhisperX) | No | Yes (diarize mode) | **No (v2)** | **No (v2)** |
| Model selection | Via env var | Dynamic per-request | Fixed | **No (v1.1)** | **Yes** |
| Translation mode | No (engines support) | No | No | **No (v1.1)** | **Yes** |
| Job persistence | No (ephemeral) | No | Yes (file-based) | **Yes** | Yes |
| Web UI | No | No | Yes | **No (anti-feature)** | No |
| Multi-engine | Yes (3 engines) | No | No | **No (v2)** | No |
| OpenAI API compatible | No | Yes | No | **No** | **No** |

### Key Insight

**v2t2's differentiators in the open-source space:**
1. **True async job model with polling** — No other open-source Whisper server has submit→poll→retrieve. Everything is sync request/response or folder-watching. This is the core architectural differentiator.
2. **Webhook callbacks** — None of the open-source alternatives offer this. It's a SaaS-level feature.
3. **Job persistence** — TranscriptionStream has file-based persistence but via folder watching, not an API. Other servers are stateless.
4. **Clean CLI + config** — speaches and whisper-asr-webservice are Docker-first. v2t2 is CLI-first.

**v2t2's gaps vs open-source alternatives (acceptable for v1):**
- No speaker diarization (whisper-asr-webservice has it via WhisperX)
- No streaming (speaches has it)
- No OpenAI API compatibility (speaches has it — deliberately not a goal for v2t2)
- No Web UI (TranscriptionStream has it — deliberately anti-feature for v1)

## Feature Dependency Graph for Phase Planning

```
Phase 1 (Core Pipeline)
├── CLI entry point
├── File-based job store (create, read, update)
├── FFmpeg integration (extract audio from video)
├── faster-whisper integration (transcribe)
├── Submit job endpoint (POST /jobs)
├── Status polling endpoint (GET /jobs/{id})
├── Result retrieval endpoint (GET /jobs/{id}/result?format=json|text)
├── Health endpoint (GET /health)
├── Structured logging
└── Error handling

Phase 2 (Output Enrichment)
├── Word-level timestamps
├── SRT/VTT output formatting
└── Language detection in result

Phase 3 (Quality & DX)
├── Webhook callbacks
├── VAD filter option
├── Prompt / hotword support
└── Model selection at job time

Phase 4 (Performance)
├── GPU acceleration (auto-detect, device selection)
└── Translation mode (task="translate")

Phase 5 (Advanced — v2)
├── Speaker diarization
├── Streaming partial results
├── Job TTL and cleanup
└── Rate limiting
```

## Sources

### Official Documentation (HIGH confidence)
- faster-whisper (CTranslate2-optimized Whisper): https://github.com/SYSTRAN/faster-whisper — Context7 docs confirmed VAD filter, word_timestamps, hotwords, beam_size, language detection, translation task
- OpenAI Speech-to-Text API: https://platform.openai.com/docs/guides/speech-to-text — Confirmed output formats (json, text, srt, vtt, verbose_json), prompting, diarization via gpt-4o-transcribe-diarize
- Gladia STT API: https://docs.gladia.io/ — Confirmed async job model (upload→create→poll/webhook/callback), features catalog (diarization, translation, summarization, NER, PII redaction, chapterization, sentiment, audio-to-LLM, custom vocabulary, subtitles)
- Google Cloud Speech-to-Text: https://cloud.google.com/speech-to-text/docs — Confirmed batch recognition, automatic punctuation, profanity filter, word confidence, SRT/VTT, model adaptation, speaker diarization, Chirp 3 models
- AWS Transcribe: https://docs.aws.amazon.com/transcribe/latest/dg/what-is.html — Confirmed batch mode, HIPAA, custom vocabulary, PII redaction, supported regions/quotas

### Open-Source Reference Implementations (HIGH confidence)
- whisper-asr-webservice (3.3k stars): https://github.com/ahmetoner/whisper-asr-webservice — Confirmed multi-engine support (openai_whisper, faster_whisper, whisperX), multi-format output (text, JSON, VTT, SRT, TSV), word timestamps, VAD, speaker diarization (WhisperX), FFmpeg, GPU, REST API with Swagger
- speaches (3.3k stars): https://github.com/speaches-ai/speaches — Confirmed OpenAI API compatibility, streaming, dynamic model loading/offloading, GPU/CPU, Docker Compose, Realtime API, TTS
- TranscriptionStream (934 stars): https://github.com/transcriptionstream/transcriptionstream — Confirmed self-hosted diarization, SSH drop zones, web UI, Ollama/Mistral summarization, Meilisearch, drag-and-drop, offline

### Competitive Landscape (MEDIUM confidence via official docs)
- AssemblyAI: https://www.assemblyai.com/ — Well-known for async transcription + audio intelligence (diarization, entity detection, sentiment, chapters, PII redaction, custom vocabulary). URL fetches returned 404s but features are well-established in the industry.
- Deepgram: https://deepgram.com/ — Known for fast async transcription, Nova-2 model, summarization, diarization, language detection, custom models. URL fetches returned 404s but features are well-established.

### Project Context (PRIMARY source)
- .planning/PROJECT.md — Confirmed requirements (Python 3.12+, uv, FastAPI, faster-whisper, file-based persistence, CLI utility, no auth/UI/streaming for v1)

---

*Feature research for: v2t2 async transcription server*
*Researched: 2026-05-30*
