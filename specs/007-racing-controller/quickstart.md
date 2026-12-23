# Quickstart: Racing Controller

```bash
docker compose exec app pytest tests/unit/test_racing_line.py
docker compose exec app python -m autonomous_rc_car --source sim --track hairpin
docker compose exec app python -m autonomous_rc_car --source sim --track teacher_reverse
```

`real_mat` and `teacher` tracks simulate the measured car with its weak left side. Set `sim.healthy_car: true` in `config/default.yaml` for a healthy one.

First drive on the real car:

1. Put the car on a straight and start Autonomous. The first seconds teach it the car's speed.
2. A car with a weak side drives its first turns to that side too wide, then plans for it.
3. With a new car, set `car.steer_trim` so that it drives straight in Manual at Wheel 50 %. Everything else is learned.
