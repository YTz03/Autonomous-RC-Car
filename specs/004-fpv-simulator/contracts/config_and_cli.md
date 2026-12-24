# Configuration and CLI Contracts: `004-fpv-simulator`

## 1. `config/default.yaml`, `sim:` section

```yaml
sim:
  track: "white"
  width: 640
  height: 360
  fps: 25.0
  lane_width_m: 0.30
  realism: true
  camera_tilt_spread_deg: 1.5
  seed: 42
  max_duration_s: 60.0
```

The simulator also reads the `car:` section (steering and throttle byte settings), except `steer_trim`. Detector and controller settings come from `perception:` and `control:`, the same as for the real car. Invalid values raise `ConfigError` before a run folder is made.

## 2. CLI (`python -m autonomous_rc_car`, or `./drive.sh`)

| Flag | Effect |
|---|---|
| `--source sim` | drive the simulator |
| `--track NAME` | `white`, `white_reverse`, `pink`, `pink_reverse`, or `all` (one run each) |
| `--no-prompt` | do not ask for a track; without it and without `--track`, a terminal is asked |
| `--seed INT` | overrides `sim.seed` |
| `--no-realism` | sets `sim.realism` to false |
| `--max-duration S` | time limit; otherwise `sim.max_duration_s` |
| `--config FILE` | YAML file merged over the defaults |
| `--no-record`, `--runs-dir DIR`, `--debug-overlay` | as for the other sources |

After each run it prints a summary line and a `race_telemetry:` line (track, laps, lap times, exits, mean distance from centre, passed).
