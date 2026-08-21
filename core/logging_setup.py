"""Egységes naplózás: konzolra és forgatott naplófájlba, szintekkel."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)-22s | %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def setup_logging(
    level: str = "INFO",
    log_file: Path | None = None,
    max_bytes: int = 5_000_000,
    backup_count: int = 3,
) -> logging.Logger:
    """Beállítja a gyökér loggert.

    :param level: DEBUG / INFO / WARNING / ERROR / CRITICAL
    :param log_file: naplófájl útvonala (``None`` = csak konzol)
    :param max_bytes: naplófájl mérethatára, felette forgatás
    :param backup_count: megőrzött korábbi naplófájlok száma
    :returns: a beállított gyökér logger
    """
    formatter = logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT)
    resolved_level = getattr(logging, level.upper(), logging.INFO)

    handlers: list[logging.Handler] = []
    console = logging.StreamHandler(stream=sys.stdout)
    console.setFormatter(formatter)
    handlers.append(console)

    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            log_file, maxBytes=max_bytes, backupCount=backup_count, encoding="utf-8"
        )
        file_handler.setFormatter(formatter)
        handlers.append(file_handler)

    root = logging.getLogger()
    for existing in list(root.handlers):
        root.removeHandler(existing)
        existing.close()
    for handler in handlers:
        root.addHandler(handler)
    root.setLevel(resolved_level)
    return root


def get_logger(name: str) -> logging.Logger:
    """Modul szintű logger kérése (a beállítást a ``setup_logging`` végzi)."""
    return logging.getLogger(name)
