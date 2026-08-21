"""A még meg nem valósított rétegek stubjainak tesztjei.

A 3. fázis után a capture és a webes réteg működik; a felismerés
(detection) és az adattárolás (storage) továbbra is csak interfész vázlat.
Itt azt ellenőrizzük, hogy a vázuk konzisztens, és a hívásuk egyértelmű
``NotImplementedError``-t ad, nem véletlen hibát.
"""

from __future__ import annotations

import pytest

from core.config import DetectionConfig, StorageConfig
from detection import FaceRecognizer, ObjectDetector
from storage import Database, FileStore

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
