"""Transcription engine interface and stub implementation.

Plan 02: Stub that returns placeholder segments.
Plan 03: Real faster-whisper integration replaces this module.
"""

from typing import Any


class SegmentStub:
    """Stub segment object with .text attribute for format_text()."""

    def __init__(self, text: str) -> None:
        self.text = text


class InfoStub:
    """Stub info object matching faster-whisper's transcription info shape."""

    language: str = "en"
    language_probability: float = 1.0


class TranscriptionEngine:
    """Transcription engine wrapper.

    Plan 02: Stub with placeholder output.
    Plan 03: Wraps faster_whisper.WhisperModel for real transcription.
    """

    def __init__(self, model: Any) -> None:
        """Store model reference (unused in stub phase).

        In Plan 03, model will be a faster_whisper.WhisperModel instance.
        """
        self.model = model

    def transcribe(self, audio_path: str) -> tuple[list[SegmentStub], InfoStub]:
        """Transcribe audio at the given path.

        Plan 02: Returns a single placeholder segment.
        Plan 03: Runs faster-whisper inference and returns real segments.
        """
        return ([SegmentStub(text="placeholder")], InfoStub())
