"""Transcription worker.

Runs transcription in a synchronous thread via asyncio.to_thread() (D-09).
Plan 02: Stub that returns a placeholder string with simulated delay.
Plan 03: Real worker with ffmpeg preprocessing + faster-whisper inference.
"""

import time

from v2t2.transcription.engine import TranscriptionEngine


class TranscriptionWorker:
    """Wraps the transcription engine for thread-safe execution.

    In Plan 02, transcribe_and_format() returns a placeholder after a
    short simulated delay. Plan 03 replaces this with real ffmpeg and
    faster-whisper inference per D-08/D-09/D-11/D-26.
    """

    def __init__(self, engine: TranscriptionEngine) -> None:
        self.engine = engine

    def transcribe_and_format(self, audio_path: str) -> str:
        """Run transcription and format the result as plain text.

        Called via asyncio.to_thread() from the JobManager worker loop.

        Plan 02: Returns placeholder with simulated work delay.
        Plan 03: Runs ffmpeg preprocessing + faster-whisper inference.
        """
        time.sleep(0.5)  # Simulate transcription work
        return "Transcription placeholder — real worker in Plan 03"
