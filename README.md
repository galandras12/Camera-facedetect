# Home Camera Surveillance System

A self-hosted, Python-based surveillance system for TAPO IP cameras.
Goal: process the RTSP streams of several cameras at once, with real-time
object, animal and person detection, face recognition and face capture,
presented on a web interface.

Hungarian version: [README.hu.md](README.hu.md) ·
Setup guide: [INSTRUCTION.md](INSTRUCTION.md) ·
Change history: [CHANGELOG.md](CHANGELOG.md)

The system is built in 7 phases. **Current state: phase 4 complete —
multiple cameras streaming live with YOLOv8 object detection.**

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

**Web interface (phases 2–4)**
- FastAPI server with an MJPEG endpoint per camera: `/stream/{camera_id}`
- Responsive CSS grid: one tile per camera, labelled with the camera name,
  description and a live status badge
- `/health` returns the state of every camera as JSON (connected, FPS,
  frames received, reconnects, last error) plus per-camera detection status
  (model loaded, frames processed, average inference time, objects found)
- Each tile lists the objects currently detected on that camera
- When a camera is unavailable the stream keeps running and shows a
  "no signal" placeholder instead of breaking the page

**Not implemented yet:** face recognition, the database layer and event
storage. Those modules exist as documented interface stubs.

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # fill in camera host, user and password
python main.py --check-cameras   # verify the cameras are reachable
python main.py --check-model     # verify the YOLO model loads
python main.py                   # start the web server
```

Then open <http://localhost:8000/>. Full details in
[INSTRUCTION.md](INSTRUCTION.md).

## Endpoints

| URL | Description |
|-----|-------------|
| `/` | grid view with one live tile per camera |
| `/stream/{camera_id}` | raw MJPEG stream (`camera_id` is the camera's `name`) |
| `/health` | JSON status of every camera |

## Project layout

```
capture/     camera streams: CameraStream, CameraManager, FrameStore
core/        configuration loading, logging
web/         FastAPI app, MJPEG streaming, templates, static files
detection/   YOLOv8 detector, detection workers, drawing
             (face recognition is still an interface stub)
storage/     DB models, file storage        (interface stub)
faces/       saved faces (known/unknown)
events/      saved event images
tests/       automated tests
config.yaml  configuration
main.py      entry point
```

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
megabytes, so a per-camera instance is a cheap price for independence.

## Tests

```bash
python -m pytest tests -q
```

157 tests, no camera hardware and no model download required: the suite
generates a video file as a camera source and uses a fake YOLO model, and
exercises the HTTP endpoints against a real uvicorn server. If `yolov8n.pt` is
present locally, an extra suite runs the real model on a sample photo.

## Phases

| Phase | Content | State |
|-------|---------|-------|
| 1 | Skeleton: structure, configuration, logging, stubs | ✅ done |
| 2 | One camera live on the web (RTSP → MJPEG) | ✅ done |
| 3 | Multiple cameras in parallel, grid view, graceful shutdown | ✅ done |
| 4 | YOLOv8 object, animal and person detection | ✅ done |
| 5 | Face recognition and face capture (known / unknown) | planned |
| 6 | SQLite + SQLAlchemy, event and file storage | planned |
| 7 | Tuning, notifications, operations | planned |
