# Quickstart Validation: `001-core-pipeline`

All commands run inside the `autonomous-rc-car` Docker container (`/workspace`).

## 1. Run Automated Unit & Integration Tests
```bash
docker compose exec app pytest -v
```
Expected: all unit and integration tests pass inside Docker.

## 2. Run End-to-End on Provided FPV Videos
```bash
# Unpaced full run on sample video 4.mp4 (848x478, 25.04 FPS, 818 frames)
docker compose exec app python -m autonomous_rc_car --video data/videos/4.mp4

# Unpaced full run on sample video 8.mp4 (848x478, 24.98 FPS, 1455 frames)
docker compose exec app python -m autonomous_rc_car --video data/videos/8.mp4
```
Expected: exits `0`, prints run summary (`mean_fps` >= 2x native FPS), and creates `runs/<timestamp>_video/` containing `raw.mp4`, `overlay.mp4`, `log.csv`, and `meta.json`.

## 3. Verify Recording Parity & Options
- **1:1 Parity check**: inspect the latest `runs/<timestamp>_video/` and verify `raw.mp4` frame count == `overlay.mp4` frame count == `log.csv` data rows (`818` for `4.mp4`), header is `time,frame,wheel,speed`, and every `wheel` / `speed` stays in `[0, 100]`.
- **Duration limit**: run with `--video data/videos/8.mp4 --max-duration 5.0` → stops cleanly near `5.0 s` source timestamp (~125 frames).
- **Recording disabled**: run with `--video data/videos/4.mp4 --no-record` → exits `0` without creating a new folder in `runs/`.
- **Fail-fast validation**: run with `--video data/videos/missing.mp4` or `--max-duration -1` → exits non-zero immediately with a readable error and creates no run directory.
