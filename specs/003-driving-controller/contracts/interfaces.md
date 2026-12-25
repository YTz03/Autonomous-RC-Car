# Interface Contracts: Driving Controller

## 1. `DrivingController` (a `ControlStage`), `driving_controller/controller.py`

```python
class DrivingController:
    def __init__(self, cfg: ControlConfig | None, vehicle: VehicleModel) -> None: ...
    def update(self, perception: LanePerceptionResult, timestamp_s: float) -> DrivingCommand: ...
    def reset(self) -> None: ...
```

- `vehicle` is required. `cfg=None` means default settings.
- `FAILSAFE_STOP` (Wheel 50, Speed 0) when `valid` is false; `path_m` is missing or has fewer than 4 points; `offset_m`, `heading_rad`, `curvature`, `confidence`, `path_m`, `speed_mps` or `turn_rate_rad_s` is not finite; or `confidence < min_confidence`.
- `CAUTION` when `confidence < caution_confidence`: at most crawl speed.
- A time step that is zero, negative or not finite counts as 1/30 s; longer than 0.25 s counts as 0.25 s.
- `reset()` forgets the last command, the picture time and everything learned about the car. A safe stop forgets only the last command.

## 2. Car model, `driving_controller/vehicle.py`

```python
real_car(car: CarConfig | None = None) -> VehicleModel
with_speeds(vehicle, cfg: ControlConfig) -> VehicleModel    # sets corner and straight speed from cfg; vehicle.py
TurnLearner(vehicle).update(asked, turn_rate, speed, dt) -> VehicleModel
predict(vehicle, commands, now, speed, curvature) -> (x, z, heading, curvature)
```

## 3. Line and speed

```python
LinePlanner(vehicle, cfg).plan(path, width, pose, curvature, next_corner=0) -> Plan   # line_planner.py; cfg: line_distance, line_weight
safe_speed(plan, vehicle, width, cfg) -> float                                        # speed_planner.py; cfg: full_speed_room, corner_ease, brake_distance
SpeedControl(vehicle).measure(measured, now, dt) -> float
SpeedControl(vehicle).throttle(wanted, curvature) -> float
SpeedControl(vehicle).sent(now, throttle, curvature) -> None
```

## 4. Overlay, `lane_perception/overlay.py`

```python
LaneOverlayRenderer(debug_overlay: bool = False, show_controls: bool = True, source: str | None = None)
    .render(frame, perception, cmd) -> np.ndarray
```

- Draws on a copy of the picture; the yellow centre line and red track lines come from `002-lane-perception`.
- `show_controls`: corner box top left with `Wheel: XX%` and `Speed: YY%` (whole numbers), red text in `FAILSAFE_STOP`.
- `debug_overlay`: a line under the box with `cmd.state`, perception state, confidence, offset and curvature.
- `source`: a label top right (`SIMULATOR`, `REAL CAR`, `RECORDING`).
