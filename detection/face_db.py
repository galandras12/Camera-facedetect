"""Ismert arcok adatbázisa: referencia képek -> embeddingek, cache-eléssel.

A ``faces/known/<Név>/`` mappákban lévő képek a referenciák. Indításkor
ezekből készül egy-egy embedding, amit egy ``.pkl`` cache-be mentünk. A cache
egy ujjlenyomatot is tárol (fájlnevek, méretek, módosítási idők és a modell
neve): ha a mappa tartalma vagy a modell változik, a cache automatikusan
újraépül.

A ``<Név>/`` mappa **közvetlen** képfájljai számítanak referenciának. Az
almappák (pl. a futás közben mentett ``seen/`` képek) szándékosan kimaradnak,
nehogy egy rosszul sikerült pillanatkép rontsa el a személy referenciáit.
"""

from __future__ import annotations

import hashlib
import logging
import pickle
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)

# Több kamera egyszerre indul: az adatbázist csak egyszer építsük fel.
_LOAD_LOCK = threading.Lock()

IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".bmp", ".webp")
CACHE_VERSION = 1


@dataclass(frozen=True)
class FaceMatchResult:
    """Egy embedding összevetésének eredménye az ismert arcokkal."""

    name: str | None
    similarity: float

    @property
    def is_known(self) -> bool:
        return self.name is not None


@dataclass
class KnownFaceDatabase:
    """Ismert személyek embeddingjei, névvel indexelve."""

    known_dir: Path
    cache_file: Path
    model_pack: str
    match_threshold: float = 0.45
    people: dict[str, list[Any]] = field(default_factory=dict)
    is_loaded: bool = False

    # -- betöltés -----------------------------------------------------------
    @property
    def names(self) -> list[str]:
        return sorted(self.people)

    @property
    def face_count(self) -> int:
        return sum(len(items) for items in self.people.values())

    def reference_images(self) -> dict[str, list[Path]]:
        """Személyenként a referencia képek (csak a névmappa saját fájljai)."""
        if not self.known_dir.is_dir():
            return {}
        result: dict[str, list[Path]] = {}
        for person_dir in sorted(self.known_dir.iterdir()):
            if not person_dir.is_dir() or person_dir.name.startswith("."):
                continue
            images = sorted(
                path
                for path in person_dir.iterdir()
                if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
            )
            if images:
                result[person_dir.name] = images
        return result

    def fingerprint(self) -> str:
        """A referencia képek és a modell alapján képzett ujjlenyomat."""
        hasher = hashlib.sha256()
        hasher.update(f"v{CACHE_VERSION}|{self.model_pack}".encode("utf-8"))
        for name, images in sorted(self.reference_images().items()):
            hasher.update(name.encode("utf-8"))
            for image in images:
                stat = image.stat()
                hasher.update(f"|{image.name}:{stat.st_size}:{stat.st_mtime_ns}".encode("utf-8"))
        return hasher.hexdigest()

    def load(self, embedder: Any, use_cache: bool = True) -> "KnownFaceDatabase":
        """Betölti az ismert arcokat: cache-ből, vagy újraépítve."""
        with _LOAD_LOCK:
            return self._load(embedder, use_cache)

    def _load(self, embedder: Any, use_cache: bool) -> "KnownFaceDatabase":
        current = self.fingerprint()

        if use_cache:
            cached = self._read_cache()
            if cached is not None and cached.get("fingerprint") == current:
                self.people = cached["people"]
                self.is_loaded = True
                logger.info(
                    "Ismert arcok a cache-ből: %d személy, %d arc (%s)",
                    len(self.people), self.face_count, self.cache_file.name,
                )
                return self

        self.people = self._build(embedder)
        self.is_loaded = True
        if use_cache:
            self._write_cache(current)
        return self

    def _build(self, embedder: Any) -> dict[str, list[Any]]:
        """Embeddingek készítése a referencia képekből."""
        import cv2

        people: dict[str, list[Any]] = {}
        references = self.reference_images()
        if not references:
            logger.info(
                "Nincs regisztrált arc a %s mappában. Vegyél fel valakit: "
                "python register_face.py --name \"Anna\" kep.jpg",
                self.known_dir,
            )
            return people

        for name, images in references.items():
            embeddings: list[Any] = []
            for image_path in images:
                image = cv2.imread(str(image_path))
                if image is None:
                    logger.warning("[%s] A kép nem olvasható: %s", name, image_path)
                    continue
                faces = embedder.faces(image)
                if not faces:
                    logger.warning(
                        "[%s] Nem található arc a referencia képen: %s", name, image_path.name
                    )
                    continue
                if len(faces) > 1:
                    logger.warning(
                        "[%s] Több arc van a képen (%d), a legnagyobbat használom: %s",
                        name, len(faces), image_path.name,
                    )
                largest = max(faces, key=lambda face: face.width * face.height)
                embeddings.append(largest.embedding)
            if embeddings:
                people[name] = embeddings
                logger.info("[%s] %d referencia arc betöltve.", name, len(embeddings))
            else:
                logger.warning("[%s] Egyetlen használható referencia kép sem volt.", name)
        return people

    # -- cache --------------------------------------------------------------
    def _read_cache(self) -> dict | None:
        if not self.cache_file.exists():
            return None
        try:
            with self.cache_file.open("rb") as handle:
                data = pickle.load(handle)
        except Exception as error:  # sérült vagy régi formátumú cache
            logger.warning("Az arc cache nem olvasható (%s), újraépítem: %s", self.cache_file, error)
            return None
        if not isinstance(data, dict) or "people" not in data:
            return None
        return data

    def _write_cache(self, fingerprint: str) -> None:
        try:
            self.cache_file.parent.mkdir(parents=True, exist_ok=True)
            with self.cache_file.open("wb") as handle:
                pickle.dump({"fingerprint": fingerprint, "people": self.people}, handle)
        except OSError as error:
            logger.warning("Az arc cache nem menthető (%s): %s", self.cache_file, error)

    def invalidate_cache(self) -> None:
        """Törli a cache fájlt, hogy a következő betöltés újraépítse."""
        self.cache_file.unlink(missing_ok=True)

    # -- keresés ------------------------------------------------------------
    def match(self, embedding: Any) -> FaceMatchResult:
        """A legjobban hasonlító ismert személy, ha a küszöb felett van.

        A hasonlóság koszinusz hasonlóság: mivel az embeddingek egységnyi
        hosszúak, ez egyszerű skaláris szorzat. 1.0 = azonos, 0.0 = független.
        """
        if not self.people:
            return FaceMatchResult(None, 0.0)

        best_name: str | None = None
        best_score = -1.0
        for name, embeddings in self.people.items():
            for known in embeddings:
                score = float(np.dot(known, embedding))
                if score > best_score:
                    best_name, best_score = name, score

        if best_score < self.match_threshold:
            return FaceMatchResult(None, max(best_score, 0.0))
        return FaceMatchResult(best_name, best_score)
