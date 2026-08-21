"""Felismerési réteg.

Tervezett felelősség:
- objektum-, állat- és személyfelismerés YOLOv8 modellel (2. fázis)
- arcfelismerés és arcmentés known/unknown bontásban (3. fázis)

Állapot: interfész vázlat, megvalósítás nélkül.
"""

from detection.face_recognizer import FaceMatch, FaceRecognizer
from detection.object_detector import Detection, ObjectDetector

__all__ = ["Detection", "FaceMatch", "FaceRecognizer", "ObjectDetector"]
