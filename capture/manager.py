"""Több kamera streamjének egyidejű kezelése.

Miért szálak (``threading.Thread``) és nem processzek (``multiprocessing``)?
------------------------------------------------------------------------
A kamerák olvasása itt **I/O-kötött, nem CPU-kötött** munka: a szál ideje
nagy részében hálózati csomagra vár, a H.264 dekódolást pedig az OpenCV
FFmpeg háttérrétege natív kódban végzi, ami a művelet idejére **elengedi a
GIL-t**. Így több kamera valóban párhuzamosan fut szálakkal is - a GIL nem
szűk keresztmetszet ebben a fázisban.

A processzek ára viszont azonnal jelentkezne: minden képkocka egy néhány
MB-os numpy tömb, amit processzhatáron át csak másolva (pickle vagy
megosztott memória) lehetne átadni. Ez kameránként másodpercenként több
tíz MB felesleges másolás lenne, a leállítás és a hibakezelés pedig
lényegesen bonyolultabbá válna.

Ha egy későbbi fázisban a **felismerés** (YOLO, arcfelismerés) valóban
CPU-t eszik és tisztán Pythonban futna, akkor érdemes lesz processzekre
váltani - de akkor is a felismerési réteget kell kiszervezni, nem a
stream olvasást. A tervezés ezt megengedi: a képkockák a ``FrameStore``-on
keresztül jutnak a fogyasztókhoz, ez a réteg cserélhető ki később
megosztott memóriára anélkül, hogy a hívók változnának.
"""

from __future__ import annotations

import logging
import time

from capture.camera import CameraStream, Frame, StreamStats
from capture.frame_store import FrameStore
from core.config import AppConfig, CameraConfig, CaptureConfig

logger = logging.getLogger(__name__)


class CameraManager:
    """Kameránként egy-egy ``CameraStream`` életciklusát fogja össze.

    Minden stream ugyanabba a ``FrameStore``-ba dolgozik, így a webes réteg
    egyetlen, szálbiztos helyről olvassa az összes kamera friss képét.
    """

    def __init__(
        self,
        cameras: list[CameraConfig],
        capture: CaptureConfig,
        store: FrameStore | None = None,
    ) -> None:
        self.capture_config = capture
        self.store = store if store is not None else FrameStore()
        self._streams: dict[str, CameraStream] = {
            camera.name: CameraStream(camera, capture, self.store) for camera in cameras
        }

    @classmethod
    def from_config(cls, config: AppConfig) -> "CameraManager":
        """A config.yaml összes engedélyezett kamerájával hozza létre a menedzsert."""
        skipped = [camera.name for camera in config.cameras if not camera.enabled]
        if skipped:
            logger.info("Kikapcsolt kamerák (kihagyva): %s", ", ".join(skipped))
        return cls(config.enabled_cameras(), config.capture)

    # -- életciklus ---------------------------------------------------------
    def start_all(self) -> "CameraManager":
        """Elindítja az összes kamera streamjét egyszerre."""
        if not self._streams:
            logger.warning("Nincs engedélyezett kamera a konfigurációban.")
            return self
        for stream in self._streams.values():
            stream.start()
        logger.info("%d kamera streamje elindítva: %s", len(self._streams), ", ".join(self.names))
        return self

    def stop_all(self, timeout: float = 3.0) -> None:
        """Leállítja az összes streamet és megvárja a szálak befejeződését.

        Először minden szálnak jelez, és csak utána vár rájuk: így a
        leállítás a kamerák számától függetlenül nagyjából ``timeout`` idő
        alatt lefut, nem kameránként ennyi ideig.

        Ha egy szál épp egy elérhetetlen kamera kapcsolatnyitásában vár, azt
        az OpenCV nem engedi megszakítani - démon szálként viszont nem
        akadályozza a folyamat kilépését, így zombi folyamat nem marad.
        """
        if not self._streams:
            return
        for stream in self._streams.values():
            stream.request_stop()

        # Közös határidő: a szálak párhuzamosan állnak le, nem egymás után.
        deadline = time.monotonic() + timeout
        for stream in self._streams.values():
            stream.stop(timeout=max(0.1, deadline - time.monotonic()))
        logger.info("Minden kamerastream leállt (%d kamera).", len(self._streams))

    def __enter__(self) -> "CameraManager":
        return self.start_all()

    def __exit__(self, *exc_info: object) -> None:
        self.stop_all()

    # -- lekérdezés ---------------------------------------------------------
    @property
    def names(self) -> list[str]:
        return list(self._streams)

    def __len__(self) -> int:
        return len(self._streams)

    def __contains__(self, name: object) -> bool:
        return name in self._streams

    def get(self, name: str) -> CameraStream:
        """Egy adott kamera streamje név alapján."""
        try:
            return self._streams[name]
        except KeyError:
            known = ", ".join(self._streams) or "(nincs)"
            raise KeyError(f"Ismeretlen kamera: '{name}'. Elérhető: {known}") from None

    def streams(self) -> list[CameraStream]:
        return list(self._streams.values())

    def cameras(self) -> list[CameraConfig]:
        return [stream.camera for stream in self._streams.values()]

    def latest_frames(self) -> dict[str, Frame]:
        """A kamerák legfrissebb képkockái kameranév szerint."""
        return self.store.snapshot()

    def stats(self) -> dict[str, StreamStats]:
        return {name: stream.stats for name, stream in self._streams.items()}

    def status_lines(self) -> list[str]:
        """Ember által olvasható állapotsorok naplózáshoz."""
        lines: list[str] = []
        for name, stats in self.stats().items():
            if stats.connected:
                lines.append(
                    f"{name}: OK | {stats.fps:.1f} FPS | {stats.frames_received} képkocka "
                    f"| újracsatlakozás: {stats.reconnects}"
                )
            else:
                lines.append(
                    f"{name}: OFFLINE | {stats.last_error or 'csatlakozás folyamatban'} "
                    f"| újracsatlakozás: {stats.reconnects}"
                )
        return lines
