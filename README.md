# v2t2 — Async Transcription Server

v2t2 is an async transcription server that accepts audio and video files, transcribes them using open-source [faster-whisper](https://github.com/SYSTRAN/faster-whisper) models, and returns results via a REST API. It runs as a single-process CLI utility with file-based persistence that survives restarts.

## Features

- **Audio + video** — WAV, MP3, FLAC, MP4, MKV, MOV, and more
- **Async jobs** — Submit, poll, retrieve — non-blocking, concurrency-capped
- **Structured output** — Plain text or JSON with word-level segments and timestamps
- **Crash-safe** — Atomic file writes; jobs survive server restarts
- **Observable** — Structured logging to terminal (colored) and rotating log file (JSON)
- **Health endpoint** — Model info, uptime, job statistics
- **Single binary** — `v2t2` is all you need; no Docker, no databases

## Requirements

- **Python 3.12–3.14** (capped at `<3.15` for `ctranslate2` wheel compatibility)
- **[uv](https://docs.astral.sh/uv/)** — package manager
- **[ffmpeg](https://ffmpeg.org/)** — audio extraction from video files
- **2–4 GB RAM** for the `large-v3` model (CPU/INT8); less for smaller models

Install ffmpeg:

```bash
# macOS
brew install ffmpeg

# Debian/Ubuntu
sudo apt install ffmpeg

# Windows (choco)
choco install ffmpeg
```

## Quick Start

```bash
# Clone and install
git clone https://github.com/rokicool/v2t2.git
cd v2t2
uv sync

# Start the server (downloads the model on first run)
uv run v2t2

# In another terminal, submit a file
curl -F "file=@recording.wav" http://localhost:8000/jobs/
# → {"job_id": "a1b2c3d4-..."}

# Check status
curl http://localhost:8000/jobs/a1b2c3d4-...
# → {"job_id":"a1b2c3d4-...","status":"processing","progress_pct":50,...}

# Get result
curl http://localhost:8000/jobs/a1b2c3d4-.../result?format=text
```

## CLI Reference

```
v2t2 [OPTIONS]
```

| Flag | Default | Description |
|------|---------|-------------|
| `--host` | `0.0.0.0` | Bind address |
| `--port` | `8000` | Bind port |
| `--model` | `large-v3` | Whisper model: `tiny`, `base`, `small`, `medium`, `large-v3`, `turbo` |
| `--concurrency` | `1` | Max concurrent transcription jobs |
| `--log-level` | `info` | Log level: `debug`, `info`, `warning`, `error` |

All flags are also settable via environment variables (prefixed with `V2T2_`, e.g. `V2T2_PORT=9000`).

## API Endpoints

### `POST /jobs/`

Submit a file for transcription. Returns 202 with a `job_id`.

```bash
curl -F "file=@audio.mp3" http://localhost:8000/jobs/
```

**Status codes:** `202` (accepted), `413` (file too large), `422` (unsupported format), `429` (server at capacity, includes `Retry-After` header).

### `GET /jobs/{job_id}`

Poll job status and progress.

```json
{
  "job_id": "a1b2c3d4-...",
  "status": "processing",
  "progress_pct": 50,
  "created_at": "2026-05-30T12:00:00Z",
  "updated_at": "2026-05-30T12:00:05Z",
  "error_message": null
}
```

**Status values:** `pending` → `processing` → `completed` | `failed`

### `GET /jobs/{job_id}/result?format=text|json`

Retrieve transcription results. Returns 404 if the job is not yet completed.

- `format=text` — plain text (`text/plain`)
- `format=json` — structured JSON with word-level segments and timestamps

```json
{
  "job_id": "a1b2c3d4-...",
  "text": "Hello world",
  "language": "en",
  "language_probability": 0.98,
  "segments": [
    {
      "text": "Hello world",
      "start": 0.0,
      "end": 2.5,
      "words": [
        {"word": "Hello", "start": 0.0, "end": 1.0, "probability": 0.99},
        {"word": "world", "start": 1.1, "end": 2.5, "probability": 0.97}
      ]
    }
  ]
}
```

### `GET /health`

Server health and statistics.

```json
{
  "status": "ok",
  "model": "large-v3",
  "ffmpeg_available": true,
  "uptime_seconds": 1234.5,
  "job_stats": {
    "total": 10,
    "pending": 0,
    "processing": 1,
    "completed": 8,
    "failed": 1
  }
}
```

## Supported Formats

**Audio:** `.wav`, `.mp3`, `.flac`, `.ogg`, `.m4a`, `.aac`, `.wma`, `.opus`, `.webm`, `.aiff`, `.au`

**Video:** `.mp4`, `.mkv`, `.mov`, `.avi`

All input is normalized to 16kHz mono WAV via ffmpeg before transcription.

## Configuration

v2t2 uses [pydantic-settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/) with the `V2T2_` prefix. Set any of these as environment variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `V2T2_HOST` | `0.0.0.0` | Server bind address |
| `V2T2_PORT` | `8000` | Server port |
| `V2T2_MODEL_SIZE` | `large-v3` | Whisper model size |
| `V2T2_DEVICE` | `cpu` | `cpu` or `cuda` |
| `V2T2_COMPUTE_TYPE` | `int8` | Quantization (`int8`, `float16`, etc.) |
| `V2T2_MAX_CONCURRENCY` | `1` | Max simultaneous transcriptions |
| `V2T2_JOBS_DIR` | `./jobs` | Job persistence directory |
| `V2T2_MAX_UPLOAD_SIZE_MB` | `500` | Max upload size in MB |
| `V2T2_KEEP_UPLOADED_FILES` | `false` | Keep input files after processing |
| `V2T2_LOG_LEVEL` | `INFO` | Log level |
| `V2T2_LOG_FILE` | `v2t2.log` | Rotating log file path |
| `V2T2_LOG_MAX_BYTES` | `10485760` | Log rotation size (10 MB) |
| `V2T2_LOG_BACKUP_COUNT` | `5` | Number of rotated log backups |

## Architecture

```
v2t2
  └─ Uvicorn + FastAPI
       ├── POST /jobs/          submit file → create job
       ├── GET  /jobs/{id}       poll status
       ├── GET  /jobs/{id}/result  retrieve transcription
       └── GET  /health          server stats

       Background worker loop:
         pending job → ffmpeg normalize → faster-whisper → text + JSON → complete
```

**Persistence:** Each job creates a directory under `./jobs/{uuid}/` containing `job.json` (metadata), `result.txt`, `result.json`, and the uploaded input file. All writes are atomic (temp file → fsync → rename). On restart, jobs in `processing` state are reset to `pending` and re-queued.

**Concurrency:** `asyncio.BoundedSemaphore` caps simultaneous transcription jobs. Additional submissions get `429 Too Many Requests`.

**Models:** downloaded automatically from Hugging Face on first use (`~/.cache/huggingface/`). Choose smaller models (`tiny`, `base`) for fast iteration; `large-v3` for production accuracy.

## Troubleshooting

### `ffmpeg` not found

```
TranscriptionError: ffmpeg not found — install it (brew install ffmpeg, apt install ffmpeg, etc.)
```

Install ffmpeg via your system package manager. Verify with `ffmpeg -version`. The health endpoint also reports `ffmpeg_available`.

### Model download hangs

On first run, faster-whisper downloads the selected model from Hugging Face. This can take several minutes for `large-v3` (~3 GB). Set `V2T2_MODEL_SIZE=tiny` for a quick smoke test (~75 MB download).

### Memory usage too high

- Use a smaller model: `--model base` or `--model small`
- Reduce `--concurrency` to 1
- On CPU, `compute_type=int8` is used by default (2–3 GB for `large-v3`)

### GPU acceleration

Set `V2T2_DEVICE=cuda` and `V2T2_COMPUTE_TYPE=float16`. Requires a CUDA-capable GPU and the CUDA build of CTranslate2. Expect 2–4x faster transcription.

### Port already in use

```
ERROR: [Errno 48] Address already in use
```

Change the port: `v2t2 --port 8001`

### Jobs disappear after restart

Check that `V2T2_JOBS_DIR` points to a writable, persistent directory. Job state is stored on disk — if the directory is removed or on a temp filesystem, data is lost.

## Development

```bash
# Install dependencies including dev tools
uv sync

# Run the server
uv run v2t2 --model tiny

# Run tests (requires ffmpeg)
uv run pytest

# Run with coverage
uv run pytest --cov=src/v2t2

# Lint
uv run ruff check src/ tests/

# Type check
uv run mypy src/
```

Tests use the `tiny` model size to keep CI fast. A full test run takes ~30–60 seconds depending on model download status.

## License

MIT
