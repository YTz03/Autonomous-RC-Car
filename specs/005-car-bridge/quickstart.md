# Quickstart Validation: `005-car-bridge`

**Updated**: 2026-12-24 | [spec.md](./spec.md)

All Python code and tests run inside the `autonomous-rc-car` Docker container (`/workspace`). `./drive.sh` is a thin 1-command shortcut that ensures Docker is up and forwards directly to `python -m autonomous_rc_car` inside the container (zero host Python scripts).

## Prerequisite (macOS Once-Only Setup)
On macOS 15+, Docker Desktop requires Local Network permission to reach `172.16.11.1:554` directly:
1. Open **System Settings → Privacy & Security → Local Network** and turn **Docker** **ON**.
2. Quit and reopen **Docker Desktop**.

## 1. Offline Automated Verification (No Physical Car Needed)
```bash
docker compose exec app pytest tests/unit/test_car_bridge.py tests/unit/test_rtsp.py tests/integration/test_car_loopback.py
```
Expected: all pass. The tests that encode a test stream are skipped if `ffmpeg` cannot do it.

These tests also prove that no driving command follows a stop (SC-009).

## 2. Physical Car Bring-Up (Mac Connected to RC Car Wi-Fi `172.16.11.1`)
*(The car's USB port is charging-only. `config/default.yaml` has `steer_trim: -21` for the car now in use; a new car needs its own value. The full steering range, `steer_half_range: 127`, works on the real car (owner's check, 2026-12-26); with another car, start with the wheels off the ground.)*

### Step 0 — Connection & RTSP Check (`--check`)
```bash
./drive.sh --check
```
Expected: prints `OK: rtsp://172.16.11.1/live/ch00_1 responded RTSP/1.0 200 OK` (or tells you in `<= 2 s` if Local Network permission or car Wi-Fi is off).

To see which video streams the car offers, with picture size and rate:
```bash
./drive.sh --check-streams
```

### Step A — Camera-Only Dry Run (Zero UDP Packets Sent)
```bash
./drive.sh --source car --dry-run --max-duration 10
```
Expected: connects directly to `rtsp://172.16.11.1/live/ch00_1`, detects the road and draws it, records `raw.mp4` / `overlay.mp4` / `log.csv` / `meta.json`, and sends `0` UDP packets.

### Step B — Wheels-Off-Ground Manual Bench & Trim Calibration Check
```bash
./drive.sh --manual --no-camera
```
Controls: `W` forward, `S` reverse, `A`/`D` steer (simultaneous with `W`/`S`), `C` center, `+/-` speed cap, `[`/`]` live trim left/right, `Space` instant E-STOP that ends manual mode, `Q` quit (prints updated `steer_trim` for `config/default.yaml`).
1. Check `A` turns left and `D` turns right (adjust `steer_invert` in `config/default.yaml` if reversed).
2. With `Speed = 0%`, use `[` / `]` until front wheels point dead straight (`-21` on the car now in use).
3. Put car on a flat floor and hold `W` for ~2 m to confirm straight tracking, then verify symmetric `A`/`D` turns.

4. Still with the wheels off the ground, hold `W` and press `Space`: the wheels stop, manual mode ends, and they stay stopped.

### Step C — Manual Driving with Live Video Recording
```bash
./drive.sh --manual
```

### Step D — Live Autonomous Driving
```bash
./drive.sh --source car --max-duration 60
```
Expected: the same detector and controller as in the simulator drive the physical RC car autonomously with 5-packet MCU arming, `0.30 s` watchdog, stream-loss fail-safe, `Ctrl+C` stop burst, and 1:1 run recording.
