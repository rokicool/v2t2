"""JSON result endpoint integration tests.

Tests GET /jobs/{id}/result?format=json returns valid structured data
with segments, timestamps, and language metadata per D-30/D-39.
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


def test_json_result_segments(test_app):
    """Submit audio → get JSON result → verify structure has expected keys."""
    wav_bytes = _generate_silent_wav(duration_sec=1.0)
    files = {"file": ("test.wav", wav_bytes, "audio/wav")}
    post_resp = test_app.post("/jobs/", files=files)
    assert post_resp.status_code == 202
    job_id = post_resp.json()["job_id"]

    job_data = _wait_for_completion(test_app, job_id)
    assert job_data, f"Job {job_id} did not complete"

    result_resp = test_app.get(f"/jobs/{job_id}/result",
                               params={"format": "json"})
    assert result_resp.status_code == 200, (
        f"Expected 200, got {result_resp.status_code}: {result_resp.text}"
    )
    assert result_resp.headers.get("content-type", "").startswith(
        "application/json"
    )

    body = result_resp.json()
    # Verify all expected top-level keys
    for key in ("job_id", "text", "language", "language_probability",
                "segments"):
        assert key in body, (
            f"Expected key '{key}' in JSON result, got keys: {list(body.keys())}"
        )

    assert body["job_id"] == job_id
    assert isinstance(body["segments"], list)
    assert isinstance(body["language_probability"], float)


def test_json_result_segment_shape(test_app):
    """Each segment in JSON result has text, start, end, words fields."""
    wav_bytes = _generate_silent_wav(duration_sec=1.0)
    files = {"file": ("test.wav", wav_bytes, "audio/wav")}
    post_resp = test_app.post("/jobs/", files=files)
    assert post_resp.status_code == 202
    job_id = post_resp.json()["job_id"]

    job_data = _wait_for_completion(test_app, job_id)
    assert job_data, f"Job {job_id} did not complete"

    result_resp = test_app.get(f"/jobs/{job_id}/result",
                               params={"format": "json"})
    assert result_resp.status_code == 200

    body = result_resp.json()
    for segment in body["segments"]:
        for seg_key in ("text", "start", "end", "words"):
            assert seg_key in segment, (
                f"Expected '{seg_key}' in segment, got {list(segment.keys())}"
            )
        assert isinstance(segment["text"], str)
        assert isinstance(segment["start"], float)
        assert isinstance(segment["end"], float)
        assert isinstance(segment["words"], list)
        for word in segment["words"]:
            for word_key in ("word", "start", "end", "probability"):
                assert word_key in word, (
                    f"Expected '{word_key}' in word, got {list(word.keys())}"
                )


def test_json_result_text_format_equivalence(test_app):
    """Text from format=text matches text field from format=json."""
    wav_bytes = _generate_silent_wav(duration_sec=1.0)
    files = {"file": ("test.wav", wav_bytes, "audio/wav")}
    post_resp = test_app.post("/jobs/", files=files)
    assert post_resp.status_code == 202
    job_id = post_resp.json()["job_id"]

    job_data = _wait_for_completion(test_app, job_id)
    assert job_data, f"Job {job_id} did not complete"

    text_resp = test_app.get(f"/jobs/{job_id}/result",
                             params={"format": "text"})
    json_resp = test_app.get(f"/jobs/{job_id}/result",
                             params={"format": "json"})
    assert text_resp.status_code == 200
    assert json_resp.status_code == 200

    text_content = text_resp.text
    json_content = json_resp.json()
    assert text_content == json_content["text"], (
        f"Text mismatch: format=text gave '{text_content[:50]}...', "
        f"json.text gave '{json_content['text'][:50]}...'"
    )


def test_unsupported_format_error(test_app):
    """GET /jobs/{id}/result?format=srt on completed job → 400."""
    wav_bytes = _generate_silent_wav(duration_sec=1.0)
    files = {"file": ("test.wav", wav_bytes, "audio/wav")}
    post_resp = test_app.post("/jobs/", files=files)
    assert post_resp.status_code == 202
    job_id = post_resp.json()["job_id"]

    job_data = _wait_for_completion(test_app, job_id)
    assert job_data, f"Job {job_id} did not complete"

    result_resp = test_app.get(f"/jobs/{job_id}/result",
                               params={"format": "srt"})
    assert result_resp.status_code == 400, (
        f"Expected 400, got {result_resp.status_code}: {result_resp.text}"
    )
    body = result_resp.json()
    assert "srt" in body["detail"].lower()
    assert "text" in body["detail"].lower()
    assert "json" in body["detail"].lower()
