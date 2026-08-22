# Otthoni kamera-megfigyelő rendszer

Saját gépen futtatható, Python alapú megfigyelő rendszer TAPO IP kamerákhoz.
Cél: több kamera RTSP streamjének egyidejű feldolgozása valós idejű objektum-,
állat- és személyfelismeréssel, arcfelismeréssel és arcmentéssel, webes
felületen megjelenítve.

Angol változat: [README.md](README.md) ·
Telepítési útmutató: [INSTRUCTION.hu.md](INSTRUCTION.hu.md) ·
Változásnapló: [CHANGELOG.hu.md](CHANGELOG.hu.md)

A rendszer 7 fázisban épül fel. **Jelenlegi állapot: mind a 7 fázis kész —
élő kép, felismerés, arcfelismerés, eseménynapló és kész webes felület.**

## Mit tud most

**Konfiguráció és naplózás (1. fázis)**
- Minden beállítás a `config.yaml`-ben van; a titkok a `.env`-ből oldódnak fel
  `${VALTOZO}` hivatkozással, `${VALTOZO:-alapertek}` alapértelmezéssel
- Teljes validáció beszédes hibaüzenetekkel: ismeretlen kulcs, rossz RTSP
  séma, duplikált kameranév, tartományon kívüli küszöb
- Naplózás konzolra és forgatott naplófájlba, állítható szintekkel
- A jelszó soha nem kerül a naplóba és HTTP válaszba sem — az URL maszkolva
  jelenik meg: `rtsp://admin:***@...`

**Kamerastreamek (2–3. fázis)**
- A `CameraStream` OpenCV-vel csatlakozik az RTSP URL-hez, és külön szálon
  olvassa a képkockákat
- A dekóder pufferét folyamatosan üríti (`grab`), és csak a beállított FPS
  ütemében dekódol (`retrieve`), így a fogyasztó mindig a legfrissebb képet
  kapja, nem egy felgyűlt sor elejét
- Kapcsolódási hibánál a szál nem hal meg: kiírja, mit érdemes ellenőrizni,
  és 5 másodpercenként újrapróbálkozik (állítható)
- Az összes engedélyezett kamera egyszerre indul, kameránként külön szálon,
  és mind ugyanabba a szálbiztos `FrameStore`-ba dolgozik
- Rendezett leállás: Ctrl+C-re minden kameraszál párhuzamosan leáll, zombi
  folyamat nem marad

**Objektumfelismerés (4. fázis)**
- Az `ObjectDetector` YOLOv8-at futtat a képkockákon (alapból `yolov8n.pt`)
- Csak a `config.yaml`-ban felsorolt osztályok kerülnek feldolgozásra — a
  szűrést már a modellnek átadjuk, így a többivel nem is foglalkozik
- Küszöbök kategóriánként (személy / állat / objektum), osztályonkénti
  felülírással
- A felismerés kameránként külön szálon fut, egy elemű sorból véve a képkockát:
  a modell soha nem lassítja a stream olvasását, és egyik kamera inferenciája
  sem tartja fel a másikat
- Bounding boxok és címkék (osztálynév + confidence %) a képre rajzolva, mielőtt
  a webes streamre kerül — NVR-szerű sárga keretek, mint a Frigate-nél
- Az elavult találatokat nem rajzoljuk ki: ha a detektálás megáll, a keretek
  eltűnnek, nem vezetik félre a nézőt

**Arcfelismerés (5. fázis)**
- Az arcokat csak a YOLO által talált `person` dobozokban keressük, ráhagyásos
  kivágáson — kevesebb átnézendő képpont, és az arc arányaiban nagyobb, ami
  pontosabb embeddinget ad
- InsightFace (ArcFace, 512 dimenziós embedding) ONNX Runtime-on; alapból
  `buffalo_s`, nagyobb pontossághoz `buffalo_l`
- Az ismert személyek a `faces/known/<Név>/` mappában laknak; az embeddingek
  induláskor készülnek, és egy `.pkl` cache-be kerülnek, ami automatikusan
  újraépül, ha a mappa vagy a modell változik
- Az ismert arcot néven naplózzuk, és csak ritkán (alapból óránként) mentünk
  róla friss képet a `faces/known/<Név>/seen/` almappába — a pillanatkép soha
  nem válik referencia fotóvá
