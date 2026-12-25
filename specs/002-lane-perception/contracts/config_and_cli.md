# Configuration & CLI Contracts: `002-lane-perception`

**Updated**: 2026-12-25

## 1. `config/default.yaml`

```yaml
perception:
  lane_width_m: 0.30
  contrast_threshold: 25.0
  debug_overlay: false
```

Unknown keys or invalid values raise `ConfigError` before a run starts. A config file that contains a setting that no longer exists is rejected.

## 2. Command line (`python -m autonomous_rc_car`)

- Every pipeline run uses `RoadDetector` and `LaneOverlayRenderer`.
- `--debug-overlay` sets `perception.debug_overlay` to true; it is recorded in `meta.json`.
