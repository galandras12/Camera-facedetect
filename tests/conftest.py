"""Közös teszt beállítások és fixture-ök."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.config import (  # noqa: E402
    AppConfig,
    CameraConfig,
    CaptureConfig,
    DetectionConfig,
    StorageConfig,
    WebConfig,
)

VIDEO_WIDTH, VIDEO_HEIGHT, VIDEO_FPS, VIDEO_FRAMES = 320, 240, 20, 120


@pytest.fixture(scope="session")
def video_file(tmp_path_factory) -> Path:
    """Generált videófájl, amit "kameraként" használunk valódi hardver helyett."""
    cv2 = pytest.importorskip("cv2")
    numpy = pytest.importorskip("numpy")

    path = tmp_path_factory.mktemp("videos") / "teszt.mp4"
    writer = cv2.VideoWriter(
        str(path), cv2.VideoWriter_fourcc(*"mp4v"), VIDEO_FPS, (VIDEO_WIDTH, VIDEO_HEIGHT)
    )
    if not writer.isOpened():
        pytest.skip("Nincs elérhető videó kodek ebben a környezetben.")
    for index in range(VIDEO_FRAMES):
        frame = numpy.full((VIDEO_HEIGHT, VIDEO_WIDTH, 3), index * 2 % 255, dtype=numpy.uint8)
        writer.write(frame)
    writer.release()
    return path


@pytest.fixture
def capture_config() -> CaptureConfig:
    """Gyors tesztekhez hangolt stream beállítások."""
    return CaptureConfig(
        target_fps=20,
        open_timeout_seconds=2,
        read_timeout_seconds=2,
        reconnect_delay_seconds=0.3,
        resize_width=None,
    )


@pytest.fixture
def video_camera(video_file) -> CameraConfig:
    """Kamera, aminek a "streamje" a generált videófájl."""
    return CameraConfig(name="teszt", rtsp_url=str(video_file), description="Teszt kamera")


@pytest.fixture
def video_cameras(video_file) -> list[CameraConfig]:
    """Két kamera ugyanarra a forrásra - a több kamerás nézet teszteléséhez."""
    return [
        CameraConfig(name="teszt", rtsp_url=str(video_file), description="Elso kamera"),
        CameraConfig(name="teszt2", rtsp_url=str(video_file), description="Masodik kamera"),
    ]


@pytest.fixture
def app_config(video_cameras, capture_config, tmp_path) -> AppConfig:
    """Teljes konfiguráció a webes teszteléshez, két kamerával."""
    return AppConfig(
        name="teszt rendszer",
        log_level="INFO",
        log_file=None,
        log_max_bytes=100_000,
        log_backup_count=1,
        capture=capture_config,
        web=WebConfig(host="127.0.0.1", port=8000, stream_fps=20, jpeg_quality=70),
        detection=DetectionConfig(),
        storage=StorageConfig(
            events_dir=tmp_path / "events",
            faces_dir=tmp_path / "faces",
            known_faces_dir=tmp_path / "faces" / "known",
            unknown_faces_dir=tmp_path / "faces" / "unknown",
        ),
        cameras=video_cameras,
    )
