# Installation and setup guide

Hungarian version: [INSTRUCTION.hu.md](INSTRUCTION.hu.md)

This guide walks through installing the system, preparing the cameras and
starting the web interface. Estimated time: 15–20 minutes.

## 1. Requirements

- **Python 3.11 or newer** (`python3 --version`)
- One or more **TAPO IP cameras** on the same local network
- About 2 GB of free disk space (OpenCV, FastAPI, PyTorch, InsightFace)
- Internet access on first run: the `yolov8n.pt` weights and the InsightFace
  model pack are downloaded once
- Linux, macOS or Windows

## 2. Prepare the camera

RTSP access on TAPO cameras is off by default; you have to create a camera
account for it:

1. Open the **TAPO app** and select the camera
2. **Settings → Advanced Settings → Camera Account**
3. Create a username and password — these are *not* your TP-Link account
   credentials, this is a separate local account
4. Note the camera's **IP address**: Settings → Device Info, or the DHCP
   client list of your router

Each TAPO camera publishes two RTSP paths:

| Path | Meaning |
|------|---------|
| `/stream1` | high resolution (usually 1080p) |
| `/stream2` | lower resolution, less CPU and bandwidth |

The resulting URL looks like this:
`rtsp://username:password@192.168.0.101:554/stream1`

**Tip:** assign a static IP (or a DHCP reservation) to each camera in your
router, otherwise the address may change and the configuration will break.

## 3. Install the project

```bash
git clone https://github.com/galandras12/Camera-facedetect.git
cd Camera-facedetect

python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

pip install -r requirements.txt
```

The installation pulls in OpenCV, FastAPI, uvicorn, ultralytics (YOLOv8),
insightface (face recognition) and their dependencies.

**Smaller install on a CPU-only machine.** `ultralytics` depends on PyTorch,
whose default wheels include CUDA support and are large. If you have no GPU,
install the CPU build first:

```bash
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
```

## 4. Enter the credentials

```bash
cp .env.example .env
```

Edit `.env` — this file is git-ignored, so secrets never leave your machine:

```ini
LOG_LEVEL=INFO

CAM_BEJARAT_HOST=192.168.0.101
CAM_BEJARAT_USER=camera_user
CAM_BEJARAT_PASS=camera_password

CAM_UDVAR_HOST=192.168.0.102
CAM_UDVAR_USER=camera_user
CAM_UDVAR_PASS=camera_password
```

## 5. Set up the cameras in the configuration

Open `config.yaml`. Every camera is one entry in the `cameras` list, and every
entry with `enabled: true` starts and gets its own tile on the web page.

```yaml
cameras:
  - name: "bejarat"                  # unique id, also used in the URL
    description: "Front door"
    enabled: true
    rtsp_url: "rtsp://${CAM_BEJARAT_USER}:${CAM_BEJARAT_PASS}@${CAM_BEJARAT_HOST}:554/stream1"

  - name: "udvar"
    description: "Back yard"
    enabled: true
    rtsp_url: "rtsp://${CAM_UDVAR_HOST}:554/stream1"
    username: "${CAM_UDVAR_USER}"    # alternative: credentials in separate fields
    password: "${CAM_UDVAR_PASS}"
```

Only have one physical camera but want to try the multi-camera view? Add a
second entry pointing at the same device's `/stream2` path (or simply the same
URL) under a different `name`.

Useful settings in the same file:

| Key | Meaning |
|-----|---------|
| `capture.target_fps` | frames read per second, per camera |
| `capture.rtsp_transport` | `tcp` (more stable) or `udp` |
| `capture.reconnect_delay_seconds` | wait time before retrying a failed camera |
| `capture.resize_width` | resize width before processing (empty = original) |
| `web.host` / `web.port` | server address and port |
| `web.stream_fps` / `web.jpeg_quality` | MJPEG frame rate and image quality |

## 6. Set up detection

The `detection` section of `config.yaml` controls what the system looks for:

```yaml
detection:
  enabled: true
  model_path: "yolov8n.pt"     # downloaded automatically on first use
  device: "cpu"                # "cuda" / "cuda:0" if you have a GPU
  frame_sample_rate: 3         # run the model on every 3rd incoming frame
  classes:                     # only these COCO classes are processed
    - "person"
    - "cat"
    - "dog"
    - "car"
  person_confidence: 0.5       # thresholds per category
  animal_confidence: 0.4
  object_confidence: 0.4
  class_confidence:            # optional per-class override
    car: 0.55
  draw_boxes: true
  box_color: "#FFD700"
```

Useful class names from the COCO set: `person`, `cat`, `dog`, `bird`, `horse`,
`car`, `truck`, `bus`, `motorcycle`, `bicycle`, `backpack`, `umbrella`.

**Tuning tips.** Detection is the expensive part: on a CPU one frame takes
roughly 150–250 ms with `yolov8n`. If the machine cannot keep up, raise
`frame_sample_rate` (fewer frames analysed), lower `capture.resize_width`
(smaller images), or narrow the `classes` list. Detection never slows down the
live picture — it runs on separate threads — so the stream stays smooth even
when the model lags behind.

