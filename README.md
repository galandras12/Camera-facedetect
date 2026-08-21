# Otthoni kamera-megfigyelő rendszer

Saját gépen futtatható, Python alapú megfigyelő rendszer TAPO IP kamerákhoz.
A cél: több kamera RTSP streamjének egyidejű feldolgozása valós idejű objektum-,
állat- és személyfelismeréssel, arcfelismeréssel és arcmentéssel, webes felületen.

A rendszer 7 fázisban épül fel. **Jelenlegi állapot: 1. fázis kész.**

| Fázis | Tartalom | Állapot |
|-------|----------|---------|
| 1 | Projektváz, konfigurációkezelés, RTSP stream olvasás több kamerával | ✅ kész |
| 2–7 | Objektumfelismerés, arcfelismerés, adatbázis, webes felület, események | tervezett |

## 1. fázis - mit tud most

- Konfiguráció külső `config.yaml` fájlból, titkok `.env`-ből (`${VALTOZO}` feloldás)
- Tetszőleges számú kamera, kameránként külön beállításokkal
- RTSP stream olvasása kameránként külön szálon, mindig a legfrissebb képkockával
- Automatikus újracsatlakozás exponenciális visszalépéssel, ha egy kamera elérhetetlen
- Célzott FPS (a dekóder puffere folyamatosan ürül, csak a szükséges kockák dekódolódnak)
- Naplózás konzolra és fájlba, állapotjelentés kameránként (FPS, képkockák, újracsatlakozások)
- Tesztelhetőség valódi kamera nélkül, videófájlból vagy webkamerából

Felismerés, adatbázis és webes felület **még nincs** - azok a következő fázisok.

## Telepítés

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env               # ide jönnek a kamera hozzáférési adatok
```

Ezután szerkeszd a `.env` fájlt (kamera IP, felhasználónév, jelszó) és a
`config.yaml` fájlt (hány kamera van, melyik legyen bekapcsolva).

> A TAPO kamerákhoz a TAPO appban kell létrehozni egy „Kamera fiók”-ot
> (Beállítások → Speciális beállítások → Kamera fiók). Az RTSP útvonalak:
> `/stream1` (HD) és `/stream2` (kisebb felbontás).

## Használat

```bash
python main.py list                    # a konfigurált kamerák kiírása
python main.py test                    # egy képkocka minden engedélyezett kameráról
python main.py test --camera bejarat   # csak egy kamera tesztelése
python main.py run                     # folyamatos streamelés (Ctrl+C = leállítás)
python main.py run --duration 30       # 30 másodperces futás
```

Hasznos kapcsolók: `--config <fájl>`, `--env <fájl>`, `test --no-save`.

A `test` parancs a `paths.snapshots_dir` mappába menti a képet, így ellenőrizhető,
hogy tényleg a kamera képe érkezik-e.

### Tesztelés valódi kamera nélkül

```bash
python scripts/make_test_video.py samples/test.mp4
```

Ezután a `config.yaml`-ben állítsd a `teszt` kamera `enabled` értékét `true`-ra
(`source: "samples/test.mp4"`). Webkamerával: `source: 0`.

### Automata tesztek

```bash
python -m pytest tests -q
```

## Projektstruktúra

```
capture/     kamerastream kezelés (RTSP olvasás, újracsatlakozás, több kamera)
core/        konfiguráció betöltés, naplózás
detection/   YOLO + arcfelismerés          (2-3. fázis)
storage/     DB modellek, fájlmentés       (4. fázis)
web/         FastAPI app, templates, static (5. fázis)
faces/       mentett arcok (known/unknown)
events/      mentett esemény-képek
scripts/     segédszkriptek
tests/       automata tesztek
config.yaml  konfiguráció
main.py      belépési pont
```

## Konfiguráció

Minden beállítás a `config.yaml`-ben van, magyarázó kommentekkel. A fontosabbak:

| Kulcs | Jelentés |
|-------|----------|
| `capture.target_fps` | másodpercenként feldolgozott képkockák száma |
| `capture.rtsp_transport` | `tcp` (stabilabb) vagy `udp` |
| `capture.read_timeout_seconds` | ennyi képkocka nélküli másodperc után újracsatlakozás |
| `capture.reconnect_delay_seconds` | első újracsatlakozási várakozás (majd duplázódik) |
| `cameras[].host/port/stream_path` | ebből épül fel az RTSP URL |
| `cameras[].username/password` | `${VALTOZO}` formában, a `.env`-ből |
| `cameras[].url` | teljes RTSP URL, ha nem a host/port formát használod |
| `cameras[].source` | fájl vagy webkamera index (teszteléshez) |
| `cameras[].resize_width` | feldolgozás előtti átméretezés szélessége |

A jelszavak soha nem kerülnek a naplóba: a napló a maszkolt URL-t írja ki.

## Hibakeresés

| Tünet | Teendő |
|-------|--------|
| `Hiányzó környezeti változó` | nincs `.env`, vagy hiányzik belőle egy változó |
| `Nem sikerült csatlakozni` | IP/jelszó ellenőrzése, RTSP engedélyezve van-e a kamerán |
| Szaggatott kép, sok újracsatlakozás | `rtsp_transport: tcp`, kisebb `target_fps`, vagy `/stream2` |
| Magas CPU-használat | kisebb `target_fps`, `resize_width` beállítása |
