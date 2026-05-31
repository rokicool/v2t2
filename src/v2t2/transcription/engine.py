"""Transcription engine — faster-whisper wrapper.

Plan 02: Stub with no real transcription output.
Plan 03: Real faster_whisper.WhisperModel integration.

D-11: The transcribe() method always materialises the lazy segment
generator with list() before returning.
"""

from typing import Any

from faster_whisper import WhisperModel  # type: ignore[import-untyped]

from v2t2.transcription.errors import TranscriptionError


class TranscriptionEngine:
    """Wraps a faster_whisper.WhisperModel for synchronous transcription.

    The model is a heavy singleton loaded once in the FastAPI lifespan
    (D-22).  This wrapper keeps the transcribe() call simple so the
    worker thread can focus on preprocessing and formatting.
    """

    def __init__(self, model: WhisperModel) -> None:
        """Store a pre-loaded WhisperModel instance."""
        self.model = model

    def transcribe(self, audio_path: str) -> tuple[list[Any], Any]:
        """Run faster-whisper inference on the preprocessed audio file.

        Word-level timestamps (D-37) are enabled via word_timestamps=True.
        The performance overhead is negligible — it reuses already-computed
        cross-attention weights.

        Returns:
            (segments_list, info)
              * segments_list is a fully-materialised list of segment
                objects (each has .text, .start, .end, .words attributes).
              * info carries .language and .language_probability.

        Raises:
            TranscriptionError: if the model inference fails.
        """
        try:
            segments, info = self.model.transcribe(
                audio_path, beam_size=5, word_timestamps=True
            )
        except Exception as exc:
            raise TranscriptionError(
                "Whisper model inference failed",
                detail=str(exc),
            ) from exc

        # D-11: materialise the lazy generator *immediately* to avoid
        # leaking it across function boundaries where it could silently
        # truncate result text.
        return (list(segments), info)
