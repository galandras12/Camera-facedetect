# Otthoni kamera-megfigyelő rendszer

Saját gépen futtatható, Python alapú megfigyelő rendszer TAPO IP kamerákhoz.
Cél: több kamera RTSP streamjének egyidejű feldolgozása valós idejű objektum-,
állat- és személyfelismeréssel, arcfelismeréssel és arcmentéssel, webes felületen.

A rendszer 7 fázisban épül fel. **Jelenlegi állapot: 1. fázis (alapváz) kész.**

## 1. fázis - mit tartalmaz

- Teljes mappastruktúra a tervezett rétegek szerint
- `config.yaml` sablon: kameralista, detektálási beállítások, mentési útvonalak
- `.env.example` az érzékeny adatokhoz (jelszó nem kerül a gitbe)
- Config betöltő modul (yaml + dataclass), teljes validációval
- Naplózás konzolra és forgatott naplófájlba, szintekkel
- `requirements.txt` az eddig ismert függőségekkel
- Modul stubok docstringgel, hogy látszódjon a tervezett interfész
- `main.py`, ami betölti a configot, elindítja a naplózást és összegzést ír ki

**Nincs még benne:** kamerakapcsolódás, detektálás, adatbázis, webszerver -
ezek a következő fázisokban jönnek.

## Telepítés

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env               # ide jönnek a kamera hozzáférési adatok
```

Az 1. fázis futásához elég a `PyYAML` és a `python-dotenv`; a
`requirements.txt` a későbbi fázisok ismert csomagjait is tartalmazza.

## Futtatás

```bash
python main.py
```

Kapcsolók: `--config <fájl>` (alapértelmezés: `config.yaml`),
`--env <fájl>` (alapértelmezés: `.env`), `--log-level DEBUG|INFO|WARNING|ERROR|CRITICAL`.

Sikeres futás esetén a kimenetben szerepel:

```
Rendszer inicializálva, 2 kamera konfigurálva
```

A kilépési kód `0`. Hibás vagy hiányzó konfiguráció esetén `2`, ha a mentési
mappák nem hozhatók létre, `3`.

### Tesztek

```bash
python -m pytest tests -q
```

## Projektstruktúra

```
capture/     kamerastream kezelés         (stub - 2. fázis)
detection/   YOLO + arcfelismerés         (stub - 2-3. fázis)
storage/     DB modellek, fájlmentés      (stub - 4. fázis)
web/         FastAPI app, templates, static (stub - 5. fázis)
core/        konfiguráció betöltés, naplózás
faces/       mentett arcok (known/unknown)
events/      mentett esemény-képek
tests/       automata tesztek
config.yaml  konfiguráció
main.py      belépési pont
```

## Konfiguráció

Minden beállítás a `config.yaml`-ben van, magyarázó kommentekkel. A titkok
`${VALTOZO}` hivatkozással a `.env`-ből oldódnak fel; a `${VALTOZO:-alapertek}`
forma alapértelmezést is megad. A jelszavak soha nem kerülnek a naplóba,
az URL maszkolva jelenik meg (`rtsp://admin:***@...`).

| Kulcs | Jelentés |
|-------|----------|
| `app.log_level` | naplózási szint |
| `app.log_file` | naplófájl útvonala (üres = csak konzol) |
| `app.log_max_bytes` / `app.log_backup_count` | naplóforgatás mérethatára és megőrzött fájlok |
| `cameras[].name` | egyedi kameranév |
| `cameras[].rtsp_url` | RTSP URL (hitelesítés nélkül is megadható) |
| `cameras[].username` / `password` | hitelesítés, `${VALTOZO}` formában |
| `cameras[].enabled` | a kamera aktív-e |
| `detection.frame_sample_rate` | minden hányadik képkockát dolgozzuk fel |
| `detection.*_confidence` | felismerési küszöbök (0-1) |
| `detection.face_match_threshold` | ennél nagyobb hasonlóság = ismert személy |
| `detection.min_detection_interval_seconds` | azonos esemény újramentésének minimális időköze |
| `storage.database_url` | SQLite adatbázis elérése |
| `storage.events_dir` | esemény-képek mappája |
| `storage.faces_dir` / `known_faces_dir` / `unknown_faces_dir` | arcképek mappái |

> A TAPO kamerákhoz a TAPO appban kell létrehozni egy „Kamera fiók"-ot
> (Beállítások → Speciális beállítások → Kamera fiók). Az RTSP útvonalak:
> `/stream1` (HD) és `/stream2` (kisebb felbontás).

## Fázisok

| Fázis | Tartalom | Állapot |
|-------|----------|---------|
| 1 | Alapváz: struktúra, konfiguráció, naplózás, stubok | ✅ kész |
| 2 | Kamerastream olvasás + YOLOv8 objektumfelismerés | tervezett |
| 3 | Arcfelismerés és arcmentés (known / unknown) | tervezett |
| 4 | SQLite + SQLAlchemy adatmodellek, esemény- és fájlmentés | tervezett |
| 5 | FastAPI webes felület, MJPEG élőkép | tervezett |
| 6-7 | Több kamera párhuzamos futtatása, finomhangolás | tervezett |
