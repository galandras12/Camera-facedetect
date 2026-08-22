# Változásnapló

Angol változat: [CHANGELOG.md](CHANGELOG.md)

A projekt minden lényeges változása, fejlesztési fázisok szerint csoportosítva.
A rendszer 7 fázisban épül fel; mindegyik elkészült.

## [Kezdeti fázisok]

### 7. fázis — Végleges webes felület

**Elrendezés**
- Egy oldal, két nézet fülekkel: élő kamerarács és eseménylista; fülváltáskor a
  rejtett nézet MJPEG kapcsolatai elengedődnek, így az eseménylistán hagyott
  telefon nem tölt tovább videót
- Négy statisztika felül: mai események, aktív kamerák, ismeretlen arcok az
  elmúlt 24 órában, ismert személyek az elmúlt 24 órában
- Piros riasztó sáv, ha a `web.unknown_alert_minutes` percen belül ismeretlen
  arcot látott a rendszer, ugrással az adott eseményre és elrejtés gombbal
- Reszponzív elrendezés: 720 képpont alatt egyoszlopos rács, kétoszlopos
  statisztika és egymás alá tördelt szűrősáv
- A felület logikája a `web/static/app.js` fájlba került (sima JavaScript,
  build lépés nélkül); beágyazott SVG favicon váltja ki a korábbi 404-et

**Eseménylista**
- Kártyák előnézeti képpel, kamerával, időponttal, magabiztossággal és az
  arcok számával
- Szűrők kamerára, objektumtípusra és dátumtartományra, személy kereső mező
  javaslatokkal, valamint egy *Csak ismeretlen* gyorsgomb
- Lapozás a `web.events_page_size` szerinti oldalmérettel
- A kártyára kattintva nagyban nyílik a kép az esemény adataival és az arcokkal
  (zöld az ismert névnél, piros az ismeretlennél); Escape vagy kattintás a
  képen kívülre bezárja

**API**
- `GET /api/stats` — a statisztika sor számai, benne az utolsó ismeretlen arc
  a riasztó sávhoz
- `GET /api/filters` — a szűrők választható értékei, az eseménnyel még nem
  rendelkező kamerákkal együtt

**Eseménynapló**
- Azok az arc sorok, amikhez a felismerő nem mentett képet, mostantól kapnak
  egy kivágást az esemény mappájába, így a felületen minden archoz van kép

**Konfiguráció**
- Új `web` kulcsok: `events_page_size`, `unknown_alert_minutes`

**Dokumentáció**
- A `README.md` telepítés, konfiguráció, indítás és ismert korlátok köré
  szervezve, mindkét nyelven

**Tesztek**
- Összesen 297 teszt; új készletek a statisztika és szűrő végpontokra, valamint
  az oldal szerkezetére (fülek, statisztika, szűrők, riasztás, nagy kép,
  mobil szabályok)

### 6. fázis — Adatbázis és eseménynapló

**Adatmodell**
- Új SQLAlchemy modellek: `Event` (id, camera_id, timestamp, object_type,
  confidence, image_path) és `FaceEvent` (id, event_id FK, person_name vagy
  `unknown`, similarity, image_path), kaszkádolt törléssel és indexekkel azokon
  az oszlopokon, amikre a lekérdezések ténylegesen szűrnek
- Új `schema_version` tábla, hogy az `init_db.py` össze tudja hasonlítani az
  adatbázist a kóddal

**Adatbázis réteg**
- Új `Database`: engine, session factory és tranzakciós `session()` context
  manager, ami sikeres blokk végén commitol, hibánál visszagörget
- Az SQLite fájl és a mappája induláskor automatikusan létrejön
- WAL naplózás bekapcsolva, hogy a detektáló szálak írhassanak, miközben a
  webes végpontok olvasnak
- Javítva az SQLite URL feldolgozása: a `sqlite:///relativ.db` és a
  `sqlite:////abszolut.db` pontosan egy perjelben tér el, a relatív útvonal
  pedig mostantól a config fájl mappájához oldódik fel, mint a többi útvonal

**Eseménynapló ritkítással**
- Új `EventLogger`: az adatbázisba írja a detekciókat, kameránként és
  objektumtípusonként a `storage.event_cooldown_seconds` (alapból 60 mp)
  szerint ritkítva - így a folyamatos jelenlétből percenként egy sor lesz,
  nem több száz
- Az arcok külön, személynevenként ritkítva: egy újonnan megjelenő arc akkor is
  eseményt hoz létre, ha az objektum oldali ritkítás épp aktív
- Körönként egy esemény-kép: a kirajzolt keretekkel mentett képkocka az
  `events/<kamera>/<dátum>/<idő>_<típus>.jpg` útvonalra kerül, és a kör
  eseményei erre hivatkoznak; a kirajzolás csak akkor fut le, ha tényleg mentünk
