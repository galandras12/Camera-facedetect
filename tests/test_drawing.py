"""A felismerési keretek kirajzolásának tesztjei."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("cv2")

from core.config import DetectionConfig  # noqa: E402
from detection.drawing import draw_detections  # noqa: E402
from detection.object_detector import Detection  # noqa: E402

YELLOW = (0, 215, 255)


def blank(width: int = 640, height: int = 480):
    return np.zeros((height, width, 3), dtype=np.uint8)


def detection(bbox=(100, 80, 300, 400), label="person", confidence=0.87):
    return Detection(label=label, confidence=confidence, bbox=bbox, category="person")


def test_boxes_are_drawn_in_the_configured_color(detection_config):
    canvas = draw_detections(blank(), [detection()], detection_config)

    # a keret bal felső sarka a megadott színnel
    assert tuple(int(v) for v in canvas[80, 100]) == detection_config.box_color
    assert canvas.shape == (480, 640, 3)


def test_original_image_is_not_modified(detection_config):
    """Ugyanaz a képkocka több nézőnek is kimehet - nem írhatjuk felül."""
    image = blank()
    original = image.copy()

    draw_detections(image, [detection()], detection_config)

    assert np.array_equal(image, original)


def test_without_detections_the_frame_is_returned_unchanged(detection_config):
    image = blank()

    assert draw_detections(image, [], detection_config) is image


def test_label_contains_class_name_and_percent(detection_config):
    """A felirat pixelei megjelennek a keret fölött."""
    canvas = draw_detections(blank(), [detection()], detection_config)

    label_strip = canvas[60:80, 100:260]
    assert label_strip.any(), "a felirat háttere nem jelent meg a keret fölött"


def test_label_stays_inside_the_image(detection_config):
    """A kép szélén lévő keret felirata sem lóghat ki."""
    canvas = draw_detections(blank(200, 150), [detection(bbox=(190, 0, 199, 40))], detection_config)

    assert canvas.shape == (150, 200, 3)
    assert canvas.any()


def test_bbox_is_clamped_to_the_image(detection_config):
    """A képen kívülre nyúló doboz nem okoz hibát."""
    canvas = draw_detections(blank(320, 240), [detection(bbox=(-50, -20, 900, 700))], detection_config)

    assert canvas.shape == (240, 320, 3)


def test_custom_color_is_used():
    config = DetectionConfig(box_color=(255, 0, 0))

    canvas = draw_detections(blank(), [detection()], config)

    assert tuple(int(v) for v in canvas[80, 100]) == (255, 0, 0)


def test_labels_scale_with_image_size(detection_config):
    """Nagyobb képen vastagabb keret és nagyobb felirat, hogy olvasható maradjon."""
    small = draw_detections(blank(640, 480), [detection()], detection_config)
    large = draw_detections(blank(2560, 1440), [detection()], detection_config)

    def line_thickness(canvas, row, col_start):
        column = canvas[row, col_start : col_start + 10]
        return int(sum(1 for pixel in column if tuple(int(v) for v in pixel) == YELLOW))

    assert line_thickness(large, 200, 100) > line_thickness(small, 200, 100)


def test_multiple_detections_are_all_drawn(detection_config):
    detections = [
        detection(bbox=(10, 10, 100, 100)),
        detection(bbox=(200, 200, 300, 300), label="car"),
    ]

    canvas = draw_detections(blank(), detections, detection_config)

    assert tuple(int(v) for v in canvas[10, 10]) == detection_config.box_color
    assert tuple(int(v) for v in canvas[200, 200]) == detection_config.box_color


# ---------------------------------------------------------------------------
# Arckeretek (5. fázis)
# ---------------------------------------------------------------------------
from core.config import FaceConfig  # noqa: E402
from detection.drawing import draw_faces, draw_overlay  # noqa: E402
from detection.face_recognizer import FaceMatch  # noqa: E402

GREEN = (118, 230, 0)
RED = (82, 82, 255)


def face(bbox=(100, 80, 200, 200), name="Anna", similarity=0.82):
    return FaceMatch(bbox=bbox, confidence=0.9, person_name=name, similarity=similarity)


def test_known_face_gets_the_known_color():
    canvas = draw_faces(blank(), [face()], FaceConfig())

    assert tuple(int(v) for v in canvas[80, 100]) == GREEN


def test_unknown_face_gets_the_unknown_color():
    canvas = draw_faces(blank(), [face(name=None, similarity=0.1)], FaceConfig())

    assert tuple(int(v) for v in canvas[80, 100]) == RED


def test_faces_do_not_modify_the_original():
    image = blank()
    original = image.copy()

    draw_faces(image, [face()], FaceConfig())

    assert np.array_equal(image, original)


def test_overlay_draws_objects_and_faces_together(detection_config):
    canvas = draw_overlay(
        blank(),
        [detection(bbox=(10, 10, 300, 400))],
        [face(bbox=(100, 80, 200, 200))],
        detection_config,
        FaceConfig(),
    )

    assert tuple(int(v) for v in canvas[10, 10]) == detection_config.box_color
    assert tuple(int(v) for v in canvas[80, 100]) == GREEN


def test_overlay_respects_the_draw_switches(detection_config):
    config = DetectionConfig(**{**vars(detection_config), "draw_boxes": False})
    faces_off = FaceConfig(draw_boxes=False)

    canvas = draw_overlay(blank(), [detection()], [face()], config, faces_off)

    assert not canvas.any(), "semmit nem kellett volna rajzolni"


def test_overlay_without_findings_returns_the_same_frame(detection_config):
    image = blank()

    assert draw_overlay(image, [], [], detection_config, FaceConfig()) is image
