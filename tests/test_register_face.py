"""A register_face.py CLI tesztjei."""

from __future__ import annotations

import textwrap

import numpy as np
import pytest

pytest.importorskip("cv2")

import cv2  # noqa: E402

import register_face  # noqa: E402
from detection.face_db import KnownFaceDatabase  # noqa: E402
from detection.face_embedder import InsightFaceEmbedder  # noqa: E402
from tests.conftest import FakeFace, FakeFaceApp  # noqa: E402

CONFIG = """
app:
  log_level: "INFO"
cameras:
  - name: "bejarat"
    rtsp_url: "rtsp://10.0.0.1:554/stream1"
detection:
  enabled: false
faces:
  enabled: true
  cache_file: "faces/known/.embeddings.pkl"
storage:
  events_dir: "events"
  faces_dir: "faces"
"""


@pytest.fixture
def config_file(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text(textwrap.dedent(CONFIG), encoding="utf-8")
    return path


@pytest.fixture
def photo(tmp_path):
    path = tmp_path / "anna.jpg"
    cv2.imwrite(str(path), np.full((120, 120, 3), 150, dtype=np.uint8))
    return path


def run(config_file, *args: str) -> int:
    return register_face.main(
        ["--config", str(config_file), "--env", str(config_file.parent / ".env"), *args]
    )


def known_dir(config_file):
    return config_file.parent / "faces" / "known"


class TestRegister:
    def test_image_is_copied_into_the_person_folder(self, config_file, photo, capsys):
        exit_code = run(config_file, "--name", "Anna", "--no-verify", str(photo))

        assert exit_code == 0
        assert (known_dir(config_file) / "Anna" / "anna.jpg").is_file()

    def test_multiple_images_can_be_added(self, config_file, tmp_path, capsys):
        paths = []
        for index in range(3):
            path = tmp_path / f"kep{index}.jpg"
            cv2.imwrite(str(path), np.full((120, 120, 3), 100 + index, dtype=np.uint8))
            paths.append(str(path))

        run(config_file, "--name", "Anna", "--no-verify", *paths)

        assert len(list((known_dir(config_file) / "Anna").glob("*.jpg"))) == 3

    def test_same_filename_is_not_overwritten(self, config_file, photo, capsys):
        run(config_file, "--name", "Anna", "--no-verify", str(photo))
        run(config_file, "--name", "Anna", "--no-verify", str(photo))

        files = sorted(path.name for path in (known_dir(config_file) / "Anna").glob("*.jpg"))
        assert files == ["anna.jpg", "anna_1.jpg"]

    def test_registration_drops_the_cache(self, config_file, photo, capsys):
        cache = config_file.parent / "faces" / "known" / ".embeddings.pkl"
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes("régi cache".encode("utf-8"))

        run(config_file, "--name", "Anna", "--no-verify", str(photo))

        assert not cache.exists(), "a cache-nek újra kell épülnie az új referenciával"

    def test_missing_image_is_an_error(self, config_file, tmp_path, capsys):
        exit_code = run(config_file, "--name", "Anna", "--no-verify", str(tmp_path / "nincs.jpg"))

        assert exit_code == 1

    def test_unsafe_name_is_rejected(self, config_file, photo, capsys):
        exit_code = run(config_file, "--name", "../../etc", "--no-verify", str(photo))

        assert exit_code == 2
        # nem jött létre semmilyen mappa a nevekhez
        assert list(known_dir(config_file).iterdir()) == []

    def test_name_without_images_is_an_error(self, config_file, capsys):
        assert run(config_file, "--name", "Anna", "--no-verify") == 2

    def test_accented_names_are_allowed(self, config_file, photo, capsys):
        assert run(config_file, "--name", "Kovács Áron", "--no-verify", str(photo)) == 0
        assert (known_dir(config_file) / "Kovács Áron").is_dir()

    def test_verification_rejects_a_photo_without_a_face(self, config_file, photo, monkeypatch, capsys):
        """A modell ellenőrzi, hogy tényleg van-e arc a képen."""

        def fake_build(config, verify):
            database = KnownFaceDatabase(
                known_dir=config.storage.known_faces_dir,
                cache_file=config.faces.cache_file,
                model_pack=config.faces.model_pack,
            )
            return database, InsightFaceEmbedder(config.faces, app=FakeFaceApp([]))

        monkeypatch.setattr(register_face, "build_database", fake_build)

        exit_code = run(config_file, "--name", "Anna", str(photo))

        person_dir = known_dir(config_file) / "Anna"
        assert exit_code == 1
        assert not person_dir.exists() or not list(person_dir.glob("*.jpg"))

    def test_verification_accepts_a_photo_with_a_face(self, config_file, photo, monkeypatch, capsys):
        vector = np.array([1.0, 0.0, 0.0], dtype=np.float32)

        def fake_build(config, verify):
            database = KnownFaceDatabase(
                known_dir=config.storage.known_faces_dir,
                cache_file=config.faces.cache_file,
                model_pack=config.faces.model_pack,
            )
            app = FakeFaceApp([FakeFace((10, 10, 90, 90), vector)])
            return database, InsightFaceEmbedder(config.faces, app=app)

        monkeypatch.setattr(register_face, "build_database", fake_build)

        exit_code = run(config_file, "--name", "Anna", str(photo))

        assert exit_code == 0
        assert (known_dir(config_file) / "Anna" / "anna.jpg").is_file()


class TestListAndRemove:
    def test_list_shows_registered_people(self, config_file, photo, capsys):
        run(config_file, "--name", "Anna", "--no-verify", str(photo))
        capsys.readouterr()

        run(config_file, "--list")

        output = capsys.readouterr().out
        assert "Anna" in output
        assert "1 referencia kép" in output

    def test_list_is_helpful_when_empty(self, config_file, capsys):
        run(config_file, "--list")

        assert "még senki nincs felvéve" in capsys.readouterr().out

    def test_remove_deletes_the_person(self, config_file, photo, capsys):
        run(config_file, "--name", "Anna", "--no-verify", str(photo))

        exit_code = run(config_file, "--remove", "Anna")

        assert exit_code == 0
        assert not (known_dir(config_file) / "Anna").exists()

    def test_removing_an_unknown_person_is_an_error(self, config_file, capsys):
        assert run(config_file, "--remove", "Senki") == 1

    def test_without_a_command_usage_is_printed(self, config_file, capsys):
        assert run(config_file) == 2
        assert "--list" in capsys.readouterr().out
