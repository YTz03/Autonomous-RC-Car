# Quickstart: Driving Controller Upgrade

```bash
docker compose exec app pytest tests/unit/test_line_driving.py
docker compose exec app python -m autonomous_rc_car --video data/videos/4.mp4
docker compose exec app python -m autonomous_rc_car --source sim --track white --no-prompt
docker compose exec app pytest tests/integration/test_full_lap.py
```

The simulator (`--source sim`) drives with the same detection and controller as the car. Its tracks are `white`, `white_reverse`, `pink` and `pink_reverse`.

First drive on the real car:

1. Put the car on a straight and start Autonomous. The first seconds teach it the car's speed.
2. A car with a weak side drives its first turns to that side too wide, then plans for it.
3. With a new car, set `car.steer_trim` so that it drives straight in Manual at Wheel 50 %. Everything else is learned.
