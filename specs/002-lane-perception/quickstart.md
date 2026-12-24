# Quickstart Validation: `002-lane-perception`

**Updated**: 2026-12-24 | [spec.md](./spec.md)

Run from the repository root; commands execute in the `autonomous-rc-car` container.

## 1. Automated tests

```bash
docker compose exec app pytest tests/unit/test_road_detector.py tests/unit/test_road_tilt.py \
  tests/unit/test_road_steadying.py tests/unit/test_off_board.py tests/unit/test_lap_counter.py \
  tests/unit/test_overlay.py tests/integration/test_gate2a_video.py
```

Expected: all pass.

## 2. Run on the recorded video

```bash
docker compose exec app python -m autonomous_rc_car --video data/videos/4.mp4
docker compose exec app python -m autonomous_rc_car --video data/videos/4.mp4 --debug-overlay
```

Expected: `overlay.mp4` in the new run folder shows the yellow center line, red edges and `RECORDING`; the second run adds the diagnostic text line.

## 3. Lap counting

Laps are counted only in web app runs on the real car ([006-web-app](../006-web-app/spec.md), [005-car-bridge](../005-car-bridge/spec.md)). The count is shown in the app and saved in `meta.json`.
