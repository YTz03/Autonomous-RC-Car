# Configuration & CLI Contracts: `005-car-bridge`

**Updated**: 2026-12-24

## 1. `config/default.yaml` (`car:` section)
```yaml
car:
  stream_url: "rtsp://172.16.11.1/live/ch00_1"
  host: "172.16.11.1"
  port: 23458
  send_hz: 20.0
  watchdog_timeout_s: 0.30
  stream_timeout_s: 1.50
  camera_fps: 25.0  # picture rate of the car's camera, used for its videos
  stop_burst_count: 10
  stop_burst_interval_s: 0.05
  packet_base_hex: "ca 47 d5 00 00 00 00 00 66 80 80 80 00 00 80 99"
  steer_invert: false
  steer_trim: -21
  steer_center: 128
  steer_half_range: 127
  steer_min_byte: 0
  steer_max_byte: 255
  throttle_stop: 128
  throttle_deadband: 138
  throttle_max: 180
  manual_speed_pct: 40.0
  manual_idle_timeout_s: 0.45
```
- Code fallbacks differ in two places: `steer_trim = 0` and `steer_half_range = 64`. `-21` corrects the car now in use.
- `run.source` accepts `video`, `sim` or `car`.
- `load_config()` accepts `car_overrides`.
- Unknown keys or out-of-range values inside `car:` raise `ConfigError` before any socket, camera or run folder is created.

## 2. CLI (`python -m autonomous_rc_car`)
- `--source {video,sim,car}` (overrides `run.source`)
- `--dry-run` (for `--source car`: complete UDP radio silence — 0 UDP packets sent while live camera, perception, overlay, and recording run normally)
- `--manual` (launches interactive pulse/auto-stop terminal manual mode via `run_terminal_manual()`, defaulting `run.source` to `"car"` when `--source` is omitted; rejected if `--source sim` or `--source video` is explicitly chosen)
- `--no-camera` (for `--manual`: skips opening RTSP camera stream for control-only bench testing)
- `--stream-url <url>` (overrides `car.stream_url`, e.g., a local test video path)
- `--check` (runs `check_car_connection(cfg.car)`: probes container TCP `554` + sends RTSP `DESCRIBE`, printing `OK` and returning `0` on `RTSP/1.0 200 OK`, or printing exact macOS Local Network / car Wi-Fi remediation and returning `1`)
- `--check-streams` (measures the configured stream and the neighboring names `ch00_0`, `ch00_1`, `ch00_2`, `ch01_0`, `ch01_1`; prints size and new pictures per second)
- When `cfg.run.source == "car"` (autonomous mode): `cli.py` opens `CarCameraSource(cfg.car)` and `RCCarActuator(cfg.car, dry_run=args.dry_run)`, runs `Pipeline` with `RoadDetector` + `DrivingController` + `LaneOverlayRenderer`, and guarantees `sink.stop()`, `sink.close()`, and `source.close()` on exit or `Ctrl+C`.

## 3. Thin 1-Command Launcher (`./drive.sh`)
- Short bash wrapper at repo root (zero host Python scripts or packages):
  - Locates `docker` (falling back to `/Applications/Docker.app/Contents/Resources/bin/docker`).
  - Ensures `docker compose up -d` is running.
  - Auto-selects `-T` vs interactive TTY (`docker compose exec [-T] app /opt/venv/bin/python -m autonomous_rc_car "$@"`).
