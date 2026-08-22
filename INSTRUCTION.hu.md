# Telepítési és beüzemelési útmutató

Angol változat: [INSTRUCTION.md](INSTRUCTION.md)

Ez az útmutató végigvezet a telepítésen, a kamerák előkészítésén és a webes
felület elindításán. Becsült idő: 15–20 perc.

## 1. Előfeltételek

- **Python 3.11 vagy újabb** (`python3 --version`)
- Egy vagy több **TAPO IP kamera** ugyanazon a helyi hálózaton
- Kb. 2 GB szabad hely (OpenCV, FastAPI, PyTorch, InsightFace)
- Az első indításhoz internet: a `yolov8n.pt` súlyfájl és az InsightFace
  modellcsomag egyszer letöltődik
- Linux, macOS vagy Windows

## 2. A kamera előkészítése

A TAPO kamerákon az RTSP hozzáférés alapból ki van kapcsolva, előbb létre kell
hozni hozzá egy kamera fiókot:

1. Nyisd meg a **TAPO alkalmazást**, és válaszd ki a kamerát
2. **Beállítások → Speciális beállítások → Kamera fiók**
3. Adj meg egy felhasználónevet és jelszót — ez *nem* a TP-Link fiókod
   belépési adata, hanem egy külön, helyi fiók
4. Jegyezd fel a kamera **IP-címét**: Beállítások → Eszközinformáció, vagy a
   routered DHCP kliens listája

Minden TAPO kamera két RTSP útvonalat kínál:

| Útvonal | Jelentés |
|---------|----------|
| `/stream1` | nagy felbontás (általában 1080p) |
| `/stream2` | kisebb felbontás, kevesebb CPU és sávszélesség |

Az így kapott URL formája:
`rtsp://felhasznalo:jelszo@192.168.0.101:554/stream1`

**Tipp:** adj a kameráknak fix IP-t (vagy DHCP foglalást) a routeren, különben
megváltozhat a címük, és elszáll a konfiguráció.

## 3. A projekt telepítése

```bash
git clone https://github.com/galandras12/Camera-facedetect.git
cd Camera-facedetect

python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

pip install -r requirements.txt
```

A telepítés felhúzza az OpenCV-t, a FastAPI-t, az uvicornt, az ultralytics-et
(YOLOv8), az insightface-t (arcfelismerés) és a függőségeiket.

**Kisebb telepítés GPU nélküli gépen.** Az `ultralytics` a PyTorch-ot is
telepíti, aminek az alapértelmezett csomagja CUDA támogatással jön, és nagy.
Ha nincs GPU-d, előbb a CPU-s változatot tedd fel:

```bash
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
```

## 4. A hozzáférési adatok megadása

```bash
cp .env.example .env
```

Szerkeszd a `.env` fájlt — ez git-ignorált, tehát a titkok nem hagyják el a
gépedet:

```ini
LOG_LEVEL=INFO

CAM_BEJARAT_HOST=192.168.0.101
CAM_BEJARAT_USER=kamera_felhasznalo
CAM_BEJARAT_PASS=kamera_jelszo

CAM_UDVAR_HOST=192.168.0.102
CAM_UDVAR_USER=kamera_felhasznalo
CAM_UDVAR_PASS=kamera_jelszo
```

## 5. A kamerák beállítása a konfigurációban

Nyisd meg a `config.yaml` fájlt. Minden kamera egy bejegyzés a `cameras`
listában, és minden `enabled: true` bejegyzés elindul, saját csempét kapva a
weboldalon.

```yaml
cameras:
  - name: "bejarat"                  # egyedi azonosító, ez szerepel az URL-ben is
    description: "Bejárati ajtó"
    enabled: true
    rtsp_url: "rtsp://${CAM_BEJARAT_USER}:${CAM_BEJARAT_PASS}@${CAM_BEJARAT_HOST}:554/stream1"

  - name: "udvar"
    description: "Hátsó udvar"
    enabled: true
    rtsp_url: "rtsp://${CAM_UDVAR_HOST}:554/stream1"
    username: "${CAM_UDVAR_USER}"    # másik lehetőség: külön mezőben az adatok
    password: "${CAM_UDVAR_PASS}"
```

