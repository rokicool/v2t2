# Phase 2 Research: Video Support & Full API

**Domain:** Video file handling, JSON structured output, health statistics
**Researched:** 2026-05-30
**Confidence:** HIGH

## 1. Video File Handling via Existing ffmpeg Pipeline

### Current State
The Phase 1 `TranscriptionWorker._preprocess_audio()` already calls ffmpeg with `-vn` (no video) and converts to 16kHz mono WAV. This means:

```
ffmpeg -y -i input.mp4 -vn -ar 16000 -ac 1 -f wav output.wav
```

This command works identically for audio files (WAV, MP3, FLAC) and video files (MP4, MKV, MOV, AVI, WebM). The `-vn` flag drops video streams; ffmpeg auto-selects the first audio stream.

### What Needs to Change
The only Phase 1 code that explicitly blocks video is the `SUPPORTED_AUDIO_EXTENSIONS` frozenset in `api/jobs.py:21-24`. This needs to be expanded to include video extensions.

### Common Video Format Compatibility
| Format | Extension | ffmpeg Support | Notes |
|--------|-----------|----------------|-------|
| MP4 | .mp4 | Universal | Most common container |
| Matroska | .mkv | Universal | Common for high-quality rips |
| QuickTime | .mov | Universal | Apple ecosystem |
| AVI | .avi | Universal | Legacy Windows format |
| WebM | .webm | Universal | Web-optimized, VP8/VP9 |

### File Size Considerations
Video files are typically larger than audio-only files. The existing 500MB default limit (D-24) is adequate for most use cases — a 2-hour video at moderate bitrate is ~200-400MB. No change needed to `max_upload_size_mb`.

### Audio Stream Selection
ffmpeg auto-selects the first audio stream when no `-map` is specified. This is the desired behavior for v1 — we transcribe the primary audio track. Multi-audio-track files get the first track only, which is documented behavior.

## 2. JSON Structured Output

### faster-whisper Segment Data
Each segment from `model.transcribe()` has these attributes:
```python
segment.text       # str — transcribed text for this segment
segment.start      # float — start time in seconds
segment.end        # float — end time in seconds
segment.words      # list[Word] — word-level timestamps (only if word_timestamps=True)
segment.id         # int — segment index
segment.seek       # int — seek offset
segment.temperature  # float — sampling temperature used
segment.avg_logprob  # float — average log probability
segment.compression_ratio  # float — gzip compression ratio of text
segment.no_speech_prob  # float — probability of no speech
```

### Word-Level Timestamp Data
When `word_timestamps=True`:
```python
word.word         # str
word.start        # float
word.end          # float
word.probability  # float
```

### JSON Schema (D-30)
```json
{
  "job_id": "uuid-string",
  "language": "en",
  "language_probability": 0.98,
  "segments": [
    {
      "text": "Hello world",
      "start": 0.0,
      "end": 2.5,
      "words": [
        {"word": "Hello", "start": 0.0, "end": 0.8, "probability": 0.99},
        {"word": "world", "start": 1.0, "end": 2.5, "probability": 0.97}
      ]
    }
  ]
}
```

### Result Storage Strategy (D-32)
Two approaches considered:

**Approach A: Store both result.txt and result.json**
- Pro: Immediate backward compatibility, `format=text` is a simple file read
- Con: Two sources of truth, potential for inconsistency if one write fails

**Approach B: Store only result.json, derive text on-the-fly**
- Pro: Single source of truth, no consistency risk
- Con: Slight overhead for text format (join segment texts — trivial)

**Decision: Approach B** — the text derivation is `" ".join(s.text for s in segments)`, which is a single string join. The storage simplicity of a single canonical format outweighs the trivial compute cost.

### Existing format_text() Compatibility
Current `format_text()`:
```python
def format_text(segments: list[Any]) -> str:
    return " ".join(segment.text.strip() for segment in segments if segment.text)
```

This function can continue to work — it just needs to be called at result-retrieval time instead of at transcription time. Alternatively, store the formatted text as a `text` field inside `result.json` alongside `segments`.

**Decision for D-32 refinement:** Store both `text` (pre-formatted) and `segments` in `result.json`. This avoids reformatting on every text retrieval while keeping a single file. The text field is derived once at transcription time and immutable thereafter.

Revised `result.json` schema:
```json
{
  "job_id": "uuid-string",
  "text": "Hello world. This is a test.",
  "language": "en",
  "language_probability": 0.98,
  "segments": [...]
}
```

## 3. Enhanced Health Endpoint

### Job Statistics Collection
The `JobStore` already has directory-scanning capability — `recover_crashed_jobs()` iterates all job directories, reads `job.json`, and checks status.

**Implementation pattern:**
```python
def get_stats(self) -> dict[str, int]:
    """Return job counts by status."""
    from collections import Counter
    stats = Counter({"total": 0, "pending": 0, "processing": 0, 
                     "completed": 0, "failed": 0})
    for job_dir in self.jobs_path.iterdir():
        if job_dir.is_dir():
            job = self.load_job(job_dir.name)
            if job:
                stats["total"] += 1
                stats[job.status.value] += 1
    return dict(stats)
```

