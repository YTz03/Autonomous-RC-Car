# Research & Technical Decisions: `005-car-bridge`

## 1. Direct Container RTSP Connectivity on macOS Docker Desktop
- **Verified Root Cause & No-Script Fix**:
  - Earlier, container TCP `172.16.11.1:554` returned `ECONNREFUSED (111)` on macOS Docker Desktop (`4.103.0`, `macOS 27.2.1`, gVisor VM networking) while UDP `23458` worked.
  - Because Docker Desktop's gVisor userspace stack re-dials outbound container **TCP** from Docker's macOS backend process, macOS **Local Network privacy** was blocking Docker's host-side TCP dial.
  - **Empirically verified fix:** Turning **Docker** ON under `System Settings → Privacy & Security → Local Network` and restarting Docker Desktop immediately changed container `connect_ex(('172.16.11.1', 554))` from **`111` → `0`**, returned **`RTSP/1.0 200 OK`**, and persisted **`0`** across Wi-Fi network switches!
- **Decision (Pure-Docker, Zero Host Bridge Scripts)**:
  - Remove all host-side RTSP relay/bridge scripts (`KISS` + Constitution Principle I: zero host Python code or packages).
  - Add `probe_rtsp_tcp(url, timeout_s=1.5)` inside `camera.py` (using stdlib `socket.create_connection`) BEFORE invoking OpenCV FFmpeg:
    - `ConnectionRefusedError` (`errno 111`) → immediate fail-fast (`<= 1.5 s`) error telling the user to enable Docker under `System Settings → Privacy & Security → Local Network` (and restart Docker Desktop) or close the car's phone app.
    - `TimeoutError` / `OSError` → fast (`<= 1.5 s`) error telling the user to check Mac Wi-Fi connection to `172.16.11.1` (instead of waiting 30–70 s in FFmpeg).
  - Add `--check` diagnostic flag to `cli.py` that probes container TCP `554` and sends an RTSP `DESCRIBE` request (`RTSP/1.0 200 OK`), printing pass/fail and exact remediation.
  - Provide a thin, ~25-line POSIX bash wrapper `./drive.sh` at repo root (zero Python on host) that auto-runs `docker compose up -d`, auto-detects interactive TTY vs `-T`, and forwards all arguments to `python -m autonomous_rc_car "$@"` so `./drive.sh --source car`, `./drive.sh --manual`, and `./drive.sh --check` run in 1 short command.
- **Rationale**: Eliminates all host-side networking scripts, SDP rewriting, and dual-URL fallback complexity while keeping fast, crystal-clear diagnostics if macOS Local Network permission or Wi-Fi is ever off.

## 2. Wire Protocol & Physical Unit Calibration (`protocol.py` & `config/default.yaml`)
- **Decision**: Implement pure-function 16-byte packet building and calibration mapping matching `naomital/my-car-control`:
  - Base packet template: `ca 47 d5 00 00 00 00 00 66 80 80 80 00 00 80 99` (16 bytes).
  - Byte `9`: steering (`steer_center + sign * (wheel - 50.0) / 50.0 * steer_half_range + steer_trim`, where `sign = -1` if `steer_invert` else `+1`, rounded and clamped to `[steer_min_byte, steer_max_byte]`).
  - Byte `10`: throttle (`throttle_stop` strictly when `speed <= 0.0`; forward `round(throttle_deadband + (speed / 100.0) * (throttle_max - throttle_deadband))`; manual-only reverse mirrors symmetrically below `throttle_stop` when `cmd.state == "MANUAL_REVERSE"`).
  - Byte `14`: XOR checksum `packet[9] ^ packet[10] ^ packet[11]`.
  - Physical unit calibration: USB on the RC car is charging-only; all telemetry/control runs over the car's Wi-Fi AP (`172.16.11.1`). Empirical floor roll tests on our physical car showed a rightward pull at raw `0x80` (`128`), so `config/default.yaml` ships `car.steer_trim: -21` (neutral straight byte `107`, `steer_invert: false`), while `CarConfig` dataclass defaults to `steer_trim = 0` for clean unit tests.
- **Rationale**: Pure functions have zero I/O dependencies, can be unit-tested exhaustively across all boundary/inversion/trim/deadband/reverse cases, and match the physical RC car's firmware byte-for-byte.
- **Alternatives considered**: Embedding byte math inside the UDP sender thread (rejected — harder to test and reuse).

## 3. Low-Latency Camera Acquisition & Deadlock-Free Shutdown (`camera.py`)
- **Decision**: Use `cv2.VideoCapture(url, cv2.CAP_FFMPEG)` with `CAP_PROP_BUFFERSIZE = 1` inside a background daemon grabber thread (`_grab_loop`) that overwrites a single latest-frame slot protected by `threading.Condition`.
  - **Fast reachability pre-check**: When opening `rtsp://` with the default capture factory (or when `tcp_probe` is explicitly provided), call `probe_rtsp_tcp(url, timeout_s=min(1.5, stream_timeout_s))` before calling OpenCV FFmpeg, failing fast (`<= 1.5 s`) with actionable `Local Network` vs `Wi-Fi` hints.
  - **Transport probing**: `_default_capture_factory()` tries `OPENCV_FFMPEG_CAPTURE_OPTIONS="rtsp_transport;tcp"` then `"rtsp_transport;udp"` (avoiding deprecated FFmpeg 7+ `stimeout` options).
  - **Cold-start vs. steady-state timeout**: Initial frame wait for live `rtsp://` URLs uses `max(5.0, stream_timeout_s)` so H.264 SPS/PPS/IDR negotiation completes cleanly, while `read()` waits up to `stream_timeout_s` (`1.5 s`) and returns `None` cleanly on disconnect/stall.
  - **Thread-safe `close()`**: `_grab_loop` owns `cv2.VideoCapture.release()` via `_release_cap_once()` in its `finally:` block; `close()` sets `_closed = True`, notifies all waiters, and joins `_thread` *before* touching `_cap` (only calling `_release_cap_once()` if `_thread` already exited or for non-`VideoCapture` test doubles).
