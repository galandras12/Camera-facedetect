"""A detektálási réteg összefogása: kameránként egy worker.

A pipeline köti össze a ``FrameStore``-t (ahonnan a képkockák jönnek) a
kameránkénti ``DetectionWorker``-ekkel, és egyetlen helyen teszi elérhetővé
az eredményeket a webes réteg számára.
"""

from __future__ import annotations

import logging
import time
from typing import Callable, Iterable, TYPE_CHECKING

from capture.frame_store import FrameStore
from core.config import AppConfig, DetectionConfig, FaceConfig, StorageConfig
from detection.face_db import KnownFaceDatabase
from detection.face_recognizer import FaceRecognizer, FaceSaveTracker
from detection.object_detector import ObjectDetector
from detection.worker import DetectionResult, DetectionResultStore, DetectionStats, DetectionWorker

if TYPE_CHECKING:  # csak típusjelöléshez
    from storage.event_log import EventLogger

logger = logging.getLogger(__name__)

DetectorFactory = Callable[[DetectionConfig], ObjectDetector]
RecognizerFactory = Callable[[], FaceRecognizer]


def default_detector_factory(config: DetectionConfig) -> ObjectDetector:
    """Kameránként külön detektor példány (lásd a worker modul docstringjét)."""
    return ObjectDetector(config)


class DetectionPipeline:
    """Kameránként külön szálon futó detektálás, közös eredménytárolóval."""

    def __init__(
        self,
        config: DetectionConfig,
        camera_names: Iterable[str],
        frames: FrameStore,
        detector_factory: DetectorFactory = default_detector_factory,
        faces: FaceConfig | None = None,
        storage: StorageConfig | None = None,
        recognizer_factory: "RecognizerFactory | None" = None,
        event_logger: "EventLogger | None" = None,
        annotate=None,
    ) -> None:
        """:param faces: arcfelismerés beállításai; ``None`` = nincs arcfelismerés.
        :param event_logger: eseménynapló; ``None`` = nincs adatbázis írás.
        :param annotate: kirajzolás az esemény-képekhez.
        """
        self.config = config
        self.faces_config = faces
        self.frames = frames
        self.results = DetectionResultStore()
        self._workers: dict[str, DetectionWorker] = {}

        if not config.enabled:
            logger.info("A detektálás ki van kapcsolva (detection.enabled: false).")
            return

        make_recognizer = recognizer_factory or self._build_recognizer_factory(faces, storage)

        for name in camera_names:
            self._workers[name] = DetectionWorker(
                camera_name=name,
                frames=frames.subscribe(name),
                detector=detector_factory(config),
                config=config,
                results=self.results,
                face_recognizer=make_recognizer() if make_recognizer else None,
                event_logger=event_logger,
                annotate=annotate,
            )

    @classmethod
    def from_app_config(
        cls,
        config: AppConfig,
        camera_names: Iterable[str],
        frames: FrameStore,
        detector_factory: DetectorFactory = default_detector_factory,
        recognizer_factory: "RecognizerFactory | None" = None,
        event_logger: "EventLogger | None" = None,
        annotate=None,
    ) -> "DetectionPipeline":
        """A teljes konfigurációból építi fel a pipeline-t."""
        return cls(
            config.detection,
            camera_names,
            frames,
            detector_factory=detector_factory,
            faces=config.faces,
            storage=config.storage,
            recognizer_factory=recognizer_factory,
            event_logger=event_logger,
            annotate=annotate,
        )

    @staticmethod
    def _build_recognizer_factory(
        faces: FaceConfig | None, storage: StorageConfig | None
    ) -> "RecognizerFactory | None":
        """Kameránként külön felismerő, de közös arcadatbázissal és mentéssel.

        A modell példány kameránként külön (mint a YOLO-nál, a függetlenség
        miatt), az ismert arcok adatbázisa viszont közös: elég egyszer
        betölteni. A mentést ritkító számláló is közös, hogy az "ismert
        arcról óránként egy kép" szabály az egész rendszerre vonatkozzon.
        """
        if faces is None or storage is None or not faces.enabled:
            if faces is not None and not faces.enabled:
                logger.info("Az arcfelismerés ki van kapcsolva (faces.enabled: false).")
            return None

        database = KnownFaceDatabase(
            known_dir=storage.known_faces_dir,
            cache_file=faces.cache_file,
            model_pack=faces.model_pack,
            match_threshold=faces.match_threshold,
        )
        saver = FaceSaveTracker(faces, storage)

        def factory() -> FaceRecognizer:
            return FaceRecognizer(faces, storage, database=database, saver=saver)

        return factory

    # -- életciklus ---------------------------------------------------------
    @property
    def enabled(self) -> bool:
        return bool(self._workers)

    @property
    def names(self) -> list[str]:
        return list(self._workers)

    def __len__(self) -> int:
        return len(self._workers)

    def start_all(self) -> "DetectionPipeline":
        """Elindítja az összes kamera detektáló szálát."""
        if not self._workers:
            return self
        for worker in self._workers.values():
            worker.start()
        logger.info(
            "Detektálás elindítva %d kamerára: %s | modell: %s | osztályok: %s",
            len(self._workers), ", ".join(self.names),
            self.config.model_path, ", ".join(self.config.classes),
        )
        if self.faces_config is not None and self.faces_config.enabled:
            logger.info(
                "Arcfelismerés: %s modell, egyezési küszöb %.2f",
                self.faces_config.model_pack, self.faces_config.match_threshold,
            )
        return self

    def stop_all(self, timeout: float = 5.0) -> None:
        """Leállítja az összes detektáló szálat egy közös határidőig várva."""
        if not self._workers:
            return
        for worker in self._workers.values():
            worker.request_stop()
        deadline = time.monotonic() + timeout
        for worker in self._workers.values():
            worker.stop(timeout=max(0.1, deadline - time.monotonic()))
        logger.info("Minden detektáló szál leállt (%d kamera).", len(self._workers))

    def __enter__(self) -> "DetectionPipeline":
        return self.start_all()

    def __exit__(self, *exc_info: object) -> None:
        self.stop_all()

    # -- lekérdezés ---------------------------------------------------------
    def latest(self, camera_name: str) -> DetectionResult | None:
        """A kamera legutóbbi detektálási eredménye."""
        return self.results.get(camera_name)

    def fresh(self, camera_name: str) -> DetectionResult | None:
        """A legutóbbi eredmény, ha még nem túl régi a kirajzoláshoz.

        Az elavult kereteket nem rajzoljuk ki: ha a kamera lecsatlakozott vagy
        a detektálás megállt, jobb keret nélkül mutatni a képet, mint egy
        régi doboz alapján félrevezetni a nézőt.
        """
        result = self.results.get(camera_name)
        if result is None or result.age_seconds > self.config.overlay_max_age_seconds:
            return None
        return result

    def stats(self) -> dict[str, DetectionStats]:
        return {name: worker.stats for name, worker in self._workers.items()}

    def worker(self, camera_name: str) -> DetectionWorker:
        try:
            return self._workers[camera_name]
        except KeyError:
            known = ", ".join(self._workers) or "(nincs)"
            raise KeyError(
                f"Nincs detektáló worker ehhez a kamerához: '{camera_name}'. Elérhető: {known}"
            ) from None
