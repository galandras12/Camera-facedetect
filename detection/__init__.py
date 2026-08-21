"""Felismerési réteg.

Felelősség:
- objektum-, állat- és személyfelismerés YOLOv8 modellel
- arcfelismerés és arcmentés known/unknown bontásban (InsightFace)

A detektálás kameránként külön szálon fut, a kameraolvasástól függetlenül;
az arcfelismerés a "person" találatok kivágásain dolgozik.
"""

from detection.drawing import draw_detections, draw_faces, draw_overlay
from detection.face_db import FaceMatchResult, KnownFaceDatabase
from detection.face_embedder import DetectedFace, FaceModelError, InsightFaceEmbedder
from detection.face_recognizer import FaceMatch, FaceRecognizer, FaceSaveTracker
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
    "DetectedFace",
    "Detection",
    "DetectionPipeline",
    "DetectionResult",
    "DetectionResultStore",
    "DetectionStats",
    "DetectionWorker",
    "DetectorError",
    "FaceMatch",
    "FaceMatchResult",
    "FaceModelError",
    "FaceRecognizer",
    "FaceSaveTracker",
    "InsightFaceEmbedder",
    "KnownFaceDatabase",
    "ObjectDetector",
    "category_for",
    "draw_detections",
    "draw_faces",
    "draw_overlay",
]