Csak egy fizikai kamerád van, de kipróbálnád a több kamerás nézetet? Vegyél
fel egy második bejegyzést ugyanannak az eszköznek a `/stream2` útvonalára
(vagy akár ugyanarra az URL-re) más `name` értékkel.

Hasznos beállítások ugyanebben a fájlban:

| Kulcs | Jelentés |
|-------|----------|
| `capture.target_fps` | kameránként másodpercenként kiolvasott képkockák száma |
| `capture.rtsp_transport` | `tcp` (stabilabb) vagy `udp` |
| `capture.reconnect_delay_seconds` | hiba után ennyi mp múlva próbálkozunk újra |
| `capture.resize_width` | átméretezés szélessége (üres = eredeti felbontás) |
| `web.host` / `web.port` | a szerver címe és portja |
| `web.stream_fps` / `web.jpeg_quality` | az MJPEG stream sűrűsége és minősége |

## 6. A felismerés beállítása

A `config.yaml` `detection` szekciója szabályozza, mit keressen a rendszer:

```yaml
detection:
  enabled: true
  model_path: "yolov8n.pt"     # első használatkor automatikusan letöltődik
  device: "cpu"                # "cuda" / "cuda:0", ha van GPU-d
  frame_sample_rate: 3         # minden 3. beérkező képkockán fusson a modell
  classes:                     # csak ezek a COCO osztályok kerülnek feldolgozásra
    - "person"
    - "cat"
    - "dog"
    - "car"
  person_confidence: 0.5       # küszöbök kategóriánként
  animal_confidence: 0.4
  object_confidence: 0.4
  class_confidence:            # opcionális osztályonkénti felülírás
    car: 0.55
  draw_boxes: true
  box_color: "#FFD700"
```

Hasznos osztálynevek a COCO készletből: `person`, `cat`, `dog`, `bird`, `horse`,
`car`, `truck`, `bus`, `motorcycle`, `bicycle`, `backpack`, `umbrella`.

**Hangolási tippek.** A felismerés a drága művelet: CPU-n egy képkocka nagyjából
150–250 ms a `yolov8n` modellel. Ha a gép nem bírja, növeld a
`frame_sample_rate` értékét (kevesebb elemzett képkocka), csökkentsd a
`capture.resize_width` értékét (kisebb kép), vagy szűkítsd a `classes` listát.
Az élő képet a felismerés soha nem lassítja — külön szálakon fut —, így a
stream akkor is folyamatos marad, ha a modell lemarad.

## 7. Az arcfelismerés beállítása

A `config.yaml` `faces` szekciója szabályozza a felismerést és a mentést:

```yaml
faces:
  enabled: true
  model_pack: "buffalo_s"           # buffalo_s = gyorsabb, buffalo_l = pontosabb
  device: "cpu"
  det_size: 320                     # az arcdetektálás bemeneti mérete (kisebb = gyorsabb)
  match_threshold: 0.45             # efeletti koszinusz hasonlóság = ismert személy
  min_face_size: 40                 # ennél kisebb (képpont) arcot kihagyunk
  save_unknown: true
  unknown_save_interval_seconds: 30 # kameránkénti ritkítás az ismeretlen mentéseknél
  known_save_interval_minutes: 60   # ismert személyről óránként egy friss kép
  known_color: "#00E676"
  unknown_color: "#FF5252"
```

### Ismert személy regisztrálása

```bash
python register_face.py --name "Anna" anna1.jpg anna2.jpg
python register_face.py --list        # ki van felvéve
python register_face.py --remove "Anna"
python register_face.py --rebuild     # az embedding cache újraépítése
```

