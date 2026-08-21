"""Kamerastream kezelés.

Tervezett felelősség: az RTSP streamek megnyitása, olvasása külön szálon,
újracsatlakozás hiba esetén, és a legfrissebb képkocka átadása a
detektálási rétegnek.

Állapot: interfész vázlat - a megvalósítás a 2. fázisban készül el.
"""

from capture.camera import CameraStream, Frame
from capture.manager import CameraManager

__all__ = ["CameraManager", "CameraStream", "Frame"]
