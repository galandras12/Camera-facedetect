"""Az eseménynapló (debounce logika) tesztjei."""

from __future__ import annotations

import time
from datetime import datetime

import numpy as np
import pytest
from sqlalchemy import select

pytest.importorskip("cv2")

from core.config import StorageConfig  # noqa: E402
from detection.face_recognizer import FaceMatch  # noqa: E402
from detection.object_detector import Detection  # noqa: E402
from storage.database import Database  # noqa: E402
from storage.event_log import EventLogger  # noqa: E402
from storage.file_store import FileStore  # noqa: E402
from storage.models import Event, FaceEvent  # noqa: E402


def detection(label="person", confidence=0.9, category=None):
    return Detection(
        label=label,
        confidence=confidence,
        bbox=(10, 10, 100, 200),
        category=category or ("person" if label == "person" else "object"),
    )


def face(name="Anna", similarity=0.82, saved_path=None):
    return FaceMatch(
        bbox=(20, 20, 60, 60), confidence=0.9, person_name=name,
        similarity=similarity, saved_path=saved_path,
    )


def frame():
    return np.full((240, 320, 3), 100, dtype=np.uint8)


@pytest.fixture
def event_logger(database, storage_config):
    return EventLogger(database, storage_config, FileStore(storage_config))


def stored_events(database) -> list[Event]:
    with database.session() as session:
        return list(session.scalars(select(Event).order_by(Event.id)).all())


def stored_faces(database) -> list[FaceEvent]:
    with database.session() as session:
        return list(session.scalars(select(FaceEvent).order_by(FaceEvent.id)).all())


class TestWriting:
    def test_detection_is_written(self, event_logger, database):
        ids = event_logger.record("bejarat", [detection()], image=frame())

        events = stored_events(database)
        assert len(ids) == 1
        assert len(events) == 1
        assert events[0].camera_id == "bejarat"
        assert events[0].object_type == "person"
        assert events[0].confidence == pytest.approx(0.9)
        assert events[0].image_path is not None

    def test_every_object_type_gets_its_own_event(self, event_logger, database):
        event_logger.record(
            "bejarat", [detection("person"), detection("dog", 0.6, "animal")], image=frame()
        )

        assert sorted(event.object_type for event in stored_events(database)) == ["dog", "person"]

    def test_the_strongest_detection_of_a_type_is_kept(self, event_logger, database):
        event_logger.record(
            "bejarat", [detection("person", 0.6), detection("person", 0.95)], image=frame()
        )

        assert stored_events(database)[0].confidence == pytest.approx(0.95)

    def test_faces_are_attached_to_the_person_event(self, event_logger, database):
        event_logger.record("bejarat", [detection()], [face("Anna")], image=frame())

        events = stored_events(database)
        faces = stored_faces(database)
        assert len(faces) == 1
        assert faces[0].person_name == "Anna"
        assert faces[0].event_id == events[0].id

    def test_unknown_face_is_stored_as_unknown(self, event_logger, database):
        event_logger.record("bejarat", [detection()], [face(None, 0.1)], image=frame())

        assert stored_faces(database)[0].person_name == "unknown"

    def test_face_image_path_is_taken_from_the_recognizer(self, event_logger, database):
        event_logger.record(
            "bejarat", [detection()], [face("Anna", saved_path="/tmp/anna.jpg")], image=frame()
        )

        assert stored_faces(database)[0].image_path == "/tmp/anna.jpg"

    def test_nothing_to_record_writes_nothing(self, event_logger, database):
        assert event_logger.record("bejarat", [], []) == []
        assert stored_events(database) == []


