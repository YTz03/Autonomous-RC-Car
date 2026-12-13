# Data Model: `003-driving-controller`

**Feature**: [spec.md](./spec.md) | **Date**: 2026-12-13

## 1. Configuration Entity: `ControlConfig`

Added to `PipelineConfig` (under `control:` in `config/default.yaml`) and validated upfront in `src/autonomous_rc_car/config.py`.

| Field | Type | Default | Constraint / Validation Rule |
|---|---|---|---|
| `k_offset` | `float` | `2.2` | finite float `>= 0.0` |
| `k_heading` | `float` | `0.70` | finite float `>= 0.0` |
| `k_curvature` | `float` | `0.18` | finite float `>= 0.0` |
| `max_steer_rad` | `float` | `0.65` | finite float `> 0.0` |
| `min_speed` | `float` | `25.0` | finite float in `[0.0, 100.0]` |
| `max_speed` | `float` | `70.0` | finite float in `[0.0, 100.0]` |
| `k_speed_curvature` | `float` | `0.90` | finite float `>= 0.0` |
| `k_speed_offset` | `float` | `2.50` | finite float `>= 0.0` |
| `k_speed_steer` | `float` | `0.60` | finite float `>= 0.0` |
| `steer_smoothing` | `float` | `0.45` | finite float in `(0.0, 1.0]` |
| `max_steer_rate_per_s` | `float` | `220.0` | finite float `> 0.0` |
| `max_accel_rate_per_s` | `float` | `120.0` | finite float `> 0.0` |
| `max_decel_rate_per_s` | `float` | `250.0` | finite float `> 0.0` |
| `min_confidence` | `float` | `0.30` | finite float in `[0.0, 1.0)` |
| `caution_confidence` | `float` | `0.65` | finite float in `(0.0, 1.0]` |

Cross-field invariants:
- `min_speed <= max_speed`
- `min_confidence < caution_confidence`

## 2. Output Entity: `DrivingCommand` *(reused unchanged from `001-core-pipeline`)*

- `wheel: float` (`[0.0, 100.0]`, `0.0` = full left, `50.0` = straight, `100.0` = full right)
- `speed: float` (`[0.0, 100.0]`, forward throttle only, no reverse)
- `state: str` (`"DRIVING"`, `"CAUTION"`, or `"FAILSAFE_STOP"`)

## 3. Internal Controller State (`ControllerState`)

```text
FAILSAFE_STOP ◄──(valid=False / conf < min_confidence / non-finite)── ANY STATE
      │                                                                   ▲
      └──(valid & conf >= min_confidence)──► CAUTION (conf < caution) ────┤
                                               │ ▲                        │
                                               ▼ │                        │
                                             DRIVING (conf >= caution) ───┘
```

Internal memory (all cleared on `DrivingController.reset()`):
- `_state: str` (`"FAILSAFE_STOP"` initially or `"DRIVING"` / `"CAUTION"`)
- `_prev_wheel: float` (`50.0`)
- `_prev_speed: float` (`0.0`)
- `_last_timestamp_s: float | None` (`None`)