- Az arc sorok azt a képet használják, amit az arcfelismerő már elmentett
- Az adatbázis hibája számlálódik és naplózódik, de soha nem állítja le a
  felismerést

**API**
- `GET /api/events` — szűrés kamera, objektumtípus, személy és dátum szerint,
  lapozással (`page`, `per_page`, max 200), a legfrissebbel az elején
- `GET /api/events/{id}` — egy esemény a hozzá tartozó arcokkal
- `GET /api/events/{id}/image` és `GET /api/faces/{id}/image` — a képek, csak a
  konfigurált mentési mappákon belülről kiszolgálva
- `GET /api/events/summary` — darabszámok kameránként, típusonként, személyenként
- A `/health` jelenti az eseménynapló állapotát (megírt, kihagyott, hibás sorok)

**Eszközök**
- Új `init_db.py`: az `--info` a séma állapotát írja ki, a `--migrate` az újabb
  verzió által bevezetett oszlopokat pótolja adatvesztés nélkül, a
  `--reset --yes` pedig nulláról építi újra (megerősítés nélkül nem fut le)

**Konfiguráció**
- Új `storage` kulcsok: `save_events`, `save_event_images`,
  `event_cooldown_seconds`

**Tesztek**
- Összesen 282 teszt; új tesztkészletek az adatbázis réteghez, az
  eseménynaplóhoz (ritkítás, kamerák és személyek függetlensége, képkezelés),
  az API-hoz (szűrők, lapozás, képkiszolgálás, útvonal kitörés) és az
  `init_db.py`-hoz
- A stub tesztkészlet törölve: minden réteg meg van valósítva

### 5. fázis — Arcfelismerés és arcmentés

**Arcfelismerés**
- Új `InsightFaceEmbedder` az InsightFace köré (ArcFace, 512 dimenziós
  embedding) ONNX Runtime-on; a modell lustán töltődik be, alapból `buffalo_s`
- Új `FaceRecognizer`: az arcokat a YOLO által talált `person` dobozokban
  keressük, ráhagyásos kivágáson, és a koordinátákat visszaszámoljuk a teljes
  képkockára
- Az átfedő person dobozokban kétszer megtalált arc a dobozok átfedése alapján
  deduplikálva van, így nem dolgozzuk fel és nem mentjük el kétszer
- A `faces.min_face_size`-nál kisebb arcokat kihagyjuk: azokból nem lesz
  használható embedding
- Az InsightFace-t választottuk a dlib alapú `face_recognition` helyett:
  pontosabb a kamera által ténylegesen látott, elfordult arcokon, CPU-ra
  optimalizált ONNX inferenciát ad, és sima pip telepítés, fordító nélkül

**Ismert arcok**
- Új `KnownFaceDatabase`: a referencia képek a `faces/known/<Név>/` mappában
  vannak, az embeddingjeik induláskor készülnek el
- Az embeddingek egy `.pkl` cache-be kerülnek, amit a referencia fájlokból és a
  modell nevéből képzett ujjlenyomat azonosít — így bármelyik változásakor
  automatikusan újraépül; a sérült cache-t is újraépítjük hiba helyett
- Csak a névmappa közvetlen képfájljai számítanak referenciának, az almappák
  (például a `seen/`) szándékosan kimaradnak
- Az adatbázis és a mentést ritkító számláló közös a kamerák között, miközben
  minden kamera saját modell példányt kap a függetlenség érdekében

**Mentés**
- Az ismeretlen arcok a `faces/unknown/` mappába kerülnek
  `időbélyeg_kamera.jpg` néven, a `faces.unknown_save_interval_seconds`
  szerint ritkítva
- Az ismert arcot néven naplózzuk, és csak
  `faces.known_save_interval_minutes` időnként (alapból óránként) mentünk róla
  friss képet a `faces/known/<Név>/seen/` mappába, hogy a pillanatkép soha ne
  váljon referenciává
- Mindkét mentés kikapcsolható a konfigurációban

**Parancssor**
- Új `register_face.py`: `--name` a felvételhez, valamint `--list`,
  `--remove` és `--rebuild`; a modellel ellenőrzi, hogy tényleg van-e arc a
  képen, és visszautasítja a veszélyes neveket
- A `main.py --check-faces` betölti az arcmodellt és kiírja a regisztrált
  személyeket

**Webes felület**
- Az arckeretek a streamre rajzolódnak: zöld a névvel és az egyezés
  százalékával az ismert személynél, piros „ismeretlen" felirattal az
  ismeretlennél
- A `draw_overlay()` egyetlen képmásolattal rajzolja ki az objektum- és
  arckereteket
- A `/health` jelenti a regisztrált személyeket, és kameránként azt is, kiket
  lát éppen, illetve hány ismeretlen arcot
- A csempéken zölden a felismert nevek, pirosan az ismeretlen arcok látszanak

