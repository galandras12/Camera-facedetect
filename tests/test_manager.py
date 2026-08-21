"""A több kamerát kezelő CameraManager tesztjei."""

from __future__ import annotations

import threading
import time

import pytest

pytest.importorskip("cv2")

from capture import CameraManager, FrameStore  # noqa: E402
from core.config import CameraConfig  # noqa: E402


def camera_threads() -> list[threading.Thread]:
    return [t for t in threading.enumerate() if t.name.startswith("camera-")]


def test_two_cameras_stream_at_the_same_time(video_cameras, capture_config):
    with CameraManager(video_cameras, capture_config) as manager:
        assert manager.names == ["teszt", "teszt2"]
        for stream in manager.streams():
            assert stream.wait_for_frame(timeout=15) is not None, f"{stream.name}: nincs kép"

        frames = manager.latest_frames()
        assert set(frames) == {"teszt", "teszt2"}
        assert all(frame.age_seconds < 10 for frame in frames.values())
        assert len(camera_threads()) >= 2


def test_all_streams_share_one_frame_store(video_cameras, capture_config):
    manager = CameraManager(video_cameras, capture_config)

    assert all(stream.store is manager.store for stream in manager.streams())


def test_from_config_starts_every_enabled_camera(app_config, capture_config):
    disabled = CameraConfig(name="kikapcsolt", rtsp_url="rtsp://10.0.0.9:554/stream1", enabled=False)
    config = type(app_config)(**{**vars(app_config), "cameras": [*app_config.cameras, disabled]})

    manager = CameraManager.from_config(config)

    assert manager.names == ["teszt", "teszt2"]
    assert "kikapcsolt" not in manager


def test_stop_all_leaves_no_running_threads(video_cameras, capture_config):
    """Graceful shutdown: leállás után nem marad futó kameraszál."""
    before = len(camera_threads())
    manager = CameraManager(video_cameras, capture_config).start_all()
    for stream in manager.streams():
        stream.wait_for_frame(timeout=15)

    manager.stop_all()

    deadline = time.time() + 5
    while time.time() < deadline and len(camera_threads()) > before:
        time.sleep(0.1)

    assert len(camera_threads()) == before
    assert all(not stream.is_running for stream in manager.streams())


def test_stop_all_is_safe_to_call_twice(video_cameras, capture_config):
    manager = CameraManager(video_cameras, capture_config).start_all()
    manager.stop_all()
    manager.stop_all()

    assert all(not stream.is_running for stream in manager.streams())


def test_unknown_camera_lookup(capture_config):
    manager = CameraManager([], capture_config)

    with pytest.raises(KeyError, match="Ismeretlen kamera"):
        manager.get("nincs")


def test_status_lines_cover_every_camera(video_cameras, capture_config):
    with CameraManager(video_cameras, capture_config) as manager:
        for stream in manager.streams():
            stream.wait_for_frame(timeout=15)
        lines = manager.status_lines()

    assert len(lines) == 2
    assert any(line.startswith("teszt:") for line in lines)
    assert any(line.startswith("teszt2:") for line in lines)


def test_manager_accepts_an_external_store(video_cameras, capture_config):
    store = FrameStore()
    with CameraManager(video_cameras, capture_config, store=store) as manager:
        manager.get("teszt").wait_for_frame(timeout=15)

    assert store.get("teszt") is not None
