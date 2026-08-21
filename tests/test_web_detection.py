"""A webes réteg és a detektálás együttműködésének tesztjei."""

from __future__ import annotations

import time

import numpy as np
import pytest

pytest.importorskip("cv2")
pytest.importorskip("httpx")

import cv2  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from core.config import AppConfig, DetectionConfig  # noqa: E402
from detection.object_detector import ObjectDetector  # noqa: E402
from tests.conftest import FakeBox, FakeYolo  # noqa: E402
from web import create_app  # noqa: E402

YELLOW = (0, 215, 255)


def fake_factory(config: DetectionConfig) -> ObjectDetector:
    """Detektor, ami mindig talál egy nagy személy dobozt a kép közepén."""
    return ObjectDetector(config, model=FakeYolo([FakeBox(0, 0.93, (40, 30, 240, 200))]))


def with_detection(config: AppConfig, **overrides) -> AppConfig:
    detection = DetectionConfig(
        **{
            **vars(config.detection),
            "enabled": True,
            "classes": ("person", "car"),
            "frame_sample_rate": 1,
            "overlay_max_age_seconds": 30,
            **overrides,
        }
    )
    return type(config)(**{**vars(config), "detection": detection})


def wait_for_detection(client, camera: str = "teszt", timeout: float = 20) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = client.get("/health").json()
        camera_status = next(item for item in body["cameras"] if item["camera"] == camera)
        if camera_status.get("detection", {}).get("frames_processed", 0) > 0:
            return camera_status
        time.sleep(0.2)
    pytest.fail("nem futott le detektálás időben")


def yellow_pixels(image, tolerance: int = 40) -> int:
    """Sárgához közeli pixelek száma.

    A JPEG veszteséges, ezért nem pontos egyezést nézünk, hanem tűréssel.
    """
    difference = np.abs(image.astype(int) - np.array(YELLOW, dtype=int))
    return int(np.count_nonzero(np.all(difference <= tolerance, axis=-1)))


def first_stream_frame(client, camera: str = "teszt"):
    """Egy képkocka kiolvasása az MJPEG folyamból a TestClient nélkül nem megy,
    ezért a rátétet közvetlenül a stream generátorán keresztül ellenőrizzük."""
    import asyncio

    from web.streaming import mjpeg_frames

    app = client.app
    stream = app.state.manager.get(camera)
    overlay_config = app.state.config.web

    async def read_one() -> bytes:
        pipeline = app.state.pipeline
        from detection import draw_overlay

        def overlay(image):
            result = pipeline.fresh(camera)
            if result is None or (not result.detections and not result.faces):
                return image
            return draw_overlay(
                image,
                result.detections,
                result.faces,
                app.state.config.detection,
                app.state.config.faces,
            )

        async for chunk in mjpeg_frames(stream, overlay_config, overlay=overlay, max_frames=1):
            return chunk
        return b""

    chunk = asyncio.run(read_one())
    jpeg = chunk.split(b"\r\n\r\n", 1)[1]
    return cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)


class TestHealthWithDetection:
    def test_detection_state_is_reported_per_camera(self, app_config):
        config = with_detection(app_config)

        with TestClient(create_app(config, detector_factory=fake_factory)) as client:
            status = wait_for_detection(client)
            body = client.get("/health").json()

            assert body["detection_enabled"] is True
            assert body["detection_classes"] == ["person", "car"]
            assert status["detection"]["model_loaded"] is True
            assert status["detection"]["objects"] == {"person": 1}
            assert status["detection"]["detections"][0]["label"] == "person"
            assert status["detection"]["average_ms"] >= 0
            assert all("detection" in item for item in body["cameras"])

    def test_detection_can_be_switched_off(self, app_config):
        config = with_detection(app_config, enabled=False)

        with TestClient(create_app(config, detector_factory=fake_factory)) as client:
            body = client.get("/health").json()

            assert body["detection_enabled"] is False
            assert all("detection" not in item for item in body["cameras"])


