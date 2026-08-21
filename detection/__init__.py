"""Felismerési réteg.

Felelősség:
- objektum-, állat- és személyfelismerés YOLOv8 modellel (kész)
- arcfelismerés és arcmentés known/unknown bontásban (későbbi fázis)

A detektálás kameránként külön szálon fut, a kameraolvasástól függetlenül.
"""

from detection.drawing import draw_detections
from detection.face_recognizer import FaceMatch, FaceRecognizer
from detection.object_detector import (
    ANIMAL_CLASSES,
    Detection,
    DetectorError,
    ObjectDetector,
    category_for,
)
from detection.pipeline import DetectionPipeline
from detection.worker import (
    DetectionResult,
    DetectionResultStore,
    DetectionStats,
    DetectionWorker,
)

__all__ = [
    "ANIMAL_CLASSES",
    "Detection",
    "DetectionPipeline",
    "DetectionResult",
    "DetectionResultStore",
    "DetectionStats",
    "DetectionWorker",
    "DetectorError",
    "FaceMatch",
    "FaceRecognizer",
    "ObjectDetector",
    "category_for",
    "draw_detections",
]
