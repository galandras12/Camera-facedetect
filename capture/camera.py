"""Egy kamera RTSP streamjének olvasása (interfész vázlat).

Megvalósítás: 2. fázis. Itt most csak a tervezett felület látszik, hogy a
későbbi rétegek (detection, storage, web) ehhez tudjanak igazodni.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.config import CameraConfig


@dataclass(frozen=True)
class Frame:
    """Egy képkocka a hozzá tartozó metaadatokkal.

    :param camera_name: a kamera neve a konfigurációból
    :param image: a képkocka BGR formátumban (numpy tömb)
    :param timestamp: a képkocka beolvasásának ideje (unix időbélyeg)
    :param index: a kamera indulása óta beolvasott hányadik képkocka
    """

    camera_name: str
    image: Any
    timestamp: float
    index: int


class CameraStream:
    """Egy kamera streamjét olvasó, automatikusan újracsatlakozó egység.

    Tervezett működés: háttérszálon folyamatosan olvassa a streamet, és
    mindig a legfrissebb képkockát tartja elérhetővé, hogy a feldolgozás
    ne egy felgyűlt puffer elejét dolgozza fel.
    """

    def __init__(self, camera: CameraConfig) -> None:
        self.camera = camera

    @property
    def name(self) -> str:
        return self.camera.name

    def start(self) -> "CameraStream":
        """Elindítja a háttérszálat, ami a streamet olvassa."""
        raise NotImplementedError("A stream olvasás a 2. fázisban készül el.")

    def stop(self) -> None:
        """Leállítja a háttérszálat és felszabadítja a kapcsolatot."""
        raise NotImplementedError("A stream olvasás a 2. fázisban készül el.")

    def read(self) -> Frame | None:
        """A legutóbbi képkocka, vagy ``None``, ha még nincs kép."""
        raise NotImplementedError("A stream olvasás a 2. fázisban készül el.")

    @property
    def is_connected(self) -> bool:
        """Igaz, ha a stream jelenleg él."""
        raise NotImplementedError("A stream olvasás a 2. fázisban készül el.")
