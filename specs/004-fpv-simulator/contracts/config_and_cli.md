# Configuration & CLI Contracts: `004-fpv-simulator`

## 1. `config/default.yaml` (`sim:` section)
```yaml
sim:
  track: "oval"
  style: "dark_on_light"
  custom_mat_path: null
  custom_mat_width_m: 4.0
  width: 640
  height: 360
  fps: 25.0
  lane_width_m: 0.30
  wheelbase_m: 0.16
  max_speed_mps: 0.85
  max_steer_rad: 0.65
  steer_lag_s: 0.06
  speed_lag_s: 0.12
  latency_s: 0.04
  cam_height_m: 0.095
  cam_pitch_deg: 3.0
  cam_hfov_deg: 78.0
  realism: true
  seed: 42
  max_duration_s: 60.0
```
- `ALLOWED_SOURCES = frozenset({"video", "sim"})` in `config.py`.
- `PipelineConfig` gains `sim: SimConfig` (defaulting cleanly if `sim:` is omitted in older custom YAML files).
- `load_config()` accepts optional `sim_overrides: dict[str, Any] | None = None`.
- Unknown keys inside `sim:` or violated field bounds raise `ConfigError` upfront before any run directory is created.

## 2. CLI Updates (`python -m autonomous_rc_car`)
- New CLI flags:
  - `--source {video,sim}` (overrides `run.source`)
  - `--track {oval,s_curve,hairpin}` (overrides `sim.track`)
  - `--sim-style {dark_on_light,light_on_dark}` (overrides `sim.style`)
  - `--seed INT` (overrides `sim.seed`)
  - `--no-realism` (sets `sim.realism = False`)
- When `cfg.run.source == "sim"`, `cli.py` instantiates `sim = FpvSimulator(cfg.sim)` as both `source=sim` and `sink=sim`, drives with `LaneDetector(cfg.perception)` + `DrivingController(cfg.control)` + `LaneOverlayRenderer(...)`, passes `extra_meta_provider=lambda: {"race_telemetry": sim.telemetry().to_dict()}` to `RunRecorder`, uses `max_duration_s = cfg.run.max_duration_s if cfg.run.max_duration_s is not None else cfg.sim.max_duration_s`, and prints a concise race telemetry summary line.
