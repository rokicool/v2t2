"""Transcription worker — ffmpeg + faster-whisper pipeline.

Runs in a synchronous thread via asyncio.to_thread() (D-09).
"""

import logging
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from v2t2.transcription.engine import TranscriptionEngine
from v2t2.transcription.errors import TranscriptionError
from v2t2.transcription.formats import format_json, format_text

logger = logging.getLogger(__name__)


class TranscribeResult(BaseModel):
    """Structured result from the transcription pipeline (D-35).

    Encapsulates plain text output, structured segments with word-level
    timestamps, and language metadata from faster-whisper.
    """

    text: str
    segments: list[dict[str, Any]]
    language: str
    language_probability: float


class TranscriptionWorker:
    """Wraps the transcription engine for thread-safe execution.

    Called via asyncio.to_thread() from the JobManager worker loop.
    The _preprocess_audio step normalises any input format to 16 kHz
    mono WAV (D-08), then faster-whisper transcribes the normalised
    audio (D-11), and finally formats output as TranscribeResult with
    both plain text and structured JSON segments (D-35).
    """

    def __init__(self, engine: TranscriptionEngine) -> None:
        self.engine = engine

    def transcribe_and_format(self, audio_path: str) -> TranscribeResult:
        """Run the full transcription pipeline and return structured result.

        Steps:
          1. ffmpeg preprocessing → 16 kHz mono WAV  (D-08)
          2. faster-whisper inference                 (D-11)
          3. format segments to text + JSON           (D-35)
        """
        processed_path = self._preprocess_audio(audio_path)

        try:
            segments, info = self.engine.transcribe(str(processed_path))
        except TranscriptionError:
            raise
        except Exception as exc:
            raise TranscriptionError(
                "Transcription failed",
                detail=str(exc),
            ) from exc
        finally:
            _cleanup_temp_dir(processed_path)

        text = format_text(segments)
        json_data = format_json(segments, info)

        return TranscribeResult(
            text=text,
            segments=json_data["segments"],
            language=info.language,
            language_probability=info.language_probability,
        )

    # ── ffmpeg preprocessing ──────────────────────────────────────────

    @staticmethod
    def _preprocess_audio(input_path: str) -> Path:
        """D-08: Convert input audio to 16 kHz mono WAV via ffmpeg.

        Uses subprocess with an argument list (no shell injection).
        On failure the ffmpeg stderr is captured and surfaced in the
        error so the user gets actionable details (D-19).
        """
        output_dir = Path(tempfile.mkdtemp())
        output_path = output_dir / "audio.wav"

        try:
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-i",
                    input_path,
                    "-vn",  # drop video streams
                    "-ar",
                    "16000",  # 16 kHz sample rate (Whisper native)
                    "-ac",
                    "1",  # mono
                    "-f",
                    "wav",  # WAV output
                    str(output_path),
                ],
                check=True,
                capture_output=True,
            )
        except FileNotFoundError:
            raise TranscriptionError(
                "ffmpeg not found on system PATH — install ffmpeg to continue",
                detail="Required for audio format normalisation (D-08)",
            ) from None
        except subprocess.CalledProcessError as exc:
            stderr_text = (
                exc.stderr.decode("utf-8", errors="replace") if exc.stderr else "(no stderr)"
            )
            raise TranscriptionError(
                "ffmpeg audio preprocessing failed — the file may be "
                "corrupt or in an unsupported format",
                detail=stderr_text.strip(),
            ) from exc

        return output_path


# ── helpers ───────────────────────────────────────────────────────────


def _cleanup_temp_dir(path: Path) -> None:
    """Remove a temp directory created by _preprocess_audio, if it exists."""
    if path.exists() and path.parent.exists():
        try:
            shutil.rmtree(path.parent)
        except OSError:
            logger.debug("Could not clean up temp dir %s", path.parent)
