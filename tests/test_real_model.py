"""Valódi YOLOv8 modellel futó ellenőrzés.

Ez a teszt kihagyódik, ha az ultralytics nincs telepítve, vagy ha a súlyfájl
nem érhető el helyben - így egy friss klónon sem bukik el, viszont a
fejlesztői gépen tényleg leellenőrzi a teljes láncot.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("cv2")
ultralytics = pytest.importorskip("ultralytics")

import cv2  # noqa: E402

from core.config import DetectionConfig  # noqa: E402
from detection import ObjectDetector, draw_detections  # noqa: E402

MODEL_PATH = Path(__file__).resolve().parents[1] / "yolov8n.pt"
SAMPLE = Path(ultralytics.__file__).resolve().parent / "assets" / "bus.jpg"

pytestmark = pytest.mark.skipif(
    not MODEL_PATH.exists() or not SAMPLE.exists(),
    reason="a yolov8n.pt súlyfájl vagy a minta kép nem érhető el helyben",
)


@pytest.fixture(scope="module")
def detector() -> ObjectDetector:
    config = DetectionConfig(
        model_path=str(MODEL_PATH),
        classes=("person", "bus", "car"),
        person_confidence=0.5,
        object_confidence=0.4,
    )
    return ObjectDetector(config).load()


def test_people_and_bus_are_detected_on_a_real_photo(detector):
    image = cv2.imread(str(SAMPLE))

    detections = detector.detect(image)
    labels = [detection.label for detection in detections]

    assert "person" in labels
    assert "bus" in labels
    assert all(detection.confidence >= 0.4 for detection in detections)
    assert all(detection.category in {"person", "animal", "object"} for detection in detections)


def test_boxes_are_inside_the_image(detector):
    image = cv2.imread(str(SAMPLE))
    height, width = image.shape[:2]

    for detection in detector.detect(image):
        x1, y1, x2, y2 = detection.bbox
        assert 0 <= x1 < x2 <= width
        assert 0 <= y1 < y2 <= height


def test_drawing_on_a_real_detection_changes_the_image(detector):
    image = cv2.imread(str(SAMPLE))
    detections = detector.detect(image)

    drawn = draw_detections(image, detections, detector.config)

    assert drawn is not image
    assert (drawn != image).any()


def test_unlisted_classes_are_not_returned(detector):
    """A képen van kerékpár és tábla is, de azokat nem kértük."""
    image = cv2.imread(str(SAMPLE))

    labels = {detection.label for detection in detector.detect(image)}

    assert labels <= {"person", "bus", "car"}