A képek a `faces/known/Anna/` mappába másolódnak, és ezek lesznek a személy
referencia képei. Két-három, különböző szögből készült fotó sokkal jobban
működik, mint egyetlen kép. Az eszköz ellenőrzi, hogy tényleg felismerhető-e
arc a képen, és a használhatatlan képeket visszautasítja.

**Ne vágd szorosan az arcra a referencia képet.** A detektornak kell némi
kontextus körülötte; egy szorosan kivágott arcot gyakran meg sem talál. Hagyd
rajta a vállat és egy kis hátteret.

A futás közben készült pillanatképek a `faces/known/<Név>/seen/` mappába
kerülnek, és szándékosan *nem* számítanak referenciának — így egy rosszul
sikerült képkocka soha nem rontja el a felismerést.

## 8. Az eseménynapló

Amit a rendszer észlel, az egy SQLite adatbázisba kerül (alapból
`data/surveillance.db`). Az adatbázis és a táblái induláskor automatikusan
létrejönnek — nem kell semmit előkészítened.

```yaml
storage:
  database_url: "sqlite:///data/surveillance.db"
  save_events: true
  save_event_images: true
  event_cooldown_seconds: 60   # ugyanaz a típus / személy kameránként percenként egyszer
  events_dir: "events"
```

**Miért kell a ritkítás?** Aki a kamera előtt áll, az minden képkockán
detekciót ad. Ritkítás nélkül ez percenként több száz sor lenne egyetlen
látogatóról. Az alapértelmezett egyperces ablakkal kameránként és típusonként
egy sor keletkezik — egy újonnan megjelenő arc viszont azonnal eseményt hoz
létre, tehát senki nem marad ki.

Az adatbázis kezelése:

```bash
python init_db.py            # a hiányzó táblák létrehozása
python init_db.py --info     # a séma állapota (verzió, táblák, oszlopok)
python init_db.py --migrate  # újabb verzió által bevezetett oszlopok pótlása
python init_db.py --reset --yes   # minden adat törlése és újrakezdés
```

A `--migrate` adatvesztés nélkül adja hozzá az új oszlopokat a meglévő
táblákhoz. Az SQLite nem tud oszlopot törölni vagy típust váltani; ha valaha
ilyen kellene, az `--info` megmutatja az eltérést, a `--reset` pedig nulláról
építi újra.

## 9. A beállítás ellenőrzése

Először a konfiguráció, a kamerák megérintése nélkül:

```bash
python main.py --check
```

Utána a tényleges kamerakapcsolatok:

```bash
python main.py --check-cameras
```

Végül a felismerő modell (első futáskor letölti a súlyfájlt):

```bash
python main.py --check-model
```

És az arcfelismerés:

```bash
python main.py --check-faces
```

Betölti az arcmodellt, és kiírja a regisztrált személyeket a hozzájuk tartozó
referencia képek számával.

Sikeres futás így néz ki:

```
Modell betöltése: yolov8n.pt (cpu)
  person     kategória: person  küszöb: 0.50
  cat        kategória: animal  küszöb: 0.40
  car        kategória: object  küszöb: 0.55
SIKERES - a modell betöltődött és a figyelt osztályok feloldva.
```

Sikeres futás így néz ki:

```
[bejarat] SIKERES - 1280x720 méretű képkocka érkezett.
[udvar]   SIKERES - 1280x720 méretű képkocka érkezett.
Kamera teszt: 2/2 sikeres.
```

A kilépési kód `0`, ha minden kamera válaszolt, és `1`, ha bármelyik hibázott.

## 10. A szerver indítása

```bash
python main.py
```

Az indulási napló kiírja a pontos címeket:

```
Kamerák a webes felületen (2): bejarat, udvar
Nyisd meg a böngészőben: http://localhost:8000/
  MJPEG stream - bejarat: http://localhost:8000/stream/bejarat
  MJPEG stream - udvar: http://localhost:8000/stream/udvar
```

