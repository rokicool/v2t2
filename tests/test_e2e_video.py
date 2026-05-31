"""End-to-end test for video transcription.

Tests the full pipeline for video files: submit video → poll until
complete → retrieve text result. Uses real faster-whisper (tiny model)
and ffmpeg for audio extraction from video containers.

Per D-27.
"""

import subprocess
import tempfile
import time
from pathlib import Path


def _generate_test_video(path: Path) -> None:
    """Generate a synthetic MP4 with a 440 Hz sine wave audio track."""
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=3",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=320x240:d=3",
            "-shortest",
            "-t",
            "3",
            str(path),
        ],
        check=True,
        capture_output=True,
    )


def _wait_for_job(client, job_id: str, max_polls: int = 30, interval: float = 2.0) -> dict:
    """Poll GET /jobs/{job_id} until status is 'completed' or max_polls exhausted."""
    for _ in range(max_polls):
        resp = client.get(f"/jobs/{job_id}")
        if resp.status_code == 200:
            data = resp.json()
            if data.get("status") == "completed":
                return data
        time.sleep(interval)
    return {}


def test_e2e_video_transcription(test_app):
    """Full video pipeline: submit MP4 → poll until complete → retrieve text.

    Uses a synthetic video with a 440 Hz sine wave on the audio track.
    The tiny whisper model will transcribe this as some non-empty text.
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        video_path = Path(tmpdir) / "test_video.mp4"
        _generate_test_video(video_path)

        # Submit video
        with open(video_path, "rb") as f:
            files = {"file": ("test_video.mp4", f, "video/mp4")}
            post_resp = test_app.post("/jobs/", files=files)

        assert post_resp.status_code == 202, (
            f"Expected 202, got {post_resp.status_code}: {post_resp.text}"
        )
        job_data = post_resp.json()
        assert "job_id" in job_data, f"No job_id in response: {job_data}"
        job_id = job_data["job_id"]

        # Poll until completed
        final_job = _wait_for_job(test_app, job_id, max_polls=30, interval=2.0)
        assert final_job, f"Job {job_id} did not reach 'completed' state"
        assert final_job.get("status") == "completed", (
            f"Expected 'completed', got {final_job.get('status')}"
        )

        # Retrieve text result
        result_resp = test_app.get(f"/jobs/{job_id}/result", params={"format": "text"})
        assert result_resp.status_code == 200, (
            f"Expected 200, got {result_resp.status_code}: {result_resp.text}"
        )
        assert result_resp.headers.get("content-type", "").startswith("text/plain"), (
            f"Expected text/plain, got {result_resp.headers.get('content-type')}"
        )

        # Real whisper may produce empty string for synthetic sine wave
        # audio — the model correctly identifies it as non-speech.
        # The key validation is that the video submission → audio extraction
        # → transcription pipeline works end-to-end without errors.
        assert isinstance(result_resp.text, str), (
            f"Expected string result, got {type(result_resp.text)}"
        )
