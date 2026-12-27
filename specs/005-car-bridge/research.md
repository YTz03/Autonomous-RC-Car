# Research & Technical Decisions: `005-car-bridge`

**Date**: 2026-12-14 | **Updated**: 2026-12-24 | **Feature**: [spec.md](./spec.md)

## 1. Direct Container RTSP Connectivity on macOS Docker Desktop

- **Decision**: Connect straight from the container to the car; no host scripts. Before opening the stream, `probe_rtsp_tcp()` tries the TCP port (at most 1.5 s) and says whether the problem is macOS Local Network permission (refused) or the car's Wi-Fi (timeout). `--check` also sends an RTSP `DESCRIBE`.
- **Rationale**: On macOS Docker Desktop `4.103.0` (`macOS 27.2.1`) container TCP to `172.16.11.1:554` was refused while UDP `23458` worked. Turning Docker on under `System Settings -> Privacy & Security -> Local Network` and restarting it fixed this, also after switching Wi-Fi networks.
- **Alternatives considered**: A host-side relay script (needs host Python).

## 2. Wire Protocol & Physical Unit Calibration (`protocol.py` & `config/default.yaml`)
- **Decision**: Implement pure-function 16-byte packet building and calibration mapping matching `naomital/my-car-control`:
  - Base packet template: `ca 47 d5 00 00 00 00 00 66 80 80 80 00 00 80 99` (16 bytes).
  - Byte `9`: steering (`steer_center + sign * (wheel - 50.0) / 50.0 * steer_half_range + steer_trim`, where `sign = -1` if `steer_invert` else `+1`, rounded and clamped to `[steer_min_byte, steer_max_byte]`).
  - Byte `10`: throttle (`throttle_stop` strictly when `speed <= 0.0`; forward `round(throttle_deadband + (speed / 100.0) * (throttle_max - throttle_deadband))`; manual-only reverse mirrors symmetrically below `throttle_stop` when `cmd.state == "MANUAL_REVERSE"`).
  - Byte `14`: XOR checksum `packet[9] ^ packet[10] ^ packet[11]`.
  - Physical unit calibration: USB on the RC car is charging-only; all telemetry/control runs over the car's Wi-Fi AP (`172.16.11.1`). Floor roll tests showed the car now in use pulls right at raw `0x80` (`128`), so `config/default.yaml` has `car.steer_trim: -21` (straight byte `107`, `steer_invert: false`); a new car needs its own value. The code fallback is `steer_trim = 0`. The controller learns a remaining small drift itself, up to 12% of full steering.
  - `config/default.yaml` uses `steer_half_range: 127` (the whole byte range; the code fallback is `64`). It works on the real car (owner's check, 2026-12-26).
- **Rationale**: Pure functions have zero I/O dependencies, can be unit-tested exhaustively across all boundary/inversion/trim/deadband/reverse cases, and match the physical RC car's firmware byte-for-byte.
- **Alternatives considered**: Embedding byte math inside the UDP sender thread (rejected — harder to test and reuse).

## 3. Low-Delay Camera Receiving & Safe Shutdown (`rtsp.py`, `camera.py`)

- **Decision**: For `rtsp://`, `RtspCapture` receives H.264 or H.265 over the RTSP connection (TCP). The marker bit of the last packet says a picture is complete, and it is decoded with one thread. If it cannot be used, OpenCV's FFmpeg reader is used (TCP, then UDP, one decoding thread, buffer size 1). A background thread keeps only the newest picture.
- **Rationale**: FFmpeg's own reader waits for the next picture to know the current one ended, which costs a frame interval; extra decoding threads and buffers hold pictures back. Tested with a stand-in camera; the gain on the real car is not recorded here.
- **Shutdown**: The reader thread releases the capture itself, so `close()` never releases it while it is being read. The first picture may take `max(5.0, stream_timeout_s)`; later `read()` returns `None` after `stream_timeout_s`.
- **Alternatives considered**: Only `cv2.VideoCapture` (later pictures); an `ffmpeg` subprocess pipe.

## 4. Actuator Safety & MCU Startup Arming (`actuator.py`)
- **Decision**: Use stdlib `socket.socket(socket.AF_INET, socket.SOCK_DGRAM)` driven by a background daemon heartbeat thread running every `1.0 / send_hz` seconds (default `20 Hz` = `50 ms`).
  - **Startup arming**: When `dry_run=False`, `RCCarActuator.__init__()` transmits `5` `NEUTRAL_STOP` packets spaced by `min(0.05, stop_burst_interval_s)` before starting the heartbeat thread so the car's MCU/ESC arms reliably before autonomous throttle begins.
  - **Watchdog & stop burst**: Track `_last_send_t` on every `send(cmd)` call. If `now - _last_send_t > watchdog_timeout_s` while commanded speed > 0, the heartbeat thread trips the watchdog, resets target command to `NEUTRAL_STOP`, increments `watchdog_trips`, and emits `stop_burst_count` (`10`) neutral packets spaced by `stop_burst_interval_s` (`0.05 s`). `stop()` synchronously transmits the full `stop_burst_count` neutral burst; it is final (section 8).
  - **Live trim & dry-run**: `update_calibration(steer_trim=...)` updates steering trim live and transmits immediately; `dry_run=True` enforces complete UDP radio silence (`0` sockets opened, `0` arming/control packets sent).
- **Rationale**: Physical bring-up showed the RC car's MCU/ESC ignores immediate throttle bursts unless armed with neutral packets first, and repeated stop bursts prevent Wi-Fi UDP packet loss from leaving throttle active.
- **Alternatives considered**: Sending UDP only inside `send()` without arming or a background thread (rejected — unreliable startup and cannot recover from pipeline stalls).

## 5. Manual Mode, Shared with the Web App (`manual.py`)
- **Decision**: Separate `ManualDriveSession` (pure-Python state machine with injectable `clock` for deterministic testing) from `run_terminal_manual()` (POSIX `termios` + `tty.setcbreak` + `select.select` non-blocking stdin reader inside Docker TTY, always restoring terminal settings in `finally`).
  - `ManualDriveSession` implements pulse/auto-stop (`W` forward, `S` reverse, `A`/`D` steer while refreshing active throttle for single-key-repeat terminals, `C` center steering, `+`/`-` adjust `speed_cap_pct` in 5% steps, `[`/`]` live visual trim left/right via `actuator.update_calibration()`, `Space` instant E-STOP, auto-returns to `Wheel=50%, Speed=0%` after `manual_idle_timeout_s = 0.45 s` without input), and directly exposes `set_command(wheel, speed, reverse=...)`, `set_trim()`, `adjust_trim()`, and `estop()` so [006-web-app](../006-web-app/spec.md) uses the same session logic. (`steer_invert` remains an external YAML configuration parameter — no live `I` invert toggle key.)
  - **Terminal limitation vs. Web App**: macOS Terminal (`stdin`) has no `keyup` event and only repeats the last-held key (after a `0.375 s` `InitialKeyRepeat`), so `manual_idle_timeout_s = 0.45 s` balances smooth held-key driving against short tap coasts; the web app avoids this because browser `keyup` calls `set_command(wheel=50, speed=0)` immediately.
  - When `no_camera=False`, `run_terminal_manual()` attempts to open `CarCameraSource(cfg.car)` with graceful control-only fallback if unavailable. When recording, it runs the same lane detection to draw on the video (it never steers).
- **Rationale**: Terminal cbreak + `select` works inside headless `docker compose exec -it app` without X11 or host keyboard libraries, while keeping `ManualDriveSession` clean and independent of the user interface.
- **Alternatives considered**: `curses` or `pygame` (rejected — unnecessary terminal/display dependencies and harder to test).

## 6. CLI & Launcher (`cli.py`, `drive.sh`)

- **Decision**: Car flags in the normal command line, with `sink.close()` and `source.close()` in `finally`. `drive.sh` starts the container if needed and forwards all arguments.
- **Rationale**: `Ctrl+C` during a test sends the stop burst and closes the recordings; one short command starts a run.

## 7. Recording beside the driving loop (`core_pipeline/recorder.py`)

- **Decision**: Videos and the CSV are written by a background thread with a queue of 60 entries.
- **Rationale**: Encoding must not slow steering down.

## 8. A Stop Is Final (2026-12-24)

- **Decision**: `RCCarActuator.stop()` marks the sender as finished, before waiting for its lock. From then on `send()` drops every command. Driving again needs a new sender, which every start already creates. In terminal manual mode, `Space` ends the mode.
- **Rationale**: One place protects every way a run can end, in both modes. Tried on a throwaway copy with a stand-in for the car: before the change 14 of 20 stops were followed by a driving command; with the mark 0 of 60. The first stop command took at most 54 ms in both.
- **Alternatives considered**:
  - Checking the stop request in the driving loop just before sending: a command can still slip in between the check and the sending, and manual mode does not use that loop.
  - Sending the stop commands without the lock: commands could still follow, and stop and drive would mix.
  - Allowing driving again once the keys are released: the owner decided that E-STOP always ends the run.
- **Known limit**: The last row of `log.csv` may show the command that was calculated but dropped.
- **Known limit**: With a key repeat of 30 ms, held keys pile up in the terminal and `Space` took effect 2.2 s late in a trial; with the usual 90 ms there was no delay. Left as it is.
