"""FastAPI alkalmazás (interfész vázlat).

Megvalósítás: 5. fázis. Tervezett végpontok:

- ``GET /``                      áttekintő oldal a kamerákkal
- ``GET /stream/{camera_name}``  MJPEG élőkép
- ``GET /events``                esemény lista
- ``GET /faces``                 mentett arcok (known / unknown)
- ``GET /health``                állapot ellenőrzés
"""

from __future__ import annotations

from typing import Any

from core.config import AppConfig


def create_app(config: AppConfig) -> Any:
    """Létrehozza és beállítja a FastAPI alkalmazást.

    :param config: a betöltött konfiguráció
    :returns: a futtatható FastAPI példány
    """
    raise NotImplementedError("A webes felület az 5. fázisban készül el.")
