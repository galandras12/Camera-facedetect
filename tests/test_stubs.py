"""A még meg nem valósított rétegek stubjainak tesztjei.

A 2. fázisban a ``capture.CameraStream`` és a webes réteg már működik; a
több kamerás menedzser, a felismerés és az adattárolás továbbra is csak
interfész vázlat. Itt azt ellenőrizzük, hogy a vázuk konzisztens, és a
hívásuk egyértelmű ``NotImplementedError``-t ad, nem véletlen hibát.
"""

from __future__ import annotations

import pytest

from capture import CameraManager
from core.config import CameraConfig, DetectionConfig, StorageConfig
from detection import FaceRecognizer, ObjectDetector
from storage import Database, FileStore

CAMERA = CameraConfig(name="bejarat", rtsp_url="rtsp://10.0.0.1:554/stream1")


def test_camera_manager_is_built_from_config(app_config):
    disabled = CameraConfig(name="udvar", rtsp_url="rtsp://10.0.0.2:554/stream1", enabled=False)
    config = type(app_config)(**{**vars(app_config), "cameras": [CAMERA, disabled]})

    manager = CameraManager.from_config(config)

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
    ],
)
def test_stub_calls_raise_not_implemented(call):
    with pytest.raises(NotImplementedError):
        call()


def test_database_uses_configured_url():
    database = Database(StorageConfig(database_url="sqlite:///teszt.db"))
    assert database.database_url == "sqlite:///teszt.db"