### Health Response Extension (D-33)
Extended `HealthResponse`:
```python
class HealthResponse(BaseModel):
    status: str  # "ok" or "degraded"
    model: str
    ffmpeg_available: bool
    uptime_seconds: float
    job_stats: dict[str, int]  # NEW: {total, pending, processing, completed, failed}
```

## 4. Worker Interface Changes (D-35)

### Current Interface
```python
class TranscriptionWorker:
    def transcribe_and_format(self, audio_path: str) -> str:
```

### Proposed Interface
```python
class TranscribeResult(BaseModel):
    text: str
    segments: list[dict[str, Any]]
    language: str
    language_probability: float

class TranscriptionWorker:
    def transcribe_and_format(self, audio_path: str) -> TranscribeResult:
```

The `JobManager._process_job()` changes accordingly:
```python
result = await asyncio.to_thread(
    self.worker.transcribe_and_format,
    job.file_path,
)
# Store structured result
self.store.save_json_result(job.job_id, result.model_dump())
# Also store text for backward compatibility
self.store.save_result(job.job_id, result.text)
```

Wait — per D-32 we want single source of truth. Let's just store `result.json` and have `load_result()` derive text from it.

### Revised Storage Flow
```python
# In _process_job:
result = await asyncio.to_thread(self.worker.transcribe_and_format, job.file_path)
self.store.save_json_result(job.job_id, result)
# No separate save_result() call — result.txt is derived on read

# In JobStore:
def load_json_result(self, job_id: str) -> dict | None: ...
def load_result(self, job_id: str) -> str | None:
    """Derive plain text from stored JSON result."""
    data = self.load_json_result(job_id)
    if data is None:
        return None
    return data.get("text", "")

def save_json_result(self, job_id: str, result: TranscribeResult) -> None:
    """Atomic write of structured result to result.json."""
    # Same atomic write pattern as save_result()
```

## 5. Engine Change: word_timestamps

### Current
```python
segments, info = self.model.transcribe(audio_path, beam_size=5)
```

### Proposed (D-37)
```python
segments, info = self.model.transcribe(
    audio_path,
    beam_size=5,
    word_timestamps=True,
)
```

Per faster-whisper docs, `word_timestamps=True` has negligible performance impact. It reuses already-computed cross-attention weights from the encoder-decoder attention.

## 6. API Changes Summary

### New/Modified Endpoints

| Endpoint | Change | Method |
|----------|--------|--------|
| POST /jobs | Expanded accepted extensions (D-27) | Modify `SUPPORTED_AUDIO_EXTENSIONS` → `SUPPORTED_MEDIA_EXTENSIONS` |
| GET /jobs/{id}/result | New `format` values: `json` (D-39) | Add `format` param validation, JSONResponse for json |
| GET /jobs/{id}/result | `format=text` unchanged (D-38) | No response shape change |
| GET /health | New `job_stats` field (D-33) | Extend HealthResponse, call JobStore.get_stats() |

### Error Handling
- `format=invalid` → 400 RFC 7807: `"Unknown format 'invalid'. Valid formats: text, json"`
- Existing 404 (job not found/result not ready) and 422 (job failed) remain unchanged

## 7. Test Strategy

### New Test Cases
1. **test_video_submission.py:** Submit MP4 → poll → get text result (happy path)
2. **test_json_result.py:** Submit audio → poll → get JSON result with segments
3. **test_json_result_video.py:** Submit video → poll → get JSON result with segments
4. **test_health_stats.py:** Submit jobs → check health endpoint shows correct counts
5. **test_unsupported_format_error.py:** GET /jobs/{id}/result?format=srt → 400
6. **test_video_with_no_audio.py:** Submit video with no audio track → graceful failure

### Modified Test Cases
- `test_errors.py` — update "unsupported format" test to include video formats as valid
- `test_e2e_transcription.py` — no changes needed (audio path still works)

## 8. Backward Compatibility

| Concern | Resolution |
|---------|------------|
| `result.txt` file removed | `GET /jobs/{id}/result?format=text` still works — text derived from `result.json` |
| Existing completed Phase 1 jobs only have `result.txt` | `load_json_result()` returns None → `load_result()` falls back to reading `result.txt` |
| Health response shape changes | New `job_stats` field is additive — existing clients ignore unknown fields |
| POST /jobs validation expands | More file types accepted — no existing behavior removed |

## Sources

- faster-whisper 1.2.1 source: `transcribe()` parameters including `word_timestamps` (HIGH confidence — from package source)
- faster-whisper segment object attributes (HIGH confidence — from package source and Context7 /systran/faster-whisper)
- ffmpeg `-vn` flag behavior (HIGH confidence — ffmpeg manpage, verified in Phase 1)
- Existing codebase analysis at `src/v2t2/` (HIGH confidence — live code)
- PITFALLS.md Pitfall 10 (HIGH confidence — audio extraction from video already handled)

---

*Research for: Phase 2-Video Support & Full API*
*Researched: 2026-05-30*
