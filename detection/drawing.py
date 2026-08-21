"""Felismerések kirajzolása a képkockára (NVR-szerű megjelenés).

A keret és a felirat stílusa a Frigate-hez hasonló: vékony, élénk (alapból
borostyánsárga) keret, fölötte kitöltött hátterű felirat az osztály nevével
és a magabiztossággal százalékban.

Az arcok külön színt kapnak: az ismert személy zöld keretet a nevével, az
ismeretlen piros keretet "ismeretlen" felirattal.
"""

from __future__ import annotations

from typing import Any, Sequence

import cv2

from core.config import DetectionConfig, FaceConfig
from detection.face_recognizer import FaceMatch
from detection.object_detector import Detection

FONT = cv2.FONT_HERSHEY_SIMPLEX
LABEL_TEXT_COLOR = (0, 0, 0)  # sötét felirat a világos háttéren
_REFERENCE_WIDTH = 1280  # ehhez a szélességhez van hangolva az alap méretezés


def _scale_for(width: int) -> tuple[float, int, int, int]:
    """A kép szélességéhez igazított betű- és keretméret.

    Fix méretekkel egy 640 pixeles kamerán túl nagy, egy 2K-son pedig
    olvashatatlanul apró lenne a felirat, mert a böngésző a csempe méretére
    skálázza a képet.
    """
    ratio = max(0.5, min(width / _REFERENCE_WIDTH, 2.0))
    font_scale = 0.5 * ratio
    font_thickness = max(1, round(1.2 * ratio))
    box_thickness = max(2, round(2 * ratio))
    padding = max(3, round(4 * ratio))
    return font_scale, font_thickness, box_thickness, padding


def draw_detections(
    image: Any,
    detections: Sequence[Detection],
    config: DetectionConfig,
) -> Any:
    """A képkocka másolata a kirajzolt keretekkel és feliratokkal.

    Az eredeti képet nem módosítjuk: ugyanaz a képkocka több nézőnek is
    kimehet, és a tárolóban lévő kép sem változhat meg utólag.
    """
    if not detections:
        return image

    canvas = image.copy()
    height, width = canvas.shape[:2]
    color = config.box_color
    font_scale, font_thickness, box_thickness, padding = _scale_for(width)

    for detection in detections:
        x1, y1, x2, y2 = detection.bbox
        x1 = max(0, min(x1, width - 1))
        y1 = max(0, min(y1, height - 1))
        x2 = max(0, min(x2, width - 1))
        y2 = max(0, min(y2, height - 1))
        cv2.rectangle(canvas, (x1, y1), (x2, y2), color, box_thickness)
        _draw_label(
            canvas, detection.caption, (x1, y1), color, font_scale, font_thickness, padding
        )

    return canvas


def _draw_label(
    canvas: Any,
    text: str,
    anchor: tuple[int, int],
    color: tuple[int, int, int],
    font_scale: float,
    font_thickness: int,
    padding: int,
) -> None:
    """Kitöltött hátterű felirat a keret bal felső sarkához igazítva."""
    height, width = canvas.shape[:2]
    (text_width, text_height), baseline = cv2.getTextSize(text, FONT, font_scale, font_thickness)
    box_height = text_height + baseline + 2 * padding
    box_width = text_width + 2 * padding

    x, y = anchor
    # A felirat alapból a keret fölé kerül; ha ott nem fér el, a kereten belülre.
    top = y - box_height
    if top < 0:
        top = min(y, height - box_height)
    top = max(0, top)
    left = max(0, min(x, width - box_width))

    cv2.rectangle(canvas, (left, top), (left + box_width, top + box_height), color, cv2.FILLED)
    cv2.putText(
        canvas,
        text,
        (left + padding, top + box_height - baseline - padding + 1),
        FONT,
        font_scale,
        LABEL_TEXT_COLOR,
        font_thickness,
        cv2.LINE_AA,
    )


def draw_faces(
    image: Any,
    faces: Sequence[FaceMatch],
    config: FaceConfig,
) -> Any:
    """Arckeretek és nevek rajzolása a képkocka másolatára.

    Ismert arc: zöld keret a névvel és az egyezés százalékával.
    Ismeretlen arc: piros keret "ismeretlen" felirattal.
    """
    if not faces:
        return image

    canvas = image.copy()
    height, width = canvas.shape[:2]
    font_scale, font_thickness, box_thickness, padding = _scale_for(width)

    for face in faces:
        color = config.known_color if face.is_known else config.unknown_color
        x1, y1, x2, y2 = face.bbox
        x1 = max(0, min(x1, width - 1))
        y1 = max(0, min(y1, height - 1))
        x2 = max(0, min(x2, width - 1))
        y2 = max(0, min(y2, height - 1))
        cv2.rectangle(canvas, (x1, y1), (x2, y2), color, box_thickness)
        _draw_label(canvas, face.caption, (x1, y1), color, font_scale, font_thickness, padding)

    return canvas


def draw_overlay(
    image: Any,
    detections: Sequence[Detection],
    faces: Sequence[FaceMatch],
    detection_config: DetectionConfig,
    face_config: FaceConfig | None = None,
) -> Any:
    """Objektum- és arckeretek egy menetben, egyetlen képmásolattal."""
    canvas = image
    if detections and detection_config.draw_boxes:
        canvas = draw_detections(canvas, detections, detection_config)
    if faces and face_config is not None and face_config.draw_boxes:
        # Ha az objektumkeretek már készültek, azon a másolaton dolgozunk
        # tovább - így legfeljebb egy másolat készül képkockánként.
        if canvas is image:
            canvas = draw_faces(canvas, faces, face_config)
        else:
            _draw_faces_in_place(canvas, faces, face_config)
    return canvas


def _draw_faces_in_place(canvas: Any, faces: Sequence[FaceMatch], config: FaceConfig) -> None:
    """Arckeretek rajzolása egy már meglévő másolatra."""
    height, width = canvas.shape[:2]
    font_scale, font_thickness, box_thickness, padding = _scale_for(width)
    for face in faces:
        color = config.known_color if face.is_known else config.unknown_color
        x1, y1, x2, y2 = face.bbox
        x1 = max(0, min(x1, width - 1))
        y1 = max(0, min(y1, height - 1))
        x2 = max(0, min(x2, width - 1))
        y2 = max(0, min(y2, height - 1))
        cv2.rectangle(canvas, (x1, y1), (x2, y2), color, box_thickness)
        _draw_label(canvas, face.caption, (x1, y1), color, font_scale, font_thickness, padding)