class TestCooldown:
    def test_the_same_type_is_written_once_per_cooldown(self, event_logger, database):
        """Folyamatos jelenlét: egy bejegyzés, nem képkockánként egy."""
        for _ in range(20):
            event_logger.record("bejarat", [detection()], image=frame())

        assert len(stored_events(database)) == 1
        assert event_logger.stats.events_skipped == 19

    def test_cooldown_expires(self, database, storage_config):
        config = StorageConfig(**{**vars(storage_config), "event_cooldown_seconds": 0.2})
        logger_instance = EventLogger(database, config, FileStore(config))

        logger_instance.record("bejarat", [detection()], image=frame())
        time.sleep(0.25)
        logger_instance.record("bejarat", [detection()], image=frame())

        assert len(stored_events(database)) == 2

    def test_cameras_are_independent(self, event_logger, database):
        event_logger.record("bejarat", [detection()], image=frame())
        event_logger.record("udvar", [detection()], image=frame())

        assert sorted(event.camera_id for event in stored_events(database)) == ["bejarat", "udvar"]

    def test_types_are_independent(self, event_logger, database):
        event_logger.record("bejarat", [detection("person")], image=frame())
        event_logger.record("bejarat", [detection("person")], image=frame())
        event_logger.record("bejarat", [detection("dog", 0.7, "animal")], image=frame())

        assert len(stored_events(database)) == 2

    def test_a_new_person_forces_an_event_despite_the_object_cooldown(
        self, event_logger, database
    ):
        """Ha új arc jelenik meg, az akkor is bekerül, ha a person ritkítás aktív."""
        event_logger.record("bejarat", [detection()], [face("Anna")], image=frame())
        event_logger.record("bejarat", [detection()], [face("Bela")], image=frame())

        faces = stored_faces(database)
        assert [item.person_name for item in faces] == ["Anna", "Bela"]
        assert len(stored_events(database)) == 2, "a második arc új eseményt kap"

    def test_the_same_person_is_not_written_again_during_cooldown(self, event_logger, database):
        for _ in range(5):
            event_logger.record("bejarat", [detection()], [face("Anna")], image=frame())

        assert len(stored_faces(database)) == 1

    def test_cooldown_remaining_is_reported(self, event_logger):
        assert event_logger.cooldown_remaining("object", "bejarat", "person") == 0.0

        event_logger.record("bejarat", [detection()], image=frame())

        assert event_logger.cooldown_remaining("object", "bejarat", "person") > 50

    def test_reset_clears_the_cooldown(self, event_logger, database):
        event_logger.record("bejarat", [detection()], image=frame())
        event_logger.reset()
        event_logger.record("bejarat", [detection()], image=frame())

        assert len(stored_events(database)) == 2


class TestImages:
    def test_image_is_saved_next_to_the_event(self, event_logger, database, storage_config):
        event_logger.record("bejarat", [detection()], image=frame(), moment=datetime(2026, 8, 21, 14, 30, 5))

        saved = list((storage_config.events_dir / "bejarat" / "2026-08-21").glob("*.jpg"))
        assert len(saved) == 1
        assert saved[0].name == "143005_person.jpg"
        assert stored_events(database)[0].image_path == str(saved[0])

    def test_annotate_runs_only_when_saving(self, event_logger, storage_config):
        """A keretek kirajzolása ne terhelje a ritkítás miatt kihagyott köröket."""
        calls = []

        def annotate(image):
            calls.append(image)
            return image

        for _ in range(5):
            event_logger.record("bejarat", [detection()], image=frame(), annotate=annotate)

        assert len(calls) == 1

    def test_image_saving_can_be_switched_off(self, database, storage_config):
        config = StorageConfig(**{**vars(storage_config), "save_event_images": False})
        logger_instance = EventLogger(database, config, FileStore(config))

        logger_instance.record("bejarat", [detection()], image=frame())

        assert stored_events(database)[0].image_path is None
        assert not list(config.events_dir.rglob("*.jpg"))

    def test_recording_without_an_image_works(self, event_logger, database):
        event_logger.record("bejarat", [detection()])

        assert stored_events(database)[0].image_path is None


class TestStats:
    def test_counters_are_updated(self, event_logger):
        event_logger.record("bejarat", [detection()], [face("Anna")], image=frame())
        event_logger.record("bejarat", [detection()], [face("Anna")], image=frame())

        stats = event_logger.stats
        assert stats.events_written == 1
        assert stats.faces_written == 1
        assert stats.events_skipped == 1
        assert stats.errors == 0

    def test_database_error_is_counted_and_does_not_raise(self, storage_config, monkeypatch):
        from storage.database import DatabaseError

        database = Database(storage_config).connect()
        database.create_schema()
        logger_instance = EventLogger(database, storage_config, FileStore(storage_config))

        def boom(*args, **kwargs):
            raise DatabaseError("nincs hely a lemezen")

        monkeypatch.setattr(logger_instance, "_write_rows", boom)

        assert logger_instance.record("bejarat", [detection()], image=frame()) == []
        assert logger_instance.stats.errors == 1
        assert "nincs hely" in logger_instance.stats.last_error


class TestFaceImages:
    def test_face_without_a_saved_image_gets_a_crop(self, event_logger, database, storage_config):
        """Az arcfelismerő ritkítása miatt kimaradt kép helyett készül egy."""
        event_logger.record("bejarat", [detection()], [face("Anna", saved_path=None)], image=frame())

        stored = stored_faces(database)
        assert stored[0].image_path is not None
        assert "arc_Anna" in stored[0].image_path
        assert stored_faces(database)[0].image_path.endswith(".jpg")

    def test_existing_face_image_is_reused(self, event_logger, database):
        event_logger.record(
            "bejarat", [detection()], [face("Anna", saved_path="/tmp/anna.jpg")], image=frame()
        )

        assert stored_faces(database)[0].image_path == "/tmp/anna.jpg"

    def test_no_crop_without_an_image(self, event_logger, database):
        event_logger.record("bejarat", [detection()], [face("Anna")])

        assert stored_faces(database)[0].image_path is None
