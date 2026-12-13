# Configuration & CLI Contracts: `003-driving-controller`

## 1. `config/default.yaml` (`control:` section)
```yaml
control:
  k_offset: 2.2
  k_heading: 0.70
  k_curvature: 0.18
  max_steer_rad: 0.65
  min_speed: 25.0
  max_speed: 70.0
  k_speed_curvature: 0.90
  k_speed_offset: 2.50
  k_speed_steer: 0.60
  steer_smoothing: 0.45
  max_steer_rate_per_s: 220.0
  max_accel_rate_per_s: 120.0
  max_decel_rate_per_s: 250.0
  min_confidence: 0.30
  caution_confidence: 0.65
```
- `PipelineConfig` gains `control: ControlConfig` (defaulting cleanly if `control:` is omitted in older custom YAML files).
- `load_config()` accepts optional `control_overrides: dict[str, Any] | None = None` so overrides merge cleanly and are recorded in `meta.json`.
- Unknown keys inside `control:` or violated bounds/invariants (`min_speed > max_speed`, `min_confidence >= caution_confidence`, speeds outside `[0, 100]`, negative gains) raise `ConfigError` upfront before any run directory is created.

## 2. CLI Updates (`python -m autonomous_rc_car`)
- Default video runs instantiate `DrivingController(cfg.control)` as `control=DrivingController(cfg.control)` in `Pipeline` (replacing `NeutralController`), alongside `LaneDetector(cfg.perception)` and `LaneOverlayRenderer(debug_overlay=cfg.perception.debug_overlay)` (with `show_controls=True`).
- Output `overlay.mp4` and `log.csv` now deliver complete **Gate 2a** artifacts out of the box.
