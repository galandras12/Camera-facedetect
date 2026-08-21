"""Objektum-, állat- és személyfelismerés YOLOv8-cal.

A modell (alapértelmezés: ``yolov8n.pt``) betöltése lusta: csak a ``load()``
hívásakor történik meg, hogy a konfiguráció ellenőrzése és a tesztek ne
függjenek a nehéz csomagoktól.

Csak a ``detection.classes`` listában megadott osztályok kerülnek
feldolgozásra: ezeket már a modellnek is átadjuk szűrésre, így a felesleges
osztályokkal a modell sem foglalkozik.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from core.config import DetectionConfig

logger = logging.getLogger(__name__)

# A COCO készlet állat osztályai - ezekre az "animal" küszöb vonatkozik.
ANIMAL_CLASSES = frozenset(
    {"bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe"}
)
PERSON_CLASS = "person"


def category_for(label: str) -> str:
    """Egy osztálynév besorolása: ``person`` / ``animal`` / ``object``."""
    if label == PERSON_CLASS:
        return "person"
    if label in ANIMAL_CLASSES:
        return "animal"
    return "object"


class DetectorError(RuntimeError):
    """A modell nem tölthető be vagy nem futtatható."""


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

    @property
    def percent(self) -> int:
        return int(round(self.confidence * 100))

    @property
    def caption(self) -> str:
        """A képre írt felirat: osztálynév és százalék."""
        return f"{self.label} {self.percent}%"


class ObjectDetector:
    """YOLOv8 alapú detektor egyetlen kamerához.

    Kameránként külön példányt (és külön modellt) érdemes használni: az
    ultralytics ``predict`` hívása nem szálbiztos, közös példánnyal a kamerák
    egymásra várnának. A ``yolov8n`` súlyfájl néhány MB, így a külön példány
    ára elenyésző a függetlenséghez képest.
    """

    def __init__(self, config: DetectionConfig, model: Any | None = None) -> None:
        """:param model: előre betöltött modell (teszteléshez); egyébként ``load()``."""
        self.config = config
        self._model = model
        self._class_ids: list[int] | None = None
        self._names: dict[int, str] = {}
        if model is not None:
            self._resolve_classes()

    # -- betöltés -----------------------------------------------------------
    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def load(self) -> "ObjectDetector":
        """Betölti a YOLO modellt a memóriába (idempotens)."""
        if self._model is not None:
            return self

        try:
            from ultralytics import YOLO
        except ImportError as error:  # pragma: no cover - a csomag a requirementsben van
            raise DetectorError(
                "Az ultralytics csomag nincs telepítve. Telepítsd: "
                "pip install -r requirements.txt"
            ) from error

        try:
            model = YOLO(self.config.model_path)
        except Exception as error:
            raise DetectorError(
                f"A YOLO modell betöltése sikertelen ({self.config.model_path}): {error}. "
                "Ellenőrizd a detection.model_path értékét; az alapértelmezett "
                "'yolov8n.pt' első használatkor letöltődik, ehhez internet kell."
            ) from error

        self._model = model
        self._resolve_classes()
        logger.info(
            "YOLO modell betöltve: %s (%s) | figyelt osztályok: %s",
            self.config.model_path, self.config.device, ", ".join(self.config.classes),
        )
        return self

    def _resolve_classes(self) -> None:
        """A konfigurált osztálynevekből modellbeli indexeket készít."""
        names = getattr(self._model, "names", {}) or {}
        self._names = {int(index): str(name) for index, name in dict(names).items()}
        by_name = {name.lower(): index for index, name in self._names.items()}

        class_ids: list[int] = []
        unknown: list[str] = []
        for label in self.config.classes:
            if label in by_name:
                class_ids.append(by_name[label])
            else:
                unknown.append(label)

        if unknown:
            logger.warning(
                "A modell nem ismeri ezeket az osztályokat, kimaradnak: %s. "
                "Elérhető nevek pl.: %s",
                ", ".join(unknown),
                ", ".join(sorted(by_name)[:10]),
            )
        if not class_ids:
            raise DetectorError(
                "A detection.classes egyetlen eleme sem szerepel a modell "
                f"osztályai között: {', '.join(self.config.classes)}"
            )
        self._class_ids = sorted(class_ids)

    # -- futtatás -----------------------------------------------------------
    def detect(self, image: Any) -> list[Detection]:
        """Felismerések egy képkockán, a konfigurált küszöbök felett.

        :raises DetectorError: ha a modell nincs betöltve vagy hibára fut
        """
        if self._model is None:
            raise DetectorError("A modell nincs betöltve. Hívd meg előbb a load() metódust.")

        try:
            results = self._model.predict(
                image,
                classes=self._class_ids,
                conf=self.config.min_confidence,
                device=self.config.device,
                max_det=self.config.max_detections,
                verbose=False,
            )
        except Exception as error:
            raise DetectorError(f"A detektálás hibára futott: {error}") from error

        if not results:
            return []
        return self._to_detections(results[0])

    def _to_detections(self, result: Any) -> list[Detection]:
        """A modell kimenetét saját ``Detection`` objektumokká alakítja."""
        detections: list[Detection] = []
        for box in getattr(result, "boxes", []) or []:
            label = self._names.get(int(box.cls), str(int(box.cls)))
            confidence = float(box.conf)
            category = category_for(label)
            # Osztályonkénti (vagy kategória szintű) küszöb: a modellt a
            # legkisebb küszöbbel engedtük futni, itt szűrünk pontosan.
            if confidence < self.config.confidence_for(label, category):
                continue
            x1, y1, x2, y2 = (int(round(value)) for value in box.xyxy[0].tolist())
            detections.append(
                Detection(
                    label=label,
                    confidence=confidence,
                    bbox=(x1, y1, x2, y2),
                    category=category,
                )
            )
        detections.sort(key=lambda item: item.confidence, reverse=True)
        return detections[: self.config.max_detections]
