"""Single source of truth for all v2t2 configuration.

All settings are sourced from environment variables prefixed with V2T2_,
with sensible defaults. Import get_settings() from here — no scattered
os.getenv() calls elsewhere.

Per D-03 (pydantic-settings) and D-04 (single config module).
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings with env var override support.

    Environment variables use the V2T2_ prefix (e.g. V2T2_PORT=9999).
    A .env file in the working directory is also loaded automatically.
    """

    model_config = SettingsConfigDict(env_prefix="V2T2_", env_file=".env")

    # Server
    host: str = "0.0.0.0"
    port: int = 8000

    # Transcription
    model_size: str = "large-v3"
    device: str = "cpu"
    compute_type: str = "int8"
    max_concurrency: int = 1

    # File handling
    jobs_dir: str = "./jobs"
    max_upload_size_mb: int = 500
    keep_uploaded_files: bool = False

    # Logging
    log_level: str = "INFO"
    log_file: str = "v2t2.log"
    log_max_bytes: int = 10_485_760  # 10 MB
    log_backup_count: int = 5


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance.

    Cached because Settings reads from env/.env on construction
    but does not change during the server's lifetime.
    """
    return Settings()
