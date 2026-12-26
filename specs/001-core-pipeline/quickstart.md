# Quickstart Validation: Core Pipeline

All commands run on the Mac from the repository folder; they execute in the `autonomous-rc-car` container.

## 1. Tests

```bash
docker compose exec app pytest tests/unit/test_contracts.py tests/unit/test_config.py tests/unit/test_recorder.py
docker compose exec app pytest tests/integration/test_pipeline_video.py tests/integration/test_cli.py
```

## 2. A recorded run

```bash
docker compose exec app python -m autonomous_rc_car --video tests/data/videos/4.mp4
```

Expected: a summary line and a folder `runs/video/` (or `runs/video_01/`, ...) with `raw.mp4`, `overlay.mp4`, `log.csv` (818 rows) and `meta.json`.

## 3. Options

- `--max-duration 5.0`: stops near 5 s of video time.
- `--no-record`: no folder is created.
- `--video tests/data/videos/missing.mp4` or `--max-duration -1`: exits with an error message and no folder.

## 4. Car video at real speed

```bash
./drive.sh --source car --dry-run --max-duration 30
```

With the Mac on the car's Wi-Fi; no commands are sent to the car. Expected: `raw.mp4` and `overlay.mp4` are as long as the time from the first to the last row of `log.csv` (at most 0.2 s off), and film of a running stopwatch shows real seconds.
