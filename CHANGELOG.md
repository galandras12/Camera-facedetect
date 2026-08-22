# Changelog

Hungarian version: [CHANGELOG.hu.md](CHANGELOG.hu.md)

All notable changes to this project, grouped by development phase. The
project is built in 7 phases; all of them are complete.

## [Initial phases]

### Phase 7 — Finished web interface

**Layout**
- One page, two views behind tabs: the live camera grid and the event list;
  switching tabs drops the MJPEG connections of the hidden view, so a phone
  left on the event list stops downloading video
- Four statistics on top: events today, active cameras, unknown faces in the
  last 24 hours, known people in the last 24 hours
- A red alert banner when an unknown face was seen within
  `web.unknown_alert_minutes`, with a jump to that event and a dismiss button
- Responsive layout: single-column grid, two-column statistics and a stacked
  filter bar below 720 px
- The frontend logic moved into `web/static/app.js` (plain JavaScript, no build
  step); an inline SVG favicon replaces the 404 the browser used to log

**Event list**
- Cards with a thumbnail, camera, time, confidence and face count
- Filters for camera, object type and date range, a person search box with
  suggestions, and a *Csak ismeretlen* shortcut
- Pagination with page size from `web.events_page_size`
- Clicking a card opens the full image with the event's details and face chips
  (green for a known name, red for an unknown face); Escape or a click outside
  closes it

**API**
- `GET /api/stats` — the numbers behind the statistics row, including the last
  unknown face for the alert banner
- `GET /api/filters` — the values offered by the filter controls, including
  cameras that have no events yet

**Event log**
- Face rows without an image from the recogniser now get a crop saved into the
  event folder, so every face in the interface has a picture to show

**Configuration**
- New `web` keys: `events_page_size`, `unknown_alert_minutes`

**Documentation**
- `README.md` restructured around installation, configuration, running and
  known limitations, in both languages

**Tests**
- 297 tests in total; new suites cover the statistics and filter endpoints and
  the structure of the page (tabs, statistics, filters, alert, lightbox, mobile
  rules)

### Phase 6 — Database and event log

**Data model**
- Added SQLAlchemy models: `Event` (id, camera_id, timestamp, object_type,
  confidence, image_path) and `FaceEvent` (id, event_id FK, person_name or
  `unknown`, similarity, image_path), with a cascade delete and indexes on the
  columns the queries actually filter by
- Added a `schema_version` table so `init_db.py` can compare the database with
  the code

**Database layer**
- Added `Database`: engine, session factory and a transactional `session()`
  context manager that commits on success and rolls back on failure
- The SQLite file and its folder are created automatically at startup
- WAL journal mode is enabled so the detection threads can write while the web
  endpoints read
- Fixed the SQLite URL parsing: `sqlite:///relative.db` and
  `sqlite:////absolute.db` differ by exactly one slash, and a relative path now
  resolves against the config file's folder like every other storage path

**Event log with debounce**
- Added `EventLogger`: writes detections to the database, rate-limited per
  camera and object type by `storage.event_cooldown_seconds` (default 60 s), so
  a continuous presence produces one row per minute instead of hundreds
- Faces are rate-limited separately, per person: a newly appearing face creates
  an event even while the object cooldown is active
- One event image per round: the annotated frame is saved to
  `events/<camera>/<date>/<time>_<type>.jpg` and the events of that round point
  to it; the drawing callback only runs when something is actually saved
- Face rows reuse the image the recogniser already saved, when there is one
- A database error is counted and logged, and never stops detection

**API**
- `GET /api/events` — filter by camera, object type, person and date range,
  with pagination (`page`, `per_page`, max 200), newest first
- `GET /api/events/{id}` — one event with its face rows
- `GET /api/events/{id}/image` and `GET /api/faces/{id}/image` — the images,
  served only from inside the configured storage folders
- `GET /api/events/summary` — counts per camera, type and person
- `/health` reports the event log state (rows written, skipped, errors)

**Tools**
- Added `init_db.py`: `--info` shows the schema state, `--migrate` adds columns
  introduced by a newer version without data loss, `--reset --yes` rebuilds
  from scratch (and refuses to run without the explicit confirmation)

**Configuration**
- New `storage` keys: `save_events`, `save_event_images`,
  `event_cooldown_seconds`

**Tests**
- 282 tests in total; new suites for the database layer, the event log
  (debounce, per-camera and per-person independence, image handling), the API
  (filters, pagination, image serving, path traversal) and `init_db.py`
- Removed the stub test suite: every layer is now implemented

### Phase 5 — Face recognition and face capture

**Face recognition**
- Added `InsightFaceEmbedder` around InsightFace (ArcFace, 512-d embeddings) on
  ONNX Runtime; the model loads lazily and `buffalo_s` is the default pack
- Added `FaceRecognizer`: faces are searched inside the `person` boxes YOLO
  found, on a crop taken with margin, and the coordinates are mapped back to
  the full frame
- The same face seen through overlapping person boxes is deduplicated by
  bounding-box overlap, so it is neither processed nor saved twice
- Faces smaller than `faces.min_face_size` are skipped: they cannot produce a
  usable embedding
