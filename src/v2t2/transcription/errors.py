"""Transcription-specific error types.

Used by both engine.py and worker.py to signal failures during
transcription that should be surfaced to the user per D-19.
"""


class TranscriptionError(Exception):
    """Raised when transcription processing fails.

    Captures enough context (model, compute_type, ffmpeg stderr) so the
    error message stored on the job record is actionable per D-19.
    """

    def __init__(self, message: str, *, detail: str | None = None) -> None:
        full = message if detail is None else f"{message}: {detail}"
        super().__init__(full)
        self.detail = detail
