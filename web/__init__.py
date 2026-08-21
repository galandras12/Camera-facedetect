"""Webes réteg.

Felelősség: FastAPI alkalmazás, MJPEG élőkép streamelés, és később az
esemény- és arclisták megjelenítése.

Állapot: a 2. fázisban egy kamera élő képe jelenik meg.
"""

from web.app import create_app

__all__ = ["create_app"]
