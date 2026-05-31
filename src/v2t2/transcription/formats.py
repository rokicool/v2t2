"""Transcription result formatters.

Converts raw transcription segments into output formats.
Plan 02 only supports plain text; Plan 04 adds JSON with segments.
"""


from typing import Any


def format_text(segments: list[Any]) -> str:
    """Join segment text into a single plain-text string.

    Each segment is expected to have a .text attribute.
    This is the real formatter — Plan 03 won't change it.
    """
    return " ".join(segment.text.strip() for segment in segments if segment.text)
