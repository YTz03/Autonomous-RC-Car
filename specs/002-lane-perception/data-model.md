# Data Model: `002-lane-perception`

**Feature**: [spec.md](./spec.md) | **Date**: 2026-12-13 | **Updated**: 2026-12-24

## 1. `PerceptionConfig` (`core_pipeline/config.py`, `perception:` section)

| Field | Type | Default | Rule | Meaning |
|---|---|---|---|---|
| `lane_width_m` | float | `0.30` | `> 0` | Width of the mat road; sets the scale of all meters |
| `contrast_threshold` | float | `25.0` | `> 0` | How dark a thin mark must be |
| `debug_overlay` | bool | `false` | boolean | Diagnostic text line |
| `off_board_check` | bool | `false` | boolean | Distrust a road that is no longer on a board |
| `adapt_tilt` | bool | `true` | boolean | Also try other camera tilts |

Unknown keys are rejected.

## 2. `LanePerceptionResult` (`core_pipeline/contracts.py`)

| Field | Meaning |
|---|---|
| `valid`, `confidence` | Trusted road; 0 to 1 |
| `center_line_px` | `(N, 2)` pixels of the original picture, or `None` |
| `offset_m` | Road center at a look-ahead point, `+` = left of the car |
| `heading_rad` | Road direction there, `+` = points left |
| `curvature` | 1/m, `+` = left. Only filled in while a 90 degree corner shape is followed; 0 on straights and in bends followed as arcs |
| `path_m` | Road center ahead as (right, forward) meters |
| `road_width_m` | Solid line to solid line |
| `speed_mps`, `turn_rate_rad_s` | Measured motion; turning `+` = left |
| `next_corner` | `-1` left, `1` right, `0` unknown |
| `debug_info` | `state`, `shape`, `n_boundaries`, `held_frames`, `left_line_px`, `right_line_px`, `off_board` |

Confidence: `0.70` to `0.98` while tracking, `0.5` from memory, at most `0.3` when the board check doubts.

## 3. Detector states

```text
LOST --(road found in the same place 3 pictures)--> TRACKING
TRACKING --(lines not seen well)--> MEMORY --(seen again)--> TRACKING
MEMORY --(too far or too long)--> LOST
```

- Memory limit: 4.5 camera heights of driving (7 in a corner) or 4 s. Weak but acceptable fits on the course road count only 30% toward the limit.
- `OFF_BOARD` is reported instead when the board check gives up.
- `reset()` clears all of this.

## 4. Built-in floors (`floor_plane.py`)

| Name | Horizon (share of height) | Road width | Corner radius | Bends |
|---|---|---|---|---|
| `MAT` | 0.524 | 2.258 | 1.269 | corners only |
| `COURSE` | 0.524 | 3.0 | 2.5 | yes |
| `COURSE_VIDEO` | 0.495 | 3.0 | 2.5 | yes |

Widths and radii are in camera heights. `adapt_tilt` adds two `COURSE` floors with horizons 0.47 and 0.55.

## 5. `LapTelemetry` (`lap_counter.py`)

`laps`, `lap_frames`, `lap_sources` (`"line"`, `"chequer"` or `"view"`). Saved in `meta.json` as `lap_telemetry` with `laps_completed`.
