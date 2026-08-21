"""Arcdetektálás és embedding készítés InsightFace-szel.

Miért InsightFace és nem a dlib alapú ``face_recognition``?
----------------------------------------------------------
- **Pontosság élesben**: az InsightFace ArcFace embeddingjei (512 dimenzió)
  lényegesen jobban bírják az oldalról, alulról vagy gyenge fényben készült
  felvételeket - márpedig egy kamerakép jellemzően ilyen. A dlib 128 dimenziós
  modellje jó frontális arcokra, de megfigyelési szögekben gyorsan romlik.
- **CPU sebesség**: az InsightFace ONNX Runtime-on fut, ami CPU-ra optimalizált.
  A ``buffalo_s`` csomag ezen a gépen ~290 ms egy teljes 640x640-es képen, és
  ennél sokkal gyorsabb a személy dobozból kivágott kis képeken. A dlib CNN
  detektora CPU-n ennél nagyságrenddel lassabb; a gyors HOG detektor viszont
  pont a nem frontális arcokat hagyja ki.
- **Telepítés**: az InsightFace + onnxruntime sima pip telepítés. A dlib-hez
  fordító kell (Windowson ez rendszeresen elakad).

A ``buffalo_s`` az alapértelmezés; nagyobb pontosságért a config.yaml-ben
``buffalo_l``-re lehet váltani.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from core.config import FaceConfig

logger = logging.getLogger(__name__)


class FaceModelError(RuntimeError):
    """Az arcfelismerő modell nem tölthető be vagy nem futtatható."""


@dataclass(frozen=True)
class DetectedFace:
    """Egy detektált arc: helye, magabiztossága és embeddingje."""

    bbox: tuple[int, int, int, int]
    confidence: float
    embedding: Any  # 512 elemű, egységnyi hosszúra normált vektor

    @property
    def width(self) -> int:
        return self.bbox[2] - self.bbox[0]

    @property
    def height(self) -> int:
        return self.bbox[3] - self.bbox[1]


class InsightFaceEmbedder:
    """Az InsightFace ``FaceAnalysis`` köré húzott vékony réteg.

    A modell betöltése lusta, hogy a konfiguráció ellenőrzése és a tesztek ne
    függjenek a nehéz csomagoktól.
    """

    def __init__(self, config: FaceConfig, app: Any | None = None) -> None:
        """:param app: előre elkészített modell (teszteléshez)."""
        self.config = config
        self._app = app

    @property
    def is_loaded(self) -> bool:
        return self._app is not None

    def load(self) -> "InsightFaceEmbedder":
        """Betölti az arcdetektáló és embedding modellt (idempotens)."""
        if self._app is not None:
            return self

        try:
            from insightface.app import FaceAnalysis
        except ImportError as error:  # pragma: no cover - a csomag a requirementsben van
            raise FaceModelError(
                "Az insightface csomag nincs telepítve. Telepítsd: "
                "pip install -r requirements.txt"
            ) from error

        use_gpu = self.config.device.lower().startswith("cuda")
        providers = ["CUDAExecutionProvider"] if use_gpu else ["CPUExecutionProvider"]
        try:
            app = FaceAnalysis(
                name=self.config.model_pack,
                providers=providers,
                # Csak a detektálás és az embedding kell; a kor/nem becslő
                # modellek betöltése fölösleges időt és memóriát vinne el.
                allowed_modules=["detection", "recognition"],
            )
            app.prepare(
                ctx_id=0 if use_gpu else -1,
                det_size=(self.config.det_size, self.config.det_size),
                det_thresh=self.config.detection_confidence,
            )
        except Exception as error:
            raise FaceModelError(
                f"Az arcfelismerő modell betöltése sikertelen ({self.config.model_pack}): "
                f"{error}. Az első használatkor a modell letöltődik, ehhez internet kell."
            ) from error

        self._app = app
        logger.info(
            "Arcfelismerő modell betöltve: %s (%s, det_size=%d)",
            self.config.model_pack, self.config.device, self.config.det_size,
        )
        return self

    def faces(self, image: Any) -> list[DetectedFace]:
        """A képen talált arcok, embeddinggel együtt.

        :raises FaceModelError: ha a modell nincs betöltve vagy hibára fut
        """
        if self._app is None:
            raise FaceModelError("Az arcfelismerő modell nincs betöltve (hívd a load()-ot).")
        if image is None or getattr(image, "size", 1) == 0:
            return []

        try:
            found = self._app.get(image)
        except Exception as error:
            raise FaceModelError(f"Az arcfelismerés hibára futott: {error}") from error

        faces: list[DetectedFace] = []
        for face in found:
            x1, y1, x2, y2 = (int(round(value)) for value in face.bbox)
            detected = DetectedFace(
                bbox=(x1, y1, x2, y2),
                confidence=float(getattr(face, "det_score", 1.0)),
                embedding=face.normed_embedding,
            )
            # A pár pixeles arcokból nem lesz használható embedding.
            if min(detected.width, detected.height) < self.config.min_face_size:
                continue
            faces.append(detected)
        return faces