- **Rationale**: Direct synchronous `VideoCapture.read()` over RTSP accumulates buffered frames (0.5–1.0 s lag), FFmpeg hangs ~30 s on unreachable RTSP hosts without a pre-check, and calling `cv2.VideoCapture.release()` from the main thread while `_grab_loop` is blocked inside `read()` deadlocks FFmpeg's multi-threaded H.264 decoder.
- **Alternatives considered**: Synchronous `VideoCapture.read()` or `ffmpeg` subprocess pipe (rejected — buffering lag or extra process-management complexity).

## 4. Actuator Safety & MCU Startup Arming (`actuator.py`)
- **Decision**: Use stdlib `socket.socket(socket.AF_INET, socket.SOCK_DGRAM)` driven by a background daemon heartbeat thread running every `1.0 / send_hz` seconds (default `20 Hz` = `50 ms`).
  - **Startup arming**: When `dry_run=False`, `RCCarActuator.__init__()` transmits `5` `NEUTRAL_STOP` packets spaced by `min(0.05, stop_burst_interval_s)` before starting the heartbeat thread so the car's MCU/ESC arms reliably before autonomous throttle begins.
  - **Watchdog & stop burst**: Track `_last_send_monotonic` on every `send(cmd)` call. If `now - _last_send_monotonic > watchdog_timeout_s` while commanded speed > 0, the heartbeat thread trips the watchdog, resets target command to `NEUTRAL_STOP`, increments `watchdog_trips`, and emits `stop_burst_count` (`10`) neutral packets spaced by `stop_burst_interval_s` (`0.05 s`). `stop()` synchronously transmits the full `stop_burst_count` neutral burst.
  - **Live trim & dry-run**: `update_calibration(steer_trim=...)` updates steering trim live and transmits immediately; `dry_run=True` enforces complete UDP radio silence (`0` sockets opened, `0` arming/control packets sent).
- **Rationale**: Physical bring-up showed the RC car's MCU/ESC ignores immediate throttle bursts unless armed with neutral packets first, and repeated stop bursts prevent Wi-Fi UDP packet loss from leaving throttle active.
- **Alternatives considered**: Sending UDP only inside `send()` without arming or a background thread (rejected — unreliable startup and cannot recover from pipeline stalls).

## 5. Manual Mode & `006-web-app` Reusability (`manual.py`)
- **Decision**: Separate `ManualDriveSession` (pure-Python state machine with injectable `clock` for deterministic testing) from `run_terminal_manual()` (POSIX `termios` + `tty.setcbreak` + `select.select` non-blocking stdin reader inside Docker TTY, always restoring terminal settings in `finally`).
  - `ManualDriveSession` implements pulse/auto-stop (`W` forward, `S` reverse, `A`/`D` steer while refreshing active throttle for single-key-repeat terminals, `C` center steering, `+`/`-` adjust `speed_cap_pct` in 5% steps, `[`/`]` live visual trim left/right via `actuator.update_calibration()`, `Space` instant E-STOP, auto-returns to `Wheel=50%, Speed=0%` after `manual_idle_timeout_s = 0.45 s` without input), and directly exposes `set_command(wheel, speed, reverse=...)`, `set_trim()`, `adjust_trim()`, and `estop()` so `006-web-app` can reuse the exact same session logic. (`steer_invert` remains an external YAML configuration parameter — no live `I` invert toggle key.)
  - **Terminal limitation vs. Web App**: macOS Terminal (`stdin`) has no `keyup` event and only repeats the last-held key (after a `0.375 s` `InitialKeyRepeat`), so `manual_idle_timeout_s = 0.45 s` balances smooth held-key driving against short tap coasts; `006-web-app` eliminates this completely because browser `keyup` calls `set_command(wheel=50, speed=0)` immediately.
  - When `no_camera=False`, `run_terminal_manual()` attempts to open `CarCameraSource(cfg.car)` with graceful control-only fallback if unavailable.
- **Rationale**: Terminal cbreak + `select` works inside headless `docker compose exec -it app` without X11 or host keyboard libraries, while keeping `ManualDriveSession` clean and UI-agnostic for `006-web-app`.
- **Alternatives considered**: `curses` or `pygame` (rejected — unnecessary terminal/display dependencies and harder to test).

## 6. CLI & Thin 1-Command Launcher (`cli.py` & `drive.sh`)
- **Decision**: Add `--source car`, `--dry-run`, `--manual`, `--no-camera`, `--stream-url`, and `--check` to `cli.py`, wrap pipeline/manual execution in `KeyboardInterrupt` handling, and ensure `sink.stop()` + `sink.close()` + `source.close()` always execute in `finally` before exiting. Pair with a minimal ~25-line bash `./drive.sh` wrapper (auto `docker compose up -d` + TTY/`-T` detection, zero Python on host).
- **Rationale**: Pressing `Ctrl+C` during a live physical test immediately triggers the 10× neutral-stop burst and closes MP4/CSV files without corruption, while `--check` and `./drive.sh` make bring-up effortless.
