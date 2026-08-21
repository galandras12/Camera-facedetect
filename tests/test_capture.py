"""A CameraStream tesztjei valódi kamera nélkül, generált videófájlból."""

from __future__ import annotations

import time

import pytest

pytest.importorskip("cv2")

from capture import CameraStream  # noqa: E402
from core.config import CameraConfig, CaptureConfig  # noqa: E402
from tests.conftest import VIDEO_HEIGHT, VIDEO_WIDTH  # noqa: E402


def test_stream_reads_frames(video_camera, capture_config):
    with CameraStream(video_camera, capture_config) as stream:
        frame = stream.wait_for_frame(timeout=10)

        assert frame is not None
        assert frame.camera_name == "teszt"
        assert frame.size == (VIDEO_WIDTH, VIDEO_HEIGHT)
        assert frame.age_seconds < 5
        assert stream.is_connected
        assert stream.stats.frames_received >= 1
        assert stream.stats.last_error is None

    assert stream.is_connected is False
    assert stream.is_running is False


def test_resize_is_applied(video_camera, capture_config):
    config = CaptureConfig(**{**vars(capture_config), "resize_width": 160})
    with CameraStream(video_camera, config) as stream:
        frame = stream.wait_for_frame(timeout=10)

    assert frame is not None
    assert frame.size == (160, 120)


def test_read_returns_latest_frame(video_camera, capture_config):
    with CameraStream(video_camera, capture_config) as stream:
        first = stream.wait_for_frame(timeout=10)
        second = stream.wait_for_frame(timeout=10)

        assert first is not None and second is not None
        assert second.index > first.index
        assert stream.read().index >= second.index


def test_unreachable_source_reports_error_and_retries(tmp_path, capture_config):
    """Hibás forrásnál nem száll el a szál, hanem újrapróbálkozik."""
    camera = CameraConfig(name="nincs", rtsp_url=str(tmp_path / "nincs_ilyen.mp4"))
    with CameraStream(camera, capture_config) as stream:
        assert stream.wait_for_frame(timeout=2) is None

        deadline = time.time() + 5
        while time.time() < deadline and stream.stats.reconnects < 2:
            time.sleep(0.1)

        stats = stream.stats
        assert stats.connected is False
        assert stats.reconnects >= 2, "legalább kétszer újra kellett volna próbálkoznia"
        assert stats.last_error == "A stream megnyitása sikertelen"
        assert stream.is_running, "a szál a hibák ellenére fut tovább"


def test_stream_reconnects_when_source_ends(video_camera, capture_config):
    """A videó végén a stream leszakad - ez a kamera lecsatlakozását modellezi."""
    with CameraStream(video_camera, capture_config) as stream:
        assert stream.wait_for_frame(timeout=10) is not None

        deadline = time.time() + 20
        while time.time() < deadline and stream.stats.reconnects < 1:
            time.sleep(0.2)

        assert stream.stats.reconnects >= 1


def test_start_is_idempotent(video_camera, capture_config):
    stream = CameraStream(video_camera, capture_config)
    try:
        stream.start()
        stream.start()
        assert stream.is_running
    finally:
        stream.stop()
