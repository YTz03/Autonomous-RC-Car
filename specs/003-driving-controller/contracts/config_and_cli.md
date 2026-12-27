# Configuration & CLI Contracts: Driving Controller

## 1. `config/default.yaml`

```yaml
control:
  max_speed: 70.0
  max_steer_rate_per_s: 220.0
  max_accel_rate_per_s: 120.0
  max_decel_rate_per_s: 250.0
  min_confidence: 0.30
  caution_confidence: 0.65
  straight_speed: 6.226
  corner_speed: 2.463
  line_distance: 0.263
  line_weight: 9.586
  full_speed_room: 0.12
  corner_ease: 1.507
  brake_distance: 1.413
```

The car model also reads these `car:` settings (defaults in `default.yaml`): `steer_invert: false`, `steer_trim: -21`, `steer_center: 128`, `steer_half_range: 127`, `steer_min_byte: 0`, `steer_max_byte: 255`.

- Unknown keys and invalid values raise `ConfigError` before a run folder is created (see `001-core-pipeline`).
- The seven settings after `caution_confidence` were constants in the code until 2026-12-25. They are settings now, with the limits in [data-model.md](../data-model.md) of this feature. The training of [007](../../007-training-benchmark/contracts/interfaces_and_cli.md) may change them.
- The other constants of the planner and car model are not settings; they stand at the top of their modules.

## 2. CLI (`python -m autonomous_rc_car`)

Every autonomous run (`--source video`, `sim` or `car`) and every web run uses `DrivingController(cfg.control, real_car(cfg.car))`. The controller has no option of its own; use `--config PATH` to override settings and `--debug-overlay` for diagnostics.
