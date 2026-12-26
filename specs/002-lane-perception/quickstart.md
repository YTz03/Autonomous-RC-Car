# Quickstart Validation: `002-lane-perception`

**Updated**: 2026-12-25 | [spec.md](./spec.md)

Run from the repository root; commands execute in the `autonomous-rc-car` container.

## 1. Automated tests

```bash
docker compose exec app pytest tests/unit/test_paint.py tests/unit/test_road_detector.py tests/unit/test_road_tilt.py \
  tests/unit/test_road_steadying.py tests/unit/test_lap_counter.py \
  tests/unit/test_overlay.py tests/integration/test_gate2a_video.py
```

Expected: all pass.

## 2. Run on the recorded video

```bash
docker compose exec app python -m autonomous_rc_car --video tests/data/videos/4.mp4
docker compose exec app python -m autonomous_rc_car --video tests/data/videos/4.mp4 --debug-overlay
```

Expected: `overlay.mp4` in the new run folder shows the yellow center line (dashed while remembered), red edges and `RECORDING`; the second run adds the diagnostic text line.

## 3. Lap counting

Laps are counted only in web app runs on the real car ([006-web-app](../006-web-app/spec.md), [005-car-bridge](../005-car-bridge/spec.md)). The count is shown in the app and saved in `meta.json`.

## 4. Following the dashes

```bash
docker compose exec app pytest tests/integration/test_marked_pictures.py tests/integration/test_full_lap.py
```

Expected: the middle is on the dashes in at least 95% of the marked pictures, for the white and the pink boards separately, and never past an edge line. The simulated lap succeeds on `white`, `white_reverse` and `pink_reverse`; `pink` is an expected failure, because the car swings wide in the right-hand U-turn.

Then the owner drives the real car on the white and the pink board (not done yet): the yellow line stays on the dashes through every bend, and the car stops within about a second after it leaves the board.
