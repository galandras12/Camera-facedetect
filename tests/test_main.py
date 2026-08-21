"""A belépési pont (main.py) tesztjei."""

from __future__ import annotations

import textwrap

import pytest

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
capture:
  open_timeout_seconds: 1
  read_timeout_seconds: 1
  reconnect_delay_seconds: 1
storage:
  events_dir: "events"
  faces_dir: "faces"
"""


def write_config(tmp_path, content: str = CONFIG):
    path = tmp_path / "config.yaml"
    path.write_text(textwrap.dedent(content), encoding="utf-8")
    return path


def run_main(tmp_path, *extra: str, content: str = CONFIG) -> int:
    args = ["--config", str(write_config(tmp_path, content)), "--env", str(tmp_path / ".env")]
    return main.main(args + list(extra))


def test_check_reports_initialization(tmp_path, capsys):
    exit_code = run_main(tmp_path, "--check")
    output = capsys.readouterr().out

    assert exit_code == 0
    assert "Rendszer inicializálva, 2 kamera konfigurálva" in output
    assert "Ebből engedélyezve: 1" in output


def test_check_creates_storage_directories(tmp_path, capsys):
    run_main(tmp_path, "--check")

    assert (tmp_path / "events").is_dir()
    assert (tmp_path / "faces" / "known").is_dir()
    assert (tmp_path / "faces" / "unknown").is_dir()


def test_check_writes_log_file(tmp_path, capsys):
    run_main(tmp_path, "--check")

    log_file = tmp_path / "logs" / "teszt.log"
    assert "Rendszer inicializálva" in log_file.read_text(encoding="utf-8")


def test_passwords_are_never_logged(tmp_path, capsys):
    run_main(tmp_path, "--check")

    assert "titkos" not in capsys.readouterr().out


def test_log_level_override(tmp_path, capsys):
    run_main(tmp_path, "--check", "--log-level", "WARNING")

    assert "Rendszer inicializálva" not in capsys.readouterr().out


def test_missing_config_returns_error_code(tmp_path, capsys):
    exit_code = main.main(["--config", str(tmp_path / "nincs.yaml"), "--env", str(tmp_path / ".env")])

    assert exit_code == 2
    assert "Konfigurációs hiba" in capsys.readouterr().err


def test_no_enabled_camera_is_reported(tmp_path, capsys):
    content = CONFIG.replace(
        '  - name: "bejarat"\n', '  - name: "bejarat"\n    enabled: false\n'
    )
    exit_code = run_main(tmp_path, "--check-cameras", content=content)

    assert exit_code == 1
    assert "Nincs engedélyezett kamera" in capsys.readouterr().out


@pytest.mark.skipif(pytest.importorskip("cv2") is None, reason="az OpenCV szükséges")
def test_check_cameras_fails_on_unreachable_cameras(tmp_path, capsys):
    """Elérhetetlen kamerák: hibakód és beszédes üzenet, nem összeomlás."""
    content = CONFIG.replace("rtsp://10.0.0.1:554/stream1", "rtsp://127.0.0.1:1/stream1")
    content = content.replace('    enabled: false\n', "")
    exit_code = run_main(tmp_path, "--check-cameras", content=content)
    output = capsys.readouterr().out

    assert exit_code == 1
    assert "SIKERTELEN" in output
    assert "Ellenőrizd" in output
    assert "Kamera teszt: 0/2 sikeres." in output
