"""Kép- és arcfájlok mentése a lemezre (interfész vázlat).

Megvalósítás: 4. fázis. Az útvonalak a ``StorageConfig``-ból jönnek, így
a mentés helye kizárólag konfigurációból vezérelt.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from core.config import StorageConfig


class FileStore:
    """Esemény- és arcképek mentése a konfigurált mappákba."""

    def __init__(self, config: StorageConfig) -> None:
        self.config = config

    def save_event_image(self, camera_name: str, image: Any, moment: datetime) -> str:
        """Elmenti egy esemény képét, és visszaadja a fájl útvonalát."""
        raise NotImplementedError("A fájlmentés a 4. fázisban készül el.")

    def save_face_image(self, image: Any, person_name: str | None, moment: datetime) -> str:
        """Elmenti egy arc képét a known/unknown mappába a név alapján."""
        raise NotImplementedError("A fájlmentés a 4. fázisban készül el.")
