"""Video submission integration tests.

Tests POST /jobs accepts video file formats (MP4, MKV, MOV, AVI)
and rejects unknown formats with 422.

Per D-27.
"""

import subprocess
import tempfile
from pathlib import Path


def _make_test_video(ext: str) -> Path:
    """Generate a 1-second silent synthetic video file via ffmpeg."""
    path = Path(tempfile.mktemp(suffix=f".{ext}"))
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono",
            "-f", "lavfi", "-i", "color=c=black:s=320x240:d=1",
            "-shortest", "-t", "1",
            str(path),
        ],
        check=True,
        capture_output=True,
    )
    return path


def test_submit_video_mp4(test_app):
    """Submit a valid MP4 video → 202 with job_id."""
    video_path = _make_test_video("mp4")
    try:
        with open(video_path, "rb") as f:
            files = {"file": (f"test.{video_path.suffix}", f, "video/mp4")}
            resp = test_app.post("/jobs/", files=files)
        assert resp.status_code == 202, (
            f"Expected 202 for MP4, got {resp.status_code}: {resp.text}"
        )
        assert "job_id" in resp.json()
    finally:
        video_path.unlink(missing_ok=True)


def test_submit_video_mkv(test_app):
    """Submit a valid MKV video → 202 with job_id."""
    video_path = _make_test_video("mkv")
    try:
        with open(video_path, "rb") as f:
            files = {"file": (f"test.{video_path.suffix}", f, "video/x-matroska")}
            resp = test_app.post("/jobs/", files=files)
        assert resp.status_code == 202, (
            f"Expected 202 for MKV, got {resp.status_code}: {resp.text}"
        )
        assert "job_id" in resp.json()
    finally:
        video_path.unlink(missing_ok=True)


def test_submit_video_mov(test_app):
    """Submit a valid MOV video → 202 with job_id."""
    video_path = _make_test_video("mov")
    try:
        with open(video_path, "rb") as f:
            files = {"file": (f"test.{video_path.suffix}", f, "video/quicktime")}
            resp = test_app.post("/jobs/", files=files)
        assert resp.status_code == 202, (
            f"Expected 202 for MOV, got {resp.status_code}: {resp.text}"
        )
        assert "job_id" in resp.json()
    finally:
        video_path.unlink(missing_ok=True)


def test_submit_video_avi(test_app):
    """Submit a valid AVI video → 202 with job_id."""
    video_path = _make_test_video("avi")
    try:
        with open(video_path, "rb") as f:
            files = {"file": (f"test.{video_path.suffix}", f, "video/x-msvideo")}
            resp = test_app.post("/jobs/", files=files)
        assert resp.status_code == 202, (
            f"Expected 202 for AVI, got {resp.status_code}: {resp.text}"
        )
        assert "job_id" in resp.json()
    finally:
        video_path.unlink(missing_ok=True)


def test_unsupported_video_format(test_app):
    """Submit .3gp (not in accepted list) → 422."""
    files = {"file": ("test.3gp", b"fake-video-data", "video/3gpp")}
    resp = test_app.post("/jobs/", files=files)
    assert resp.status_code == 422, (
        f"Expected 422 for .3gp, got {resp.status_code}: {resp.text}"
    )
    body = resp.json()
    assert "media" in body["detail"].lower(), (
        f"Expected 'media' in error detail, got: {body['detail']}"
    )
    assert ".3gp" in body["detail"]


def test_wav_still_accepted(test_app):
    """Regression: Phase 1 audio format .wav still returns 202."""
    import io
    import wave

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * 8000)
    wav_bytes = buf.getvalue()

    files = {"file": ("test.wav", wav_bytes, "audio/wav")}
    resp = test_app.post("/jobs/", files=files)
    assert resp.status_code == 202, (
        f"Expected 202 for WAV, got {resp.status_code}: {resp.text}"
    )
    assert "job_id" in resp.json()
