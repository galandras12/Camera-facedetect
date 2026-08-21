"""Az adatbázis réteg tesztjei."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from core.config import StorageConfig
from storage.database import Database, DatabaseError, sqlite_path
from storage.models import SCHEMA_VERSION, Event, FaceEvent


class TestConnection:
    def test_database_file_is_created_on_demand(self, tmp_path):
        """Az adatbázis fájl és a mappája induláskor jön létre."""
        config = StorageConfig(database_url=f"sqlite:///{tmp_path / 'uj' / 'app.db'}")

        Database(config).connect().create_schema().dispose()

        assert (tmp_path / "uj" / "app.db").is_file()

    def test_tables_are_created(self, database):
        assert database.table_names() == ["events", "face_events", "schema_version"]

    def test_schema_version_is_recorded(self, database):
        assert database.schema_version() == SCHEMA_VERSION

    def test_connect_is_idempotent(self, database):
        engine = database.engine

        database.connect()

        assert database.engine is engine

    def test_using_a_disconnected_database_is_an_error(self, storage_config):
        with pytest.raises(DatabaseError, match="nincs csatlakoztatva"):
            _ = Database(storage_config).engine

    def test_invalid_url_is_reported(self, tmp_path):
        with pytest.raises(DatabaseError, match="megnyitása sikertelen"):
            Database(StorageConfig(database_url="nincsilyen:///a/b")).connect()

    @pytest.mark.parametrize(
        ("url", "expected"),
        [
            ("sqlite:///data/app.db", "data/app.db"),          # relatív
            ("sqlite:////var/lib/app.db", "/var/lib/app.db"),  # abszolút
            ("sqlite:///:memory:", None),
            ("postgresql://localhost/app", None),
        ],
    )
    def test_sqlite_path_parsing(self, url, expected):
        result = sqlite_path(url)
        assert (str(result) if result else None) == expected


class TestSessions:
    def test_rows_are_committed(self, database):
        with database.session() as session:
            session.add(Event(camera_id="bejarat", object_type="person", confidence=0.9))

        with database.session() as session:
            events = session.scalars(select(Event)).all()

        assert len(events) == 1
        assert events[0].camera_id == "bejarat"
        assert events[0].timestamp is not None

    def test_failing_block_rolls_back(self, database):
        with pytest.raises(RuntimeError):
            with database.session() as session:
                session.add(Event(camera_id="bejarat", object_type="person", confidence=0.9))
                raise RuntimeError("hoppá")

        with database.session() as session:
            assert session.scalars(select(Event)).all() == []

    def test_faces_are_deleted_with_the_event(self, database):
        with database.session() as session:
            event = Event(camera_id="bejarat", object_type="person", confidence=0.9)
            event.faces.append(FaceEvent(person_name="Anna", similarity=0.8))
            session.add(event)

        with database.session() as session:
            session.delete(session.scalars(select(Event)).one())

        with database.session() as session:
            assert session.scalars(select(FaceEvent)).all() == []

    def test_events_can_be_filtered_by_time(self, database):
        now = datetime(2026, 8, 21, 12, 0, 0)
        with database.session() as session:
            session.add(Event(camera_id="a", object_type="person", timestamp=now))
            session.add(Event(camera_id="a", object_type="dog", timestamp=now - timedelta(days=2)))

        with database.session() as session:
            recent = session.scalars(
                select(Event).where(Event.timestamp >= now - timedelta(days=1))
            ).all()

        assert [event.object_type for event in recent] == ["person"]


class TestSerialization:
    def test_event_dict_contains_the_image_url(self, database):
        with database.session() as session:
            session.add(
                Event(
                    camera_id="bejarat",
                    object_type="person",
                    confidence=0.912,
                    image_path="/tmp/kep.jpg",
                )
            )

        with database.session() as session:
            data = session.scalars(select(Event)).one().to_dict(include_faces=True)

        assert data["camera_id"] == "bejarat"
        assert data["confidence"] == 0.912
        assert data["image_url"].endswith("/image")
        assert data["faces"] == []

    def test_face_dict_marks_known_and_unknown(self, database):
        with database.session() as session:
            event = Event(camera_id="a", object_type="person")
            event.faces.append(FaceEvent(person_name="Anna", similarity=0.9))
            event.faces.append(FaceEvent(person_name="unknown", similarity=0.1))
            session.add(event)

        with database.session() as session:
            faces = session.scalars(select(FaceEvent)).all()
            flags = {face.person_name: face.to_dict()["is_known"] for face in faces}

        assert flags == {"Anna": True, "unknown": False}
