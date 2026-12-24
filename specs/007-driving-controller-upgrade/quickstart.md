# Quickstart: Driving Controller Upgrade

```bash
docker compose exec app pytest tests/unit/test_line_driving.py
docker compose exec app python -m autonomous_rc_car --video data/videos/4.mp4
```

The simulator (`--source sim`) does not use the planned line: it steers by the law of `003`.

First drive on the real car:

1. Put the car on a straight and start Autonomous. The first seconds teach it the car's speed.
2. A car with a weak side drives its first turns to that side too wide, then plans for it.
3. With a new car, set `car.steer_trim` so that it drives straight in Manual at Wheel 50 %. Everything else is learned.
