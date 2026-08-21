# Otthoni kamera-megfigyelő rendszer

Saját gépen futtatható, Python alapú megfigyelő rendszer TAPO IP kamerákhoz.
Cél: több kamera RTSP streamjének egyidejű feldolgozása valós idejű objektum-,
állat- és személyfelismeréssel, arcfelismeréssel és arcmentéssel, webes
felületen megjelenítve.

Angol változat: [README.md](README.md) ·
Telepítési útmutató: [INSTRUCTION.hu.md](INSTRUCTION.hu.md) ·
Változásnapló: [CHANGELOG.hu.md](CHANGELOG.hu.md)

A rendszer 7 fázisban épül fel. **Jelenlegi állapot: a 4. fázis kész —
több kamera élő képe YOLOv8 objektumfelismeréssel.**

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

**Webes felület (2–4. fázis)**
- FastAPI szerver, kameránként MJPEG végponttal: `/stream/{camera_id}`
- Reszponzív CSS grid: kameránként egy csempe, kameranévvel, leírással és
  élő állapotjelzővel
- A `/health` JSON-ben adja vissza minden kamera állapotát (kapcsolódás, FPS,
  képkockaszám, újracsatlakozások, utolsó hiba), valamint a kameránkénti
  detektálási állapotot (betöltött modell, feldolgozott képkockák, átlagos
  inferencia idő, talált objektumok)
- Minden csempén ott van, hogy éppen mit lát az adott kamera
- Ha egy kamera nem elérhető, a stream nem törik meg: „nincs kép" táblát küld

**Ami még nincs kész:** arcfelismerés, adatbázis réteg és eseménytárolás.
Ezek a modulok dokumentált interfész vázlatként léteznek.

## Gyors indulás

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env             # töltsd ki a kamera IP-t, felhasználót, jelszót
python main.py --check-cameras   # kamerák elérhetőségének ellenőrzése
python main.py --check-model     # a YOLO modell betöltésének ellenőrzése
python main.py                   # webszerver indítása
```

Ezután nyisd meg: <http://localhost:8000/>. Részletek:
[INSTRUCTION.hu.md](INSTRUCTION.hu.md).

## Végpontok

| URL | Mit ad |
|-----|--------|
| `/` | rácsos nézet, kameránként egy élő csempével |
| `/stream/{camera_id}` | nyers MJPEG stream (a `camera_id` a kamera `name` mezője) |
| `/health` | minden kamera állapota JSON-ben |

## Projektstruktúra

```
capture/     kamerastreamek: CameraStream, CameraManager, FrameStore
core/        konfiguráció betöltés, naplózás
web/         FastAPI app, MJPEG streamelés, templates, static
detection/   YOLOv8 detektor, detektáló workerek, kirajzolás
             (az arcfelismerés még interfész vázlat)
storage/     DB modellek, fájlmentés       (interfész vázlat)
faces/       mentett arcok (known/unknown)
events/      mentett esemény-képek
tests/       automata tesztek
config.yaml  konfiguráció
main.py      belépési pont
```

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
kameránkénti külön példány olcsó ár a függetlenségért.

## Tesztek

```bash
python -m pytest tests -q
```

157 teszt, valódi kamera és modell letöltése nélkül: a tesztek generált
videófájlt használnak kameraforrásként és hamis YOLO modellt, a HTTP
végpontokat pedig igazi uvicorn szerveren keresztül próbálják ki. Ha a
`yolov8n.pt` elérhető helyben, egy külön tesztkészlet a valódi modellt is
lefuttatja egy mintaképen.

## Fázisok

| Fázis | Tartalom | Állapot |
|-------|----------|---------|
| 1 | Alapváz: struktúra, konfiguráció, naplózás, stubok | ✅ kész |
| 2 | Egy kamera élő képe weben (RTSP → MJPEG) | ✅ kész |
| 3 | Több kamera párhuzamosan, rácsos nézet, rendezett leállás | ✅ kész |
| 4 | YOLOv8 objektum-, állat- és személyfelismerés | ✅ kész |
| 5 | Arcfelismerés és arcmentés (known / unknown) | tervezett |
| 6 | SQLite + SQLAlchemy, esemény- és fájlmentés | tervezett |
| 7 | Finomhangolás, értesítések, üzemeltetés | tervezett |