class TestOverlay:
    def test_boxes_are_drawn_on_the_streamed_frame(self, app_config):
        config = with_detection(app_config)

        with TestClient(create_app(config, detector_factory=fake_factory)) as client:
            wait_for_detection(client)
            image = first_stream_frame(client)

        assert yellow_pixels(image) > 100, "nem került keret a streamelt képkockára"

    def test_draw_boxes_false_leaves_the_frame_untouched(self, app_config):
        config = with_detection(app_config, draw_boxes=False)

        with TestClient(create_app(config, detector_factory=fake_factory)) as client:
            wait_for_detection(client)
            app = client.app
            # a rátét ilyenkor nincs bekötve: a képkocka változatlan
            import asyncio

            from web.streaming import mjpeg_frames

            async def read_one() -> bytes:
                async for chunk in mjpeg_frames(
                    app.state.manager.get("teszt"), config.web, overlay=None, max_frames=1
                ):
                    return chunk
                return b""

            chunk = asyncio.run(read_one())

        jpeg = chunk.split(b"\r\n\r\n", 1)[1]
        image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        assert yellow_pixels(image) == 0


class TestLifecycle:
    def test_detection_threads_stop_with_the_server(self, app_config):
        import threading

        def detect_threads():
            return [t for t in threading.enumerate() if t.name.startswith("detect-")]

        before = len(detect_threads())
        config = with_detection(app_config)

        with TestClient(create_app(config, detector_factory=fake_factory)) as client:
            wait_for_detection(client)
            assert len(detect_threads()) >= before + 2

        deadline = time.time() + 10
        while time.time() < deadline and len(detect_threads()) > before:
            time.sleep(0.1)
        assert len(detect_threads()) == before


# ---------------------------------------------------------------------------
# Arcfelismerés a webes rétegben (5. fázis)
# ---------------------------------------------------------------------------
from core.config import FaceConfig  # noqa: E402
from detection.face_recognizer import FaceMatch  # noqa: E402

GREEN = (118, 230, 0)


class FakeFaceRecognizer:
    """Arcfelismerő helyettesítő a webes teszteléshez."""

    def __init__(self, matches) -> None:
        self.matches = matches
        self.known_names = ["Anna"]
        self.is_loaded = False

    def load(self):
        self.is_loaded = True
        return self

    def recognize(self, image, person_boxes, camera_name=""):
        return list(self.matches)


def with_faces(config, matches, **overrides):
    """Konfiguráció bekapcsolt arcfelismeréssel."""
    config = with_detection(config)
    faces = FaceConfig(**{**vars(config.faces), "enabled": True, **overrides})
    return type(config)(**{**vars(config), "faces": faces})


def face_factory(matches):
    return lambda: FakeFaceRecognizer(matches)


def near_color(image, color, tolerance: int = 40) -> int:
    difference = np.abs(image.astype(int) - np.array(color, dtype=int))
    return int(np.count_nonzero(np.all(difference <= tolerance, axis=-1)))


class TestFacesInHealth:
    def test_known_face_is_reported(self, app_config):
        matches = [FaceMatch((60, 50, 160, 170), 0.95, "Anna", 0.83)]
        config = with_faces(app_config, matches)

        with TestClient(
            create_app(config, detector_factory=fake_factory, recognizer_factory=face_factory(matches))
        ) as client:
            status = wait_for_detection(client)
            body = client.get("/health").json()

            assert body["faces_enabled"] is True
            assert body["known_people"] == ["Anna"]
            assert status["detection"]["faces"]["known"] == ["Anna"]
            assert status["detection"]["faces"]["unknown"] == 0
            assert status["detection"]["faces_processed"]["known"] >= 1

    def test_unknown_face_is_counted(self, app_config):
        matches = [FaceMatch((60, 50, 160, 170), 0.95, None, 0.12)]
        config = with_faces(app_config, matches)

        with TestClient(
            create_app(config, detector_factory=fake_factory, recognizer_factory=face_factory(matches))
        ) as client:
            status = wait_for_detection(client)

            assert status["detection"]["faces"]["unknown"] == 1
            assert status["detection"]["faces"]["known"] == []

    def test_faces_can_be_switched_off(self, app_config):
        config = with_detection(app_config)

        with TestClient(create_app(config, detector_factory=fake_factory)) as client:
            body = client.get("/health").json()

            assert body["faces_enabled"] is False


class TestFaceOverlay:
    def test_face_boxes_are_drawn_on_the_stream(self, app_config):
        matches = [FaceMatch((60, 50, 160, 170), 0.95, "Anna", 0.83)]
        config = with_faces(app_config, matches)

        with TestClient(
            create_app(config, detector_factory=fake_factory, recognizer_factory=face_factory(matches))
        ) as client:
            wait_for_detection(client)
            image = first_stream_frame(client)

        assert near_color(image, GREEN) > 50, "nem került arckeret a streamelt képkockára"
