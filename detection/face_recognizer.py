"""Arcfelismerés és arcmentés (interfész vázlat).

Megvalósítás: 3. fázis (InsightFace vagy face_recognition). Az ismert arcok
a ``StorageConfig.known_faces_dir``, az ismeretlenek az
``unknown_faces_dir`` mappába kerülnek.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.config import DetectionConfig, StorageConfig


@dataclass(frozen=True)
class FaceMatch:
    """Egy felismert arc és a hozzá tartozó azonosítás.

    :param bbox: (x1, y1, x2, y2) az arc helye a képkockán
    :param confidence: az arcdetektálás magabiztossága
    :param person_name: az ismert személy neve, vagy ``None``, ha ismeretlen
    :param similarity: a legjobb egyezés hasonlósági pontszáma
    """

    bbox: tuple[int, int, int, int]
    confidence: float
    person_name: str | None
    similarity: float


class FaceRecognizer:
    """Arcok detektálása, azonosítása és mentése."""

    def __init__(self, config: DetectionConfig, storage: StorageConfig) -> None:
        self.config = config
        self.storage = storage

    def load(self) -> None:
        """Betölti az arcfelismerő modellt és az ismert arcok adatbázisát."""
        raise NotImplementedError("Az arcfelismerés a 3. fázisban készül el.")

    def recognize(self, image: Any) -> list[FaceMatch]:
        """Megkeresi és azonosítja az arcokat egy képkockán."""
        raise NotImplementedError("Az arcfelismerés a 3. fázisban készül el.")

    def save_face(self, image: Any, match: FaceMatch) -> str:
        """Elmenti az arc kivágott képét, és visszaadja a fájl útvonalát."""
        raise NotImplementedError("Az arcmentés a 3. fázisban készül el.")
