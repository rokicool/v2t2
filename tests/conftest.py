"""Shared fixtures for v2t2 tests.

Provides a test FastAPI app configured with a temporary jobs directory.
"""

import os
import tempfile
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def test_app() -> Generator[TestClient, None, None]:
    """Return a TestClient against a v2t2 app.

    Uses a temporary directory for jobs_dir via env override.
    The app uses in-memory JobStore and stub TranscriptionEngine
    so no model download is needed.

    TestClient is used as a context manager to trigger FastAPI lifespan
    events (startup creates JobManager on app.state, shutdown cleans up).
    """
    with tempfile.TemporaryDirectory() as jobs_dir:
        os.environ["V2T2_JOBS_DIR"] = jobs_dir

        from v2t2.app import create_app
        from v2t2.config import Settings

        settings = Settings()
        app = create_app(settings)
        with TestClient(app) as client:
            yield client
