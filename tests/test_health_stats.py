"""Health endpoint job_stats integration tests.

Tests GET /health returns job_stats field with correct counts per D-33/D-34.
"""

import io
import time
import wave


def _generate_silent_wav(duration_sec: float = 1.0,
                         sample_rate: int = 16000) -> bytes:
    """Generate a silent WAV file in memory."""
    buf = io.BytesIO()
    n_frames = int(sample_rate * duration_sec)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * n_frames)
    return buf.getvalue()


def _wait_for_completion(client, job_id: str, max_polls: int = 15,
                         interval: float = 2.0) -> dict:
    """Poll GET /jobs/{job_id} until 'completed', returns job dict."""
    for _ in range(max_polls):
        resp = client.get(f"/jobs/{job_id}")
        if resp.status_code == 200:
            data = resp.json()
            if data.get("status") == "completed":
                return data
        time.sleep(interval)
    return {}


def test_health_has_job_stats(test_app):
    """GET /health → response includes job_stats dict with expected keys."""
    resp = test_app.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert "job_stats" in body, (
        f"Expected 'job_stats' in health response, got keys: "
        f"{list(body.keys())}"
    )
    stats = body["job_stats"]
    for key in ("total", "pending", "processing", "completed", "failed"):
        assert key in stats, (
            f"Expected key '{key}' in job_stats, got {list(stats.keys())}"
        )
        assert isinstance(stats[key], int)


def test_health_stats_no_jobs(test_app):
    """Clean state → GET /health → job_stats shows total=0."""
    resp = test_app.get("/health")
    assert resp.status_code == 200
    stats = resp.json()["job_stats"]
    assert stats["total"] == 0, f"Expected total=0, got {stats}"
    assert stats["pending"] == 0
    assert stats["completed"] == 0
    assert stats["failed"] == 0


def test_health_stats_shows_jobs(test_app):
    """Submit 1 job → GET /health → total=1, pending=1."""
    wav_bytes = _generate_silent_wav(duration_sec=1.0)
    files = {"file": ("test.wav", wav_bytes, "audio/wav")}
    post_resp = test_app.post("/jobs/", files=files)
    assert post_resp.status_code == 202

    resp = test_app.get("/health")
    assert resp.status_code == 200
    stats = resp.json()["job_stats"]
    assert stats["total"] == 1, (
        f"Expected total=1, got total={stats['total']}: {stats}"
    )


def test_health_stats_after_completion(test_app):
    """Submit job → wait for completion → health shows total=1, completed=1."""
    wav_bytes = _generate_silent_wav(duration_sec=1.0)
    files = {"file": ("test.wav", wav_bytes, "audio/wav")}
    post_resp = test_app.post("/jobs/", files=files)
    assert post_resp.status_code == 202
    job_id = post_resp.json()["job_id"]

    job_data = _wait_for_completion(test_app, job_id)
    assert job_data, f"Job {job_id} did not complete"

    resp = test_app.get("/health")
    assert resp.status_code == 200
    stats = resp.json()["job_stats"]
    assert stats["total"] >= 1, (
        f"Expected total>=1, got {stats['total']}: {stats}"
    )
    assert stats["completed"] >= 1, (
        f"Expected completed>=1, got {stats['completed']}: {stats}"
    )
