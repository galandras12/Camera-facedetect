"""Az arcfelismerés és arcmentés tesztjei (valódi modell nélkül)."""

from __future__ import annotations

import re
import time

import numpy as np
import pytest

pytest.importorskip("cv2")

from core.config import FaceConfig  # noqa: E402
from detection.face_db import KnownFaceDatabase  # noqa: E402
from detection.face_embedder import FaceModelError, InsightFaceEmbedder  # noqa: E402
from detection.face_recognizer import FaceMatch, FaceRecognizer  # noqa: E402
from tests.conftest import FakeFace, FakeFaceApp  # noqa: E402

FILENAME_PATTERN = re.compile(r"^\d{8}-\d{6}_[\w-]+\.jpg$")


def embedding(*values: float) -> np.ndarray:
    vector = np.array(values, dtype=np.float32)
    return vector / np.linalg.norm(vector)


def frame(width: int = 640, height: int = 480):
    return np.full((height, width, 3), 90, dtype=np.uint8)


def build(face_config, face_storage, faces: list[FakeFace], known=None) -> FaceRecognizer:
    """Felismerő hamis modellel és előre feltöltött arcadatbázissal."""
    embedder = InsightFaceEmbedder(face_config, app=FakeFaceApp(faces))
    database = KnownFaceDatabase(
        known_dir=face_storage.known_faces_dir,
        cache_file=face_config.cache_file,
        model_pack=face_config.model_pack,
        match_threshold=face_config.match_threshold,
    )
    database.people = known or {}
    database.is_loaded = True
    return FaceRecognizer(face_config, face_storage, embedder=embedder, database=database).load()


class TestRecognize:
    def test_faces_are_searched_inside_person_boxes(self, face_config, face_storage):
        recognizer = build(face_config, face_storage, [FakeFace((10, 10, 50, 50), embedding(1, 0, 0))])

        matches = recognizer.recognize(frame(), [(100, 100, 300, 400)], "bejarat")

        assert len(matches) == 1
        assert recognizer.embedder._app.calls == 1, "csak a kivágáson futott a modell"

    def test_face_coordinates_are_mapped_back_to_the_full_frame(self, face_config, face_storage):
        """A kivágásban talált arc helyét a teljes képre kell visszaszámolni."""
        recognizer = build(face_config, face_storage, [FakeFace((10, 20, 50, 60), embedding(1, 0, 0))])
        person_box = (200, 100, 300, 400)  # 15% ráhagyással: bal 185, felső 55

        match = recognizer.recognize(frame(), [person_box], "bejarat")[0]

        assert match.bbox == (10 + 185, 20 + 55, 50 + 185, 60 + 55)

    def test_without_person_boxes_nothing_runs(self, face_config, face_storage):
        recognizer = build(face_config, face_storage, [FakeFace((10, 10, 50, 50), embedding(1, 0, 0))])

        assert recognizer.recognize(frame(), [], "bejarat") == []
        assert recognizer.embedder._app.calls == 0

    def test_known_person_is_identified(self, face_config, face_storage):
        recognizer = build(
            face_config,
            face_storage,
            [FakeFace((10, 10, 50, 50), embedding(1, 0, 0))],
            known={"Anna": [embedding(0.98, 0.02, 0)]},
        )

        match = recognizer.recognize(frame(), [(100, 100, 300, 400)], "bejarat")[0]

        assert match.is_known
        assert match.person_name == "Anna"
        assert match.percent > 90
        assert match.caption.startswith("Anna ")

    def test_unknown_person_is_reported_as_unknown(self, face_config, face_storage):
        recognizer = build(
            face_config,
            face_storage,
            [FakeFace((10, 10, 50, 50), embedding(0, 0, 1))],
            known={"Anna": [embedding(1, 0, 0)]},
        )

        match = recognizer.recognize(frame(), [(100, 100, 300, 400)], "bejarat")[0]

        assert not match.is_known
        assert match.person_name is None
        assert match.caption == "ismeretlen"

    def test_small_faces_are_skipped(self, face_config, face_storage):
        config = FaceConfig(**{**vars(face_config), "min_face_size": 100})
        recognizer = build(config, face_storage, [FakeFace((10, 10, 50, 50), embedding(1, 0, 0))])

        assert recognizer.recognize(frame(), [(100, 100, 300, 400)], "bejarat") == []

    def test_recognize_without_loading_raises(self, face_config, face_storage):
        recognizer = FaceRecognizer(
            face_config, face_storage, embedder=InsightFaceEmbedder(face_config, app=FakeFaceApp([]))
        )

        with pytest.raises(FaceModelError, match="nincs betöltve"):
            recognizer.recognize(frame(), [(0, 0, 100, 100)], "bejarat")


