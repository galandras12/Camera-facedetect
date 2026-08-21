"""Arcfelismerés és arcmentés.

A folyamat: a YOLO által talált **person** dobozokat kivágjuk (kis ráhagyással),
és csak ezeken a kivágásokon futtatunk arcdetektálást. Ez két okból jobb, mint
a teljes képen keresni: kevesebb és kisebb képterületet kell átnézni, a
kivágásban pedig az arc arányaiban nagyobb, így pontosabb az embedding.

Mentési szabályok:
- **ismeretlen arc**: mentés a ``faces/unknown/`` mappába
  ``ideobelyeg_kamera.jpg`` néven, kameránként ritkítva
- **ismert arc**: a nevet naplózzuk, és csak ritkán (alapból óránként egyszer)
  mentünk friss képet a ``faces/known/<Név>/seen/`` mappába. Ez szándékosan
  almappa: a referencia képek a névmappa saját fájljai, így egy rossz szögből
  készült pillanatkép nem rontja el a személy referenciáit.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

from core.config import FaceConfig, StorageConfig
from detection.face_db import KnownFaceDatabase
from detection.face_embedder import DetectedFace, FaceModelError, InsightFaceEmbedder
from detection.object_detector import Detection

logger = logging.getLogger(__name__)

SEEN_SUBDIR = "seen"
UNKNOWN_LABEL = "ismeretlen"


@dataclass(frozen=True)
class FaceMatch:
    """Egy felismert arc és a hozzá tartozó azonosítás.

    :param bbox: (x1, y1, x2, y2) az arc helye a teljes képkockán
    :param confidence: az arcdetektálás magabiztossága
    :param person_name: az ismert személy neve, vagy ``None``, ha ismeretlen
    :param similarity: a legjobb egyezés hasonlósági pontszáma (0-1)
    """

    bbox: tuple[int, int, int, int]
    confidence: float
    person_name: str | None
    similarity: float
    saved_path: str | None = None

    @property
    def is_known(self) -> bool:
        return self.person_name is not None

    @property
    def percent(self) -> int:
        return int(round(self.similarity * 100))

    @property
    def caption(self) -> str:
        """A képre írt felirat: név és egyezés, vagy "ismeretlen"."""
        if self.person_name:
            return f"{self.person_name} {self.percent}%"
        return UNKNOWN_LABEL


class FaceSaveTracker:
    """Az arcképek mentése és a mentések ritkítása.

    Több kamera osztozik egy példányon, hogy az "ismert arcról óránként egy
    kép" szabály az egész rendszerre vonatkozzon, ne kameránként külön.
    """

    def __init__(self, config: FaceConfig, storage: StorageConfig) -> None:
        self.config = config
        self.storage = storage
        self._lock = threading.Lock()
        self._last_known_save: dict[str, float] = {}
        self._last_unknown_save: dict[str, float] = {}

    def should_save(self, match: "FaceMatch") -> bool:
        """Ritkítás: ne mentsünk minden képkockán ugyanarról."""
        now = time.time()
        with self._lock:
            if match.is_known:
                if not self.config.save_known:
                    return False
                last = self._last_known_save.get(match.person_name, 0.0)
                return now - last >= self.config.known_save_interval_seconds
            if not self.config.save_unknown:
                return False
            last = max(self._last_unknown_save.values(), default=0.0)
            return now - last >= self.config.unknown_save_interval_seconds

    def target_path(self, match: "FaceMatch", camera_name: str, moment: datetime) -> Path:
        """A mentendő fájl útvonala: ``ideobelyeg_kamera.jpg``."""
        stamp = moment.strftime("%Y%m%d-%H%M%S")
        filename = f"{stamp}_{camera_name or 'kamera'}.jpg"
        if match.is_known:
            return self.storage.known_faces_dir / match.person_name / SEEN_SUBDIR / filename
        return self.storage.unknown_faces_dir / filename

    def save(self, image: Any, match: "FaceMatch", camera_name: str = "") -> Path | None:
        """Elmenti az arc kivágott képét, ha a szabályok engedik."""
        if not self.should_save(match):
            return None

        crop = face_crop(image, match.bbox)
        if crop is None:
            return None

        path = self.target_path(match, camera_name, datetime.now())
        if not write_image(path, crop):
            return None

        with self._lock:
            if match.is_known:
                self._last_known_save[match.person_name] = time.time()
            else:
                self._last_unknown_save[camera_name] = time.time()

        if match.is_known:
            logger.info(
                "[%s] Ismert arc: %s (%d%%) - friss kép mentve: %s",
                camera_name, match.person_name, match.percent, path,
            )
        else:
            logger.info("[%s] Ismeretlen arc mentve: %s", camera_name, path)
        return path


def face_crop(image: Any, bbox: tuple[int, int, int, int], margin: float = 0.3) -> Any | None:
    """Az arc kivágása ráhagyással, hogy a mentett kép felismerhető legyen."""
    height, width = image.shape[:2]
    x1, y1, x2, y2 = bbox
    margin_x = int((x2 - x1) * margin)
    margin_y = int((y2 - y1) * margin)
    left = max(0, x1 - margin_x)
    top = max(0, y1 - margin_y)
    right = min(width, x2 + margin_x)
    bottom = min(height, y2 + margin_y)
    if right <= left or bottom <= top:
        return None
    return image[top:bottom, left:right]


def write_image(path: Path, image: Any) -> bool:
    """Kép mentése a lemezre, a mappát is létrehozva."""
    import cv2

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        return bool(cv2.imwrite(str(path), image))
    except OSError as error:
        logger.error("Az arckép mentése sikertelen (%s): %s", path, error)
        return False


class FaceRecognizer:
    """Arcok detektálása, azonosítása és mentése egy kamerához.

    Kameránként külön példány (és külön modell), mint az objektumfelismerőnél:
    így a kamerák nem várnak egymásra. Az ismert arcok adatbázisa és a mentést
    ritkító számláló viszont megosztható, hogy egyszer kelljen betölteni és
    globálisan érvényesüljön a mentési szabály.
    """

    def __init__(
        self,
        config: FaceConfig,
        storage: StorageConfig,
        embedder: InsightFaceEmbedder | None = None,
        database: KnownFaceDatabase | None = None,
        saver: FaceSaveTracker | None = None,
    ) -> None:
        self.config = config
        self.storage = storage
        self.embedder = embedder if embedder is not None else InsightFaceEmbedder(config)
        self.database = database if database is not None else KnownFaceDatabase(
            known_dir=storage.known_faces_dir,
            cache_file=config.cache_file,
            model_pack=config.model_pack,
            match_threshold=config.match_threshold,
        )
        self.saver = saver if saver is not None else FaceSaveTracker(config, storage)
        self._loaded = False

    # -- betöltés -----------------------------------------------------------
    @property
    def is_loaded(self) -> bool:
        return self._loaded

    @property
    def known_names(self) -> list[str]:
        return self.database.names

    def load(self) -> "FaceRecognizer":
        """Betölti az arcfelismerő modellt és az ismert arcokat."""
        if self._loaded:
            return self
        self.embedder.load()
        # Megosztott adatbázisnál csak az első kamera építi fel; a többi a
        # már betöltött embeddingeket használja.
        if not self.database.people or not self.database.is_loaded:
            self.database.load(self.embedder)
        self._loaded = True
        if self.database.people:
            logger.info(
                "Ismert arcok: %s (%d arc)",
                ", ".join(self.database.names), self.database.face_count,
            )
        return self

    # -- felismerés ---------------------------------------------------------
    def recognize(
        self,
        image: Any,
        person_boxes: Sequence[tuple[int, int, int, int]] | None = None,
        camera_name: str = "",
    ) -> list[FaceMatch]:
        """Arcok keresése és azonosítása.

        :param image: a teljes képkocka
        :param person_boxes: a YOLO "person" dobozai; ha üres, nincs mit nézni
        :param camera_name: a mentett fájlok nevéhez
        :raises FaceModelError: ha a modell nincs betöltve vagy hibára fut
        """
        if not self._loaded:
            raise FaceModelError("Az arcfelismerő nincs betöltve (hívd a load()-ot).")
        if image is None or not person_boxes:
            return []

        # Előbb minden kivágásból összeszedjük az arcokat, és csak utána
        # azonosítunk: az átfedő person dobozok miatt ugyanaz az arc több
        # kivágásban is megjelenhet, azt pedig felesleges kétszer feldolgozni
        # (és kétszer elmenteni).
        found: list[tuple[DetectedFace, tuple[int, int]]] = []
        for box in person_boxes:
            crop, offset = self._crop(image, box)
            if crop is None:
                continue
            for face in self.embedder.faces(crop):
                found.append((face, offset))

        matches: list[FaceMatch] = []
        for face, offset in self._deduplicate(found):
            matches.append(self._identify(face, offset, image, camera_name))
        return matches

    @staticmethod
    def _deduplicate(
        found: list[tuple[DetectedFace, tuple[int, int]]],
        overlap_threshold: float = 0.5,
    ) -> list[tuple[DetectedFace, tuple[int, int]]]:
        """Az átfedő kivágásokból származó azonos arcok kiszűrése."""
        kept: list[tuple[DetectedFace, tuple[int, int]]] = []
        for face, offset in sorted(found, key=lambda item: item[0].confidence, reverse=True):
            absolute = _shift(face.bbox, offset)
            if any(
                _iou(absolute, _shift(other.bbox, other_offset)) > overlap_threshold
                for other, other_offset in kept
            ):
                continue
            kept.append((face, offset))
        return kept

    def _identify(
        self,
        face: DetectedFace,
        offset: tuple[int, int],
        image: Any,
        camera_name: str,
    ) -> FaceMatch:
        """Egy arc azonosítása és - ha kell - mentése."""
        result = self.database.match(face.embedding)
        x1, y1, x2, y2 = face.bbox
        offset_x, offset_y = offset
        absolute = (x1 + offset_x, y1 + offset_y, x2 + offset_x, y2 + offset_y)

        match = FaceMatch(
            bbox=absolute,
            confidence=face.confidence,
            person_name=result.name,
            similarity=result.similarity,
        )

        saved = self.save_face(image, match, camera_name)
        if saved is None:
            return match
        return FaceMatch(
            bbox=match.bbox,
            confidence=match.confidence,
            person_name=match.person_name,
            similarity=match.similarity,
            saved_path=str(saved),
        )

    def _crop(
        self, image: Any, box: tuple[int, int, int, int]
    ) -> tuple[Any | None, tuple[int, int]]:
        """A személy doboz kivágása ráhagyással; visszaadja az eltolást is."""
        height, width = image.shape[:2]
        x1, y1, x2, y2 = box
        margin_x = int((x2 - x1) * self.config.crop_margin)
        margin_y = int((y2 - y1) * self.config.crop_margin)

        left = max(0, x1 - margin_x)
        top = max(0, y1 - margin_y)
        right = min(width, x2 + margin_x)
        bottom = min(height, y2 + margin_y)
        if right - left < self.config.min_face_size or bottom - top < self.config.min_face_size:
            return None, (0, 0)
        return image[top:bottom, left:right], (left, top)

    # -- mentés -------------------------------------------------------------
    def save_face(self, image: Any, match: FaceMatch, camera_name: str = "") -> Path | None:
        """Elmenti az arc képét, ha a ritkítási szabályok engedik."""
        return self.saver.save(image, match, camera_name)


def _shift(bbox: tuple[int, int, int, int], offset: tuple[int, int]) -> tuple[int, int, int, int]:
    """Kivágásbeli koordináták áthelyezése a teljes képre."""
    x1, y1, x2, y2 = bbox
    dx, dy = offset
    return x1 + dx, y1 + dy, x2 + dx, y2 + dy


def _iou(first: tuple[int, int, int, int], second: tuple[int, int, int, int]) -> float:
    """Két doboz átfedése (metszet / unió)."""
    left = max(first[0], second[0])
    top = max(first[1], second[1])
    right = min(first[2], second[2])
    bottom = min(first[3], second[3])
    if right <= left or bottom <= top:
        return 0.0

    intersection = (right - left) * (bottom - top)
    first_area = max(0, first[2] - first[0]) * max(0, first[3] - first[1])
    second_area = max(0, second[2] - second[0]) * max(0, second[3] - second[1])
    union = first_area + second_area - intersection
    return intersection / union if union > 0 else 0.0
