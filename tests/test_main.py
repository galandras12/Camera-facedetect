"""A belépési pont (main.py) tesztjei."""

from __future__ import annotations

import textwrap

import main

CONFIG = """
app:
  name: "teszt rendszer"
  log_level: "INFO"
  log_file: "logs/teszt.log"
cameras:
  - name: "bejarat"
    rtsp_url: "rtsp://10.0.0.1:554/stream1"
    username: "admin"
    password: "titkos"
  - name: "udvar"
    enabled: false
    rtsp_url: "rtsp://10.0.0.2:554/stream1"
storage:
  events_dir: "events"
  faces_dir: "faces"
"""


def write_config(tmp_path, content: str = CONFIG):
    path = tmp_path / "config.yaml"
    path.write_text(textwrap.dedent(content), encoding="utf-8")
    return path


def test_main_reports_initialization(tmp_path, capsys):
    exit_code = main.main(["--config", str(write_config(tmp_path)), "--env", str(tmp_path / ".env")])
    output = capsys.readouterr().out

    assert exit_code == 0
    assert "Rendszer inicializálva, 2 kamera konfigurálva" in output
    assert "Ebből engedélyezve: 1" in output


def test_main_creates_storage_directories(tmp_path, capsys):
    main.main(["--config", str(write_config(tmp_path)), "--env", str(tmp_path / ".env")])

    assert (tmp_path / "events").is_dir()
    assert (tmp_path / "faces" / "known").is_dir()
    assert (tmp_path / "faces" / "unknown").is_dir()


def test_main_writes_log_file(tmp_path, capsys):
    main.main(["--config", str(write_config(tmp_path)), "--env", str(tmp_path / ".env")])

    log_file = tmp_path / "logs" / "teszt.log"
    assert "Rendszer inicializálva" in log_file.read_text(encoding="utf-8")


def test_main_never_logs_passwords(tmp_path, capsys):
    main.main(["--config", str(write_config(tmp_path)), "--env", str(tmp_path / ".env")])

    assert "titkos" not in capsys.readouterr().out


def test_log_level_override(tmp_path, capsys):
    args = ["--config", str(write_config(tmp_path)), "--env", str(tmp_path / ".env")]
    main.main(args + ["--log-level", "WARNING"])
    output = capsys.readouterr().out

    assert "Rendszer inicializálva" not in output  # INFO szint elnyomva


def test_missing_config_returns_error_code(tmp_path, capsys):
    exit_code = main.main(["--config", str(tmp_path / "nincs.yaml"), "--env", str(tmp_path / ".env")])

    assert exit_code == 2
    assert "Konfigurációs hiba" in capsys.readouterr().err
