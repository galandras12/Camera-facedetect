"""Az init_db.py (létrehozás, ellenőrzés, migrálás) tesztjei."""

from __future__ import annotations

import textwrap

import pytest
from sqlalchemy import text

import init_db
from storage.database import Database
from storage.models import SCHEMA_VERSION

CONFIG = """
app:
  log_level: "INFO"
cameras:
  - name: "bejarat"
    rtsp_url: "rtsp://10.0.0.1:554/stream1"
detection:
  enabled: false
faces:
  enabled: false
storage:
  database_url: "sqlite:///data/teszt.db"
  events_dir: "events"
  faces_dir: "faces"
"""


@pytest.fixture
def config_file(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text(textwrap.dedent(CONFIG), encoding="utf-8")
    return path


def run(config_file, *args: str) -> int:
    return init_db.main(
        ["--config", str(config_file), "--env", str(config_file.parent / ".env"), *args]
    )


def open_database(config_file) -> Database:
    from core import load_config

    config = load_config(config_file, env_path=None)
    return Database(config.storage).connect()


class TestCreate:
    def test_database_and_tables_are_created(self, config_file):
        exit_code = run(config_file)

        assert exit_code == 0
        assert (config_file.parent / "data" / "teszt.db").is_file()
        database = open_database(config_file)
        assert database.table_names() == ["events", "face_events", "schema_version"]
        assert database.schema_version() == SCHEMA_VERSION
        database.dispose()

    def test_running_twice_is_safe(self, config_file):
        run(config_file)

        assert run(config_file) == 0

    def test_missing_config_is_reported(self, tmp_path, capsys):
        exit_code = init_db.main(["--config", str(tmp_path / "nincs.yaml")])

        assert exit_code == 2
        assert "Konfigurációs hiba" in capsys.readouterr().err


class TestInfo:
    def test_info_reports_a_current_schema(self, config_file, capsys):
        run(config_file)
        capsys.readouterr()

        run(config_file, "--info")

        output = capsys.readouterr().out
        assert "A séma naprakész." in output
        assert f"kód={SCHEMA_VERSION}" in output

    def test_info_lists_missing_columns(self, config_file, capsys):
        run(config_file)
        database = open_database(config_file)
        with database.engine.begin() as connection:
            connection.execute(text("ALTER TABLE events DROP COLUMN confidence"))
        database.dispose()
        capsys.readouterr()

        run(config_file, "--info")

        output = capsys.readouterr().out
        assert "Hiányzó oszlopok - events: confidence" in output
        assert "--migrate" in output


class TestMigrate:
    def test_missing_column_is_added(self, config_file, capsys):
        """Séma változás: az új oszlop adatvesztés nélkül kerül be."""
        run(config_file)
        database = open_database(config_file)
        with database.engine.begin() as connection:
            connection.execute(
                text("INSERT INTO events (camera_id, timestamp, object_type, confidence) "
                     "VALUES ('bejarat', '2026-08-21 12:00:00', 'person', 0.9)")
            )
            connection.execute(text("ALTER TABLE events DROP COLUMN image_path"))
        database.dispose()

        exit_code = run(config_file, "--migrate")

        assert exit_code == 0
        database = open_database(config_file)
        assert "image_path" in database.column_names("events")
        with database.engine.connect() as connection:
            rows = connection.execute(text("SELECT camera_id FROM events")).all()
        assert rows == [("bejarat",)], "a meglévő adat megmarad"
        database.dispose()

    def test_missing_table_is_created_by_migrate(self, config_file):
        run(config_file)
        database = open_database(config_file)
        with database.engine.begin() as connection:
            connection.execute(text("DROP TABLE face_events"))
        database.dispose()

        run(config_file, "--migrate")

        database = open_database(config_file)
        assert "face_events" in database.table_names()
        database.dispose()

    def test_migrate_on_a_current_schema_does_nothing(self, config_file):
        run(config_file)

        assert run(config_file, "--migrate") == 0


class TestReset:
    def test_reset_requires_confirmation(self, config_file, capsys):
        run(config_file)
        database = open_database(config_file)
        with database.engine.begin() as connection:
            connection.execute(
                text("INSERT INTO events (camera_id, timestamp, object_type, confidence) "
                     "VALUES ('bejarat', '2026-08-21 12:00:00', 'person', 0.9)")
            )
        database.dispose()

        exit_code = run(config_file, "--reset")

        assert exit_code == 2
        assert "--reset --yes" in capsys.readouterr().err
        database = open_database(config_file)
        with database.engine.connect() as connection:
            assert connection.execute(text("SELECT COUNT(*) FROM events")).scalar() == 1
        database.dispose()

    def test_reset_with_yes_clears_everything(self, config_file):
        run(config_file)
        database = open_database(config_file)
        with database.engine.begin() as connection:
            connection.execute(
                text("INSERT INTO events (camera_id, timestamp, object_type, confidence) "
                     "VALUES ('bejarat', '2026-08-21 12:00:00', 'person', 0.9)")
            )
        database.dispose()

        exit_code = run(config_file, "--reset", "--yes")

        assert exit_code == 0
        database = open_database(config_file)
        with database.engine.connect() as connection:
            assert connection.execute(text("SELECT COUNT(*) FROM events")).scalar() == 0
        assert database.schema_version() == SCHEMA_VERSION
        database.dispose()
