"""Stream olvasás tesztjei valódi kamera nélkül, generált videófájlból."""

from __future__ import annotations

import time

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

from capture import CameraManager, CameraStream, grab_single_frame  # noqa: E402
from core.config import CameraConfig, CaptureConfig  # noqa: E402

WIDTH, HEIGHT = 320, 240


@pytest.fixture(scope="module")
def video_file(tmp_path_factory):
    """Rövid, generált videó, amit "kameraként" használunk."""
    path = tmp_path_factory.mktemp("videos") / "teszt.mp4"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 20.0, (WIDTH, HEIGHT))
    if not writer.isOpened():
        pytest.skip("Nincs elérhető videó kodek ebben a környezetben.")
    for index in range(60):
        frame = np.full((HEIGHT, WIDTH, 3), index * 4 % 255, dtype=np.uint8)
        writer.write(frame)
    writer.release()
    return path


@pytest.fixture
def capture_config():
    return CaptureConfig(target_fps=20, read_timeout_seconds=3, reconnect_delay_seconds=0.2,
                         max_reconnect_delay_seconds=0.4)


def test_grab_single_frame(video_file, capture_config):
    camera = CameraConfig(name="teszt", source=str(video_file))
    frame = grab_single_frame(camera, capture_config)

    assert frame is not None
    assert frame.camera_name == "teszt"
    assert frame.size == (WIDTH, HEIGHT)
    assert frame.age_seconds < 5


def test_resize_is_applied(video_file, capture_config):
    camera = CameraConfig(name="teszt", source=str(video_file), resize_width=160)
    frame = grab_single_frame(camera, capture_config)

    assert frame is not None
    assert frame.size == (160, 120)


def test_missing_source_returns_none(tmp_path, capture_config):
    camera = CameraConfig(name="nincs", source=str(tmp_path / "nincs.mp4"))
    assert grab_single_frame(camera, capture_config) is None


def test_stream_thread_publishes_frames(video_file, capture_config):
    camera = CameraConfig(name="teszt", source=str(video_file))
    with CameraStream(camera, capture_config) as stream:
        frame = stream.wait_for_frame(timeout=10)

        assert frame is not None
        assert stream.is_connected
        assert stream.stats.frames_received >= 1
    assert stream.stats.connected is False


def test_stream_reconnects_when_source_ends(video_file, capture_config):
    """A videó végén a stream leszakad, és újracsatlakozik - mint egy kamera."""
    camera = CameraConfig(name="teszt", source=str(video_file))
    with CameraStream(camera, capture_config) as stream:
        assert stream.wait_for_frame(timeout=10) is not None
        deadline = time.time() + 15
        while time.time() < deadline and stream.stats.reconnects < 1:
            time.sleep(0.2)
        assert stream.stats.reconnects >= 1


def test_manager_runs_multiple_cameras(video_file, capture_config):
    cameras = [
        CameraConfig(name="egy", source=str(video_file)),
        CameraConfig(name="ketto", source=str(video_file), resize_width=160),
    ]
    with CameraManager(cameras, capture_config) as manager:
        assert manager.names == ["egy", "ketto"]
        for stream in manager.streams():
            assert stream.wait_for_frame(timeout=10) is not None

        frames = manager.latest_frames()
        assert set(frames) == {"egy", "ketto"}
        assert frames["ketto"].size == (160, 120)
        assert len(manager.status_lines()) == 2


def test_manager_unknown_camera(capture_config):
    manager = CameraManager([], capture_config)
    with pytest.raises(KeyError, match="Ismeretlen kamera"):
        manager.get("nincs")