Nyisd meg a böngészőben: <http://localhost:8000/>. Leállítás `Ctrl+C`-vel —
ilyenkor minden kameraszál rendezetten leáll.

### A felület használata

Az oldalnak két füle van:

- **Élő kép** — kameránként egy csempe a kirajzolt keretekkel érkező MJPEG
  streammel, alatta a felismert objektumok és nevek.
- **Események** — az eseménynapló kártyákban. Szűrhetsz kamerára, típusra és
  dátumra, kereshetsz személynévre, vagy a *Csak ismeretlen* gombbal az
  ismeretlen arcokra. A kártyára kattintva nagyban nyílik a kép, az esemény
  adataival és a hozzá tartozó arcokkal.

A két nézet felett négy szám foglalja össze az állapotot: mai események, aktív
kamerák, ismeretlen arcok az elmúlt 24 órában, ismert személyek az elmúlt 24
órában. Ha a `web.unknown_alert_minutes` (alapból 5) percen belül ismeretlen
arcot látott a rendszer, piros sáv jelenik meg a tetején; a *Megnézem* gomb
egyből az adott eseményre ugrik.

Az élő streamek lekapcsolódnak, amíg az események fül van nyitva, így egy
telefonon hagyott eseménylista nem tölt tovább videót.

### Elérés más eszközről

Alapból a szerver csak a saját gépről érhető el. Ha telefonról vagy másik
gépről is néznéd a házi hálózaton:

```bash
python main.py --host 0.0.0.0
```

Ezután nyisd meg: `http://<a-géped-IP-címe>:8000/`. A tűzfalon engedélyezd a
portot. Állandó beállításként a `config.yaml`-ben is megadhatod:
`web.host: "0.0.0.0"`.

> **Biztonsági megjegyzés:** a felületen még nincs beléptetés, ezért csak a
> saját, megbízható hálózatodon tedd elérhetővé — a portot soha ne nyisd ki
> az internet felé.

### Parancssori kapcsolók

| Kapcsoló | Hatás |
|----------|-------|
| `--config <fájl>` | másik konfigurációs fájl (alapértelmezés: `config.yaml`) |
| `--env <fájl>` | másik env fájl (alapértelmezés: `.env`) |
| `--log-level DEBUG` | a konfigurációban megadott naplószint felülírása |
| `--host` / `--port` | a cím és a port felülírása |
| `--check` | konfiguráció betöltése és ellenőrzése, majd kilépés |
| `--check-cameras` | minden engedélyezett kamera tesztelése, majd kilépés |
| `--check-model` | a YOLO modell betöltése és a figyelt osztályok kiírása, majd kilépés |
| `--check-faces` | az arcmodell és az ismert arcok betöltése, majd kilépés |

## 11. Tesztek futtatása

```bash
python -m pytest tests -q
```

A tesztekhez nem kell kamera és modell letöltés sem: generált videófájlt
használnak kameraforrásként és hamis YOLO modellt. Ha a `yolov8n.pt` elérhető,
egy külön tesztkészlet a valódi modellt is lefuttatja egy mintaképen.

## Hibakeresés

