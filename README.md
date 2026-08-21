# Otthoni kamera-megfigyelő rendszer

Saját gépen futtatható, Python alapú megfigyelő rendszer TAPO IP kamerákhoz.
Cél: több kamera RTSP streamjének egyidejű feldolgozása valós idejű objektum-,
állat- és személyfelismeréssel, arcfelismeréssel és arcmentéssel, webes felületen.

A rendszer 7 fázisban épül fel. **Jelenlegi állapot: 2. fázis kész -
egy kamera élő képe böngészőben.**

## Mit tud most

- Konfiguráció külső `config.yaml`-ből, titkok `.env`-ből (`${VALTOZO}` feloldás)
- RTSP stream olvasása OpenCV-vel, külön szálon, mindig a legfrissebb képkockával
- Kapcsolódási hiba esetén beszédes hibaüzenet és automatikus újrapróbálkozás
  (alapértelmezés: 5 másodpercenként), a szerver leállása nélkül
- FastAPI szerver MJPEG végponttal: `/stream/{camera_id}`
- Egyszerű HTML oldal, ami `<img>` taggel jeleníti meg az élő képet
- Ha nincs kép, a stream „nincs kapcsolat" táblát küld, nem törik meg
- Naplózás konzolra és forgatott naplófájlba, szintekkel

Jelenleg **a `config.yaml` első kamerája** jelenik meg. Felismerés, adatbázis
és több kamerás nézet a következő fázisokban jön.

## Telepítés

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env               # ide jönnek a kamera hozzáférési adatok
```

A `.env`-ben az első kamera adatai kötelezőek:

```ini
CAM_BEJARAT_HOST=192.168.0.101
CAM_BEJARAT_USER=kamera_felhasznalo
CAM_BEJARAT_PASS=kamera_jelszo
```

> A TAPO kamerákhoz a TAPO appban kell létrehozni egy „Kamera fiók"-ot
> (Beállítások → Speciális beállítások → Kamera fiók). Az RTSP útvonalak:
> `/stream1` (HD) és `/stream2` (kisebb felbontás). A `config.yaml` a
> `rtsp://felhasznalo:jelszo@kamera_ip:554/stream1` formátumot használja,
> az adatok a `.env`-ből behelyettesítve.

## Futtatás

```bash
python main.py                     # webszerver indítása
python main.py --check             # csak a konfiguráció ellenőrzése
python main.py --check-camera      # kamerakapcsolat tesztelése, szerver nélkül
python main.py --host 0.0.0.0      # elérhetővé tétel a házi hálózaton
python main.py --port 8080
```

Indulás után a naplóban megjelenik a pontos cím. Alapértelmezés szerint:

| Cím | Mit ad |
|-----|--------|
| <http://localhost:8000/> | HTML oldal az élő képpel |
| <http://localhost:8000/stream/bejarat> | nyers MJPEG stream (`camera_id` = a kamera neve) |
| <http://localhost:8000/health> | JSON állapot: kapcsolódás, FPS, képkockaszám |

Leállítás: `Ctrl+C`.

### Tesztek

```bash
python -m pytest tests -q
```

A tesztek generált videófájlt használnak kamera helyett, így valódi hardver
nélkül is lefutnak.

## Projektstruktúra

```
capture/     kamerastream kezelés (CameraStream kész, CameraManager stub)
core/        konfiguráció betöltés, naplózás
web/         FastAPI app, MJPEG streamelés, templates, static
detection/   YOLO + arcfelismerés         (stub - következő fázisok)
storage/     DB modellek, fájlmentés      (stub - következő fázis)
faces/       mentett arcok (known/unknown)
events/      mentett esemény-képek
tests/       automata tesztek
config.yaml  konfiguráció
main.py      belépési pont
```

## Konfiguráció

Minden beállítás a `config.yaml`-ben van, magyarázó kommentekkel. A titkok
`${VALTOZO}` hivatkozással a `.env`-ből oldódnak fel; a `${VALTOZO:-alapertek}`
forma alapértelmezést is megad. A jelszavak soha nem kerülnek a naplóba és a
`/health` válaszba sem — az URL maszkolva jelenik meg (`rtsp://admin:***@...`).

| Kulcs | Jelentés |
|-------|----------|
| `app.log_level` / `log_file` | naplózási szint és naplófájl |
| `cameras[].name` | egyedi kameranév, ez a `camera_id` az URL-ben |
| `cameras[].rtsp_url` | RTSP URL (hitelesítéssel vagy anélkül) |
| `cameras[].username` / `password` | ha az URL nem tartalmazza a hitelesítést |
| `cameras[].enabled` | a kamera aktív-e |
| `capture.target_fps` | másodpercenként kiolvasott képkockák száma |
| `capture.rtsp_transport` | `tcp` (stabilabb) vagy `udp` |
| `capture.reconnect_delay_seconds` | hiba után ennyi mp múlva próbálkozunk újra |
| `capture.read_timeout_seconds` | ennyi képkocka nélküli mp után újracsatlakozás |
| `capture.resize_width` | átméretezés szélessége (üres = eredeti felbontás) |
| `web.host` / `web.port` | a szerver címe és portja |
| `web.stream_fps` / `jpeg_quality` | az MJPEG stream sűrűsége és minősége |
| `detection.*` | felismerési küszöbök (a következő fázisokhoz) |
| `storage.*` | adatbázis és mentési útvonalak (a következő fázisokhoz) |

## Hibakeresés

| Tünet | Teendő |
|-------|--------|
| `Hiányzó környezeti változó` | nincs `.env`, vagy hiányzik belőle egy változó |
| `Nem sikerült csatlakozni` | `python main.py --check-camera`; IP, felhasználó/jelszó, RTSP engedélyezés ellenőrzése |
| A böngészőben „NINCS KEP" tábla | a kamera nem elérhető; a napló mutatja az okot, a rendszer 5 mp-enként újrapróbálkozik |
| Szaggatott kép | kisebb `capture.target_fps` / `web.stream_fps`, vagy `/stream2` használata |
| Magas CPU-használat | kisebb `resize_width`, `jpeg_quality` vagy FPS |
| A telefonról nem érhető el | `python main.py --host 0.0.0.0`, és a tűzfalon engedélyezd a portot |

## Fázisok

| Fázis | Tartalom | Állapot |
|-------|----------|---------|
| 1 | Alapváz: struktúra, konfiguráció, naplózás, stubok | ✅ kész |
| 2 | Egy kamera élő képe weben (RTSP → MJPEG) | ✅ kész |
| 3 | YOLOv8 objektum-, állat- és személyfelismerés | tervezett |
| 4 | Arcfelismerés és arcmentés (known / unknown) | tervezett |
| 5 | SQLite + SQLAlchemy, esemény- és fájlmentés | tervezett |
| 6 | Több kamera párhuzamosan, webes áttekintő nézet | tervezett |
| 7 | Finomhangolás, értesítések, üzemeltetés | tervezett |
