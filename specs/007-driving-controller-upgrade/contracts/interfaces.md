# Interface Contracts: Driving Controller Upgrade

```python
DrivingController(cfg: ControlConfig | None = None, vehicle: VehicleModel | None = None)
real_car(car: CarConfig | None = None) -> VehicleModel
```

- The car and videos pass `real_car(cfg.car)`. The simulator passes no `vehicle`.
- With a `vehicle` and a `path_m` in the perception the line is planned. Otherwise the law of `003` is used, unchanged.
- `FAILSAFE_STOP` (Wheel 50, Speed 0) when the road is invalid, confidence is below `min_confidence`, or any number is not finite.
- `CAUTION` below `caution_confidence`: at most crawl speed.
- `reset()` forgets everything learned about the car. A fail-safe stop does not.

Settings in `config/default.yaml` that still count: `control.max_speed`, the three rate limits, both confidence limits, and all `car.steer_*` values. The `k_*` gains, `min_speed` and `steer_smoothing` only apply to the law of `003`.