| Tünet | Teendő |
|-------|--------|
| `Hiányzó környezeti változó` | nincs `.env`, vagy hiányzik belőle egy változó |
| `Nem sikerült csatlakozni` | `python main.py --check-cameras`; ellenőrizd az IP-t, a kamera fiókot és hogy engedélyezve van-e az RTSP |
| A böngészőben „NINCS KEP" tábla | a kamera nem elérhető; a napló mutatja az okot, a rendszer 5 mp-enként újrapróbálkozik |
| Szaggatott kép | kisebb `capture.target_fps` / `web.stream_fps`, vagy a `/stream2` útvonal |
| Magas CPU-használat | kisebb `capture.resize_width`, `web.jpeg_quality` vagy FPS |
| Telefonról nem érhető el | indítás `--host 0.0.0.0`-val, és a port engedélyezése a tűzfalon |
| `Address already in use` | a portot más folyamat foglalja: `python main.py --port 8080` |
| `A YOLO modell betöltése sikertelen` | ellenőrizd a `detection.model_path` értékét; az alapértelmezett súlyfájlhoz első futáskor internet kell |
| Nincsenek keretek a képen | nézd meg a `/health`-et: `model_loaded` igaz? nő a `frames_processed`? benne van az objektum a `classes` listában? a küszöb felett van a találat? |
| Lemarad a felismerés | növeld a `frame_sample_rate` értékét, csökkentsd a `capture.resize_width`-et, vagy szűkítsd a `classes` listát |
| Túl sok téves keret | emeld a kategória küszöbét, vagy adj hozzá `class_confidence` felülírást |
| Egy ismert személyt nem ismer fel | vegyél fel több referencia képet más szögekből, vagy csökkentsd kicsit a `faces.match_threshold` értékét (pl. 0.40) |
| Két különböző embert összekever | emeld a `faces.match_threshold` értékét (pl. 0.50), és ellenőrizd, hogy minden mappában tényleg csak az adott személy van |
| Egyáltalán nem talál arcot | túl kicsi lehet az arc: csökkentsd a `faces.min_face_size` értékét, emeld a `faces.det_size`-t, vagy vidd közelebb a kamerát |
| Gyorsan telik a `faces/unknown/` | emeld az `faces.unknown_save_interval_seconds` értékét, vagy regisztráld a visszatérő látogatókat |
| Túl sok esemény keletkezik | emeld a `storage.event_cooldown_seconds` értékét |
| Egyáltalán nincs esemény | be van kapcsolva a `storage.save_events`? nő a `/health`-ben az `events.written`? egyáltalán észlel valamit a rendszer? |
| `unable to open database file` | a `storage.database_url` mappája nem írható |
| Frissítés után elavult a séma | `python init_db.py --migrate` |

### Az eseménynapló lekérdezése

```bash
curl -s localhost:8000/api/events | python3 -m json.tool | head -40
curl -s "localhost:8000/api/events?camera=bejarat&type=person" | python3 -m json.tool
curl -s "localhost:8000/api/events?from=2026-08-21&to=2026-08-21&per_page=50" | python3 -m json.tool
curl -s "localhost:8000/api/events?person=Anna" | python3 -m json.tool
curl -s localhost:8000/api/events/summary | python3 -m json.tool
curl -s localhost:8000/api/events/12 | python3 -m json.tool     # egy esemény az arcaival
curl -s localhost:8000/api/events/12/image -o esemeny.jpg       # az esemény képe
```

Az `/api/events` paraméterei: `camera`, `type`, `person`, `from`, `to`
(`ÉÉÉÉ-HH-NN` vagy ISO időbélyeg), `page` (1-től) és `per_page` (max 200).
A válasz tartalmazza az `items`, `total`, `page`, `per_page` és `pages` mezőket.

### A mentett fájlok és a felismerés pontosságának ellenőrzése

```bash
ls -lt faces/unknown/ | head           # a legfrissebb ismeretlen arcok
ls -lt "faces/known/Anna/seen/" | head # friss pillanatképek egy ismert személyről
grep "Ismert arc" logs/surveillance.log | tail    # felismerések százalékkal
grep "Ismeretlen arc" logs/surveillance.log | tail
curl -s localhost:8000/health | python3 -m json.tool
```

A `/health` válasz kameránként megmutatja, kiket lát éppen a rendszer, hány
ismeretlen arc van, és hány képkockát dolgozott fel a felismerés. Minden
felismerés naplózva van a hasonlósági százalékkal — ezt a számot érdemes
figyelni, amikor a `match_threshold` értéket hangolod.

A naplók a `logs/surveillance.log` fájlba (forgatva) és a konzolra kerülnek.
