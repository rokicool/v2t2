"""Dual-output structured logging via structlog + stdlib logging.

Configures two outputs:
  - Console: colored output via Rich's ConsoleRenderer (INFO level)
  - File:   plain JSON via JSONRenderer (DEBUG level, rotating)

The rotation uses RotatingFileHandler (not WatchedFileHandler) for
macOS compatibility (RESEARCH.md assumption A4).

Usage: call setup_logging(settings) once at server startup, before
       any loggers are created. All subsequent structlog.get_logger()
       calls automatically use this configuration.

Per D-20 (structlog dual output) and D-21 (log rotation).
"""

import logging.config
import os

import structlog

from v2t2.config import Settings


def setup_logging(settings: Settings) -> None:
    """Configure structlog with dual output via logging.config.dictConfig.

    Must be called exactly once, before any loggers are created.
    The filename is resolved from settings.log_file using os.fspath
    for Path resolution.
    """
    log_file = os.fspath(settings.log_file)

    timestamper = structlog.processors.TimeStamper(fmt="iso")

    pre_chain = [
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        timestamper,
    ]

    logging.config.dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {
                "colored": {
                    "()": structlog.stdlib.ProcessorFormatter,
                    "processors": [
                        structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                        structlog.dev.ConsoleRenderer(colors=True),
                    ],
                    "foreign_pre_chain": pre_chain,
                },
                "plain": {
                    "()": structlog.stdlib.ProcessorFormatter,
                    "processors": [
                        structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                        structlog.processors.JSONRenderer(),
                    ],
                    "foreign_pre_chain": pre_chain,
                },
            },
            "handlers": {
                "console": {
                    "level": settings.log_level.upper(),
                    "class": "logging.StreamHandler",
                    "formatter": "colored",
                },
                "file": {
                    "level": "DEBUG",
                    "class": "logging.handlers.RotatingFileHandler",
                    "filename": log_file,
                    "maxBytes": settings.log_max_bytes,
                    "backupCount": settings.log_backup_count,
                    "formatter": "plain",
                },
            },
            "loggers": {
                "": {
                    "handlers": ["console", "file"],
                    "level": "DEBUG",
                    "propagate": True,
                },
            },
        }
    )

    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            structlog.stdlib.add_log_level,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.PositionalArgumentsFormatter(),
            timestamper,
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.UnicodeDecoder(),
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )
