"""A konfiguráció betöltésének és validálásának tesztjei."""

from __future__ import annotations

import textwrap

import pytest

from core.config import CameraConfig, ConfigError, load_config

BASE_CONFIG = """
app:
  name: "teszt rendszer"
  log_level: "DEBUG"
  log_file: "logs/teszt.log"
cameras:
  - name: "bejarat"
    rtsp_url: "rtsp://192.168.0.101:554/stream1"
    username: "${TEST_CAM_USER}"
    password: "${TEST_CAM_PASS}"
  - name: "udvar"
    enabled: false
    rtsp_url: "rtsp://192.168.0.102:554/stream1"
capture:
  target_fps: 15
  reconnect_delay_seconds: 5
web:
  host: "0.0.0.0"
  port: 8080
detection:
  frame_sample_rate: 3
  person_confidence: 0.7
storage:
  events_dir: "esemenyek"
  faces_dir: "arcok"
"""


def write_config(tmp_path, content: str):
    path = tmp_path / "config.yaml"
    path.write_text(textwrap.dedent(content), encoding="utf-8")
    return path


def test_full_config_is_loaded(tmp_path, monkeypatch):
    monkeypatch.setenv("TEST_CAM_USER", "admin")
    monkeypatch.setenv("TEST_CAM_PASS", "titkos")
    config = load_config(write_config(tmp_path, BASE_CONFIG), env_path=None)

    assert config.name == "teszt rendszer"
    assert config.log_level == "DEBUG"
    assert config.log_file == tmp_path / "logs" / "teszt.log"
    assert [camera.name for camera in config.cameras] == ["bejarat", "udvar"]
    assert [camera.name for camera in config.enabled_cameras()] == ["bejarat"]
    assert config.get_camera("bejarat").username == "admin"
    assert config.capture.target_fps == 15
    assert config.capture.reconnect_delay_seconds == 5
    assert config.capture.rtsp_transport == "tcp"  # alapértelmezés
    assert config.web.host == "0.0.0.0"
    assert config.web.port == 8080
    assert config.web.jpeg_quality == 80  # alapértelmezés
    assert config.detection.frame_sample_rate == 3
    assert config.detection.person_confidence == 0.7
    # a meg nem adott detektálási értékek alapértelmezettek maradnak
    assert config.detection.object_confidence == 0.4
    # a relatív útvonalak a config fájl mappájához képest oldódnak fel
    assert config.storage.events_dir == tmp_path / "esemenyek"
    assert config.storage.known_faces_dir == tmp_path / "arcok" / "known"
    assert config.storage.unknown_faces_dir == tmp_path / "arcok" / "unknown"


def test_directories_are_created(tmp_path, monkeypatch):
    monkeypatch.setenv("TEST_CAM_USER", "admin")
    monkeypatch.setenv("TEST_CAM_PASS", "titkos")
    config = load_config(write_config(tmp_path, BASE_CONFIG), env_path=None)

    config.storage.ensure_directories()

    assert (tmp_path / "esemenyek").is_dir()
    assert (tmp_path / "arcok" / "known").is_dir()
    assert (tmp_path / "arcok" / "unknown").is_dir()


def test_unknown_camera_lookup(tmp_path, monkeypatch):
    monkeypatch.setenv("TEST_CAM_USER", "admin")
    monkeypatch.setenv("TEST_CAM_PASS", "titkos")
    config = load_config(write_config(tmp_path, BASE_CONFIG), env_path=None)
    with pytest.raises(ConfigError, match="Ismeretlen kamera"):
        config.get_camera("nincs_ilyen")


class TestEnvironmentExpansion:
    def test_missing_variable_is_reported(self, tmp_path, monkeypatch):
        monkeypatch.delenv("TEST_CAM_USER", raising=False)
        monkeypatch.setenv("TEST_CAM_PASS", "titkos")
        with pytest.raises(ConfigError, match="TEST_CAM_USER"):
            load_config(write_config(tmp_path, BASE_CONFIG), env_path=None)

    def test_default_value_is_used(self, tmp_path, monkeypatch):
        monkeypatch.delenv("TEST_CAM_HOST", raising=False)
        config = load_config(
            write_config(
                tmp_path,
                """
                cameras:
                  - name: "kamera"
                    rtsp_url: "rtsp://${TEST_CAM_HOST:-10.0.0.5}:554/stream1"
                """,
            ),
            env_path=None,
        )
        assert config.get_camera("kamera").rtsp_url == "rtsp://10.0.0.5:554/stream1"

    def test_dotenv_file_is_loaded(self, tmp_path, monkeypatch):
        monkeypatch.delenv("TEST_CAM_USER", raising=False)
        monkeypatch.delenv("TEST_CAM_PASS", raising=False)
        env_file = tmp_path / ".env"
        env_file.write_text("TEST_CAM_USER=env_user\nTEST_CAM_PASS=env_pass\n", encoding="utf-8")

        config = load_config(write_config(tmp_path, BASE_CONFIG), env_path=env_file)

        assert config.get_camera("bejarat").username == "env_user"