- Az ismeretlen arc a `faces/unknown/` mappába kerül `időbélyeg_kamera.jpg`
  néven, ritkítva, hogy egy látogatóból ne legyen több száz fájl
- Az átfedő person dobozokban kétszer megtalált arc deduplikálva van
- A `register_face.py` parancssorból vesz fel valakit, és ellenőrzi, hogy
  tényleg van-e arc a képen

**Eseménynapló (6. fázis)**
- SQLite + SQLAlchemy: `events` (kamera, idő, objektumtípus, magabiztosság,
  kép) és `face_events` (személynév vagy `unknown`, hasonlóság, kép)
- Az adatbázis fájl és a séma induláskor automatikusan létrejön
- Ritkítás: ugyanaz az objektumtípus - és ugyanaz a személy - kameránként
  legfeljebb `storage.event_cooldown_seconds` időnként (alapból percenként)
  kerül be, így a folyamatos jelenlét nem árasztja el a naplót
- Egy újonnan megjelenő arc akkor is eseményt hoz létre, ha az objektum
  oldali ritkítás épp aktív - így egy látogató sem marad ki
- Az esemény-kép a kirajzolt keretekkel mentett képkocka, az
  `events/<kamera>/<dátum>/<idő>_<típus>.jpg` útvonalon
- Az `init_db.py` létrehozza, ellenőrzi és migrálja a sémát (új oszlopokat
  adatvesztés nélkül pótol)

**Webes felület (2–7. fázis)**
- FastAPI szerver, kameránként MJPEG végponttal: `/stream/{camera_id}`
- Reszponzív CSS grid: kameránként egy csempe, kameranévvel, leírással és
  élő állapotjelzővel
- A `/health` JSON-ben adja vissza minden kamera állapotát (kapcsolódás, FPS,
  képkockaszám, újracsatlakozások, utolsó hiba), valamint a kameránkénti
  detektálási állapotot (betöltött modell, feldolgozott képkockák, átlagos
  inferencia idő, talált objektumok)
- Minden csempén ott van, hogy éppen mit lát az adott kamera, és kiket ismert
  fel (zöld), illetve hány ismeretlen arcot lát (piros)
- Az arckeretek a streamre rajzolódnak: zöld a névvel az ismert személynél,
  piros „ismeretlen" felirattal az ismeretlennél
- Két nézet fülekkel egy oldalon: élő kamerarács és eseménylista
- Statisztika felül: mai események, aktív kamerák, ismeretlen arcok az elmúlt
  24 órában, ismert személyek az elmúlt 24 órában
- Eseménylista kártyákban, előnézeti képpel, kamera/típus/dátum szűréssel,
  személy kereső mezővel és lapozással; a kártyára kattintva nagyban nyílik a
  kép az esemény adataival és az arcokkal
- Piros sáv jelzi, ha az elmúlt percekben ismeretlen arcot látott a rendszer
- Reszponzív: telefonon is használható, és az élő streamek lekapcsolódnak,
  amíg az események fül van nyitva, így a rejtett fül nem eszi a sávszélességet
- Ha egy kamera nem elérhető, a stream nem törik meg: „nincs kép" táblát küld

## Telepítés

Előfeltétel: **Python 3.11+**, kb. 2 GB szabad hely, és az első futáshoz
internet (a YOLO súlyfájl és az arcmodell egyszer letöltődik).

```bash
git clone https://github.com/galandras12/Camera-facedetect.git
cd Camera-facedetect

python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

pip install -r requirements.txt
```

GPU nélküli gépen érdemes előbb a kisebb PyTorch csomagot feltenni:

```bash
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
```

## Konfiguráció

1. **Hozzáférési adatok.** `cp .env.example .env`, majd töltsd ki a kamera
   IP-címét, felhasználónevét és jelszavát. A TAPO kamerákhoz a TAPO appban
   kell *Kamera fiók* (Beállítások → Speciális beállítások → Kamera fiók).
   A `.env` git-ignorált.
2. **Kamerák és működés.** Szerkeszd a `config.yaml`-t — minden beállítás ott
   van, kommentekkel. Minden `enabled: true` kamera elindul és saját csempét kap:

```yaml
cameras:
  - name: "bejarat"
    description: "Bejárati ajtó"
    enabled: true
    rtsp_url: "rtsp://${CAM_BEJARAT_USER}:${CAM_BEJARAT_PASS}@${CAM_BEJARAT_HOST}:554/stream1"

detection:
  classes: ["person", "cat", "dog", "car"]   # mit keressen
  frame_sample_rate: 3                        # minden 3. képkockán fusson a modell

faces:
  match_threshold: 0.45                       # efelett "ismert" a személy

storage:
  event_cooldown_seconds: 60                  # kameránként/típusonként percenként egy sor
```

