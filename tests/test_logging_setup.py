"""A naplózás beállításának tesztjei."""

from __future__ import annotations

import logging

from core.logging_setup import setup_logging


def test_console_only_logging(capsys):
    setup_logging(level="INFO")
    logging.getLogger("teszt").info("konzol uzenet")

    assert "konzol uzenet" in capsys.readouterr().out


def test_file_logging_writes_to_disk(tmp_path):
    log_file = tmp_path / "naplok" / "app.log"
    setup_logging(level="DEBUG", log_file=log_file)
    logging.getLogger("teszt").debug("fajl uzenet")

    assert log_file.exists()
    assert "fajl uzenet" in log_file.read_text(encoding="utf-8")


def test_level_filters_lower_messages(tmp_path):
    log_file = tmp_path / "app.log"
    setup_logging(level="WARNING", log_file=log_file)
    logger = logging.getLogger("teszt")
    logger.info("ez nem latszik")
    logger.warning("ez latszik")

    content = log_file.read_text(encoding="utf-8")
    assert "ez nem latszik" not in content
    assert "ez latszik" in content


def test_repeated_setup_does_not_duplicate_handlers(tmp_path):
    log_file = tmp_path / "app.log"
    setup_logging(level="INFO", log_file=log_file)
    setup_logging(level="INFO", log_file=log_file)
    logging.getLogger("teszt").info("egyszer")

    assert len(logging.getLogger().handlers) == 2  # konzol + fájl
    assert log_file.read_text(encoding="utf-8").count("egyszer") == 1
