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


# ---------------------------------------------------------------------------
# Hamis YOLO modell: a tesztek modell letöltése és torch nélkül is futnak
# ---------------------------------------------------------------------------
class FakeCoordinates(list):
    """A modell kimenetét utánzó koordináta lista (``.tolist()``)."""

    def tolist(self) -> list:
        return list(self)


class FakeBox:
    """Egy találat a hamis modell kimenetében."""

    def __init__(self, class_id: int, confidence: float, bbox: tuple[int, int, int, int]) -> None:
        self.cls = float(class_id)
        self.conf = float(confidence)
        self.xyxy = [FakeCoordinates(bbox)]


class FakeResult:
    def __init__(self, boxes: list[FakeBox]) -> None:
        self.boxes = boxes


class FakeYolo:
    """Az ultralytics ``YOLO`` felületét utánzó modell, rögzített találatokkal."""

    names = {0: "person", 2: "car", 15: "cat", 16: "dog", 39: "bottle"}

    def __init__(self, boxes: list[FakeBox] | None = None, delay: float = 0.0) -> None:
        self.boxes = boxes if boxes is not None else [FakeBox(0, 0.9, (10, 20, 60, 120))]
        self.delay = delay
        self.calls: list[dict] = []

    def predict(self, image, **kwargs):
        import time as _time

        self.calls.append(kwargs)
        if self.delay:
            _time.sleep(self.delay)
        # A modell a kapott osztálylista szerint szűr - ezt itt is utánozzuk.
        allowed = kwargs.get("classes")
        conf = kwargs.get("conf", 0.0)
        boxes = [
            box
            for box in self.boxes
            if (allowed is None or int(box.cls) in allowed) and float(box.conf) >= conf
        ]
        return [FakeResult(boxes)]


@pytest.fixture
def fake_model() -> FakeYolo:
    """Két személy és egy autó egy képkockán."""
    return FakeYolo(
        [
            FakeBox(0, 0.92, (10, 20, 60, 120)),
            FakeBox(0, 0.55, (200, 40, 260, 150)),
            FakeBox(2, 0.71, (300, 100, 420, 180)),
        ]
    )


@pytest.fixture
def detection_config() -> DetectionConfig:
    """Detektálási beállítások a tesztekhez (minden képkocka feldolgozva)."""
    return DetectionConfig(
        enabled=True,
        classes=("person", "car", "dog"),
        frame_sample_rate=1,
        person_confidence=0.5,
        animal_confidence=0.4,
        object_confidence=0.4,
    )
