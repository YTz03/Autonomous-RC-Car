# Data Model: `004-fpv-simulator`

**Feature**: [spec.md](./spec.md) | **Date**: 2026-12-13

## 1. Configuration Entity: `SimConfig`

Added to `PipelineConfig` (under `sim:` in `config/default.yaml`) and validated upfront in `src/autonomous_rc_car/config.py`.

| Field | Type | Default | Constraint / Validation Rule |
|---|---|---|---|
| `track` | `str` | `"oval"` | `"oval" \| "s_curve" \| "hairpin"` |
| `style` | `str` | `"dark_on_light"` | `"dark_on_light" \| "light_on_dark"` |
| `custom_mat_path` | `str \| None` | `None` | `None` or existing readable file path |
| `custom_mat_width_m` | `float` | `4.0` | finite float `> 0.5` |
| `width` | `int` | `640` | integer `>= 160` |
| `height` | `int` | `360` | integer `>= 120` |
| `fps` | `float` | `25.0` | finite float `> 0.0` |
| `lane_width_m` | `float` | `0.30` | finite float `> 0.05` |
| `wheelbase_m` | `float` | `0.16` | finite float `> 0.02` |
| `max_speed_mps` | `float` | `0.85` | finite float `> 0.05` |
| `max_steer_rad` | `float` | `0.65` | finite float in `(0.05, 1.3]` |
| `steer_lag_s` | `float` | `0.06` | finite float `>= 0.0` |
| `speed_lag_s` | `float` | `0.12` | finite float `>= 0.0` |
| `latency_s` | `float` | `0.04` | finite float `>= 0.0` |
| `cam_height_m` | `float` | `0.095` | finite float `> 0.01` |
| `cam_pitch_deg` | `float` | `3.0` | finite float in `[0.0, 45.0]` |
| `cam_hfov_deg` | `float` | `78.0` | finite float in `(20.0, 140.0)` |
| `realism` | `bool` | `True` | `bool` |
| `seed` | `int` | `42` | integer `>= 0` |
| `max_duration_s` | `float` | `60.0` | finite float `> 0.0` |

## 2. Track Entity: `TrackLayout`

- `name: str`
- `centerline_xy: np.ndarray` (`(N, 2)` float64 closed centerline in meters)
- `arc_s: np.ndarray` (`(N,)` cumulative arc length in meters)
- `total_length_m: float`
- `lane_width_m: float`
- `map_canvas: np.ndarray` (`(H_map, W_map, 3)` BGR `uint8` top-down track + floor mat)
- `px_per_m: float`
- `origin_xy_m: tuple[float, float]` (world `(x, y)` of top-left canvas pixel)
- `start_pose: tuple[float, float, float]` (`(x, y, yaw_rad)`)

## 3. Physics Entity: `VehicleState`

- `x: float`, `y: float`, `yaw: float`
- `speed_mps: float` (`>= 0.0`)
- `steer_rad: float` (`+` = left, `-` = right)
- `cmd_queue: deque[DrivingCommand]` (buffered commands implementing `latency_s`)

## 4. Telemetry Entity: `RaceTelemetry`

- `track: str`
- `laps_completed: int`
- `lap_times_s: tuple[float, ...]`
- `lane_exits: int`
- `off_track_frames: int`
- `mean_abs_offset_m: float`
- `max_abs_offset_m: float`
- `distance_m: float`
- `elapsed_s: float`
- `passed_min_goal: bool` (`laps_completed >= 1 and lap_times_s[0] < 60.0 and lane_exits == 0`)
- `to_dict() -> dict[str, Any]`