class TestValidation:
    def test_missing_config_file(self, tmp_path):
        with pytest.raises(ConfigError, match="nem található"):
            load_config(tmp_path / "nincs.yaml", env_path=None)

    def test_empty_camera_list_rejected(self, tmp_path):
        with pytest.raises(ConfigError, match="cameras"):
            load_config(write_config(tmp_path, "app: {}\ncameras: []\n"), env_path=None)

    def test_duplicate_camera_names_rejected(self, tmp_path):
        with pytest.raises(ConfigError, match="Duplikált"):
            load_config(
                write_config(
                    tmp_path,
                    """
                    cameras:
                      - name: "a"
                        rtsp_url: "rtsp://1.2.3.4:554/stream1"
                      - name: "a"
                        rtsp_url: "rtsp://1.2.3.5:554/stream1"
                    """,
                ),
                env_path=None,
            )

    def test_missing_rtsp_url_rejected(self, tmp_path):
        with pytest.raises(ConfigError, match="rtsp_url kötelező"):
            load_config(
                write_config(tmp_path, 'cameras:\n  - name: "a"\n'), env_path=None
            )

    def test_bad_rtsp_scheme_rejected(self, tmp_path):
        with pytest.raises(ConfigError, match="rtsp://"):
            load_config(
                write_config(
                    tmp_path, 'cameras:\n  - name: "a"\n    rtsp_url: "http://1.2.3.4/kep"\n'
                ),
                env_path=None,
            )

    def test_unknown_camera_key_rejected(self, tmp_path):
        with pytest.raises(ConfigError, match="ismeretlen kulcs"):
            load_config(
                write_config(
                    tmp_path,
                    """
                    cameras:
                      - name: "a"
                        rtsp_url: "rtsp://1.2.3.4:554/stream1"
                        elgepelt_kulcs: 1
                    """,
                ),
                env_path=None,
            )

    def test_invalid_log_level_rejected(self, tmp_path):
        with pytest.raises(ConfigError, match="log_level"):
            load_config(
                write_config(
                    tmp_path,
                    """
                    app:
                      log_level: "BESZELGETOS"
                    cameras:
                      - name: "a"
                        rtsp_url: "rtsp://1.2.3.4:554/stream1"
                    """,
                ),
                env_path=None,
            )

    @pytest.mark.parametrize(
        ("key", "value"),
        [
            ("frame_sample_rate", 0),
            ("frame_sample_rate", "sok"),
            ("person_confidence", 1.5),
            ("person_confidence", 0),
            ("face_match_threshold", -0.2),
            ("min_detection_interval_seconds", 0),
        ],
    )
    def test_invalid_detection_values_rejected(self, tmp_path, key, value):
        with pytest.raises(ConfigError, match=key):
            load_config(
                write_config(
                    tmp_path,
                    f"""
                    detection:
                      {key}: {value}
                    cameras:
                      - name: "a"
                        rtsp_url: "rtsp://1.2.3.4:554/stream1"
                    """,
                ),
                env_path=None,
            )

    @pytest.mark.parametrize(
        ("section", "key", "value"),
        [
            ("capture", "target_fps", 0),
            ("capture", "rtsp_transport", "sctp"),
            ("capture", "resize_width", -100),
            ("capture", "reconnect_delay_seconds", "sokara"),
            ("web", "port", 99999),
            ("web", "jpeg_quality", 0),
            ("web", "stream_fps", -1),
        ],
    )
    def test_invalid_capture_and_web_values_rejected(self, tmp_path, section, key, value):
        with pytest.raises(ConfigError, match=key):
            load_config(
                write_config(
                    tmp_path,
                    f"""
                    {section}:
                      {key}: {value}
                    cameras:
                      - name: "a"
                        rtsp_url: "rtsp://1.2.3.4:554/stream1"
                    """,
                ),
                env_path=None,
            )

    def test_unknown_detection_key_rejected(self, tmp_path):
        with pytest.raises(ConfigError, match="ismeretlen kulcs"):
            load_config(
                write_config(
                    tmp_path,
                    """
                    detection:
                      confidence: 0.5
                    cameras:
                      - name: "a"
                        rtsp_url: "rtsp://1.2.3.4:554/stream1"
                    """,
                ),
                env_path=None,
            )


