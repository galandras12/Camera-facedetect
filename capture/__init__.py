"""Kamerastream kezelés.

Felelősség: az RTSP streamek megnyitása, olvasása külön szálon,
újracsatlakozás hiba esetén, és a legfrissebb képkocka átadása a webes
(és később a felismerési) rétegnek.

Állapot: a ``CameraStream`` a 2. fázisban elkészült. A több kamerát
párhuzamosan kezelő ``CameraManager`` továbbra is interfész vázlat.
"""

from capture.camera import CameraStream, Frame, StreamStats
from capture.manager import CameraManager

__all__ = ["CameraManager", "CameraStream", "Frame", "StreamStats"]
