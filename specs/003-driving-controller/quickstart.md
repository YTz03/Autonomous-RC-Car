# Quickstart Validation: Driving Controller

All commands run on the Mac from the repository folder; they execute in the `autonomous-rc-car` container.

## 1. Tests

```bash
docker compose exec app pytest tests/unit/test_controller.py tests/unit/test_line_driving.py
docker compose exec app pytest tests/integration/test_gate2a_video.py tests/integration/test_full_lap.py
```

Expected: all pass; the `pink` lap is marked as a known failure.

## 2. Gate 2a on the recorded video

```bash
docker compose exec app python -m autonomous_rc_car --video data/videos/4.mp4
docker compose exec app python -m autonomous_rc_car --video data/videos/4.mp4 --debug-overlay
```

Expected: `overlay.mp4` in the new run folder shows the yellow centre line and the `Wheel`/`Speed` box; `log.csv` has one row per picture. With `--debug-overlay` a line with state, confidence, offset and curvature is added.

## 3. Simulator

```bash
docker compose exec app python -m autonomous_rc_car --source sim --track white --no-prompt
```

Tracks: `white`, `white_reverse`, `pink`, `pink_reverse`. See `004-fpv-simulator`.

## 4. First drive on the real car (open)

1. Set `car.steer_trim` so that the car drives straight in Manual at Wheel 50 %.
2. Put the car on a straight and start Autonomous. The first seconds teach it the car's speed.
3. A car with a weak side drives its first turns to that side too wide, then plans for it. This is learned again in every run.

See `005-car-bridge` for connecting to the car and the safety stop.