class TestCameraUrl:
    def test_credentials_are_injected(self):
        camera = CameraConfig(
            name="a", rtsp_url="rtsp://10.0.0.1:554/stream1", username="admin", password="titkos"
        )
        assert camera.build_url() == "rtsp://admin:titkos@10.0.0.1:554/stream1"

    def test_special_characters_are_escaped(self):
        camera = CameraConfig(
            name="a", rtsp_url="rtsp://10.0.0.1:554/stream1", username="us er", password="p@ss/word"
        )
        assert camera.build_url() == "rtsp://us%20er:p%40ss%2Fword@10.0.0.1:554/stream1"

    def test_url_with_credentials_is_kept(self):
        camera = CameraConfig(
            name="a", rtsp_url="rtsp://sajat:jelszo@10.0.0.1:554/stream1", username="admin"
        )
        assert camera.build_url() == "rtsp://sajat:jelszo@10.0.0.1:554/stream1"

    def test_url_without_credentials_is_unchanged(self):
        camera = CameraConfig(name="a", rtsp_url="rtsp://10.0.0.1:554/stream1")
        assert camera.build_url() == "rtsp://10.0.0.1:554/stream1"

    def test_password_is_masked_for_logging(self):
        camera = CameraConfig(
            name="a", rtsp_url="rtsp://10.0.0.1:554/stream1", username="admin", password="titkos"
        )
        assert camera.safe_url() == "rtsp://admin:***@10.0.0.1:554/stream1"
        assert "titkos" not in camera.safe_url()

class TestDetectionSection:
    """A 4. fázis detektálási beállításai."""

    def test_defaults_are_sane(self, tmp_path):
        config = load_config(
            write_config(tmp_path, 'cameras:\n  - name: "a"\n    rtsp_url: "rtsp://1.2.3.4:554/s"\n'),
            env_path=None,
        )
        detection = config.detection

        assert detection.enabled is True
        assert detection.model_path == "yolov8n.pt"
        assert detection.classes == ("person", "cat", "dog", "car")
        assert detection.box_color == (0, 215, 255)

    def test_classes_and_overrides_are_loaded(self, tmp_path):
        config = load_config(
            write_config(
                tmp_path,
                """
                detection:
                  classes: ["Person", "DOG"]
                  class_confidence:
                    dog: 0.75
                  box_color: "#FF0000"
                  max_detections: 5
                cameras:
                  - name: "a"
                    rtsp_url: "rtsp://1.2.3.4:554/s"
                """,
            ),
            env_path=None,
        )
        detection = config.detection

        assert detection.classes == ("person", "dog")           # kisbetűsítve
        assert detection.class_thresholds == {"dog": 0.75}
        assert detection.box_color == (0, 0, 255)               # BGR sorrend
        assert detection.max_detections == 5

    def test_confidence_priority(self, tmp_path):
        config = load_config(
            write_config(
                tmp_path,
                """
                detection:
                  classes: ["person", "dog", "car"]
                  class_confidence:
                    car: 0.9
                  person_confidence: 0.6
                  animal_confidence: 0.3
                  object_confidence: 0.45
                cameras:
                  - name: "a"
                    rtsp_url: "rtsp://1.2.3.4:554/s"
                """,
            ),
            env_path=None,
        )
        detection = config.detection

        assert detection.confidence_for("person", "person") == 0.6
        assert detection.confidence_for("dog", "animal") == 0.3
        assert detection.confidence_for("truck", "object") == 0.45
        assert detection.confidence_for("car", "object") == 0.9   # felülírás nyer
        assert detection.min_confidence == 0.3

    def test_empty_class_list_rejected(self, tmp_path):
        with pytest.raises(ConfigError, match="classes"):
            load_config(
                write_config(
                    tmp_path,
                    """
                    detection:
                      classes: []
                    cameras:
                      - name: "a"
                        rtsp_url: "rtsp://1.2.3.4:554/s"
                    """,
                ),
                env_path=None,
            )

    def test_override_for_unlisted_class_rejected(self, tmp_path):
        with pytest.raises(ConfigError, match="class_confidence"):
            load_config(
                write_config(
                    tmp_path,
                    """
                    detection:
                      classes: ["person"]
                      class_confidence:
                        dog: 0.5
                    cameras:
                      - name: "a"
                        rtsp_url: "rtsp://1.2.3.4:554/s"
                    """,
                ),
                env_path=None,
            )

    @pytest.mark.parametrize("value", ["piros", "#12345", "#GGGGGG"])
    def test_invalid_box_color_rejected(self, tmp_path, value):
        with pytest.raises(ConfigError, match="box_color"):
            load_config(
                write_config(
                    tmp_path,
                    f"""
                    detection:
                      box_color: "{value}"
                    cameras:
                      - name: "a"
                        rtsp_url: "rtsp://1.2.3.4:554/s"
                    """,
                ),
                env_path=None,
            )

    @pytest.mark.parametrize(("key", "value"), [("max_detections", 0), ("model_path", '""'), ("device", '""')])
    def test_invalid_detection_values_rejected(self, tmp_path, key, value):
        with pytest.raises(ConfigError, match=key):
            load_config(
                write_config(
                    tmp_path,
                    f"""
                    detection:
                      {key}: {value}
                    cameras:
                      - name: "a"
                        rtsp_url: "rtsp://1.2.3.4:554/s"
                    """,
                ),
                env_path=None,
            )
