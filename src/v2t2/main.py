"""CLI entry point for the v2t2 async transcription server.

Usage: v2t2 serve [--host 0.0.0.0] [--port 8000] [--model large-v3]
                  [--concurrency 1] [--log-level info]

Per D-12: Typer command with flags for host, port, model, concurrency, log level.
"""

import os

import typer
import uvicorn

from v2t2 import __version__

cli = typer.Typer()


@cli.command()
def serve(
    host: str = typer.Option("0.0.0.0", help="Bind address"),
    port: int = typer.Option(8000, help="Bind port"),
    model: str = typer.Option(
        "large-v3",
        help="Whisper model size (tiny, base, small, medium, large-v3, turbo)",
    ),
    concurrency: int = typer.Option(1, help="Max concurrent transcriptions"),
    log_level: str = typer.Option("info", help="Log level (debug, info, warning, error)"),
) -> None:
    """Start the v2t2 async transcription server."""
    # Push CLI flags into environment so Settings can pick them up
    os.environ["V2T2_HOST"] = host
    os.environ["V2T2_PORT"] = str(port)
    os.environ["V2T2_MODEL_SIZE"] = model
    os.environ["V2T2_MAX_CONCURRENCY"] = str(concurrency)
    os.environ["V2T2_LOG_LEVEL"] = log_level

    # Import after env vars are set (Settings reads them on construction)
    from v2t2.app import create_app
    from v2t2.config import get_settings

    settings = get_settings()
    app = create_app(settings)

    # Startup banner (before uvicorn takes over stdout)
    print(f"v2t2 {__version__} starting on http://{host}:{port}")
    print(f"Model: {model} | Device: {settings.device} | Compute: {settings.compute_type}")
    print(f"Concurrency: {concurrency} | Log level: {log_level}")
    print(f"Health check: http://{host}:{port}/health")

    uvicorn.run(app, host=host, port=port, log_config=None)


if __name__ == "__main__":
    cli()
