"""Az ismert arcok adatbázisának tesztjei (valódi modell nélkül)."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("cv2")

import cv2  # noqa: E402

from core.config import FaceConfig  # noqa: E402
from detection.face_db import KnownFaceDatabase  # noqa: E402
from detection.face_embedder import InsightFaceEmbedder  # noqa: E402
from tests.conftest import FakeFace, FakeFaceApp  # noqa: E402


def embedding(*values: float) -> np.ndarray:
    vector = np.array(values, dtype=np.float32)
    return vector / np.linalg.norm(vector)


def write_image(path, color=(120, 120, 120)):
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), np.full((80, 80, 3), color, dtype=np.uint8))
    return path


def make_embedder(face_config: FaceConfig, vector: np.ndarray) -> InsightFaceEmbedder:
    app = FakeFaceApp([FakeFace((10, 10, 70, 70), vector)])
    return InsightFaceEmbedder(face_config, app=app)


def make_db(face_storage, face_config, threshold: float = 0.45) -> KnownFaceDatabase:
    return KnownFaceDatabase(
        known_dir=face_storage.known_faces_dir,
        cache_file=face_config.cache_file,
        model_pack=face_config.model_pack,
        match_threshold=threshold,
    )


class TestReferenceScanning:
    def test_person_folders_become_references(self, face_storage, face_config):
        write_image(face_storage.known_faces_dir / "Anna" / "anna1.jpg")
        write_image(face_storage.known_faces_dir / "Anna" / "anna2.png")
        write_image(face_storage.known_faces_dir / "Bela" / "bela.jpg")

        references = make_db(face_storage, face_config).reference_images()

        assert set(references) == {"Anna", "Bela"}
        assert len(references["Anna"]) == 2

    def test_seen_snapshots_are_not_references(self, face_storage, face_config):
        """A futás közben mentett képek nem ronthatják el a referenciákat."""
        write_image(face_storage.known_faces_dir / "Anna" / "anna.jpg")
        write_image(face_storage.known_faces_dir / "Anna" / "seen" / "20260101-101010_bejarat.jpg")

        references = make_db(face_storage, face_config).reference_images()

        assert [path.name for path in references["Anna"]] == ["anna.jpg"]

    def test_non_image_files_are_ignored(self, face_storage, face_config):
        write_image(face_storage.known_faces_dir / "Anna" / "anna.jpg")
        (face_storage.known_faces_dir / "Anna" / "jegyzet.txt").write_text("szia")

        references = make_db(face_storage, face_config).reference_images()

        assert [path.name for path in references["Anna"]] == ["anna.jpg"]


class TestLoading:
    def test_embeddings_are_built_from_references(self, face_storage, face_config):
        write_image(face_storage.known_faces_dir / "Anna" / "anna.jpg")
        database = make_db(face_storage, face_config)

        database.load(make_embedder(face_config, embedding(1, 0, 0)))

        assert database.names == ["Anna"]
        assert database.face_count == 1
        assert database.is_loaded

    def test_reference_without_a_face_is_skipped(self, face_storage, face_config, caplog):
        write_image(face_storage.known_faces_dir / "Anna" / "anna.jpg")
        embedder = InsightFaceEmbedder(face_config, app=FakeFaceApp([]))

        with caplog.at_level("WARNING"):
            make_db(face_storage, face_config).load(embedder)

        assert "Nem található arc" in caplog.text

    def test_empty_known_dir_is_not_an_error(self, face_storage, face_config):
        database = make_db(face_storage, face_config)

        database.load(make_embedder(face_config, embedding(1, 0, 0)))

        assert database.people == {}


class TestCache:
    def test_second_load_comes_from_the_cache(self, face_storage, face_config):
        write_image(face_storage.known_faces_dir / "Anna" / "anna.jpg")
        embedder = make_embedder(face_config, embedding(1, 0, 0))
        make_db(face_storage, face_config).load(embedder)
        calls_after_build = embedder._app.calls

        second = make_db(face_storage, face_config)
        second.load(embedder)

        assert face_config.cache_file.exists()
        assert embedder._app.calls == calls_after_build, "a cache-ből nem kell újra futtatni a modellt"
        assert second.names == ["Anna"]

    def test_new_reference_image_rebuilds_the_cache(self, face_storage, face_config):
        write_image(face_storage.known_faces_dir / "Anna" / "anna.jpg")
        embedder = make_embedder(face_config, embedding(1, 0, 0))
        make_db(face_storage, face_config).load(embedder)
        calls_after_build = embedder._app.calls

        write_image(face_storage.known_faces_dir / "Bela" / "bela.jpg")
        second = make_db(face_storage, face_config)
        second.load(embedder)

        assert embedder._app.calls > calls_after_build, "a mappa változott, újra kell építeni"
        assert second.names == ["Anna", "Bela"]

    def test_changed_model_pack_rebuilds_the_cache(self, face_storage, face_config):
        write_image(face_storage.known_faces_dir / "Anna" / "anna.jpg")
        embedder = make_embedder(face_config, embedding(1, 0, 0))
        first = make_db(face_storage, face_config)
        first.load(embedder)
        fingerprint = first.fingerprint()

        other = KnownFaceDatabase(
            known_dir=face_storage.known_faces_dir,
            cache_file=face_config.cache_file,
            model_pack="buffalo_l",
        )

        assert other.fingerprint() != fingerprint

    def test_corrupt_cache_is_rebuilt(self, face_storage, face_config, caplog):
        write_image(face_storage.known_faces_dir / "Anna" / "anna.jpg")
        face_config.cache_file.parent.mkdir(parents=True, exist_ok=True)
        face_config.cache_file.write_bytes(b"ez nem pickle")

        with caplog.at_level("WARNING"):
            database = make_db(face_storage, face_config)
            database.load(make_embedder(face_config, embedding(1, 0, 0)))

        assert database.names == ["Anna"]

    def test_invalidate_cache_removes_the_file(self, face_storage, face_config):
        write_image(face_storage.known_faces_dir / "Anna" / "anna.jpg")
        database = make_db(face_storage, face_config)
        database.load(make_embedder(face_config, embedding(1, 0, 0)))

        database.invalidate_cache()

        assert not face_config.cache_file.exists()


class TestMatching:
    def test_similar_embedding_is_matched(self, face_storage, face_config):
        database = make_db(face_storage, face_config)
        database.people = {"Anna": [embedding(1, 0, 0)], "Bela": [embedding(0, 1, 0)]}

        result = database.match(embedding(0.95, 0.05, 0))

        assert result.name == "Anna"
        assert result.is_known
        assert result.similarity > 0.9

    def test_distant_embedding_stays_unknown(self, face_storage, face_config):
        database = make_db(face_storage, face_config)
        database.people = {"Anna": [embedding(1, 0, 0)]}

        result = database.match(embedding(0, 0, 1))

        assert result.name is None
        assert not result.is_known

    def test_threshold_decides(self, face_storage, face_config):
        strict = make_db(face_storage, face_config, threshold=0.99)
        strict.people = {"Anna": [embedding(1, 0, 0)]}
        loose = make_db(face_storage, face_config, threshold=0.2)
        loose.people = {"Anna": [embedding(1, 0, 0)]}

        probe = embedding(0.8, 0.6, 0)

        assert strict.match(probe).name is None
        assert loose.match(probe).name == "Anna"

    def test_empty_database_returns_unknown(self, face_storage, face_config):
        assert make_db(face_storage, face_config).match(embedding(1, 0, 0)).name is None
