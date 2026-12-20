# Research & Technical Decisions: `006-web-app`

## 1. Web Server & Zero-Build Frontend (`Flask 3.x` + Vanilla HTML/CSS/JS)
- **Decision**: Build the web server using `Flask>=3.0,<4` (already declared in `pyproject.toml`, zero new dependencies, zero Docker image rebuild) serving static vanilla HTML/CSS/JS from `src/autonomous_rc_car/web_app/static/`, bound to `0.0.0.0:8000` (`docker-compose.yml` already publishes `8000:8000`).
- **Rationale**: Works completely offline when the laptop/smartphone is connected to the RC car's local Wi-Fi (`172.16.11.1`, which has no internet/CDN access), keeps the stack KISS per Constitution Principle V and `docs/SRS.md` CON-1, and is tested directly via Flask `test_client()` inside Docker.
- **Alternatives considered**: FastAPI + WebSockets (requires adding `fastapi` + `uvicorn` + `websockets` to `pyproject.toml`/Docker), React/Vite (unnecessary build toolchain).

## 2. Live Video Streaming (`MJPEG` via `FrameBroadcaster`)
- **Decision**: Stream live overlay frames over `GET /api/video.mjpg` (`multipart/x-mixed-replace; boundary=frame`) fed by a thread-safe latest-frame JPEG broadcaster (`FrameBroadcaster` using `threading.Condition` + sequence counter so slow/disconnected browsers never block or backpressure the driving loop). Add an optional `frame_callback` hook + optional `realtime_fps` pacing parameter to `Pipeline.__init__()` (default `None`, 100% backwards-compatible with `001`–`005` CLI/tests).
- **Rationale**: Native `<img>` tags in iOS Safari, Android Chrome, and desktop browsers render `MJPEG` with sub-50 ms latency and zero client-side decoding JavaScript. Pacing `video`/`sim` runs smoothly in web mode (`realtime=True` by default in the UI) lets operators watch runs in real time while leaving headless CLI/tests unthrottled.
- **Alternatives considered**: WebRTC (heavy signaling/codec deps) or base64 frames over SSE/polling (higher CPU/bandwidth overhead).

## 3. Live Telemetry (`GET /api/events` SSE + `GET /api/state` JSON)
- **Decision**: Push `TelemetrySnapshot` JSON payloads over Server-Sent Events (`GET /api/events`, `text/event-stream`) at `~10 Hz` plus immediate push on state transitions (`IDLE` / `AUTONOMOUS` / `MANUAL` / `ESTOP`), backed by `GET /api/state` for initial load and automated API tests.
- **Rationale**: Native `EventSource` in every mobile/desktop browser handles auto-reconnect cleanly over Wi-Fi without extra libraries, keeping telemetry decoupled from the MJPEG video stream.
- **Alternatives considered**: Rapid `setInterval` polling (higher request overhead and jitter).

## 4. Smooth Manual Control & Disconnect Watchdog (`POST /api/manual/input` + `ManualDriveSession`)
- **Decision**: Browser tracks independent `keydown`/`keyup` (`W`/`S`/`A`/`D`, `Space` E-STOP) and multi-touch Pointer Events (`pointerdown`/`pointerup`/`pointercancel` with `touch-action: none; user-select: none`) on split two-thumb pads (**Left / Right** steering on the left side, **Forward / Reverse** throttle on the right side).
  - Every press or release immediately posts `{wheel, speed, reverse}` to `POST /api/manual/input` (plus a `100 ms` keepalive while held), and release / `window.blur` / `visibilitychange` immediately posts `{wheel: 50, speed: 0, reverse: false}`.
  - Server delegates directly to `005`'s `ManualDriveSession.set_command()` (zero timeout coasting lag on release!), while a `50 ms` server-side tick thread calls `ManualDriveSession.tick()` to enforce `manual_idle_timeout_s` (`0.45 s <= 0.5 s`) auto-stop if the browser tab crashes or Wi-Fi drops.
- **Rationale**: Reuses `005`'s calibrated protocol, 5-packet MCU arming, `0.30 s` actuator watchdog, and `10×` stop burst without duplicating any hardware safety logic.
- **Alternatives considered**: Adding a separate WebSocket server thread (unnecessary complexity when `POST` on localhost/LAN takes `~1–3 ms` and `ManualDriveSession` already provides the `0.45 s` safety watchdog).

## 5. Single-Session State Machine & Mode Lock (`SessionManager`)
- **Decision**: Manage a single runtime session (`IDLE`, `AUTONOMOUS`, `MANUAL`, `ESTOP`) protected by `threading.RLock()` in `SessionManager`:
  - Starting `AUTONOMOUS` or `MANUAL` while another session is active returns `409 Conflict` (operator must tap **Stop** or **Big Red E-STOP** before switching modes).
  - `POST /api/manual/*` inputs during `AUTONOMOUS` are strictly rejected (`409 Conflict`) per Constitution Principle III.
  - `POST /api/estop` always succeeds from any state within `< 0.2 s`, signaling `stop_event` / `actuator.stop()` and resetting active motion immediately.
  - `atexit` / signal shutdown cleanly stops active pipelines/actuators and closes open recordings.
- **Rationale**: Guarantees deterministic single-hardware ownership and strict zero-human-in-the-loop race compliance.

## 6. Session-Only Config + Explicit Save & Safe Runs Browser (`config_store.py`, `runs_store.py`)
- **Decision**:
  - `ConfigStore` keeps pre-run overrides (`control.max_speed`, `control.k_offset`, `control.steer_smoothing`, `perception.debug_overlay`, `run.record`, `car.steer_trim`, `car.manual_speed_pct`) in memory per session, validating every edit upfront via `load_config()` / `ConfigError`. `POST /api/config/save` atomically writes validated values to `config/default.yaml` (temp file + `os.replace`, blocked with `409 Conflict` during `AUTONOMOUS`).
  - `RunsStore` lists completed folders in `runs/` newest-first (parsing `meta.json` when present) and serves whitelisted deliverables (`raw.mp4`, `overlay.mp4`, `topdown.mp4`, `log.csv`, `meta.json`) after strict `Path.resolve().is_relative_to(runs_root)` checks.
- **Rationale**: Prevents accidental `config/default.yaml` corruption during quick slider experiments and blocks path-traversal attacks on downloads.