## 7. Set up face recognition

The `faces` section of `config.yaml` controls recognition and saving:

```yaml
faces:
  enabled: true
  model_pack: "buffalo_s"           # buffalo_s = faster, buffalo_l = more accurate
  device: "cpu"
  det_size: 320                     # face detector input size (smaller = faster)
  match_threshold: 0.45             # cosine similarity above this = known person
  min_face_size: 40                 # faces smaller than this (pixels) are skipped
  save_unknown: true
  unknown_save_interval_seconds: 30 # rate limit for unknown snapshots, per camera
  known_save_interval_minutes: 60   # one fresh photo per known person per hour
  known_color: "#00E676"
  unknown_color: "#FF5252"
```

### Registering a known person

```bash
python register_face.py --name "Anna" anna1.jpg anna2.jpg
python register_face.py --list        # who is registered
python register_face.py --remove "Anna"
python register_face.py --rebuild     # rebuild the embedding cache
```

The photos are copied into `faces/known/Anna/` and become that person's
reference images. Two or three photos taken from different angles work much
better than a single one. The tool checks that a face is actually detectable in
each photo and refuses the ones where it is not.

**Do not crop the reference photo tightly around the face.** The detector needs
some context around it; a tightly cropped face is often not detected at all.
Leave the shoulders and some background in the frame.

Snapshots taken during operation are stored in `faces/known/<Name>/seen/` and
are deliberately *not* used as references, so a bad frame can never spoil
recognition.

## 8. The event log

Everything the system detects is written to an SQLite database
(`data/surveillance.db` by default). The database and its tables are created
automatically at startup — you do not have to prepare anything.

```yaml
storage:
  database_url: "sqlite:///data/surveillance.db"
  save_events: true
  save_event_images: true
  event_cooldown_seconds: 60   # same type / person at most once a minute per camera
  events_dir: "events"
```

**Why the cooldown?** Someone standing in front of the camera produces a
detection on every frame. Without debouncing that would be hundreds of rows per
minute for one visitor. With the default one-minute cooldown you get one row
per object type per camera — and a newly appearing face still creates an event
immediately, so nobody is missed.

Managing the database:

```bash
python init_db.py            # create the missing tables
python init_db.py --info     # schema state (version, tables, columns)
python init_db.py --migrate  # add columns introduced by a newer version
python init_db.py --reset --yes   # delete everything and start over
```

`--migrate` adds new columns to existing tables without losing data. SQLite
cannot drop or retype columns; if that is ever needed, `--info` tells you what
differs and `--reset` rebuilds from scratch.

## 9. Verify the setup

Check the configuration without touching the cameras:

```bash
python main.py --check
```

Then test the actual camera connections:

```bash
python main.py --check-cameras
```

And the detection model (this downloads the weights on first run):

```bash
python main.py --check-model
```

And face recognition:

```bash
python main.py --check-faces
```

It loads the face model and lists the registered people with the number of
reference photos each has.

Expected output:

```
Modell betöltése: yolov8n.pt (cpu)
  person     kategória: person  küszöb: 0.50
  cat        kategória: animal  küszöb: 0.40
  car        kategória: object  küszöb: 0.55
SIKERES - a modell betöltődött és a figyelt osztályok feloldva.
```

Expected output:

```
[bejarat] SIKERES - 1280x720 méretű képkocka érkezett.
[udvar]   SIKERES - 1280x720 méretű képkocka érkezett.
Kamera teszt: 2/2 sikeres.
```

The exit code is `0` when every camera answers, `1` if any of them fails.

## 10. Start the server

```bash
python main.py
```

The startup log prints the exact addresses:

```
Kamerák a webes felületen (2): bejarat, udvar
Nyisd meg a böngészőben: http://localhost:8000/
  MJPEG stream - bejarat: http://localhost:8000/stream/bejarat
  MJPEG stream - udvar: http://localhost:8000/stream/udvar
```

Open <http://localhost:8000/> in a browser. Stop the server with `Ctrl+C`;
every camera thread shuts down in an orderly fashion.

### Using the interface

The page has two tabs:

- **Élő kép (Live)** — one tile per camera with the annotated MJPEG stream, the
  detected objects and the recognised names underneath.
- **Események (Events)** — the event log as cards. Filter by camera, type and
  date range, search for a person by name, or press *Csak ismeretlen* to see
  only the unknown faces. Clicking a card opens the full image with the event's
  details and the faces that belong to it.

Above both views four numbers summarise the state: events today, active
cameras, unknown faces in the last 24 hours and known people in the last 24
hours. When an unknown face was seen within `web.unknown_alert_minutes`
(5 by default) a red banner appears at the top; *Megnézem* jumps straight to
that event.

The live streams are dropped while the events tab is open, so a phone left on
the event list does not keep downloading video.

