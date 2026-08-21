"""A detektálási réteg összefogása: kameránként egy worker.

A pipeline köti össze a ``FrameStore``-t (ahonnan a képkockák jönnek) a
kameránkénti ``DetectionWorker``-ekkel, és egyetlen helyen teszi elérhetővé
az eredményeket a webes réteg számára.
"""

from __future__ import annotations

import logging
import time
from typing import Callable, Iterable

from capture.frame_store import FrameStore
from core.config import DetectionConfig
from detection.object_detector import ObjectDetector
from detection.worker import DetectionResult, DetectionResultStore, DetectionStats, DetectionWorker

logger = logging.getLogger(__name__)

DetectorFactory = Callable[[DetectionConfig], ObjectDetector]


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
    ) -> None:
        self.config = config
        self.frames = frames
        self.results = DetectionResultStore()
        self._workers: dict[str, DetectionWorker] = {}

        if not config.enabled:
            logger.info("A detektálás ki van kapcsolva (detection.enabled: false).")
            return

        for name in camera_names:
            self._workers[name] = DetectionWorker(
                camera_name=name,
                frames=frames.subscribe(name),
                detector=detector_factory(config),
                config=config,
                results=self.results,
            )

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
