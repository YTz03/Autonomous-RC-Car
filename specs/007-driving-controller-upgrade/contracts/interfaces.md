# Interface Contracts: Driving Controller Upgrade

```python
DrivingController(cfg: ControlConfig | None, vehicle: VehicleModel)
real_car(car: CarConfig | None = None) -> VehicleModel
```

- The car, videos and the simulator pass `real_car(cfg.car)`.
- The line is planned along the `path_m` of the perception.
- `FAILSAFE_STOP` (Wheel 50, Speed 0) when the road is invalid, `path_m` is missing or has fewer than 4 points, confidence is below `min_confidence`, or any number is not finite.
- `CAUTION` below `caution_confidence`: at most crawl speed.
- `reset()` forgets everything learned about the car. A fail-safe stop does not.

Settings in `config/default.yaml` that still count: `control.max_speed`, the three rate limits, both confidence limits, and all `car.steer_*` values.
