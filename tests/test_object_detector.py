"""Az ObjectDetector tesztjei, valódi modell letöltése nélkül."""

from __future__ import annotations

import pytest

from core.config import DetectionConfig
from detection.object_detector import (
    Detection,
    DetectorError,
    ObjectDetector,
    category_for,
)
from tests.conftest import FakeBox, FakeYolo


class TestCategories:
    @pytest.mark.parametrize(
        ("label", "expected"),
        [
            ("person", "person"),
            ("dog", "animal"),
            ("cat", "animal"),
            ("bird", "animal"),
            ("car", "object"),
            ("backpack", "object"),
        ],
    )
    def test_category_for(self, label, expected):
        assert category_for(label) == expected


class TestDetect:
    def test_returns_detections_sorted_by_confidence(self, detection_config, fake_model):
        detector = ObjectDetector(detection_config, model=fake_model)

        detections = detector.detect(image=None)

        assert [d.label for d in detections] == ["person", "car", "person"]
        assert [d.percent for d in detections] == [92, 71, 55]
        assert detections[0].bbox == (10, 20, 60, 120)
        assert detections[0].category == "person"

    def test_only_configured_classes_are_requested_from_the_model(
        self, detection_config, fake_model
    ):
        """A szűrést már a modellnek átadjuk, hogy fölöslegesen ne dolgozzon."""
        detector = ObjectDetector(detection_config, model=fake_model)

        detector.detect(image=None)

        # person=0, car=2, dog=16 a hamis modell névtáblájában
        assert fake_model.calls[0]["classes"] == [0, 2, 16]
        assert fake_model.calls[0]["max_det"] == detection_config.max_detections

    def test_model_runs_with_the_lowest_threshold(self, detection_config, fake_model):
        """A modell a legkisebb küszöbbel fut, a pontos szűrés utólag történik."""
        config = DetectionConfig(**{**vars(detection_config), "person_confidence": 0.8})
        detector = ObjectDetector(config, model=fake_model)

        detector.detect(image=None)

        assert fake_model.calls[0]["conf"] == 0.4  # a legkisebb küszöb

    def test_category_thresholds_filter_results(self, detection_config, fake_model):
        """A 0.55-ös személy találat kiesik, ha a személy küszöb 0.6."""
        config = DetectionConfig(**{**vars(detection_config), "person_confidence": 0.6})
        detector = ObjectDetector(config, model=fake_model)

        detections = detector.detect(image=None)

        assert [d.label for d in detections] == ["person", "car"]

    def test_class_override_wins_over_category(self, detection_config, fake_model):
        config = DetectionConfig(
            **{**vars(detection_config), "class_confidence": (("car", 0.8),)}
        )
        detector = ObjectDetector(config, model=fake_model)

        assert [d.label for d in detector.detect(image=None)] == ["person", "person"]

    def test_max_detections_is_respected(self, detection_config, fake_model):
        config = DetectionConfig(**{**vars(detection_config), "max_detections": 2})
        detector = ObjectDetector(config, model=fake_model)

        assert len(detector.detect(image=None)) == 2

    def test_empty_result_is_handled(self, detection_config):
        detector = ObjectDetector(detection_config, model=FakeYolo(boxes=[]))

        assert detector.detect(image=None) == []

    def test_detect_without_loading_raises(self, detection_config):
        with pytest.raises(DetectorError, match="nincs betöltve"):
            ObjectDetector(detection_config).detect(image=None)

    def test_model_failure_is_wrapped(self, detection_config, fake_model):
        def boom(*args, **kwargs):
            raise RuntimeError("elszállt a modell")

        fake_model.predict = boom
        detector = ObjectDetector(detection_config, model=fake_model)

        with pytest.raises(DetectorError, match="elszállt a modell"):
            detector.detect(image=None)


class TestClassResolution:
    def test_unknown_class_is_skipped_with_a_warning(self, detection_config, fake_model, caplog):
        config = DetectionConfig(**{**vars(detection_config), "classes": ("person", "sarkany")})

        with caplog.at_level("WARNING"):
            ObjectDetector(config, model=fake_model)

        assert "sarkany" in caplog.text

    def test_no_known_class_is_an_error(self, detection_config, fake_model):
        config = DetectionConfig(**{**vars(detection_config), "classes": ("sarkany", "egyszarvu")})

        with pytest.raises(DetectorError, match="egyetlen eleme sem"):
            ObjectDetector(config, model=fake_model)

    def test_is_loaded_flag(self, detection_config, fake_model):
        assert ObjectDetector(detection_config, model=fake_model).is_loaded
        assert not ObjectDetector(detection_config).is_loaded


class TestDetectionValue:
    def test_caption_shows_label_and_percent(self):
        detection = Detection("person", 0.874, (0, 0, 10, 10), "person")

        assert detection.percent == 87
        assert detection.caption == "person 87%"
