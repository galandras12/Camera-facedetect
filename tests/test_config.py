"""A konfiguráció betöltésének tesztjei."""

from __future__ import annotations

import textwrap

import pytest

from core.config import CameraConfig, ConfigError, load_config

BASE_CONFIG = """
app:
  name: "teszt"
  log_level: "DEBUG"
capture:
  target_fps: 5
  rtsp_transport: "tcp"
paths:
  faces_dir: "faces"
cameras:
  - name: "bejarat"
    host: "192.168.0.101"
    username: "${TEST_CAM_USER}"
    password: "${TEST_CAM_PASS}"
  - name: "hatso"
    enabled: false
    host: "192.168.0.102"
"""


def write_config(tmp_path, content: str):
    path = tmp_path / "config.yaml"
    path.write_text(textwrap.dedent(content), encoding="utf-8")
    return path


def test_loads_cameras_and_expands_env(tmp_path, monkeypatch):
    monkeypatch.setenv("TEST_CAM_USER", "admin")
    monkeypatch.setenv("TEST_CAM_PASS", "titkos")
    config = load_config(write_config(tmp_path, BASE_CONFIG), env_path=None)

    assert config.name == "teszt"
    assert config.log_level == "DEBUG"
    assert config.capture.target_fps == 5
    assert [camera.name for camera in config.cameras] == ["bejarat", "hatso"]
    assert [camera.name for camera in config.enabled_cameras()] == ["bejarat"]
    assert config.get_camera("bejarat").username == "admin"
    # A relatív útvonalak a config fájl mappájához képest oldódnak fel.
    assert config.paths.faces_dir == tmp_path / "faces"


def test_missing_env_variable_is_reported(tmp_path, monkeypatch):
    monkeypatch.delenv("TEST_CAM_USER", raising=False)
    monkeypatch.setenv("TEST_CAM_PASS", "titkos")
    with pytest.raises(ConfigError, match="TEST_CAM_USER"):
        load_config(write_config(tmp_path, BASE_CONFIG), env_path=None)


def test_env_default_is_used(tmp_path, monkeypatch):
    monkeypatch.delenv("TEST_CAM_HOST", raising=False)
    config = load_config(
        write_config(
            tmp_path,
            """
            app: {}
            cameras:
              - name: "kamera"
                host: "${TEST_CAM_HOST:-10.0.0.5}"
            """,
        ),
        env_path=None,
    )
    assert config.get_camera("kamera").host == "10.0.0.5"


def test_duplicate_camera_names_rejected(tmp_path):
    with pytest.raises(ConfigError, match="Duplikált"):
        load_config(
            write_config(
                tmp_path,
                """
                cameras:
                  - name: "a"
                    host: "1.2.3.4"
                  - name: "a"
                    host: "1.2.3.5"
                """,
            ),
            env_path=None,
        )


def test_empty_camera_list_rejected(tmp_path):
    with pytest.raises(ConfigError, match="cameras"):
        load_config(write_config(tmp_path, "app: {}\ncameras: []\n"), env_path=None)


def test_invalid_transport_rejected(tmp_path):
    with pytest.raises(ConfigError, match="rtsp_transport"):
        load_config(
            write_config(
                tmp_path,
                """
                capture:
                  rtsp_transport: "sctp"
                cameras:
                  - name: "a"
                    host: "1.2.3.4"
                """,
            ),
            env_path=None,
        )


def test_missing_config_file(tmp_path):
    with pytest.raises(ConfigError, match="nem található"):
        load_config(tmp_path / "nincs.yaml", env_path=None)


def test_dotenv_file_is_loaded(tmp_path, monkeypatch):
    monkeypatch.delenv("TEST_CAM_USER", raising=False)
    monkeypatch.delenv("TEST_CAM_PASS", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("TEST_CAM_USER=env_user\nTEST_CAM_PASS=env_pass\n", encoding="utf-8")
    config = load_config(write_config(tmp_path, BASE_CONFIG), env_path=env_file)
    assert config.get_camera("bejarat").username == "env_user"


class TestCameraSource:
    def test_rtsp_url_is_built_from_parts(self):
        camera = CameraConfig(
            name="bejarat", host="192.168.0.101", username="admin", password="titkos"
        )
        assert camera.build_source() == "rtsp://admin:titkos@192.168.0.101:554/stream1"

    def test_special_characters_are_escaped(self):
        camera = CameraConfig(name="a", host="10.0.0.1", username="us er", password="p@ss/word")
        assert camera.build_source() == "rtsp://us%20er:p%40ss%2Fword@10.0.0.1:554/stream1"

    def test_password_is_masked_in_logs(self):
        camera = CameraConfig(name="a", host="10.0.0.1", username="admin", password="titkos")
        assert camera.safe_source() == "rtsp://admin:***@10.0.0.1:554/stream1"

    def test_explicit_url_wins_over_host(self):
        camera = CameraConfig(name="a", host="10.0.0.1", url="rtsp://mas/stream")
        assert camera.build_source() == "rtsp://mas/stream"

    def test_source_wins_over_url(self):
        camera = CameraConfig(name="a", url="rtsp://mas/stream", source="videos/teszt.mp4")
        assert camera.build_source() == "videos/teszt.mp4"

    def test_webcam_index_source(self):
        camera = CameraConfig.from_dict({"name": "webkamera", "source": "0"}, 0)
        assert camera.build_source() == 0

    def test_missing_source_is_an_error(self):
        with pytest.raises(ConfigError, match="bejarat"):
            CameraConfig(name="bejarat").build_source()