class TestSaving:
    def test_unknown_face_is_saved_with_timestamp_and_camera(self, face_config, face_storage):
        recognizer = build(face_config, face_storage, [FakeFace((10, 10, 50, 50), embedding(0, 0, 1))])

        recognizer.recognize(frame(), [(100, 100, 300, 400)], "bejarat")

        saved = list(face_storage.unknown_faces_dir.glob("*.jpg"))
        assert len(saved) == 1
        assert FILENAME_PATTERN.match(saved[0].name), saved[0].name
        assert saved[0].name.endswith("_bejarat.jpg")

    def test_unknown_saving_is_throttled(self, face_config, face_storage):
        """Ne szülessen fájl minden képkockán ugyanarról az ismeretlenről."""
        config = FaceConfig(**{**vars(face_config), "unknown_save_interval_seconds": 60})
        recognizer = build(config, face_storage, [FakeFace((10, 10, 50, 50), embedding(0, 0, 1))])

        for _ in range(5):
            recognizer.recognize(frame(), [(100, 100, 300, 400)], "bejarat")

        assert len(list(face_storage.unknown_faces_dir.glob("*.jpg"))) == 1

    def test_known_face_snapshot_goes_to_the_seen_subfolder(self, face_config, face_storage):
        """A friss kép nem kerülhet a referenciák közé."""
        recognizer = build(
            face_config,
            face_storage,
            [FakeFace((10, 10, 50, 50), embedding(1, 0, 0))],
            known={"Anna": [embedding(1, 0, 0)]},
        )

        recognizer.recognize(frame(), [(100, 100, 300, 400)], "bejarat")

        seen = list((face_storage.known_faces_dir / "Anna" / "seen").glob("*.jpg"))
        assert len(seen) == 1
        assert not list(face_storage.known_faces_dir.glob("Anna/*.jpg")), "a referenciák közé nem került"
        assert not list(face_storage.unknown_faces_dir.glob("*.jpg"))

    def test_known_face_is_saved_at_most_once_per_interval(self, face_config, face_storage):
        config = FaceConfig(**{**vars(face_config), "known_save_interval_minutes": 60})
        recognizer = build(
            config,
            face_storage,
            [FakeFace((10, 10, 50, 50), embedding(1, 0, 0))],
            known={"Anna": [embedding(1, 0, 0)]},
        )

        for _ in range(4):
            recognizer.recognize(frame(), [(100, 100, 300, 400)], "bejarat")

        assert len(list((face_storage.known_faces_dir / "Anna" / "seen").glob("*.jpg"))) == 1

    def test_saving_can_be_switched_off(self, face_config, face_storage):
        config = FaceConfig(**{**vars(face_config), "save_unknown": False, "save_known": False})
        recognizer = build(
            config,
            face_storage,
            [FakeFace((10, 10, 50, 50), embedding(0, 0, 1))],
            known={"Anna": [embedding(1, 0, 0)]},
        )

        recognizer.recognize(frame(), [(100, 100, 300, 400)], "bejarat")

        assert not list(face_storage.unknown_faces_dir.glob("*.jpg"))

    def test_saved_path_is_reported_on_the_match(self, face_config, face_storage):
        recognizer = build(face_config, face_storage, [FakeFace((10, 10, 50, 50), embedding(0, 0, 1))])

        match = recognizer.recognize(frame(), [(100, 100, 300, 400)], "bejarat")[0]

        assert match.saved_path is not None
        assert match.saved_path.endswith(".jpg")

    def test_save_tracker_is_shared_between_cameras(self, face_config, face_storage):
        """Az "óránként egy kép" szabály az egész rendszerre vonatkozik."""
        config = FaceConfig(**{**vars(face_config), "known_save_interval_minutes": 60})
        first = build(
            config,
            face_storage,
            [FakeFace((10, 10, 50, 50), embedding(1, 0, 0))],
            known={"Anna": [embedding(1, 0, 0)]},
        )
        second = FaceRecognizer(
            config,
            face_storage,
            embedder=InsightFaceEmbedder(
                config, app=FakeFaceApp([FakeFace((10, 10, 50, 50), embedding(1, 0, 0))])
            ),
            database=first.database,
            saver=first.saver,
        ).load()

        first.recognize(frame(), [(100, 100, 300, 400)], "bejarat")
        second.recognize(frame(), [(100, 100, 300, 400)], "udvar")

        assert len(list((face_storage.known_faces_dir / "Anna" / "seen").glob("*.jpg"))) == 1


class TestFaceMatchValue:
    def test_caption_and_percent(self):
        known = FaceMatch((0, 0, 10, 10), 0.9, "Anna", 0.812)
        unknown = FaceMatch((0, 0, 10, 10), 0.9, None, 0.2)

        assert known.percent == 81
        assert known.caption == "Anna 81%"
        assert unknown.caption == "ismeretlen"
        assert not unknown.is_known


class TestDeduplication:
    def test_the_same_face_from_overlapping_person_boxes_is_kept_once(self, face_config, face_storage):
        """Két átfedő person doboz kivágásában ugyanaz az arc látszik."""
        recognizer = build(face_config, face_storage, [FakeFace((10, 10, 60, 60), embedding(1, 0, 0))])

        # a két doboz eltolása ugyanoda esik: 100..300 és 105..305
        matches = recognizer.recognize(frame(), [(100, 100, 300, 400), (105, 100, 305, 400)], "bejarat")

        assert len(matches) == 1

    def test_distinct_faces_are_all_kept(self, face_config, face_storage):
        faces = [
            FakeFace((10, 10, 60, 60), embedding(1, 0, 0)),
            FakeFace((200, 10, 260, 70), embedding(0, 1, 0)),
        ]
        recognizer = build(face_config, face_storage, faces)

        matches = recognizer.recognize(frame(), [(100, 100, 400, 400)], "bejarat")

        assert len(matches) == 2
