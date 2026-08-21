"""A detektáló worker és a pipeline tesztjei (valódi modell nélkül)."""

from __future__ import annotations

import queue
import threading
import time

import pytest

from capture.camera import Frame
from capture.frame_store import FrameStore
from core.config import DetectionConfig
from detection.object_detector import Detection, DetectorError, ObjectDetector
from detection.pipeline import DetectionPipeline
from detection.worker import DetectionResultStore, DetectionWorker
from tests.conftest import FakeYolo


def make_frame(index: int = 1) -> Frame:
    return Frame(camera_name="teszt", image=[[index]], timestamp=time.time(), index=index)


def detector_with(config: DetectionConfig, **kwargs) -> ObjectDetector:
    return ObjectDetector(config, model=FakeYolo(**kwargs))


def wait_until(predicate, timeout: float = 5.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


def detection_threads() -> list[threading.Thread]:
    return [t for t in threading.enumerate() if t.name.startswith("detect-")]


class TestWorker:
    def test_processes_frames_from_the_queue(self, detection_config):
        frames: "queue.Queue[Frame]" = queue.Queue(maxsize=1)
        worker = DetectionWorker("teszt", frames, detector_with(detection_config), detection_config)

        with_worker = worker.start()
        try:
            frames.put(make_frame(7))
            assert wait_until(lambda: with_worker.latest() is not None)

            result = with_worker.latest()
            assert result.camera_name == "teszt"
            assert result.frame_index == 7
            assert [d.label for d in result.detections] == ["person"]
            assert result.duration_ms >= 0
            assert with_worker.stats.frames_processed == 1
            assert with_worker.stats.model_loaded
        finally:
            worker.stop()

    def test_frame_sample_rate_skips_frames(self, detection_config):
        """Minden 3. képkockát dolgozzuk fel, a többit eldobjuk."""
        config = DetectionConfig(**{**vars(detection_config), "frame_sample_rate": 3})
        frames: "queue.Queue[Frame]" = queue.Queue()
        worker = DetectionWorker("teszt", frames, detector_with(config), config).start()
        try:
            for index in range(1, 7):
                frames.put(make_frame(index))

            assert wait_until(lambda: worker.stats.frames_processed == 2)
            assert worker.stats.frames_skipped == 4
            assert worker.latest().frame_index == 6
        finally:
            worker.stop()

    def test_result_summary_counts_labels(self, detection_config, fake_model):
        frames: "queue.Queue[Frame]" = queue.Queue()
        detector = ObjectDetector(detection_config, model=fake_model)
        worker = DetectionWorker("teszt", frames, detector, detection_config).start()
        try:
            frames.put(make_frame())
            assert wait_until(lambda: worker.latest() is not None)

            assert worker.latest().summary() == {"person": 2, "car": 1}
        finally:
            worker.stop()

    def test_model_load_failure_stops_the_worker_with_a_message(self, detection_config):
        class FailingDetector(ObjectDetector):
            def load(self):
                raise DetectorError("nincs meg a súlyfájl")

        worker = DetectionWorker(
            "teszt", queue.Queue(), FailingDetector(detection_config), detection_config
        ).start()
        try:
            assert wait_until(lambda: worker.stats.last_error is not None)

            assert "nincs meg a súlyfájl" in worker.stats.last_error
            assert worker.stats.model_loaded is False
        finally:
            worker.stop()

    def test_detection_error_is_recorded_and_the_worker_survives(self, detection_config):
        model = FakeYolo()
        detector = ObjectDetector(detection_config, model=model)

        def boom(*args, **kwargs):
            raise RuntimeError("átmeneti hiba")

        model.predict = boom
        frames: "queue.Queue[Frame]" = queue.Queue()
        worker = DetectionWorker("teszt", frames, detector, detection_config).start()
        try:
            frames.put(make_frame())
            assert wait_until(lambda: worker.stats.errors >= 1)

            assert worker.is_running, "egy hibás képkocka nem állíthatja le a workert"
            assert "átmeneti hiba" in worker.stats.last_error
        finally:
            worker.stop()

    def test_stop_leaves_no_thread_running(self, detection_config):
        before = len(detection_threads())
        worker = DetectionWorker(
            "teszt", queue.Queue(), detector_with(detection_config), detection_config
        ).start()
        assert wait_until(lambda: worker.stats.model_loaded)

        worker.stop()

        assert wait_until(lambda: len(detection_threads()) == before)
        assert not worker.is_running


class TestResultStore:
    def test_results_are_kept_per_camera(self):
        store = DetectionResultStore()
        assert store.get("a") is None

        from detection.worker import DetectionResult

        store.publish(DetectionResult("a", (), 1, time.time(), 5.0))
        store.publish(DetectionResult("b", (), 2, time.time(), 5.0))

        assert store.get("a").frame_index == 1
        assert set(store.snapshot()) == {"a", "b"}


class TestPipeline:
    def test_a_worker_is_created_for_every_camera(self, detection_config):
        store = FrameStore()
        pipeline = DetectionPipeline(
            detection_config, ["egy", "ketto"], store,
            detector_factory=lambda config: detector_with(config),
        )

        assert pipeline.names == ["egy", "ketto"]
        assert pipeline.enabled

    def test_disabled_detection_creates_no_workers(self, detection_config):
        config = DetectionConfig(**{**vars(detection_config), "enabled": False})

        pipeline = DetectionPipeline(config, ["egy"], FrameStore())

        assert not pipeline.enabled
        assert len(pipeline) == 0
        assert pipeline.latest("egy") is None

    def test_frames_flow_from_the_store_to_the_workers(self, detection_config):
        store = FrameStore()
        pipeline = DetectionPipeline(
            detection_config, ["egy", "ketto"], store,
            detector_factory=lambda config: detector_with(config),
        )
        with pipeline:
            assert wait_until(lambda: all(s.model_loaded for s in pipeline.stats().values()))
            store.publish(Frame("egy", [[1]], time.time(), 1))
            store.publish(Frame("ketto", [[2]], time.time(), 1))

            assert wait_until(lambda: pipeline.latest("egy") is not None)
            assert wait_until(lambda: pipeline.latest("ketto") is not None)

    def test_cameras_are_independent(self, detection_config):
        """Egy lassú kamera detektálása nem tartja fel a másikat."""
        store = FrameStore()

        def factory(config):
            # az "egy" kamera modellje lassú, a "kettoé" gyors
            factory.calls += 1
            delay = 1.5 if factory.calls == 1 else 0.0
            return ObjectDetector(config, model=FakeYolo(delay=delay))

        factory.calls = 0
        pipeline = DetectionPipeline(detection_config, ["egy", "ketto"], store, detector_factory=factory)
        with pipeline:
            assert wait_until(lambda: all(s.model_loaded for s in pipeline.stats().values()))
            store.publish(Frame("egy", [[1]], time.time(), 1))
            store.publish(Frame("ketto", [[2]], time.time(), 1))

            # a gyors kamera nem várja meg a lassút
            assert wait_until(lambda: pipeline.latest("ketto") is not None, timeout=1.0)
            assert pipeline.latest("egy") is None

    def test_slow_worker_does_not_block_the_camera(self, detection_config):
        """A kamera oldalán a sor egy elemű: a régi képkocka eldobódik."""
        store = FrameStore()
        pipeline = DetectionPipeline(
            detection_config, ["egy"], store,
            detector_factory=lambda config: ObjectDetector(config, model=FakeYolo(delay=0.3)),
        )
        with pipeline:
            assert wait_until(lambda: all(s.model_loaded for s in pipeline.stats().values()))
            started = time.time()
            for index in range(1, 21):
                store.publish(Frame("egy", [[index]], time.time(), index))
            publish_duration = time.time() - started

            assert publish_duration < 0.5, "a publikálás nem várhat a detektálásra"
            assert wait_until(lambda: pipeline.latest("egy") is not None, timeout=5)

    def test_fresh_hides_stale_results(self, detection_config):
        config = DetectionConfig(**{**vars(detection_config), "overlay_max_age_seconds": 0.3})
        store = FrameStore()
        pipeline = DetectionPipeline(
            config, ["egy"], store, detector_factory=lambda cfg: detector_with(cfg)
        )
        with pipeline:
            assert wait_until(lambda: all(s.model_loaded for s in pipeline.stats().values()))
            store.publish(Frame("egy", [[1]], time.time(), 1))
            assert wait_until(lambda: pipeline.fresh("egy") is not None)

            time.sleep(0.4)
            assert pipeline.latest("egy") is not None
            assert pipeline.fresh("egy") is None, "az elavult keretet nem rajzoljuk ki"

    def test_stop_all_leaves_no_threads(self, detection_config):
        before = len(detection_threads())
        pipeline = DetectionPipeline(
            detection_config, ["egy", "ketto"], FrameStore(),
            detector_factory=lambda config: detector_with(config),
        ).start_all()
        assert wait_until(lambda: all(s.model_loaded for s in pipeline.stats().values()))

        pipeline.stop_all()

        assert wait_until(lambda: len(detection_threads()) == before)

    def test_unknown_worker_lookup(self, detection_config):
        pipeline = DetectionPipeline(
            detection_config, ["egy"], FrameStore(),
            detector_factory=lambda config: detector_with(config),
        )

        with pytest.raises(KeyError, match="Nincs detektáló worker"):
            pipeline.worker("nincs")


# ---------------------------------------------------------------------------
# Arcfelismerés a workerben (5. fázis)
# ---------------------------------------------------------------------------
class FakeRecognizer:
    """Arcfelismerő helyettesítő: rögzített találatokat ad vissza."""

    def __init__(self, faces=None, fail_load: bool = False, fail_recognize: bool = False) -> None:
        self._faces = faces or []
        self.fail_load = fail_load
        self.fail_recognize = fail_recognize
        self.calls: list[list] = []
        self.known_names: list[str] = ["Anna"]
        self.is_loaded = False

    def load(self):
        from detection.face_embedder import FaceModelError

        if self.fail_load:
            raise FaceModelError("nincs meg az arcmodell")
        self.is_loaded = True
        return self

    def recognize(self, image, person_boxes, camera_name=""):
        from detection.face_embedder import FaceModelError

        self.calls.append(list(person_boxes))
        if self.fail_recognize:
            raise FaceModelError("elszállt az arcfelismerés")
        return list(self._faces)


def person_detector(config: DetectionConfig) -> ObjectDetector:
    """Detektor, ami mindig egy személyt talál."""
    from tests.conftest import FakeBox

    return ObjectDetector(config, model=FakeYolo([FakeBox(0, 0.95, (50, 40, 150, 300))]))


class TestWorkerFaces:
    def test_faces_are_searched_on_person_boxes(self, detection_config):
        from detection.face_recognizer import FaceMatch

        recognizer = FakeRecognizer([FaceMatch((10, 10, 40, 40), 0.9, "Anna", 0.8)])
        frames: "queue.Queue[Frame]" = queue.Queue()
        worker = DetectionWorker(
            "teszt", frames, person_detector(detection_config), detection_config,
            face_recognizer=recognizer,
        ).start()
        try:
            frames.put(make_frame())
            assert wait_until(lambda: worker.latest() is not None)

            result = worker.latest()
            assert recognizer.calls == [[(50, 40, 150, 300)]]
            assert [face.person_name for face in result.faces] == ["Anna"]
            assert result.known_names == ["Anna"]
            assert worker.stats.known_faces == 1
            assert worker.stats.faces_enabled
        finally:
            worker.stop()

    def test_without_person_detections_no_face_search(self, detection_config):
        from tests.conftest import FakeBox

        recognizer = FakeRecognizer()
        detector = ObjectDetector(detection_config, model=FakeYolo([FakeBox(2, 0.9, (0, 0, 50, 50))]))
        frames: "queue.Queue[Frame]" = queue.Queue()
        worker = DetectionWorker(
            "teszt", frames, detector, detection_config, face_recognizer=recognizer
        ).start()
        try:
            frames.put(make_frame())
            assert wait_until(lambda: worker.latest() is not None)

            assert recognizer.calls == []
            assert worker.latest().faces == ()
        finally:
            worker.stop()

    def test_face_model_failure_keeps_object_detection_running(self, detection_config):
        recognizer = FakeRecognizer(fail_load=True)
        frames: "queue.Queue[Frame]" = queue.Queue()
        worker = DetectionWorker(
            "teszt", frames, person_detector(detection_config), detection_config,
            face_recognizer=recognizer,
        ).start()
        try:
            frames.put(make_frame())
            assert wait_until(lambda: worker.latest() is not None)

            assert worker.stats.faces_enabled is False
            assert "nincs meg az arcmodell" in worker.stats.last_face_error
            assert worker.latest().detections, "az objektumfelismerés fut tovább"
        finally:
            worker.stop()

    def test_face_error_is_recorded_but_detection_survives(self, detection_config):
        recognizer = FakeRecognizer(fail_recognize=True)
        frames: "queue.Queue[Frame]" = queue.Queue()
        worker = DetectionWorker(
            "teszt", frames, person_detector(detection_config), detection_config,
            face_recognizer=recognizer,
        ).start()
        try:
            frames.put(make_frame())
            assert wait_until(lambda: worker.stats.last_face_error is not None)

            assert worker.is_running
            assert worker.latest().faces == ()
        finally:
            worker.stop()

    def test_unknown_faces_are_counted(self, detection_config):
        from detection.face_recognizer import FaceMatch

        recognizer = FakeRecognizer([FaceMatch((10, 10, 40, 40), 0.9, None, 0.1)])
        frames: "queue.Queue[Frame]" = queue.Queue()
        worker = DetectionWorker(
            "teszt", frames, person_detector(detection_config), detection_config,
            face_recognizer=recognizer,
        ).start()
        try:
            frames.put(make_frame())
            assert wait_until(lambda: worker.latest() is not None)

            assert worker.latest().unknown_faces == 1
            assert worker.stats.unknown_faces == 1
            assert worker.stats.known_faces == 0
        finally:
            worker.stop()
