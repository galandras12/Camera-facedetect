# Home Camera Surveillance System

A self-hosted, Python-based surveillance system for TAPO IP cameras.
Goal: process the RTSP streams of several cameras at once, with real-time
object, animal and person detection, face recognition and face capture,
presented on a web interface.

Hungarian version: [README.hu.md](README.hu.md) ·
Setup guide: [INSTRUCTION.md](INSTRUCTION.md) ·
Change history: [CHANGELOG.md](CHANGELOG.md)

The system is built in 7 phases. **Current state: all 7 phases complete —
live view, detection, face recognition, event log and a finished web interface.**

## What works today

**Configuration and logging (phase 1)**
- Every setting lives in `config.yaml`; secrets are resolved from `.env`
  through `${VARIABLE}` references, with `${VARIABLE:-default}` fallbacks
- Full validation with clear error messages: unknown keys, bad RTSP scheme,
  duplicate camera names, out-of-range thresholds
- Logging to console and to a rotating log file, with configurable levels
- Passwords never reach the log or any HTTP response — URLs are masked as
  `rtsp://admin:***@...`

**Camera streams (phases 2–3)**
- `CameraStream` connects to an RTSP URL with OpenCV and reads frames on a
  dedicated thread
- The decoder buffer is drained continuously (`grab`) while frames are only
  decoded at the configured FPS (`retrieve`), so consumers always get the
  newest image instead of the head of a backed-up queue
- On a connection error the thread does not die: it reports what to check
  and retries every 5 seconds (configurable)
- Every enabled camera starts at once, each on its own thread, all publishing
  into one thread-safe `FrameStore`
- Graceful shutdown: on Ctrl+C every camera thread is stopped in parallel,
  and no zombie process is left behind

**Object detection (phase 4)**
- `ObjectDetector` runs YOLOv8 (`yolov8n.pt` by default) on the frames
- Only the classes listed in `config.yaml` are processed — the filter is passed
  to the model itself, so it does not waste time on the rest
- Confidence thresholds per category (person / animal / object) with optional
  per-class overrides
- Detection runs on its own thread per camera, fed by a one-slot queue from the
  frame store: the model never slows down frame reading, and one camera's
  inference never blocks another's
- Bounding boxes and labels (class name + confidence %) are drawn on the frame
  before it reaches the web stream — NVR-style yellow frames, like Frigate
- Stale results are not drawn: if detection stops, the boxes disappear instead
  of misleading the viewer

**Face recognition (phase 5)**
- Faces are searched only inside the `person` boxes YOLO found, on a cropped
  region with margin — fewer pixels to scan, and the face is proportionally
  larger, which makes the embedding more accurate
- InsightFace (ArcFace, 512-d embeddings) via ONNX Runtime; `buffalo_s` by
  default, `buffalo_l` for higher accuracy
- Known people live in `faces/known/<Name>/`; embeddings are built at startup
  and cached in a `.pkl` that rebuilds automatically when the folder or the
  model changes
- A known face is logged by name and only occasionally re-saved (once an hour
  by default) into `faces/known/<Name>/seen/` — a snapshot never becomes a
  reference photo
- An unknown face is saved to `faces/unknown/` as `timestamp_camera.jpg`,
  rate-limited so one visitor does not produce hundreds of files
- The same face found through overlapping person boxes is deduplicated
- `register_face.py` adds someone from the command line, verifying that the
  photo really contains a face

**Event log (phase 6)**
- SQLite + SQLAlchemy: `events` (camera, time, object type, confidence, image)
  and `face_events` (person name or `unknown`, similarity, image)
- The database file and schema are created automatically at startup
- Debounce: the same object type — and the same person — is written at most
  once per `storage.event_cooldown_seconds` (default: a minute) per camera, so
  a continuous presence does not flood the log
- A newly appearing face still creates an event even while the object cooldown
  is active, so a visitor is never missed
- The event image is the annotated frame, stored under
  `events/<camera>/<date>/<time>_<type>.jpg`
- `init_db.py` creates, inspects and migrates the schema (adding new columns
  without data loss)

**Web interface (phases 2–7)**
- FastAPI server with an MJPEG endpoint per camera: `/stream/{camera_id}`
- Responsive CSS grid: one tile per camera, labelled with the camera name,
  description and a live status badge
