"""Esemény- és arcképek mentése a lemezre.

Az útvonalak a ``StorageConfig``-ból jönnek, így a mentés helye kizárólag
konfigurációból vezérelt. A képek kamera és dátum szerint rendeződnek, hogy
egy hosszabb futás után is átlátható maradjon a mappa:

    events/<kamera>/<ÉÉÉÉ-HH-NN>/<ÓÓPPMM>_<cimke>.jpg
"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import cv2

from core.config import StorageConfig

logger = logging.getLogger(__name__)

_UNSAFE = re.compile(r"[^\w.\-]+", re.UNICODE)


def safe_name(value: str, fallback: str = "ismeretlen") -> str:
    """Fájlnévbe illő változat egy tetszőleges szövegből."""
    cleaned = _UNSAFE.sub("_", (value or "").strip()).strip("_")
    return cleaned or fallback


class FileStore:
    """Esemény- és arcképek mentése a konfigurált mappákba."""

    def __init__(self, config: StorageConfig, jpeg_quality: int = 85) -> None:
        self.config = config
        self.jpeg_quality = jpeg_quality

    # -- esemény képek ------------------------------------------------------
    def event_image_path(self, camera_name: str, moment: datetime, label: str = "") -> Path:
        """A mentendő esemény-kép útvonala (kamera és dátum szerint rendezve)."""
        suffix = f"_{safe_name(label)}" if label else ""
        return (
            self.config.events_dir
            / safe_name(camera_name, "kamera")
            / moment.strftime("%Y-%m-%d")
            / f"{moment.strftime('%H%M%S')}{suffix}.jpg"
        )

    def save_event_image(
        self,
        camera_name: str,
        image: Any,
        moment: datetime | None = None,
        label: str = "",
    ) -> Path | None:
        """Elmenti egy esemény képét, és visszaadja a fájl útvonalát."""
        return self._write(self.event_image_path(camera_name, moment or datetime.now(), label), image)

    # -- arcképek -----------------------------------------------------------
    def save_face_image(
        self,
        image: Any,
        person_name: str | None,
        moment: datetime | None = None,
        camera_name: str = "",
    ) -> Path | None:
        """Elmenti egy arc képét az eseményhez tartozó mappába.

        Ezt akkor használjuk, ha az arcfelismerő maga nem mentett képet (mert
        például a ritkítás miatt kihagyta), de az eseményhez mégis kell egy.
        """
        moment = moment or datetime.now()
        target = self.event_image_path(
            camera_name, moment, f"arc_{safe_name(person_name or 'ismeretlen')}"
        )
        return self._write(target, image)

    # -- belső --------------------------------------------------------------
    def _write(self, path: Path, image: Any) -> Path | None:
        if image is None or getattr(image, "size", 1) == 0:
            return None
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            ok = cv2.imwrite(str(path), image, [int(cv2.IMWRITE_JPEG_QUALITY), self.jpeg_quality])
        except OSError as error:
            logger.error("A kép mentése sikertelen (%s): %s", path, error)
            return None
        if not ok:
            logger.error("A kép mentése sikertelen (%s)", path)
            return None
        return path
