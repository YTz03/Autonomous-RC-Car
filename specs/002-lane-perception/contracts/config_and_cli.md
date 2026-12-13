# Configuration & CLI Contracts: `002-lane-perception`

## 1. `config/default.yaml` (`perception:` section)
```yaml
perception:
  proc_width: 320
  proc_height: 180
  roi_top_ratio: 0.55
  trapezoid_top_width: 0.45
  trapezoid_bottom_width: 1.0
  track_polarity: "auto"
  lane_mode: "road"
  lane_width_m: 0.30
  contrast_threshold: 25.0
  smoothing_alpha: 0.45
  hold_frames: 8
  debug_overlay: false
```
- `PipelineConfig` gains `perception: PerceptionConfig` (defaulting cleanly if `perception` is omitted in older custom configs).
- `load_config()` accepts optional `perception_overrides: dict[str, Any] | None = None` so CLI flags such as `--debug-overlay` merge into `perception:` and are recorded in `meta.json`.
- Unknown keys inside `perception:` or invalid values (including `trapezoid_top_width > trapezoid_bottom_width`) trigger `ConfigError` upfront before any run directory is created.

## 2. CLI Updates (`python -m autonomous_rc_car`)
- By default, video runs instantiate `LaneDetector(cfg.perception)` and `LaneOverlayRenderer(debug_overlay=cfg.perception.debug_overlay)` into `Pipeline`.
- New CLI flag: `--debug-overlay` sets `perception.debug_overlay = True` for diagnostic inspection inside `overlay.mp4`.
- `Wheel` and `Speed` remain neutral (`50.0`, `0.0`) until `003-driving-controller` is added.