- `/health` returns the state of every camera as JSON (connected, FPS,
  frames received, reconnects, last error) plus per-camera detection status
  (model loaded, frames processed, average inference time, objects found)
- Each tile lists the objects currently detected on that camera, and the
  recognised names (green) or unknown faces (red)
- Face boxes are drawn on the stream: green with the name for a known person,
  red with "ismeretlen" for an unknown one
- Two views behind tabs on one page: the live camera grid and the event list
- Statistics on top: events today, active cameras, unknown faces in the last 24
  hours, known people in the last 24 hours
- Event list as cards with thumbnails, filtered by camera, type and date range,
  with a person search box and pagination; clicking a card opens the full image
  with the event's details and face chips
- A red banner appears when an unknown face was seen in the last few minutes
- Responsive: usable on a phone, and the live streams disconnect while the
  event tab is open so a hidden tab costs no bandwidth
- When a camera is unavailable the stream keeps running and shows a
  "no signal" placeholder instead of breaking the page

## Installation

Requirements: **Python 3.11+**, about 2 GB of disk space, and internet access on
the first run (the YOLO weights and the face model pack are downloaded once).

```bash
git clone https://github.com/galandras12/Camera-facedetect.git
cd Camera-facedetect

python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

pip install -r requirements.txt
```

On a CPU-only machine, install the smaller PyTorch build first:

```bash
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
```

## Configuration

1. **Credentials.** `cp .env.example .env`, then fill in the camera host, user
   and password. TAPO cameras need a *camera account* created in the TAPO app
   (Settings → Advanced Settings → Camera Account). `.env` is git-ignored.
2. **Cameras and behaviour.** Edit `config.yaml` — every setting lives there,
   with comments. Each entry under `cameras` with `enabled: true` starts and
   gets its own tile:

```yaml
cameras:
  - name: "bejarat"
    description: "Front door"
    enabled: true
    rtsp_url: "rtsp://${CAM_BEJARAT_USER}:${CAM_BEJARAT_PASS}@${CAM_BEJARAT_HOST}:554/stream1"

detection:
  classes: ["person", "cat", "dog", "car"]   # what to look for
  frame_sample_rate: 3                        # run the model on every 3rd frame

faces:
  match_threshold: 0.45                       # above this = known person

storage:
  event_cooldown_seconds: 60                  # one row per type per camera per minute
```

3. **Known faces.** `python register_face.py --name "Anna" anna1.jpg anna2.jpg`
   — two or three photos from different angles work much better than one.

## Running

```bash
python main.py --check            # validate the configuration only
python main.py --check-cameras    # test every camera connection
python main.py --check-model      # load the YOLO model
python main.py --check-faces      # load the face model and the known faces
python main.py                    # start the web server
python main.py --host 0.0.0.0     # reachable from the home network
```

Then open <http://localhost:8000/>. Stop with `Ctrl+C` — every camera and
detection thread shuts down in an orderly fashion. Step-by-step setup:
[INSTRUCTION.md](INSTRUCTION.md).

## Endpoints

