# Pitfalls Research

**Domain:** Async transcription server (Python, FastAPI, faster-whisper, file-based persistence)
**Researched:** 2026-05-30
**Confidence:** HIGH

## Critical Pitfalls

Pitfalls that cause rewrites, data loss, or production outages.

### Pitfall 1: Using FastAPI BackgroundTasks for Long-Running ML Inference

**What goes wrong:**
FastAPI's `BackgroundTasks` runs in the same OS process, after the response is sent. For a 5-second email notification, that's fine. For a 10-minute Whisper transcription, it's catastrophic: the background task keeps running but the user has no way to query status. If the server crashes or is restarted, the job is lost with no recovery. If two users submit jobs simultaneously, both transcribe concurrently with no resource governance — the server OOMs.

**Why it happens:**
The FastAPI docs explicitly warn: *"If you need to perform heavy background computation...you might benefit from using other bigger tools like Celery."* Yet developers see "background" and reach for BackgroundTasks because it requires zero additional infrastructure. The term "background tasks" is misleading for this use case.

**How to avoid:**
Use a proper job processing system. For v1 without external brokers, the recommended approach is a dedicated thread pool with `concurrent.futures.ThreadPoolExecutor` (not ProcessPoolExecutor — CTranslate2 releases the GIL and uses its own internal threading). Pair this with an in-process job registry (a dict + asyncio primitives) that tracks job state, supports status queries, and persists to disk after each state transition. The FastAPI endpoint accepts the upload, registers the job, submits it to the executor, and immediately returns a job ID.

**Warning signs:**
- `background_tasks.add_task()` wrapping a call to `model.transcribe()`
- No `/jobs/{id}/status` endpoint exists
- No `max_concurrent_jobs` configuration
- Server restarts discard in-flight work

**Phase to address:**
Phase 1 (Core Job Pipeline) — this is an architectural decision that shapes the entire project. Must be correct from the start.

---

### Pitfall 2: Blocking the Async Event Loop with ML Inference

**What goes wrong:**
Even with a thread pool, if transcription jobs are submitted incorrectly, the event loop blocks. CTranslate2's `model.transcribe()` is a synchronous generator. While CTranslate2 *does* release the Python GIL during computation (confirmed in official docs: *"all computation methods release the Python GIL"*), calling it from an `async def` FastAPI handler without delegating to a thread will still block the event loop during Python-level coordination (file I/O, generator setup, segment iteration).

**Why it happens:**
Developers confuse "CTranslate2 releases the GIL" with "CTranslate2 is async-native." It isn't. The Python calling code still needs to run somewhere. If the transcription iterates segments in the same thread as the event loop, it blocks all other requests for the duration.

**How to avoid:**
Always wrap transcription calls with `asyncio.to_thread()` or submit to a `ThreadPoolExecutor` via `loop.run_in_executor()`. Never call `model.transcribe()` directly from an async handler. The entire transcription job — segment iteration, text accumulation, file I/O — must live in a dedicated thread.