- Chose InsightFace over the dlib-based `face_recognition`: better accuracy on
  the angled faces a camera actually sees, CPU-optimised ONNX inference, and a
  plain pip install with no compiler needed

**Known faces**
- Added `KnownFaceDatabase`: reference photos live in `faces/known/<Name>/` and
  their embeddings are built at startup
- Embeddings are cached in a `.pkl` keyed by a fingerprint of the reference
  files and the model pack, so the cache rebuilds automatically when either
  changes; a corrupt cache is rebuilt instead of failing
- Only the direct image files of a person folder count as references —
  subfolders (such as `seen/`) are deliberately excluded
- The database and the save throttle are shared between cameras, while each
  camera keeps its own model instance for independence

**Saving**
- Unknown faces are saved to `faces/unknown/` as `timestamp_camera.jpg`,
  rate-limited by `faces.unknown_save_interval_seconds`
- Known faces are logged by name and only re-saved once per
  `faces.known_save_interval_minutes` (default: hourly), into
  `faces/known/<Name>/seen/` so a snapshot never becomes a reference
- Both kinds of saving can be switched off in the configuration

**CLI**
- Added `register_face.py`: `--name` to register someone from photos, `--list`,
  `--remove` and `--rebuild`; it verifies with the model that each photo really
  contains a face, and refuses unsafe names
- `main.py --check-faces` loads the face model and lists the registered people

**Web interface**
- Face boxes are drawn on the stream: green with the name and match percentage
  for a known person, red with "ismeretlen" for an unknown one
- `draw_overlay()` draws object and face boxes with a single frame copy
- `/health` reports the registered people and, per camera, the names currently
  visible plus the number of unknown faces
- Tiles show the recognised names in green and unknown faces in red

**Configuration**
- New `faces` section: model pack, device, detection size, match threshold,
  minimum face size, crop margin, saving rules, colours and cache path
- The former `detection.face_confidence` and `detection.face_match_threshold`
  keys moved into this section

**Tests**
- 222 tests in total; new suites for the face database (cache rebuild, corrupt
  cache, reference scanning), the recognizer (coordinate mapping, throttling,
  deduplication), the CLI and the web integration — all with a fake face model
- An opt-in suite runs the real InsightFace model when the pack is available
  locally, including a full register-then-recognise round trip

### Phase 4 — Object, person and animal detection with YOLOv8

**Detection layer**
- Added `ObjectDetector`: loads the YOLOv8 model (`yolov8n.pt` by default) lazily
  and runs it on a single frame
- Only the classes listed in `detection.classes` are processed; the filter is
  passed to the model as class indices, so it never scores the rest
- Confidence thresholds resolve in order: per-class override → category
  threshold (person / animal / object); the model runs at the lowest threshold
  and the exact filtering happens afterwards
- COCO animal classes are recognised as the "animal" category
- Detections are sorted by confidence and capped at `detection.max_detections`
- Clear errors: missing package, unloadable weights, or a class that the model
  does not know

**Detection workers**
- Added `DetectionWorker`: one thread per camera, fed by a one-slot queue from
  the `FrameStore`, so the model never blocks frame reading
- Each camera gets its own model instance: `predict` is not thread-safe, and a
  shared instance behind a lock would make cameras wait for each other
- `detection.frame_sample_rate` controls how many incoming frames are analysed
- A failed inference is recorded and the worker keeps running; a failed model
  load stops that worker with the reason visible in `/health`
- Added `DetectionPipeline` to start, stop and query every worker, and
  `DetectionResultStore` for the latest result per camera

**Frame store**
- `FrameStore.subscribe()` returns a queue that receives the camera's frames and
  drops the older frame when full, so a slow consumer never backs up the pipeline

**Web interface**
- Bounding boxes and labels (class name + confidence %) are drawn on the frame
  before it is encoded for the MJPEG stream — NVR-style yellow frames with a
  filled label background, sized relative to the image resolution
- The original frame is never modified: the same frame may go to several viewers
- Results older than `detection.overlay_max_age_seconds` are not drawn
- `/health` reports per-camera detection state: model loaded, frames processed
  and skipped, average inference time, errors and the objects currently found
- Each tile lists the detected objects next to the status badge

**Configuration and CLI**
- New `detection` keys: `enabled`, `model_path`, `device`, `classes`,
  `class_confidence`, `max_detections`, `draw_boxes`, `box_color`,
  `overlay_max_age_seconds`
- `main.py --check-model` loads the model and prints the watched classes with
  their effective thresholds
- `ultralytics` added to `requirements.txt`, with a note about the CPU-only
  PyTorch install

**Tests**
- 157 tests in total; new suites for the detector, the drawing, the workers and
  the pipeline, all running against a fake YOLO model so no download is needed
- Pipeline tests prove the cameras are independent and that a slow model does
  not slow down frame publishing
- An opt-in suite runs the real `yolov8n.pt` model on a sample photo when the
  weights are available locally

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

- GPU / Coral TPU acceleration for detection
- Email or push notifications for unknown faces
- Retention policy for old images and events
- Authentication in front of the web interface
