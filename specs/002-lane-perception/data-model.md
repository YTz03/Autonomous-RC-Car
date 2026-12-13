# Data Model: `002-lane-perception`

**Feature**: [spec.md](./spec.md) | **Date**: 2026-12-13

## 1. Configuration Entity: `PerceptionConfig`

Added to `PipelineConfig` (under `perception:` in `config/default.yaml`) and validated upfront in `config.py`.

| Field | Type | Default | Constraint / Validation Rule |
|---|---|---|---|
| `proc_width` | `int` | `320` | integer `>= 64` |
| `proc_height` | `int` | `180` | integer `>= 48` |
| `roi_top_ratio` | `float` | `0.55` | finite float in `[0.1, 0.9)` |
| `trapezoid_top_width` | `float` | `0.45` | finite float in `[0.1, 1.0]` |
| `trapezoid_bottom_width` | `float` | `1.0` | finite float in `[0.2, 1.0]` |
| `track_polarity` | `str` | `"auto"` | `"auto" \| "dark_on_light" \| "light_on_dark"` |
| `lane_mode` | `str` | `"road"` | `"road" \| "right_lane" \| "left_lane"` |
| `lane_width_m` | `float` | `0.30` | finite float `> 0.0` |
| `contrast_threshold` | `float` | `25.0` | finite float `> 0.0` |
| `smoothing_alpha` | `float` | `0.45` | finite float in `(0.0, 1.0]` |
| `hold_frames` | `int` | `8` | integer `>= 0` |
| `debug_overlay` | `bool` | `False` | `bool` |

Cross-field invariant: `trapezoid_top_width <= trapezoid_bottom_width` (reject inverted road trapezoids).

## 2. Extended Output Entity: `LanePerceptionResult` (`contracts.py`)

Preserves all `001-core-pipeline` fields and adds one optional default-`None` field:
- `valid: bool = False`
- `confidence: float = 0.0` (`[0.0, 1.0]`)
- `center_line_px: np.ndarray | None = None` (`(N, 2)` int/float pixel coordinates in original frame size when `valid=True`, else `None`)
- `offset_m: float = 0.0` (`+` = lane center is to the left of car)
- `heading_rad: float = 0.0` (`+` = lane points left ahead)
- `curvature: float = 0.0` (`+` = left curve, `1/m`)
- `debug_info: dict[str, Any] | None = None` — optional diagnostic payload (`left_line_px`, `right_line_px`, `roi_polygon_px`, `polarity_used`, `n_boundaries`, `held_frames`).

## 3. Internal Tracker State Machine & Adaptive State (`LaneTrackState`)

```text
INIT ──(valid detection)──► TRACKING ──(no detection, hold_frames > 0)──► HOLDING (1..hold_frames, conf *= 0.7)
  │                             ▲                                                │
  │ (no detection)              └──────────(valid detection)─────────────────────┤ (held > hold_frames)
  ▼                                                                              ▼
LOST ◄───────────────────────────────────────────────────────────────────────── LOST (valid=False, conf=0.0)
```

Adaptive internal state (all cleared on `LaneDetector.reset()`):
- `_smooth_poly`: smoothed quadratic $u(s) = a s^2 + b s + c$ in normalized BEV coordinates ($s \in [0, 1]$ forward, $u$ in BEV px left-positive).
- `_ema_med_L` / `_active_polarity`: smoothed road luminance and hysteresis-locked polarity in `auto` mode.
- `_est_road_w_px` / `_triplet_locked`: online adaptive BEV road width in `[72.0, 175.0]` px, locked against non-triplet drift once a full `(L, C, R)` triplet is observed.
- `_smooth_s_max`: EMA-smoothed observed forward road span clamped to `[0.35, 0.90]` so `center_line_px` never extrapolates hooks past visible markings.