**Warning signs:**
- `await model.transcribe()` (no such thing exists — it's synchronous)
- Any direct `model.transcribe()` call in an `async def` handler
- Health endpoint times out while a transcription is running
- Server stops accepting new uploads during active transcription

**Phase to address:**
Phase 1 (Core Job Pipeline) — must be correct in the initial job execution path.

---

### Pitfall 3: Lazy Generator Transcription Never Materializes

**What goes wrong:**
`WhisperModel.transcribe()` returns a lazy generator `(segments, info)`. The `info` object is available immediately, but the actual transcription computation happens only when you iterate `segments`. If you call `model.transcribe()` in a background task but don't consume the segments (e.g., you log `info` and return, thinking the job is done), nothing actually transcribes. Worse: the `WhisperModel` C++ state remains open and the generator holds GPU/CPU resources.

Seen in issue [#71](https://github.com/SYSTRAN/faster-whisper/issues/71): returning a partially-consumed generator from a function caused process crashes (exit code 0xC0000409) because the CTranslate2 backend state was invalidated by garbage collection.

**Why it happens:**
The lazy generator pattern is unfamiliar to developers expecting eager computation. The `info` object being instantly available reinforces the illusion that transcription is complete. Documentation warns about this but it's easily missed.

**How to avoid:**
Always materialize segments: `segments = list(segments)` immediately after `model.transcribe()`. Never pass a live generator across function boundaries. Never return a generator from a job processing function. The job processor should consume and convert to a plain list/dict before any state transition.

**Warning signs:**
- `segments` variable stored without calling `list(segments)`
- Generator object passed between functions
- Transcription appears to succeed instantly (no time elapsed)
- SegFaults or CTranslate2 crash errors during model unload

**Phase to address:**
Phase 1 (Core Job Pipeline) — implement explicit materialization in the worker thread wrapper.

---

### Pitfall 4: File-Based Job Persistence Corruption on Crash

**What goes wrong:**
Writing JSON to a file isn't atomic. If the server crashes or runs out of disk space during `json.dump()`, the file contains truncated/invalid JSON. On restart, the server can't recover any jobs — not even the ones that were successfully completed. Concurrent readers/writers on the same file (e.g., health endpoint reads job state while worker writes) can read partially-written data.

**Why it happens:**
File-based persistence seems simple ("just write JSON to a file") but has hidden complexity. The standard `open()`/`json.dump()` pattern provides no atomicity guarantees. Developers discover this after the first crash.

**How to avoid:**
Use atomic writes for every state change:
```python
import tempfile, os, json

def atomic_write_json(path: str, data: dict) -> None:
    tmp_path = path + ".tmp"
    with open(tmp_path, "w") as f:
        json.dump(data, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp_path, path)  # Atomic on POSIX
```

Additionally:
- Use one file per job (not a monolithic JSON blob of all jobs) — avoids write contention
- Never read a file while a write might be in progress
- Validate JSON on startup; if a job file is corrupted, move it to a dead-letter directory and log an error, don't crash

**Warning signs:**
- Single `jobs.json` file containing all job state
- No `os.fsync()` or `os.replace()` pattern
- Server startup crashes on malformed job file
- Lost jobs after `kill -9` or power failure

**Phase to address:**
Phase 2 (Job Persistence & Recovery) — atomic writes should be in the persistence layer from day one.

---

### Pitfall 5: No Concurrent Job Limiting → OOM Death

**What goes wrong:**
faster-whisper with the `large-v3` model consumes ~3GB RAM (int8, CPU) or ~4.5GB VRAM (fp16, GPU). Without a semaphore or max-concurrency limit, three concurrent transcription jobs on CPU easily exceed 10GB. The Linux OOM killer terminates the process, or the system swaps to death.

**Why it happens:**
In development, there's one job at a time. The memory issue never surfaces. In production with multiple users, it all happens at once. Job processing frameworks (Celery, RQ, etc.) have built-in concurrency controls; in-process solutions don't — they have to be built manually.

**How to avoid:**
Implement a `asyncio.BoundedSemaphore` or `threading.BoundedSemaphore` to cap concurrent transcription jobs. Default to `1` for CPU deployment, `1-2` for GPU deployment. The endpoint that accepts uploads should return HTTP 429 with a `Retry-After` header when the semaphore is exhausted — don't queue silently (users will submit more).

Monitor memory usage via `psutil` and add a soft limit: if free RAM drops below 1GB, stop accepting new jobs until it recovers.

**Warning signs:**
- No `max_workers` or concurrent job limit configuration
- Server OOMs consistently when 3+ jobs submitted
- No monitoring of memory/VRAM consumption

**Phase to address:**
Phase 1 (Core Job Pipeline) — semaphore goes in the job submission path. Monitoring in Phase 3 (Observability).

---

### Pitfall 6: Graceful Shutdown Doesn't Preserve In-Progress Jobs

**What goes wrong:**
When the server receives SIGTERM or SIGINT, it starts shutdown. If in-progress transcription jobs are simply abandoned, the job file says "processing" but the worker thread is dead. On restart, these jobs remain stuck in "processing" forever because no timeout/recovery mechanism exists.

**Why it happens:**
Handling shutdown properly requires: catching signals, draining the job queue gracefully, persisting intermediate state, and recovering stale jobs on startup. It's easy to skip until the first production restart causes data loss.

**How to avoid:**
1. On shutdown signal, stop accepting new jobs (set a flag checked at submission)
2. Wait for in-progress jobs to complete, with a configurable drain timeout (e.g., 30 seconds)
3. After drain timeout, persist any in-progress jobs as "interrupted" with a timestamp
4. In the `lifespan` startup handler, scan for jobs in "processing" state that are older than N minutes — re-queue them as "pending" (stale job recovery)
5. Use `atexit` as a fallback; write "interrupted" on unexpected process death

**Warning signs:**
- No signal handler registered (SIGTERM, SIGINT)
- Jobs stuck in "processing" after restart
- No `lifespan` shutdown logic

**Phase to address:**
Phase 2 (Job Persistence & Recovery) or Phase 4 (Production Hardening)

---

### Pitfall 7: Model Download on First Request Causes Timeout

**What goes wrong:**
`WhisperModel("large-v3")` on first invocation downloads the model from Hugging Face Hub (2-3GB). If this happens inside a request handler, the first user's HTTP request times out after 30 seconds while the download completes. They resubmit, hit the same handler, and the download is still going — now you have two downloads competing.

**Why it happens:**
The Hugging Face Hub integration is too seamless — it auto-downloads missing models. Developers test locally with the model already cached and never see the first-run behavior.

**How to avoid:**
1. In the `lifespan` startup handler, check if the model is cached. If not, download it before the server starts accepting connections.
2. If startup-time download is undesirable (too slow for container startup), implement lazy loading with a threading lock: the first request to need the model triggers a one-time download, and subsequent requests block on the lock until it completes.
3. Never download models from inside a request handler without a mutex.

**Warning signs:**
- `WhisperModel(...)` called inside a route handler
- First request to server takes >60 seconds
- Duplicate model downloads on Hugging Face Hub

**Phase to address:**
Phase 1 (Core Job Pipeline) — model loading strategy is fundamental.

---

### Pitfall 8: Wrong `compute_type` for the Deployment Target

**What goes wrong:**
Using `compute_type="float16"` on CPU silently falls back to float32 but only after a confusing error in some version combinations. Using `compute_type="float32"` on CPU when `int8` works doubles RAM usage (2.2GB vs 1.4GB for the small model). On GPU, `int8` at ~3GB VRAM vs `float16` at ~4.5GB VRAM for large-v2 — the difference is whether the model fits on a consumer GPU.

**Why it happens:**
The `compute_type` parameter is not self-documenting. "int8" sounds scary (like precision loss), but Whisper is robust to quantization. Developers often cargo-cult `float16` from GPU examples onto CPU deployment.

**How to avoid:**
- CPU deployment: `compute_type="int8"` (half the memory, minimal quality loss)
- GPU deployment: `compute_type="int8_float16"` for multi-GPU or constrained VRAM, `float16` for single-GPU with ample VRAM
- Make it a CLI/config parameter, not hardcoded
- Auto-detect device type and suggest the optimal compute_type on startup

**Warning signs:**
- Hardcoded `compute_type="float16"` for CPU
- OOM on GPU despite model supposedly fitting
- No CLI flag for compute_type

**Phase to address:**
Phase 1 (Core Job Pipeline) — configuration loading

---

### Pitfall 9: OMP Thread Oversubscription Kills CPU Performance

**What goes wrong:**
CTranslate2 uses OpenMP for intra-op parallelism (matrix multiplies, etc.) via `OMP_NUM_THREADS`. If the server uses a thread pool of 4 workers and CTranslate2 spawns 4 threads per transcription, 16 threads compete for 4 cores — context switching overhead decimates throughput.

**Why it happens:**
Two threading layers: the application thread pool + the CTranslate2 internal OpenMP threads. Neither knows about the other. The result is multiplicative, not additive, thread creation.

**How to avoid:**
- CPU deployment with multiple concurrent jobs: set `OMP_NUM_THREADS=1` and use CTranslate2's `inter_threads` parameter for job-level parallelism instead
- CPU deployment with sequential jobs (max_concurrency=1): let OpenMP use all cores via `OMP_NUM_THREADS=N` (where N = core count)
- Document this clearly — it's non-obvious from the API

**Warning signs:**
- CPU at 100% but transcription throughput lower than expected
- Total threads >> CPU core count (check via `ps aux -L` or `htop`)
- Adding more concurrent jobs makes individual jobs slower and overall throughput doesn't improve

**Phase to address:**
Phase 1 (Core Job Pipeline) or Phase 3 (Observability & Tuning)

---

### Pitfall 10: Not Extracting Audio from Video Files

**What goes wrong:**
faster-whisper does NOT extract audio from video containers. Passing an MP4/MKV file to `model.transcribe()` may fail silently (empty segments) or crash. The model expects audio files (WAV, MP3, FLAC, etc.).

**Why it happens:**
The project spec says "transcribe audio and video files." Developers assume the model handles both. The name "Whisper" suggests universal audio processing. It doesn't.

**How to avoid:**
Preprocess all non-audio files with `ffmpeg` to extract audio before transcription:
```bash
ffmpeg -i input.mp4 -vn -ar 16000 -ac 1 -f wav output.wav
```
- `-vn`: no video
- `-ar 16000`: 16kHz sample rate (Whisper's native rate)
- `-ac 1`: mono channel
- `-f wav`: WAV format

Warn if `ffmpeg` is not installed. Validate file type and duration before accepting jobs. Build this into a preprocessing step in the job pipeline.

**Warning signs:**
- Empty transcription output for .mp4/.mkv files
- "Unsupported format" or cryptic ffmpeg errors
- No `ffmpeg` dependency check at startup

**Phase to address:**
Phase 1 (Core Job Pipeline) — preprocessing step

---

### Pitfall 11: No Output Validation — Garbage In, Garbage Out

**What goes wrong:**
Whisper can produce hallucinated output (repeated phrases, wrong language, garbage text for non-speech audio) without raising any errors. A user uploads 60 minutes of hammering sounds, gets back 60 minutes of hallucinated "Thank you for watching" text, and trusts it. No error, no warning — just wrong output masquerading as correct.

faster-whisper issue [#1179](https://github.com/SYSTRAN/faster-whisper/issues/1179) documents BatchedInferencePipeline producing hallucinations (language switching mid-segment, prompt leakage into output). Issue [#424](https://github.com/SYSTRAN/faster-whisper/issues/424) documents repeated segments.

**Why it happens:**
ML models don't know when they're wrong. Silence, noise, music, or non-speech audio confuses the model into generating "plausible sounding" text. The model reports no error.

**How to avoid:**
1. Check `info.language_probability` — if below a threshold (e.g., 0.5), flag the output as low-confidence
2. Check `info.no_speech_prob` — if above a threshold (e.g., 0.5), flag as potentially no speech
3. Check for excessive repetition: if the same 4-gram appears more than X times, flag as likely hallucination
4. Return quality metadata alongside transcription text (language, confidence scores, repetition count)
5. Let users know the transcription may be unreliable — don't present low-quality output as authoritative

**Warning signs:**
- Transcription output contains repeated phrases
- Output language doesn't match audio language
- "Thank you" or "Please subscribe" appearing in non-speech audio
- No confidence/quality metadata in API response

**Phase to address:**
Phase 1 (Core Job Pipeline) — quality checks belong in the job processor. Minimum: expose `language_probability` and `no_speech_prob` in results.

---

## Technical Debt Patterns

Shortcuts that seem reasonable but create long-term problems.

| Shortcut | Immediate Benefit | Long-term Cost | When Acceptable |
|----------|-------------------|----------------|-----------------|
| Single monolithic `jobs.json` | No directory management | Write contention, file corruption, slow reads with many jobs | Only for < 10 jobs, never in production |
| `json.dump()` without `os.fsync` | Simpler code | Data loss on crash | Never — atomic writes are 5 extra lines |
| No job timeout mechanism | Less code | Stuck "processing" jobs pile up, blocking the queue | Only if all jobs are < 30 seconds (transcription isn't) |
| Accepting any file without size/duration limits | Easy to implement | 4GB+ uploads exhaust disk space, 10-hour files exhaust memory/time | Never for a user-facing server |
| Hardcoded model path in source | Quick to write | Can't change model without code change | Never |
| Storing uploaded files alongside job data | Simple directory layout | Files accumulate, no cleanup strategy | Only with a cleanup routine |
| Using `print()` for logging | Zero setup | No structured logging, no log levels, no file output | Never — use `logging` or `structlog` from day one |

---

## Integration Gotchas

Common mistakes when connecting to faster-whisper / CTranslate2.

| Integration | Common Mistake | Correct Approach |
|-------------|----------------|------------------|
| faster-whisper model loading | Calling `WhisperModel()` per-request | Load once at startup/lazily, share across threads |
| CTranslate2 thread safety | Assuming it's not threadsafe → overcomplicating with multiprocessing | CTranslate2 **is** threadsafe and releases the GIL; use threads, not processes |
| faster-whisper batched inference | Using `BatchedInferencePipeline` for production | Known quality degradation (#1179); avoid until fixed upstream, use sequential `model.transcribe()` |
| Hugging Face Hub downloads | Not specifying `cache_dir` → model downloads to `~/.cache/huggingface` | Set explicit `cache_dir` for containerized/deployed environments |
| Segment iteration | Not consuming the lazy generator | Always `list(segments)`; never pass generator across boundaries |
| GPU device selection | `device="cuda"` without specifying `device_index` | Use explicit `device_index=0` (or array for multi-GPU) to prevent conflicts |
| System CUDA vs pip CUDA | Installing CUDA toolkit separately → version mismatch | Use pip-installable CUDA libraries (faster-whisper pulls them as deps) or pre-built wheels |

---

## Performance Traps

Patterns that work at small scale but fail as usage grows.

| Trap | Symptoms | Prevention | When It Breaks |
|------|----------|------------|----------------|
| Sequential job processing (no concurrency) | Single-user works fine; multi-user creates growing backlog | Thread pool with `max_workers` > 1 if resources allow | >1 concurrent user |
| Unbounded thread pool | OOM when many jobs submitted simultaneously | `BoundedSemaphore` capping concurrent transcriptions | 3+ simultaneous jobs on 16GB RAM |
| Loading full audio into memory | OOM for long files (2-hour WAV = ~1.3GB in memory) | Stream audio to ffmpeg pipe; faster-whisper already reads from file path, not memory — ensure temp files, not byte arrays | >30 min audio on 4GB RAM |
| No disk cleanup for temp files | Disk fills up after days/weeks of uploads | TTL-based cleanup: delete uploaded/temp files older than N hours | >100 jobs over a week |
| Polling `/jobs/{id}` with 100ms intervals | Unnecessary server load | Exponential backoff in client; server-side: return `Retry-After` header | >10 concurrent pollers |
| Single-file persistence with os.fsync for every status update | `fsync` per status transition on rotating disk = IOPS bottleneck | Batch status updates in memory, flush every N seconds or on completion | >50 concurrent jobs |
| Not using CTranslate2 `inter_threads` | Single worker processes one job at a time despite having resources | Set `inter_threads=2` for CPU and capping OpenMP threads to `cores/2` per worker | >1 concurrent job on >4 cores |

---

## Security Mistakes

Domain-specific security issues beyond general web security.

| Mistake | Risk | Prevention |
|---------|------|------------|
| Accepting arbitrary file types | Malicious files with `.mp3` extension but executable content | Validate MIME type + magic bytes, not just extension |
| No file size limit | Disk exhaustion DoS | Set max upload size (e.g., 500MB) via FastAPI/middleware |
| No rate limiting on job submission | Resource exhaustion (submit 1000 jobs, OOM or disk full) | Rate limit + semaphore on concurrent jobs |
| Serving transcription files directly from upload directory | Path traversal to read arbitrary server files | Store files with UUID names, never expose original paths |
| No input sanitization on filenames | Path traversal via filename `../../etc/passwd` | Generate server-side filenames, never trust user-provided names |
| Storing transcription text without input validation | XSS if results are later displayed in a web UI | Escape/validate output; this is an API server but plan for downstream consumers |
| Exposing internal paths in error messages | Information disclosure (e.g., `/home/user/models/whisper/model.bin` not found) | Generic error messages in production; detailed errors behind debug flag |

---

## UX Pitfalls

Common user experience mistakes in async processing APIs.

| Pitfall | User Impact | Better Approach |
|---------|-------------|-----------------|
| No estimated completion time | Users poll at arbitrary intervals, creating frustration | Return `estimated_seconds` based on file duration and model speed |
| 202 "Accepted" but no way to know if job started | Users resubmit the same file multiple times | Return `status: "queued"` vs `status: "processing"` distinction |
| No partial results for long transcriptions | 60-minute file fails at minute 58, all results lost | Stream segments to disk as they're produced; return partial results on failure |
| No way to cancel a stuck job | User's 4GB file is stuck in queue, no way to free resources | `DELETE /jobs/{id}` to cancel pending/processing jobs |
| Transcription complete but no notification | User polls for hours after job is done | Optional webhook/callback URL on job submission |
| Silent failures (empty transcription) | User thinks transcription is complete and accurate | Flag low/no-confidence output explicitly in response; don't hide quality issues |

---

## "Looks Done But Isn't" Checklist

Things that appear complete but are missing critical pieces.

- [ ] **Job submission:** Often missing `Retry-After` header when queue is full — verify `/submit` returns 429 with backpressure
- [ ] **Job status:** Often missing `estimated_seconds` or progress indication — verify response includes actionable progress info
- [ ] **File upload:** Often missing size/duration limits — verify server rejects .mp4 > 2GB or > 4 hours
- [ ] **Persistence:** Often missing stale-job recovery — verify jobs in "processing" state on restart are re-queued
- [ ] **Shutdown:** Often missing signal handler — verify `SIGTERM` gracefully drains in-progress work
- [ ] **Error handling:** Often missing per-job error capture — verify a failed transcription shows an error message, not just "failed"
- [ ] **Health check:** Often missing model readiness probe — verify `/health` reports whether the model is loaded and ready
- [ ] **Cleanup:** Often missing temp file cleanup — verify old uploaded files and temp files are removed on a schedule
- [ ] **Observability:** Often missing structured logging — verify log entries include `job_id`, `duration_ms`, `status`, and `error` fields
- [ ] **Output quality:** Often missing confidence metadata — verify transcription results include `language_probability` and `no_speech_prob`

---

## Recovery Strategies

When pitfalls occur despite prevention, how to recover.

| Pitfall | Recovery Cost | Recovery Steps |
|---------|---------------|----------------|
| Event loop blocking (Pitfall 2) | MEDIUM | Convert handlers to use `asyncio.to_thread()`; extract transcription to dedicated worker module |
| Corrupted job persistence (Pitfall 4) | LOW | Atomic write pattern is a drop-in replacement; corrupted files isolated to dead-letter dir on startup |
| OOM from unbounded concurrency (Pitfall 5) | LOW | Add `BoundedSemaphore` — it's a one-line change to the submission handler + config |
| Lazy generator not consumed (Pitfall 3) | LOW | Add `list(segments)` wrapper in the worker; audit all `transcribe()` call sites |
| No graceful shutdown (Pitfall 6) | MEDIUM | Add lifespan handlers + atexit fallback; scan-and-recover stale jobs on startup |
| Wrong compute_type (Pitfall 8) | LOW | Add CLI/config parameter; auto-suggest on startup based on device detection |
| BackgroundTasks for ML (Pitfall 1) | HIGH | Requires architectural rewrite of the job processing pipeline; this is why prevention is critical |

---

## Pitfall-to-Phase Mapping

How roadmap phases should address these pitfalls.

| Pitfall | Prevention Phase | Verification |
|---------|------------------|--------------|
| 1. BackgroundTasks misuse | Phase 1 (Core Pipeline) | Code review: no `background_tasks.add_task()` wrapping ML calls |
| 2. Event loop blocking | Phase 1 (Core Pipeline) | Integration test: submit 1 long job, verify health endpoint responds during processing |
| 3. Lazy generator | Phase 1 (Core Pipeline) | Unit test: verify segments are fully consumed before job marked complete |
| 4. File persistence corruption | Phase 2 (Persistence & Recovery) | Crash test: `kill -9` mid-transcription, verify job recovered on restart |
| 5. Concurrent job limiting | Phase 1 (Core Pipeline) | Load test: submit N > max_workers jobs, verify only max_workers process simultaneously |
| 6. Graceful shutdown | Phase 2 (Persistence & Recovery) | Shutdown test: SIGTERM during active job, verify job preserved and re-queued |
| 7. Model download on request | Phase 1 (Core Pipeline) | Clean-start test: start server without cached model, verify model downloads before accepting requests |
| 8. Wrong compute_type | Phase 1 (Core Pipeline) | Config validation: startup log confirms expected compute_type for detected device |
| 9. OMP oversubscription | Phase 3 (Observability & Tuning) | Performance test: measure throughput at varying `max_workers` and `OMP_NUM_THREADS` |
| 10. No audio extraction | Phase 1 (Core Pipeline) | Integration test: submit .mp4 file, verify it transcribes successfully |
| 11. No output validation | Phase 1 (Core Pipeline) | Unit test: verify quality metadata fields present in all job results |

---

## Sources

- [CTranslate2 Parallel Execution docs](https://github.com/OpenNMT/CTranslate2/blob/master/docs/parallel.md) — thread safety, GIL release, data parallelism, inter_threads (HIGH confidence)
- [faster-whisper README benchmarks](https://github.com/SYSTRAN/faster-whisper) — CPU/GPU memory usage across precision types (HIGH confidence)
- [faster-whisper Issue #71](https://github.com/SYSTRAN/faster-whisper/issues/71) — Generator/state lifetime crash (HIGH confidence)
- [faster-whisper Issue #1179](https://github.com/SYSTRAN/faster-whisper/issues/1179) — BatchedInferencePipeline quality degradation (MEDIUM confidence)
- [faster-whisper Issue #424](https://github.com/SYSTRAN/faster-whisper/issues/424) — Segment repetition hallucinations (MEDIUM confidence)
- [FastAPI Background Tasks caveat](https://fastapi.tiangolo.com/tutorial/background-tasks/#caveat) — Official warning against heavy computation in BackgroundTasks (HIGH confidence)
- [FastAPI Lifespan Events](https://fastapi.tiangolo.com/advanced/events/) — Startup/shutdown pattern for model loading (HIGH confidence)
- [FastAPI File Uploads](https://fastapi.tiangolo.com/tutorial/request-files/) — UploadFile spool behavior and large file handling (HIGH confidence)
- Context7 /systran/faster-whisper — Lazy generator behavior, compute_type options, model initialization (HIGH confidence)
- Context7 /fastapi/fastapi — Background tasks, lifespan, file uploads, thread handling (HIGH confidence)
- Context7 /opennmt/ctranslate2 — Thread safety, inter_threads, intra_threads, data parallelism (HIGH confidence)

---

*Pitfalls research for: async transcription server (v2t2)*
*Researched: 2026-05-30*