| URL | Description |
|-----|-------------|
| `/` | grid view with one live tile per camera |
| `/stream/{camera_id}` | raw MJPEG stream (`camera_id` is the camera's `name`) |
| `/health` | JSON status of every camera |
| `/api/events` | event log, filtered by camera, type, person and date, paginated |
| `/api/events/{id}` | one event with its faces |
| `/api/events/{id}/image` | the image belonging to an event |
| `/api/events/summary` | counts per camera, type and person |

## Project layout

```
capture/     camera streams: CameraStream, CameraManager, FrameStore
core/        configuration loading, logging
web/         FastAPI app, MJPEG streaming, templates, static files
detection/   YOLOv8 detector, face recognition, workers, drawing
storage/     SQLAlchemy models, event log, file storage
faces/       saved faces (known/unknown)
events/      saved event images
tests/       automated tests
config.yaml  configuration
main.py      entry point
register_face.py  CLI for managing known faces
init_db.py   database creation and migration
```

## Known limitations

- **No authentication.** The interface is open to anyone who can reach the port.
  Use it on your own trusted network only — never forward the port to the
  internet without putting a reverse proxy with authentication in front of it.
- **CPU inference is the bottleneck.** With `yolov8n` one frame takes roughly
  150–250 ms and a face pass adds a similar amount, so a modern desktop CPU
  comfortably handles two or three cameras at `frame_sample_rate: 3`. More
  cameras need a stronger CPU, a GPU (`device: "cuda"`), or a higher sample rate.
- **MJPEG is bandwidth-hungry.** Every viewer gets a full JPEG per frame; three
  tiles on a phone over mobile data is noticeable. WebRTC/HLS would be lighter
  but far more complex.
- **No retention policy.** Event images, face crops and the database grow
  without bound. Clean up `events/`, `faces/unknown/` and old rows periodically.
- **Face recognition needs a reasonable face.** Below `faces.min_face_size`
  (40 px by default) or in strong backlight it will not identify anyone, and a
  tightly cropped reference photo is often not detected at all.
- **The event log is deliberately lossy.** The cooldown means a continuous
  presence produces one row per minute, not one per frame — the point is a
  readable log, not a complete frame record.
- **Single process, single host.** SQLite and the in-process threads are sized
  for a home setup, not for dozens of cameras or several machines.
- **No notifications yet.** The unknown-face alert is visual only, inside the
  web interface.
- **Local time.** Timestamps use the host's local time; there is no timezone
  handling in the database.

## Design notes

**Why threads and not processes?** Reading cameras is I/O-bound work: the
thread spends most of its time waiting for network packets, and the H.264
decoding happens in OpenCV's native FFmpeg layer, which releases the GIL.
Processes would force every frame — a multi-megabyte numpy array — through
pickling or shared memory on every hop, and would make shutdown and error
handling considerably harder. If a later phase makes detection genuinely
CPU-bound in pure Python, that layer is the one to move into processes; the
`FrameStore` boundary is designed so this can change without touching callers.

**Why keep only the latest frame?** In a surveillance system an old frame is
worthless. A growing queue would only add memory pressure and latency, so
`FrameStore` keeps exactly one frame per camera — the newest one. The detection
workers subscribe with a one-slot queue that drops the older frame, so a slow
model never backs up the pipeline.

**Why a separate model instance per camera?** Ultralytics' `predict` is not
thread-safe, so a shared instance would need a lock — which is exactly what
would make one camera wait for another. The `yolov8n` weights are a few
megabytes, so a per-camera instance is a cheap price for independence. The same
applies to the face model; the known-face database and the save throttle are
shared, so references load once and the "one photo per hour" rule is global.

**Why InsightFace and not the dlib-based `face_recognition`?** Three reasons,
in order of weight:
1. *Accuracy in the field.* ArcFace embeddings (512-d) hold up far better on
   the angled, backlit, partially turned faces a surveillance camera actually
   sees. dlib's 128-d model is fine for frontal portraits and degrades quickly
   outside them.
2. *CPU speed.* InsightFace runs on ONNX Runtime, which is CPU-optimised: the
   `buffalo_s` pack takes ~290 ms on a full 640×640 frame on this machine, and
   much less on the person crops we actually feed it. dlib's CNN detector is an
   order of magnitude slower on CPU, and its fast HOG detector misses exactly
   the non-frontal faces that matter.
3. *Installation.* InsightFace + onnxruntime is a plain pip install. dlib needs
   a compiler, which regularly derails setup on Windows.

## Tests

```bash
python -m pytest tests -q
```

297 tests, no camera hardware and no model download required: the suite
generates a video file as a camera source and uses fake YOLO and face models,
and exercises the HTTP endpoints against a real uvicorn server. If `yolov8n.pt`
or the InsightFace model pack is present locally, extra suites run the real
models on sample photos.

## Phases

| Phase | Content | State |
|-------|---------|-------|
| 1 | Skeleton: structure, configuration, logging, stubs | ✅ done |
| 2 | One camera live on the web (RTSP → MJPEG) | ✅ done |
| 3 | Multiple cameras in parallel, grid view, graceful shutdown | ✅ done |
| 4 | YOLOv8 object, animal and person detection | ✅ done |
| 5 | Face recognition and face capture (known / unknown) | ✅ done |
| 6 | SQLite + SQLAlchemy, event and file storage | ✅ done |
| 7 | Finished web interface: tabs, event list, statistics, alert | ✅ done |
