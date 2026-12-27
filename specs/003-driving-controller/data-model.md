# Data Model: Driving Controller

**Feature**: [spec.md](./spec.md) | **Updated**: 2026-12-24

Code: `driving_controller/`, `core_pipeline/config.py`, `core_pipeline/contracts.py`.

## 1. `ControlConfig` (`control:`; the values in use are in `config/default.yaml`)

| Field | Default in the code | Rule |
|---|---|---|
| `max_speed` | `70.0` | Speed % ceiling, `[0, 100]` |
| `max_steer_rate_per_s` | `220.0` | Wheel % per second, `> 0` |
| `max_accel_rate_per_s` | `120.0` | Speed % per second, `> 0` |
| `max_decel_rate_per_s` | `250.0` | Speed % per second, `> 0` |
| `min_confidence` | `0.30` | stop below this, `[0, 1)` |
| `caution_confidence` | `0.65` | crawl below this, `(0, 1]` |
| `straight_speed` | `6.0` | speed on a free straight, camera heights per second, `[4, 16]` |
| `corner_speed` | `2.1` | speed in the tightest turn, same unit, `[1.4, 3.4]` |
| `line_distance` | `0.30` | wheels should stay this far inside the lines, share of road width, `[0.15, 0.42]` |
| `line_weight` | `12.0` | how much it minds coming closer than `line_distance`, `[4, 40]` |
| `full_speed_room` | `0.14` | free room beside the wheels that allows full speed, share of road width, `[0.06, 0.30]` |
| `corner_ease` | `1.25` | how soon it speeds up when a turn gets less tight, `[0.8, 2.2]` |
| `brake_distance` | `1.6` | how early it slows down before a corner, `[1.0, 3.0]` |

`min_confidence` must be smaller than `caution_confidence`. The last seven were constants in the code until 2026-12-25. They are the numbers that the training of [007](../007-training-benchmark/data-model.md) may change. Values outside their limits raise `ConfigError`. Other keys are rejected.

## 2. Input: `LanePerceptionResult`

| Field | Used for |
|---|---|
| `valid`, `confidence` | stop or crawl |
| `path_m` | road centre ahead, (right, forward) metres from the camera; at least 4 points |
| `road_width_m` | twice the distance to the nearer edge line (`lane_width_m` until one was seen); `0.30` if missing |
| `speed_mps`, `turn_rate_rad_s` | optional; learning the car (turn rate positive to the left) |
| `next_corner` | side the path ahead clearly bends to (-1 left, 1 right, 0 neither) |
| `offset_m`, `heading_rad`, `curvature` | only checked to be finite |

## 3. Output: `DrivingCommand`

- `wheel` 0 to 100 (0 full left, 50 straight, 100 full right), `speed` 0 to 100, never reverse.
- `state`: `DRIVING`, `CAUTION` or `FAILSAFE_STOP`.

## 4. `VehicleModel` (frozen)

Built by `real_car(CarConfig)`. Lengths are in the metres of the road path; curvature is 1 / turning radius, positive to the left.

- Steering curve: `wheel_points`, `curvature_points`, from `car.steer_center`, `steer_trim`, `steer_half_range`, `steer_min_byte`, `steer_max_byte`, `steer_invert`.
- Size and timing: `axle_m`, `wheelbase_m`, `half_width_m`, `delay_s` (0.20), `steer_lag_s` (0.18), `speed_lag_s` (0.22).
- Speed: `speed_at_full`, `speed_power`, `turn_slowdown`, `slow_curvature`, `corner_mps`, `straight_mps`, `crawl_mps`, `min_throttle` (7 %). `real_car` starts with the defaults of `corner_speed` and `straight_speed`; `with_speeds(vehicle, cfg)` sets the configured values.
- Planning: `step_m` (half a camera height).
- Learned: `left_stop`, `right_stop` (tightest turns, unlimited at first), `drift` (curvature with straight wheels, 0 at first).

## 5. `Plan` (frozen)

- `curvature`: per step.
- `margin`: distance of the outermost wheel to its line per step; below 0 is over it.
- `step_m`, and `corner` (side of the next corner on the path: -1, 1 or 0).

## 6. Controller state

```text
ANY ──(road invalid, path < 4 points, not finite, confidence < min_confidence)──> FAILSAFE_STOP
FAILSAFE_STOP ──(usable road)──> CAUTION (confidence < caution_confidence) or DRIVING
```

- Controller: last Wheel (50), last Speed (0), last picture time.
- `LineDriver`: recently sent commands, the turn the car is in, the speed estimate and speed factor, the learned `VehicleModel`, the last plan.
- A safe stop resets the last command but keeps what was learned. `reset()` clears everything.