### Access from other devices

By default the server only listens on the local machine. To reach it from a
phone or another computer on the home network:

```bash
python main.py --host 0.0.0.0
```

Then open `http://<your-computers-ip>:8000/`. Allow the port in your firewall.
Alternatively set `web.host: "0.0.0.0"` in `config.yaml` permanently.

> **Security note:** the interface has no authentication yet, so only expose
> it on your own trusted network — never forward the port to the internet.

### Command line options

| Option | Effect |
|--------|--------|
| `--config <file>` | use a different configuration file (default: `config.yaml`) |
| `--env <file>` | use a different env file (default: `.env`) |
| `--log-level DEBUG` | override the log level from the configuration |
| `--host` / `--port` | override the bind address and port |
| `--check` | load and validate the configuration, then exit |
| `--check-cameras` | test every enabled camera connection, then exit |
| `--check-model` | load the YOLO model, list the watched classes, then exit |
| `--check-faces` | load the face model and the known faces, then exit |

## 11. Running the tests

```bash
python -m pytest tests -q
```

The suite needs no camera hardware and no model download — it generates a video
file as a camera source and uses a fake YOLO model. If `yolov8n.pt` is present,
an extra suite runs the real model on a sample photo.

## Troubleshooting

| Symptom | What to do |
|---------|------------|
| `Hiányzó környezeti változó` (missing environment variable) | `.env` is missing or a variable is not filled in |
| `Nem sikerült csatlakozni` (cannot connect) | run `python main.py --check-cameras`; verify the IP, the camera account and that RTSP is enabled |
| Browser shows a "NINCS KEP" placeholder | the camera is unreachable; the log shows why, and the system retries every 5 seconds |
| Choppy image | lower `capture.target_fps` / `web.stream_fps`, or use the `/stream2` path |
| High CPU usage | lower `capture.resize_width`, `web.jpeg_quality` or the frame rates |
| Cannot reach it from a phone | start with `--host 0.0.0.0` and open the port in the firewall |
| `Address already in use` | another process holds the port: `python main.py --port 8080` |
| `A YOLO modell betöltése sikertelen` | check `detection.model_path`; the default weights need internet on first run |
| No boxes on the picture | check `/health`: is `model_loaded` true and `frames_processed` growing? Is the object in the `classes` list? Is the confidence above the threshold? |
| Detection lags behind | raise `frame_sample_rate`, lower `capture.resize_width`, or shorten the `classes` list |
| Too many false boxes | raise the category threshold or add a `class_confidence` override |
| A known person is not recognised | add more reference photos from different angles, or lower `faces.match_threshold` slightly (e.g. 0.40) |
| Two different people are mixed up | raise `faces.match_threshold` (e.g. 0.50) and make sure each reference folder holds only that person |
| No faces are found at all | the face may be too small: lower `faces.min_face_size`, raise `faces.det_size`, or move the camera closer |
| `faces/unknown/` fills up quickly | raise `faces.unknown_save_interval_seconds`, or register the recurring visitors |
| Too many event rows | raise `storage.event_cooldown_seconds` |
| No events at all | is `storage.save_events` true? does `/health` show `events.written` growing? is anything being detected at all? |
| `unable to open database file` | the folder of `storage.database_url` is not writable |
| The schema is out of date after an update | `python init_db.py --migrate` |

### Querying the event log

```bash
curl -s localhost:8000/api/events | python3 -m json.tool | head -40
curl -s "localhost:8000/api/events?camera=bejarat&type=person" | python3 -m json.tool
curl -s "localhost:8000/api/events?from=2026-08-21&to=2026-08-21&per_page=50" | python3 -m json.tool
curl -s "localhost:8000/api/events?person=Anna" | python3 -m json.tool
curl -s localhost:8000/api/events/summary | python3 -m json.tool
curl -s localhost:8000/api/events/12 | python3 -m json.tool     # one event with its faces
curl -s localhost:8000/api/events/12/image -o esemeny.jpg       # the event image
```

Parameters of `/api/events`: `camera`, `type`, `person`, `from`, `to`
(`YYYY-MM-DD` or an ISO timestamp), `page` (from 1) and `per_page` (max 200).
The response contains `items`, `total`, `page`, `per_page` and `pages`.

### Checking the saved files and recognition accuracy

```bash
ls -lt faces/unknown/ | head           # newest unknown faces
ls -lt "faces/known/Anna/seen/" | head # fresh snapshots of a known person
grep "Ismert arc" logs/surveillance.log | tail    # recognitions with percentages
grep "Ismeretlen arc" logs/surveillance.log | tail
curl -s localhost:8000/health | python3 -m json.tool
```

The `/health` response reports per camera which names are currently visible,
how many unknown faces there are, and how many frames the detector processed.
Every recognition is logged with a similarity percentage — that is the number
to watch when tuning `match_threshold`.

Logs are written to `logs/surveillance.log` (rotated) and to the console.
