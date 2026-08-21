"""Objektum-, állat- és személyfelismerés YOLOv8-cal (interfész vázlat).

Megvalósítás: 2. fázis (ultralytics + yolov8n.pt). A küszöbértékek és a
képkocka mintavételezés a ``DetectionConfig``-ból jönnek.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.config import DetectionConfig


@dataclass(frozen=True)
class Detection:
    """Egy felismert objektum egy képkockán.

    :param label: az osztály neve (pl. "person", "dog", "car")
    :param confidence: 0 és 1 közötti magabiztosság
    :param bbox: (x1, y1, x2, y2) képpont koordináták
    :param category: "person" / "animal" / "object" besorolás
    """

    label: str
    confidence: float
    bbox: tuple[int, int, int, int]
    category: str


class ObjectDetector:
    """YOLOv8 alapú detektor.

    Tervezett működés: a modell egyszer töltődik be, majd képkockánként
    hívható. A ``DetectionConfig.frame_sample_rate`` szabja meg, hogy
    minden hányadik képkockát dolgozzuk fel.
    """

    def __init__(self, config: DetectionConfig, model_path: str = "yolov8n.pt") -> None:
        self.config = config
        self.model_path = model_path

    def load(self) -> None:
        """Betölti a YOLO modellt a memóriába."""
        raise NotImplementedError("Az objektumfelismerés a 2. fázisban készül el.")

    def detect(self, image: Any) -> list[Detection]:
        """Felismerések egy képkockán, a konfigurált küszöbök felett."""
        raise NotImplementedError("Az objektumfelismerés a 2. fázisban készül el.")
