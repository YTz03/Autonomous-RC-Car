# Data Model: `004-fpv-simulator`

**Spec**: [spec.md](./spec.md) | **Updated**: 2026-12-24

## 1. `SimConfig` (`sim:` in `config/default.yaml`)

| Field | Default | Rule | Meaning |
|---|---|---|---|
| `track` | `white` | `white`, `white_reverse`, `pink`, `pink_reverse` | board and direction |
| `width` | 640 | integer >= 160 | picture width |
| `height` | 360 | integer >= 120 | picture height |
| `fps` | 25.0 | > 0 | accepted, but the simulator always runs at the camera's 24.8 |
| `lane_width_m` | 0.30 | (0.05, 2.0] | scale of the reported metres |
| `realism` | true | boolean | differences in car and camera, noise |
| `camera_tilt_spread_deg` | 1.5 | 0.0 to 10.0 | largest camera tilt a seed may draw |
| `seed` | 42 | integer >= 0 | picks the car, start and noise |
| `max_duration_s` | 60.0 | > 0 | time limit of a run |

Unknown keys are rejected.

## 2. Track assets (`fpv_simulator/assets/white/` and `pink/`)

- `scene.json`: `start`, `way` (recorded direction), `floor` (`image`, `extent_cm`, `px_per_cm`), `surfaces` (`name`, `ends`, `height`, `solid`, `image`), `gain`
- `centre.csv`, `outer.csv`, `inner.csv`: the road's lines, x and z in cm
- `.jpg` files: floor and surface pictures

The road is 10 cm from solid line to solid line; the car is 2.5 cm wide.

## 3. `VehicleState`

`x`, `y` (camera position, m), `yaw` (rad), `speed_mps`, `steer_rad`, `cmd_queue` (commands not yet acting).

## 4. `RaceTelemetry` (saved as `race_telemetry` in `meta.json`)

| Field | Meaning |
|---|---|
| `track` | track name |
| `laps_completed`, `lap_times_s` | finished laps and their times |
| `successful_laps` | under 60 s with no exit |
| `lane_exits` | times a whole wheel went past a solid line |
| `off_track_frames` | pictures during which that was so |
| `mean_abs_offset_m`, `max_abs_offset_m` | distance of the car's middle from the road's centre |
| `distance_m`, `elapsed_s` | distance driven, simulated time |
| `passed_min_goal` | at least one successful lap |