**Konfiguráció**
- Új `faces` szekció: modellcsomag, eszköz, detektálási méret, egyezési küszöb,
  minimális arcméret, kivágási ráhagyás, mentési szabályok, színek, cache út
- A korábbi `detection.face_confidence` és `detection.face_match_threshold`
  kulcsok ebbe a szekcióba kerültek át

**Tesztek**
- Összesen 222 teszt; új tesztkészletek az arcadatbázishoz (cache újraépítés,
  sérült cache, referencia beolvasás), a felismerőhöz (koordináta
  visszaszámolás, ritkítás, deduplikáció), a parancssori eszközhöz és a webes
  integrációhoz — mind hamis arcmodellel
- Külön, opcionális készlet a valódi InsightFace modellel, ha a csomag elérhető
  helyben, benne a teljes „regisztráció után felismerés" körrel

### 4. fázis — Objektum-, személy- és állatfelismerés YOLOv8-cal

**Felismerési réteg**
- Új `ObjectDetector`: lustán tölti be a YOLOv8 modellt (alapból `yolov8n.pt`),
  és egy képkockán futtatja
- Csak a `detection.classes` listában megadott osztályokat dolgozza fel; a
  szűrést osztályindexekként adjuk át a modellnek, így a többivel nem is számol
- A küszöbök feloldási sorrendje: osztályonkénti felülírás → kategória küszöb
  (személy / állat / objektum); a modell a legkisebb küszöbbel fut, a pontos
  szűrés utána történik
- A COCO állat osztályok az "animal" kategóriába sorolódnak
- A találatok magabiztosság szerint rendezve, `detection.max_detections` darabig
- Beszédes hibák: hiányzó csomag, betölthetetlen súlyfájl, ismeretlen osztálynév

**Detektáló workerek**
- Új `DetectionWorker`: kameránként egy szál, a `FrameStore` egy elemű sorából
  táplálva, így a modell soha nem akasztja meg a képkocka olvasást
- Minden kamera saját modell példányt kap: a `predict` nem szálbiztos, közös
  példánynál a zár miatt a kamerák egymásra várnának
- A `detection.frame_sample_rate` szabja meg, hány beérkező képkocka kerül
  elemzésre
- Egy hibás inferencia rögzítésre kerül, és a worker fut tovább; a modell
  betöltésének hibája leállítja az adott workert, az ok a `/health`-ben látszik
- Új `DetectionPipeline` a workerek indítására, leállítására és lekérdezésére,
  valamint `DetectionResultStore` a kameránkénti legutóbbi eredménynek

**Képkocka tároló**
- A `FrameStore.subscribe()` olyan sort ad vissza, ami megkapja a kamera
  képkockáit, és megtelve eldobja a régebbit — egy lassú fogyasztó így soha nem
  torlaszolja el a feldolgozást

**Webes felület**
- Bounding boxok és címkék (osztálynév + confidence %) a képkockára rajzolva,
  mielőtt az MJPEG streamre kódolnánk — NVR-szerű sárga keretek kitöltött
  hátterű felirattal, a kép felbontásához méretezve
- Az eredeti képkocka soha nem módosul: ugyanaz a kép több nézőnek is kimehet
- A `detection.overlay_max_age_seconds`-nél régebbi eredményt nem rajzoljuk ki
- A `/health` kameránként jelenti a detektálás állapotát: betöltött modell,
  feldolgozott és kihagyott képkockák, átlagos inferencia idő, hibák, találatok
- Minden csempén az állapotjelző mellett látszanak a felismert objektumok

**Konfiguráció és parancssor**
- Új `detection` kulcsok: `enabled`, `model_path`, `device`, `classes`,
  `class_confidence`, `max_detections`, `draw_boxes`, `box_color`,
  `overlay_max_age_seconds`
- A `main.py --check-model` betölti a modellt, és kiírja a figyelt osztályokat
  a rájuk érvényes küszöbökkel
- Az `ultralytics` bekerült a `requirements.txt`-be, megjegyzéssel a CPU-s
  PyTorch telepítéséről

**Tesztek**
- Összesen 157 teszt; új tesztkészletek a detektorhoz, a kirajzoláshoz, a
  workerekhez és a pipeline-hoz, mind hamis YOLO modellel, letöltés nélkül
- A pipeline tesztek bizonyítják a kamerák függetlenségét, és hogy egy lassú
  modell nem lassítja a képkockák publikálását
- Külön, opcionális tesztkészlet a valódi `yolov8n.pt` modellel egy mintaképen,
  ha a súlyfájl elérhető helyben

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

- GPU / Coral TPU gyorsítás a felismeréshez
- Email vagy push értesítés ismeretlen arcra
- Megőrzési szabály a régi képekhez és eseményekhez
- Beléptetés a webes felület elé
