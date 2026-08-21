# Változásnapló

Angol változat: [CHANGELOG.md](CHANGELOG.md)

A projekt minden lényeges változása, fejlesztési fázisok szerint csoportosítva.
A rendszer 7 fázisban épül fel; az 1–3. fázis elkészült.

## [Kezdeti fázisok]

### 3. fázis — Több kamera párhuzamos kezelése

**Kamera réteg**
- Új `FrameStore`: szálbiztos, megosztott tároló, ami kameránként a legfrissebb
  képkockát tartja, és támogatja a képre várakozást, illetve az ébresztést
- A `CameraStream` már a `FrameStore`-ba publikál a saját belső puffere helyett,
  így több stream közös tárolóba dolgozik, amit a webes réteg olvas
- Új `CameraStream.request_stop()`: előbb minden szálnak lehet jelezni, és csak
  utána megvárni őket, a sorban egymás utáni leállítás helyett
- Elkészült a `CameraManager`: minden engedélyezett kamerát egyszerre indít,
  kameránként külön szálon, és elérhetővé teszi a képkockákat, statisztikákat
  és állapotsorokat
- A szálak kontra processzek döntés indoklása bekerült a modul docstringjébe:
  a stream olvasás I/O-kötött, és az OpenCV dekódolás közben elengedi a GIL-t,
  míg a processzek minden több MB-os képkockát átmásolnának a processzhatáron

**Leállítás**
- A `CameraManager.stop_all()` először minden szálnak jelez, majd egyetlen közös
  határidőig várja őket, így a leállás összesen kb. a timeout ideje, nem
  kameránként ennyi
- A megszakíthatatlan OpenCV kapcsolatnyitásban ragadt szálak démon szálak, és
  ezt a napló is jelzi — a folyamat így is kilép, zombi nem marad
- A szerver Ctrl+C-re a FastAPI lifespanen keresztül minden kameraszálat leállít

**Webes felület**
- A `/` oldal reszponzív CSS gridet rajzol, kameránként egy csempével, amin
  a kamera neve, leírása és élő állapotjelzője látszik
- A `/stream/{camera_id}` bármelyik konfigurált kamerát kiszolgálja; ismeretlen
  azonosítóra 404 jön, felsorolva az elérhető kameraneveket
- A `/health` minden kamerát jelent (kapcsolódás, FPS, képkockák, újracsatlakozás,
  hibák), plusz összesítést ad: `cameras_connected` / `cameras_total`

**Konfiguráció és parancssor**
- A `config.yaml` alapból két engedélyezett kamerát tartalmaz, bemutatva, hogyan
  használható egy fizikai kamera kétszer (`/stream1` és `/stream2`) a több
  kamerás nézet kipróbálásához
- Megszűnt az `AppConfig.primary_camera()`; mostantól minden engedélyezett
  kamera használatban van
- A `--check-camera` helyett `--check-cameras`: minden engedélyezett kamerát
  párhuzamosan tesztel, kameránkénti eredménnyel és összesítéssel

**Dokumentáció**
- A dokumentáció angol és magyar változatra bontva: `README.md`, `README.hu.md`,
  `INSTRUCTION.md`, `INSTRUCTION.hu.md`, `CHANGELOG.md`, `CHANGELOG.hu.md`

**Tesztek**
- Összesen 95 teszt; új tesztkészlet a `FrameStore`-hoz (párhuzamos írókkal) és
  a `CameraManager`-hez (párhuzamos kamerák, közös tároló, nem marad futó szál)
- A webes tesztek lefedik a rácsos oldalt, két egyidejű MJPEG streamet és a
  rendezett leállást

### 2. fázis — Egy kamera élő képe weben

**Kamera réteg**
- Elkészült a `CameraStream` a `cv2.VideoCapture` fölé, külön szálon olvasva
- A dekóder pufferét folyamatosan üríti (`grab`), és csak a beállított FPS
  ütemében dekódol (`retrieve`), így mindig a legfrissebb kép jut ki
- Automatikus újracsatlakozás állítható várakozással (alapértelmezés 5 mp)
  sikertelen kapcsolódás vagy megszakadt stream után, olyan hibaüzenettel, ami
  megnevezi az ellenőrizendőket (IP, hitelesítés, RTSP engedélyezés)
- Opcionális átméretezés feldolgozás előtt; az RTSP transport és a kapcsolódási
  időkorlát az FFmpeg felé továbbítva

**Webes felület**
- Elkészült a FastAPI alkalmazás `/`, `/stream/{camera_id}` és `/health` végponttal
- A `web/streaming.py` állítja elő a `multipart/x-mixed-replace` MJPEG választ,
  és kódolja a képkockákat JPEG-be a beállított minőséggel
- Ha nincs elérhető képkocka, a stream „nincs kép" táblát küld ahelyett, hogy
  megállna vagy eltörné az oldalt
- Egyszerű HTML oldal `<img>` tagben megjelenő streammel, és 3 másodpercenként
  a `/health`-ből frissülő állapotjelzővel

**Konfiguráció és parancssor**
- Új `capture` szekció (FPS, RTSP transport, időkorlátok, újracsatlakozás,
  átméretezés) és `web` szekció (host, port, stream FPS, JPEG minőség)
- A minta kamera a TAPO `rtsp://user:pass@ip:554/stream1` formátumot használja,
  a hitelesítő adatokat a `.env`-ből behelyettesítve
- A `main.py` elindítja az uvicorn szervert, és megkapta a `--check`,
  `--check-camera`, `--host` és `--port` kapcsolókat

### 1. fázis — Alapváz és konfiguráció

**Projektstruktúra**
- Elkészült a rétegzett elrendezés: `capture/`, `core/`, `detection/`,
  `storage/`, `web/`, `faces/`, `events/`, `tests/`
- Minden még meg nem valósított réteghez dokumentált interfész vázlat készült,
  egyértelmű `NotImplementedError`-ral, ami megnevezi az érintett fázist

**Konfiguráció**
- `config.yaml` sablon kameralistával, detektálási beállításokkal és mentési
  útvonalakkal
- `.env.example` az érzékeny adatokhoz; a `.env` git-ignorált
- YAML + dataclass alapú betöltő `${VALTOZO}` és `${VALTOZO:-alapertek}`
  feloldással
- Validáció beszédes hibaüzenetekkel: ismeretlen kulcs, hibás RTSP séma,
  duplikált kameranév, tartományon kívüli küszöb, rossz naplószint
- A jelszavak minden naplósorban és HTTP válaszban maszkolva jelennek meg

**Naplózás**
- Konzol és forgatott fájl naplózás állítható szinttel, mérethatárral és
  megőrzött fájlszámmal

**Belépési pont**
- A `main.py` betölti a konfigurációt, elindítja a naplózást, létrehozza a
  mentési mappákat, és kiírja: `Rendszer inicializálva, X kamera konfigurálva`
- Kilépési kódok: `0` siker, `2` konfigurációs hiba, `3` mappalétrehozási hiba

**Függőségek**
- `requirements.txt` az addig ismert csomagokkal (OpenCV, FastAPI, uvicorn,
  SQLAlchemy, PyYAML, python-dotenv), szándékosan a YOLO és arcfelismerő
  csomagok nélkül

## [Tervezett]

- 4. fázis — YOLOv8 objektum-, állat- és személyfelismerés
- 5. fázis — Arcfelismerés és arcmentés (known / unknown)
- 6. fázis — SQLite + SQLAlchemy, esemény- és fájlmentés
- 7. fázis — Finomhangolás, értesítések, üzemeltetés
