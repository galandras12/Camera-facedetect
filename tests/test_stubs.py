"""A modul stubok tesztjei: importálhatók és a tervezett felületet mutatják.

Az 1. fázisban a capture / detection / storage / web rétegek még nem
működnek - itt csak azt ellenőrizzük, hogy a vázuk konzisztens, és a hívásuk
egyértelmű ``NotImplementedError``-t ad, nem véletlen hibát.
"""

from __future__ import annotations

import pytest

from capture import CameraManager, CameraStream
from core.config import AppConfig, CameraConfig, DetectionConfig, StorageConfig
from detection import FaceRecognizer, ObjectDetector
from storage import Database, FileStore
from web import create_app

CAMERA = CameraConfig(name="bejarat", rtsp_url="rtsp://10.0.0.1:554/stream1")


def make_config(**overrides) -> AppConfig:
    defaults = dict(
        name="teszt",
        log_level="INFO",
        log_file=None,
        log_max_bytes=1000,
        log_backup_count=1,
        detection=DetectionConfig(),
        storage=StorageConfig(),
        cameras=[CAMERA],
    )
    defaults.update(overrides)
    return AppConfig(**defaults)


def test_camera_stream_exposes_name_without_implementation():
    stream = CameraStream(CAMERA)
    assert stream.name == "bejarat"
    with pytest.raises(NotImplementedError):
        stream.start()


def test_camera_manager_is_built_from_config():
    disabled = CameraConfig(name="udvar", rtsp_url="rtsp://10.0.0.2:554/stream1", enabled=False)
    manager = CameraManager.from_config(make_config(cameras=[CAMERA, disabled]))

    assert manager.names == ["bejarat"]
    with pytest.raises(NotImplementedError):
        manager.start_all()


@pytest.mark.parametrize(
    "call",
    [
        lambda: ObjectDetector(DetectionConfig()).load(),
        lambda: ObjectDetector(DetectionConfig()).detect(None),
        lambda: FaceRecognizer(DetectionConfig(), StorageConfig()).load(),
        lambda: FaceRecognizer(DetectionConfig(), StorageConfig()).recognize(None),
        lambda: Database(StorageConfig()).connect(),
        lambda: Database(StorageConfig()).create_schema(),
        lambda: FileStore(StorageConfig()).save_event_image("bejarat", None, None),
        lambda: create_app(make_config()),
    ],
)
def test_stub_calls_raise_not_implemented(call):
    with pytest.raises(NotImplementedError):
        call()


def test_database_uses_configured_url():
    database = Database(StorageConfig(database_url="sqlite:///teszt.db"))
    assert database.database_url == "sqlite:///teszt.db"
