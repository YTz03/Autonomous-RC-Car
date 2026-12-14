# Quickstart Validation: `005-car-bridge`

All Python code and tests run inside the `autonomous-rc-car` Docker container (`/workspace`). `./drive.sh` is a thin 1-command shortcut that ensures Docker is up and forwards directly to `python -m autonomous_rc_car` inside the container (zero host Python scripts).

## Prerequisite (macOS Once-Only Setup)
On macOS 15+, Docker Desktop requires Local Network permission to reach `172.16.11.1:554` directly:
1. Open **System Settings → Privacy & Security → Local Network** and turn **Docker** **ON**.
2. Quit and reopen **Docker Desktop**.

## 1. Offline Automated Verification (No Physical Car Needed)
```bash
docker compose exec app /opt/venv/bin/pytest -v
```
Expected: all `001`–`005` unit + loopback integration tests pass with zero regressions.

## 2. Physical Car Bring-Up (Mac Connected to RC Car Wi-Fi `172.16.11.1`)
*(USB port on the car is charging-only; our physical unit is pre-calibrated with `steer_trim: -21` and `manual_idle_timeout_s: 0.45` in `config/default.yaml`.)*

### Step 0 — Connection & RTSP Check (`--check`)
```bash
./drive.sh --check
```
Expected: prints `OK: rtsp://172.16.11.1/live/ch00_1 responded RTSP/1.0 200 OK` (or tells you in `<= 2 s` if Local Network permission or car Wi-Fi is off).

### Step A — Camera-Only Dry Run (Zero UDP Packets Sent)
```bash
./drive.sh --source car --dry-run --max-duration 10
```
Expected: connects directly to `rtsp://172.16.11.1/live/ch00_1`, detects lane + yellow overlay, records `raw.mp4` / `overlay.mp4` / `log.csv` / `meta.json`, and sends `0` UDP packets.

### Step B — Wheels-Off-Ground Manual Bench & Trim Calibration Check
```bash
./drive.sh --manual --no-camera
```
Controls: `W` forward, `S` reverse, `A`/`D` steer (simultaneous with `W`/`S`), `C` center, `+/-` speed cap, `[`/`]` live trim left/right, `Space` instant E-STOP, `Q` quit (prints updated `steer_trim` for `config/default.yaml`).
1. Check `A` turns left and `D` turns right (adjust `steer_invert` in `config/default.yaml` if reversed).
2. With `Speed = 0%`, use `[` / `]` until front wheels point dead straight (already `-21` on this unit).
3. Put car on a flat floor and hold `W` for ~2 m to confirm straight tracking, then verify symmetric `A`/`D` turns.

### Step C — Manual Driving with Live Video Recording
```bash
./drive.sh --manual
```

### Step D — Live Autonomous Driving
```bash
./drive.sh --source car --max-duration 60
```
Expected: unchanged `002` + `003` drives the physical RC car autonomously with 5-packet MCU arming, `0.30 s` watchdog, stream-loss fail-safe, `Ctrl+C` stop burst, and 1:1 run recording.