3. **Ismert arcok.** `python register_face.py --name "Anna" anna1.jpg anna2.jpg`
   — két-három, különböző szögből készült kép sokkal jobb, mint egy.

## Indítás

```bash
python main.py --check            # csak a konfiguráció ellenőrzése
python main.py --check-cameras    # minden kamerakapcsolat tesztelése
python main.py --check-model      # a YOLO modell betöltése
python main.py --check-faces      # az arcmodell és az ismert arcok betöltése
python main.py                    # webszerver indítása
python main.py --host 0.0.0.0     # elérhetővé tétel a házi hálózaton
```

Ezután nyisd meg: <http://localhost:8000/>. Leállítás `Ctrl+C`-vel — minden
kamera- és detektáló szál rendezetten leáll. Lépésről lépésre:
[INSTRUCTION.hu.md](INSTRUCTION.hu.md).

## Végpontok

| URL | Mit ad |
|-----|--------|
| `/` | rácsos nézet, kameránként egy élő csempével |
| `/stream/{camera_id}` | nyers MJPEG stream (a `camera_id` a kamera `name` mezője) |
| `/health` | minden kamera állapota JSON-ben |
| `/api/events` | eseménynapló kamera, típus, személy és dátum szerint szűrve, lapozva |
| `/api/events/{id}` | egy esemény a hozzá tartozó arcokkal |
| `/api/events/{id}/image` | az eseményhez tartozó kép |
| `/api/events/summary` | darabszámok kameránként, típusonként, személyenként |

## Projektstruktúra

```
capture/     kamerastreamek: CameraStream, CameraManager, FrameStore
core/        konfiguráció betöltés, naplózás
web/         FastAPI app, MJPEG streamelés, templates, static
detection/   YOLOv8 detektor, arcfelismerés, workerek, kirajzolás
storage/     SQLAlchemy modellek, eseménynapló, fájlmentés
faces/       mentett arcok (known/unknown)
events/      mentett esemény-képek
tests/       automata tesztek
config.yaml  konfiguráció
main.py      belépési pont
register_face.py  parancssori eszköz az ismert arcokhoz
init_db.py   adatbázis létrehozása és migrálása
```

## Ismert korlátok

- **Nincs beléptetés.** A felület bárki számára nyitva áll, aki eléri a portot.
  Csak a saját, megbízható hálózatodon használd — a portot ne nyisd ki az
  internet felé beléptetést végző reverse proxy nélkül.
- **A CPU a szűk keresztmetszet.** A `yolov8n` képkockánként nagyjából
  150–250 ms, az arcfelismerés hasonló mennyiséget tesz hozzá, tehát egy mai
  asztali CPU két-három kamerát visz kényelmesen `frame_sample_rate: 3`
  mellett. Több kamerához erősebb CPU, GPU (`device: "cuda"`) vagy ritkább
  mintavételezés kell.
- **Az MJPEG sávszélesség-igényes.** Minden néző teljes JPEG-et kap
  képkockánként; három csempe telefonon, mobilneten már érezhető. A WebRTC/HLS
  könnyebb lenne, de lényegesen bonyolultabb.
- **Nincs megőrzési szabály.** Az esemény-képek, arckivágások és az adatbázis
  korlátlanul nőnek. Az `events/`, `faces/unknown/` mappákat és a régi sorokat
  időnként takarítani kell.
- **Az arcfelismeréshez értékelhető arc kell.** A `faces.min_face_size`
  (alapból 40 képpont) alatt vagy erős ellenfényben nem azonosít senkit, a
  szorosan kivágott referencia képen pedig gyakran arcot sem talál.
- **Az eseménynapló szándékosan hiányos.** A ritkítás miatt a folyamatos
  jelenlétből percenként egy sor lesz, nem képkockánként egy — a cél az
  olvasható napló, nem a teljes képkocka-rögzítés.
- **Egy folyamat, egy gép.** Az SQLite és a folyamaton belüli szálak otthoni
  méretre vannak szabva, nem több tucat kamerára vagy több gépre.
- **Még nincs értesítés.** Az ismeretlen arc riasztása csak vizuális, a webes
  felületen belül.
