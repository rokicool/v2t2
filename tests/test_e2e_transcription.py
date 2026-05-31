"""End-to-end test for the transcription happy path.

Tests the full pipeline: submit audio → poll until complete → retrieve
text result and JSON result. Uses real faster-whisper (tiny model) for
actual transcription verification.
"""

import io
import time
import wave


def generate_silent_wav(duration_sec: float = 1.0,
                        sample_rate: int = 16000) -> bytes:
    """Generate a silent WAV file in memory.

    Creates a 16kHz mono 16-bit WAV file with the specified duration.
    Returns the raw bytes for attachment to a multipart upload.
    """
    buf = io.BytesIO()
    n_frames = int(sample_rate * duration_sec)
    n_channels = 1
    sample_width = 2  # 16-bit

    with wave.open(buf, "wb") as wf:
        wf.setnchannels(n_channels)
        wf.setsampwidth(sample_width)
        wf.setframerate(sample_rate)
        # Write silence (zero samples)
        wf.writeframes(b"\x00\x00" * n_frames)

    return buf.getvalue()


def wait_for_job(client, job_id: str, max_polls: int = 15,
                 interval: float = 2.0) -> dict:
    """Poll GET /jobs/{job_id} until status is 'completed' or max_polls exhausted.

    Returns the final job status dict.
    """
    for _ in range(max_polls):
        resp = client.get(f"/jobs/{job_id}")
        if resp.status_code == 200:
            data = resp.json()
            if data.get("status") == "completed":
                return data
        time.sleep(interval)
    return {}


def test_transcription_happy_path(test_app):
    """Full happy path: submit audio → poll until complete → retrieve text + JSON result.

    Plan 03: Runs with real faster-whisper (tiny model). Silent audio
    may produce empty or near-empty text — that's expected.

    Steps:
        1. POST /jobs with a small WAV file → expect 202 + job_id
        2. Poll GET /jobs/{job_id} until status == "completed"
        3. GET /jobs/{job_id}/result?format=text → expect 200 + text/plain
        4. GET /jobs/{job_id}/result?format=json → expect 200 + application/json
        5. GET /health → expect job_stats present
    """
    # 1. Generate a silent WAV file in memory
    wav_bytes = generate_silent_wav(duration_sec=1.0)

    # 2. Submit the job
    files = {"file": ("test.wav", wav_bytes, "audio/wav")}
    post_resp = test_app.post("/jobs/", files=files)

    # Assert HTTP 202 and job_id present
    assert post_resp.status_code == 202, (
        f"Expected 202, got {post_resp.status_code}: {post_resp.text}"
    )
    job_data = post_resp.json()
    assert "job_id" in job_data, f"No job_id in response: {job_data}"
    job_id = job_data["job_id"]

    # 3. Poll until completed
    final_job = wait_for_job(test_app, job_id, max_polls=15, interval=2.0)
    assert final_job, f"Job {job_id} did not reach 'completed' state"
    assert final_job.get("status") == "completed", (
        f"Expected 'completed', got {final_job.get('status')}"
    )

    # 4. Retrieve the text result
    result_resp = test_app.get(f"/jobs/{job_id}/result", params={"format": "text"})
    assert result_resp.status_code == 200, (
        f"Expected 200, got {result_resp.status_code}: {result_resp.text}"
    )
    assert result_resp.headers.get("content-type", "").startswith("text/plain"), (
        f"Expected text/plain, got {result_resp.headers.get('content-type')}"
    )
    assert isinstance(result_resp.text, str), (
        f"Expected string result, got {type(result_resp.text)}"
    )

    # 5. Retrieve JSON result — verify structure
    json_resp = test_app.get(f"/jobs/{job_id}/result",
                             params={"format": "json"})
    assert json_resp.status_code == 200, (
        f"Expected 200, got {json_resp.status_code}: {json_resp.text}"
    )
    json_body = json_resp.json()
    assert json_body["job_id"] == job_id
    assert "text" in json_body
    assert "segments" in json_body
    assert "language" in json_body
    assert "language_probability" in json_body

    # 6. Health endpoint includes job_stats
    health_resp = test_app.get("/health")
    assert health_resp.status_code == 200
    health_body = health_resp.json()
    assert "job_stats" in health_body
    assert isinstance(health_body["job_stats"], dict)
