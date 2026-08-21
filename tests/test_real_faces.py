"""Valódi InsightFace modellel futó ellenőrzés.

Kihagyódik, ha az insightface nincs telepítve, vagy ha a modellcsomag nincs
letöltve helyben - így egy friss klónon sem bukik el, a fejlesztői gépen
viszont tényleg leellenőrzi az arcfelismerést.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("cv2")
insightface = pytest.importorskip("insightface")

import cv2  # noqa: E402

from core.config import FaceConfig  # noqa: E402
from detection.face_db import KnownFaceDatabase  # noqa: E402
from detection.face_embedder import InsightFaceEmbedder  # noqa: E402
from detection.face_recognizer import FaceRecognizer  # noqa: E402

MODEL_PACK = "buffalo_s"
MODEL_DIR = Path.home() / ".insightface" / "models" / MODEL_PACK
SAMPLE = Path(insightface.__file__).resolve().parent.parent / "ultralytics" / "assets" / "zidane.jpg"
if not SAMPLE.exists():  # az ultralytics minta képei mellette vannak telepítve
    try:
        import ultralytics

        SAMPLE = Path(ultralytics.__file__).resolve().parent / "assets" / "zidane.jpg"
    except ImportError:  # pragma: no cover
        SAMPLE = Path("nincs.jpg")

pytestmark = pytest.mark.skipif(
    not MODEL_DIR.is_dir() or not SAMPLE.exists(),
    reason=f"a(z) {MODEL_PACK} modellcsomag vagy a minta kép nem érhető el helyben",
)


@pytest.fixture(scope="module")
def config() -> FaceConfig:
    return FaceConfig(model_pack=MODEL_PACK, det_size=640, min_face_size=20)


@pytest.fixture(scope="module")
def embedder(config) -> InsightFaceEmbedder:
    return InsightFaceEmbedder(config).load()


@pytest.fixture(scope="module")
def photo():
    return cv2.imread(str(SAMPLE))


def test_faces_are_found_on_a_real_photo(embedder, photo):
    faces = embedder.faces(photo)

    assert len(faces) == 2, "a mintaképen két arc van"
    assert all(face.confidence > 0.5 for face in faces)
    assert all(face.embedding.shape == (512,) for face in faces)


def test_the_same_face_matches_itself(embedder, photo):
    """Ugyanaz az arc két kivágásból is ugyanaz kell legyen.

    A kivágásnál bőven kell ráhagyás: egy szorosan az arcra vágott képen a
    detektor már nem találja meg az arcot. Ezért dolgozik a rendszer a
    személy dobozából vett, ráhagyásos kivágással, nem magával az arccal.
    """
    face = embedder.faces(photo)[0]
    x1, y1, x2, y2 = face.bbox
    crop = photo[max(0, y1 - 60) : y2 + 60, max(0, x1 - 60) : x2 + 60]

    again = embedder.faces(crop)

    assert again, "a kivágott arcot is meg kell találni"
    similarity = float(np.dot(face.embedding, again[0].embedding))
    assert similarity > 0.8, f"az önmagával vett hasonlóság túl alacsony: {similarity:.2f}"


def test_a_tight_crop_loses_the_face(embedder, photo):
    """Dokumentált korlát: ráhagyás nélkül a detektor nem talál arcot."""
    face = embedder.faces(photo)[0]
    x1, y1, x2, y2 = face.bbox

    assert embedder.faces(photo[y1:y2, x1:x2]) == []


def test_two_different_people_do_not_match(embedder, photo):
    first, second = embedder.faces(photo)

    similarity = float(np.dot(first.embedding, second.embedding))

    assert similarity < 0.45, f"két különböző ember túl hasonló: {similarity:.2f}"


def test_registered_person_is_recognised(tmp_path, config, embedder, photo):
    """A teljes folyamat: referencia kép -> adatbázis -> felismerés."""
    from core.config import StorageConfig

    storage = StorageConfig(
        events_dir=tmp_path / "events",
        faces_dir=tmp_path / "faces",
        known_faces_dir=tmp_path / "faces" / "known",
        unknown_faces_dir=tmp_path / "faces" / "unknown",
    )
    storage.ensure_directories()

    # a bal oldali arcot regisztráljuk "Teszt Elek" néven
    face = sorted(embedder.faces(photo), key=lambda item: item.bbox[0])[0]
    x1, y1, x2, y2 = face.bbox
    reference = photo[max(0, y1 - 40) : y2 + 40, max(0, x1 - 40) : x2 + 40]
    person_dir = storage.known_faces_dir / "Teszt Elek"
    person_dir.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(person_dir / "ref.jpg"), reference)

    database = KnownFaceDatabase(
        known_dir=storage.known_faces_dir,
        cache_file=tmp_path / "cache.pkl",
        model_pack=config.model_pack,
        match_threshold=config.match_threshold,
    )
    recognizer = FaceRecognizer(
        FaceConfig(**{**vars(config), "cache_file": tmp_path / "cache.pkl"}),
        storage,
        embedder=embedder,
        database=database,
    ).load()

    height, width = photo.shape[:2]
    matches = recognizer.recognize(photo, [(0, 0, width, height)], "teszt")

    names = [match.person_name for match in matches]
    assert "Teszt Elek" in names, f"a regisztrált személyt nem ismerte fel: {names}"
    assert None in names, "a másik ember maradjon ismeretlen"
    # az ismeretlenről mentés készült, a regisztráltról pedig friss pillanatkép
    assert list((storage.unknown_faces_dir).glob("*.jpg"))
    assert list((person_dir / "seen").glob("*.jpg"))
