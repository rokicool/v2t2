"""Shared fixtures for v2t2 tests.

Provides a test FastAPI app that avoids model downloading by patching
the WhisperModel with a stub during lifespan startup.
"""

import os
import tempfile
from collections.abc import Generator
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient


class StubWhisperModel:
    """A stub WhisperModel that doesn't download anything."""

    def __init__(self, *args, **kwargs):
        self.size = kwargs.get("size", args[0] if args else "stub")

    def transcribe(self, *args, **kwargs):
        return ([], type("Info", (), {"language": "en"})())


@pytest.fixture
def test_app() -> Generator[TestClient, None, None]:
    """Return a TestClient against a v2t2 app with stubbed WhisperModel.

    Uses a temporary directory for jobs_dir and patches the WhisperModel
    class so the lifespan doesn't attempt to download models.
    """
    # Override jobs_dir to use a temp directory
    with tempfile.TemporaryDirectory() as jobs_dir:
        os.environ["V2T2_JOBS_DIR"] = jobs_dir

        # Patch WhisperModel to avoid model download
        with patch("v2t2.app.WhisperModel", StubWhisperModel):
            from v2t2.app import create_app
            from v2t2.config import Settings

            settings = Settings()
            app = create_app(settings)
            client = TestClient(app)
            yield client