- **Helyi idő.** Az időbélyegek a gép helyi idejét használják, időzóna-kezelés
  nincs az adatbázisban.

## Tervezési döntések

**Miért szálak és nem processzek?** A kamerák olvasása I/O-kötött munka: a
szál idejének nagy részében hálózati csomagra vár, a H.264 dekódolást pedig
az OpenCV natív FFmpeg rétege végzi, ami elengedi a GIL-t. A processzek
viszont minden képkockát — egy több MB-os numpy tömböt — másolással
(pickle vagy megosztott memória) adnának át, és a leállítás meg a hibakezelés
is lényegesen bonyolultabb lenne. Ha egy későbbi fázisban a felismerés
valóban CPU-kötött lesz tiszta Pythonban, azt a réteget érdemes processzekbe
tenni; a `FrameStore` határa pont azért van, hogy ez a hívók módosítása
nélkül cserélhető legyen.

**Miért csak a legfrissebb képkocka?** Egy megfigyelő rendszerben a régi
képkocka értéktelen. Egy növekvő sor csak memóriát enne és késleltetést
okozna, ezért a `FrameStore` kameránként pontosan egy képet tart: a legújabbat.
A detektáló workerek is egy elemű sorral iratkoznak fel, ami eldobja a régebbi
képkockát — így egy lassú modell sem torlaszolja el a feldolgozást.

**Miért kameránként külön modell példány?** Az ultralytics `predict` hívása nem
szálbiztos, tehát közös példánynál zárral kellene sorosítani — pont ez tenné
függővé egymástól a kamerákat. A `yolov8n` súlyfájl néhány MB, így a
kameránkénti külön példány olcsó ár a függetlenségért. Ugyanez igaz az
arcmodellre is; az ismert arcok adatbázisa és a mentést ritkító számláló
viszont közös, így a referenciák egyszer töltődnek be, és az „óránként egy
kép" szabály az egész rendszerre érvényes.

**Miért InsightFace és nem a dlib alapú `face_recognition`?** Három ok,
fontossági sorrendben:
1. *Pontosság élesben.* Az ArcFace embeddingek (512 dimenzió) lényegesen jobban
   bírják az oldalról, ellenfényben vagy félig elfordulva látott arcokat —
   márpedig egy megfigyelő kamera pont ilyeneket lát. A dlib 128 dimenziós
   modellje jó frontális portrékra, de azon kívül gyorsan romlik.
2. *CPU sebesség.* Az InsightFace ONNX Runtime-on fut, ami CPU-ra optimalizált:
   a `buffalo_s` csomag ezen a gépen ~290 ms egy teljes 640×640-es képkockán, és
   sokkal kevesebb a személy kivágásokon, amiket ténylegesen kap. A dlib CNN
   detektora CPU-n nagyságrenddel lassabb, a gyors HOG detektora pedig épp a
   nem frontális arcokat hagyja ki.
3. *Telepítés.* Az InsightFace + onnxruntime sima pip telepítés. A dlib-hez
   fordító kell, ami Windowson rendszeresen elakasztja a beüzemelést.

## Tesztek

```bash
python -m pytest tests -q
```

297 teszt, valódi kamera és modell letöltése nélkül: a tesztek generált
videófájlt használnak kameraforrásként, valamint hamis YOLO és arcmodellt, a
HTTP végpontokat pedig igazi uvicorn szerveren keresztül próbálják ki. Ha a
`yolov8n.pt` vagy az InsightFace modellcsomag elérhető helyben, külön
tesztkészletek a valódi modelleket is lefuttatják mintaképeken.

## Fázisok

| Fázis | Tartalom | Állapot |
|-------|----------|---------|
| 1 | Alapváz: struktúra, konfiguráció, naplózás, stubok | ✅ kész |
| 2 | Egy kamera élő képe weben (RTSP → MJPEG) | ✅ kész |
| 3 | Több kamera párhuzamosan, rácsos nézet, rendezett leállás | ✅ kész |
| 4 | YOLOv8 objektum-, állat- és személyfelismerés | ✅ kész |
| 5 | Arcfelismerés és arcmentés (known / unknown) | ✅ kész |
| 6 | SQLite + SQLAlchemy, esemény- és fájlmentés | ✅ kész |
| 7 | Kész webes felület: fülek, eseménylista, statisztika, riasztás | ✅ kész |
