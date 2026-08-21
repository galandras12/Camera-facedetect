# Installation and setup guide

Hungarian version: [INSTRUCTION.hu.md](INSTRUCTION.hu.md)

This guide walks through installing the system, preparing the cameras and
starting the web interface. Estimated time: 15–20 minutes.

## 1. Requirements

- **Python 3.11 or newer** (`python3 --version`)
- One or more **TAPO IP cameras** on the same local network
- About 300 MB of free disk space for the Python packages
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

The installation pulls in OpenCV, FastAPI, uvicorn and their dependencies.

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

## 6. Verify the setup

Check the configuration without touching the cameras:

```bash
python main.py --check
```

Then test the actual camera connections:

```bash
python main.py --check-cameras
```

Expected output:

```
[bejarat] SIKERES - 1280x720 méretű képkocka érkezett.
[udvar]   SIKERES - 1280x720 méretű képkocka érkezett.
Kamera teszt: 2/2 sikeres.
```

The exit code is `0` when every camera answers, `1` if any of them fails.

## 7. Start the server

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

## 8. Running the tests

```bash
python -m pytest tests -q
```

The suite needs no camera hardware — it generates a video file and uses it as
a camera source.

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

Logs are written to `logs/surveillance.log` (rotated) and to the console.
