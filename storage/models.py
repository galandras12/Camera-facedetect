"""SQLAlchemy adatmodellek (interfész vázlat).

Megvalósítás: 4. fázis. Itt most csak az tervezett táblák és mezőik
láthatók, hogy a többi réteg tudjon rájuk hivatkozni.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass
class Event:
    """Egy megfigyelt esemény (mozgás, felismert objektum vagy személy).

    Tervezett tábla: ``events``

    :param id: elsődleges kulcs
    :param camera_name: melyik kamera rögzítette
    :param detected_at: az esemény időpontja
    :param label: a felismert osztály neve (pl. "person")
    :param confidence: a felismerés magabiztossága
    :param image_path: a mentett esemény-kép útvonala
    """

    id: int | None = None
    camera_name: str = ""
    detected_at: datetime | None = None
    label: str = ""
    confidence: float = 0.0
    image_path: str = ""


@dataclass
class Person:
    """Egy ismert személy, akihez arcminták tartoznak.

    Tervezett tábla: ``persons``
    """

    id: int | None = None
    name: str = ""
    created_at: datetime | None = None


@dataclass
class FaceRecord:
    """Egy mentett arc: kép, embedding és a hozzárendelt személy.

    Tervezett tábla: ``faces``
    """

    id: int | None = None
    person_id: int | None = None
    event_id: int | None = None
    image_path: str = ""
    embedding_path: str = ""
    is_known: bool = False
