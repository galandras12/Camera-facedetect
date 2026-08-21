# Changelog

Hungarian version: [CHANGELOG.hu.md](CHANGELOG.hu.md)

All notable changes to this project, grouped by development phase. The
project is built in 7 phases; phases 1–3 are complete.

## [Initial phases]

### Phase 3 — Multiple cameras in parallel

**Camera layer**
- Added `FrameStore`: a thread-safe, shared store holding the latest frame per
  camera, with per-camera wait/notify support for consumers
- `CameraStream` now publishes into a `FrameStore` instead of a private buffer,
  so several streams can share one storage the web layer reads from
- Added `CameraStream.request_stop()` so many streams can be signalled first
  and joined afterwards, instead of stopping one after another
- Implemented `CameraManager`: starts every enabled camera at once, each on its
  own thread, and exposes their frames, stats and status lines
- Documented the threads-versus-processes decision in the module docstring:
  stream reading is I/O-bound and OpenCV releases the GIL while decoding, while
  processes would copy every multi-megabyte frame across a process boundary

**Shutdown**
- `CameraManager.stop_all()` signals all threads first, then joins them against
  one shared deadline, so shutdown takes about the timeout in total rather than
  per camera
- Threads blocked in an uninterruptible OpenCV connect are daemon threads and
  are reported as such — the process still exits, leaving no zombie
- Ctrl+C on the server stops every camera thread through the FastAPI lifespan

**Web interface**
- `/` now renders a responsive CSS grid with one tile per camera, showing the
  camera name, description and a live status badge
- `/stream/{camera_id}` serves any configured camera; unknown ids return 404
  listing the available camera names
- `/health` reports every camera (connected, FPS, frames, reconnects, errors)
  plus an aggregate `cameras_connected` / `cameras_total` summary

**Configuration and CLI**
- `config.yaml` ships with two enabled cameras, showing how one physical camera
  can be used twice (`/stream1` and `/stream2`) to try the multi-camera view
- Removed `AppConfig.primary_camera()`; every enabled camera is used now
- `--check-camera` became `--check-cameras`: it tests all enabled cameras in
  parallel and reports a per-camera result plus a summary

**Documentation**
- Split the documentation into English and Hungarian versions: `README.md`,
  `README.hu.md`, `INSTRUCTION.md`, `INSTRUCTION.hu.md`, `CHANGELOG.md`,
  `CHANGELOG.hu.md`

**Tests**
- 95 tests in total; new suites for `FrameStore` (including concurrent writers)
  and `CameraManager` (parallel cameras, shared store, no threads left running)
- Web tests cover the grid page, two simultaneous MJPEG streams and shutdown

### Phase 2 — One camera live on the web

**Camera layer**
- Implemented `CameraStream` on top of `cv2.VideoCapture`, reading frames on a
  dedicated thread
- The decoder buffer is drained continuously (`grab`) while frames are decoded
  only at the configured FPS (`retrieve`), so the newest frame is always served
- Automatic reconnect with a configurable delay (default 5 seconds) after a
  failed connection or a broken stream, with an error message naming what to
  check (IP, credentials, RTSP enabled)
- Frames are optionally resized before processing; RTSP transport and connect
  timeouts are passed to FFmpeg

**Web interface**
- Added the FastAPI application with `/`, `/stream/{camera_id}` and `/health`
- `web/streaming.py` produces the `multipart/x-mixed-replace` MJPEG response
  and encodes frames to JPEG at the configured quality
- When no frame is available the stream sends a "no signal" placeholder image
  instead of stalling or breaking the page
- Simple HTML page displaying the stream in an `<img>` tag, with a status badge
  refreshed from `/health` every three seconds

**Configuration and CLI**
- New `capture` section (FPS, RTSP transport, timeouts, reconnect delay, resize)
  and `web` section (host, port, stream FPS, JPEG quality)
- The example camera uses the TAPO `rtsp://user:pass@ip:554/stream1` format with
  credentials injected from `.env`
- `main.py` starts the uvicorn server and gained `--check`, `--check-camera`,
  `--host` and `--port`

### Phase 1 — Skeleton and configuration

**Project structure**
- Created the layered layout: `capture/`, `core/`, `detection/`, `storage/`,
  `web/`, `faces/`, `events/`, `tests/`
- Added documented interface stubs for every layer that was not implemented yet,
  each raising a clear `NotImplementedError` naming the phase it belongs to

**Configuration**
- `config.yaml` template with camera list, detection settings and storage paths
- `.env.example` for secrets; `.env` is git-ignored
- Loader built on YAML + dataclasses with `${VARIABLE}` and
  `${VARIABLE:-default}` expansion
- Validation with explicit error messages: unknown keys, invalid RTSP scheme,
  duplicate camera names, out-of-range thresholds, bad log level
- Passwords are masked in every log line and HTTP response

**Logging**
- Console and rotating file logging with configurable level, size and backups

**Entry point**
- `main.py` loads the configuration, starts logging, creates the storage
  directories and reports `Rendszer inicializálva, X kamera konfigurálva`
- Exit codes: `0` success, `2` configuration error, `3` storage directory error

**Dependencies**
- `requirements.txt` with the packages known at that point (OpenCV, FastAPI,
  uvicorn, SQLAlchemy, PyYAML, python-dotenv), deliberately without the YOLO and
  face recognition packages

## [Planned]

- Phase 4 — YOLOv8 object, animal and person detection
- Phase 5 — Face recognition and face capture (known / unknown)
- Phase 6 — SQLite + SQLAlchemy, event and file storage
- Phase 7 — Tuning, notifications, operations
