"""Transcription result formatters.

Converts raw transcription segments into output formats.
Supports plain text and structured JSON with segments and timestamps.
"""

from __future__ import annotations

from typing import Any


def format_text(segments: list[Any]) -> str:
    """Join segment text into a single plain-text string.

    Each segment is expected to have a .text attribute.
    """
    return " ".join(segment.text.strip() for segment in segments if segment.text)


def format_json(segments: list[Any], info: Any, job_id: str = "") -> dict[str, Any]:
    """Build a structured JSON result with segments and word-level timestamps (D-30).

    Returns a dict with keys: job_id, text, language, language_probability, segments.
    Each segment contains text, start, end, and words (with word-level timestamps
    when word_timestamps=True was used during transcription).
    """
    return {
        "job_id": job_id,
        "text": format_text(segments),
        "language": info.language,
        "language_probability": round(info.language_probability, 4),
        "segments": [
            {
                "text": seg.text.strip(),
                "start": round(seg.start, 3),
                "end": round(seg.end, 3),
                "words": [
                    {
                        "word": w.word,
                        "start": round(w.start, 3),
                        "end": round(w.end, 3),
                        "probability": round(w.probability, 4),
                    }
                    for w in (seg.words or [])
                ],
            }
            for seg in segments
            if seg.text and seg.text.strip()
        ],
    }
