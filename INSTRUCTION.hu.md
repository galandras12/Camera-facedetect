# Telepítési és beüzemelési útmutató

Angol változat: [INSTRUCTION.md](INSTRUCTION.md)

Ez az útmutató végigvezet a telepítésen, a kamerák előkészítésén és a webes
felület elindításán. Becsült idő: 15–20 perc.

## 1. Előfeltételek

- **Python 3.11 vagy újabb** (`python3 --version`)
- Egy vagy több **TAPO IP kamera** ugyanazon a helyi hálózaton
- Kb. 300 MB szabad hely a Python csomagoknak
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

A telepítés felhúzza az OpenCV-t, a FastAPI-t, az uvicornt és a függőségeiket.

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

## 6. A beállítás ellenőrzése

Először a konfiguráció, a kamerák megérintése nélkül:

```bash
python main.py --check
```

Utána a tényleges kamerakapcsolatok:

```bash
python main.py --check-cameras
```

Sikeres futás így néz ki:

```
[bejarat] SIKERES - 1280x720 méretű képkocka érkezett.
[udvar]   SIKERES - 1280x720 méretű képkocka érkezett.
Kamera teszt: 2/2 sikeres.
```

A kilépési kód `0`, ha minden kamera válaszolt, és `1`, ha bármelyik hibázott.

## 7. A szerver indítása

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

## 8. Tesztek futtatása

```bash
python -m pytest tests -q
```

A tesztekhez nem kell kamera: generált videófájlt használnak kameraforrásként.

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

A naplók a `logs/surveillance.log` fájlba (forgatva) és a konzolra kerülnek.
