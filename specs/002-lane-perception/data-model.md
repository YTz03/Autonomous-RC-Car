# Data Model: `002-lane-perception`

**Feature**: [spec.md](./spec.md) | **Date**: 2026-12-13 | **Updated**: 2026-12-25

## 1. `PerceptionConfig` (`core_pipeline/config.py`, `perception:` section)

| Field | Type | Default | Rule | Meaning |
|---|---|---|---|---|
| `lane_width_m` | float | `0.30` | `> 0` | Sets the scale of all meters (2.258 camera heights); also the road width until an edge line is seen |
| `contrast_threshold` | float | `25.0` | `> 0` | How much a thin mark must stand out from the floor |
| `debug_overlay` | bool | `false` | boolean | Diagnostic text line |

Unknown keys are rejected.

## 2. `LanePerceptionResult` (`core_pipeline/contracts.py`)

| Field | Meaning |
|---|---|
| `valid`, `confidence` | Trusted road; 0 to 1 |
| `center_line_px` | `(N, 2)` pixels of the original picture, or `None` |
| `offset_m` | Road middle at a look-ahead point, `+` = left of the car |
| `heading_rad` | Road direction there, `+` = points left |
| `curvature` | 1/m, `+` = left, for every bend |
| `path_m` | Road middle ahead as (right, forward) meters |
| `road_width_m` | See below |
| `speed_mps`, `turn_rate_rad_s` | Measured motion; turning `+` = left |
| `next_corner` | `-1` left, `1` right, `0` unknown |
| `debug_info` | `state`, `dashes` (number linked), `held_frames` (pictures since the dashes), `left_line_px`, `right_line_px` (edge lines in view, else `None`) |

When no road is reported, `valid` is false, `confidence` is 0 and `debug_info` holds only `state` = `LOST`.

**Road width**: `lane_width_m` until an edge line has been seen beside the dashes. After that, twice the distance from the middle to the nearer edge. The distances are learned slowly, only while dashes are in view, and kept while no edge line is in view. A side that was never seen counts as 1.5 camera heights (about 0.20 m).

### Confidence

| State | What supports the road | Confidence | The controller |
|---|---|---|---|
| `TRACKING` | Linked dashes | 0.70 with two, 0.07 more per dash, at most 0.98 | drives |
| `EDGES` | Solid lines or single dashes only | 0.70, falling to 0.65 over 8 s without dashes | drives |
| `MEMORY` | Memory only | 0.50 | careful |
| `LOST` | No road | 0, not valid | stops |

### Entities (`paint.py`)

| Name | Fields |
|---|---|
| `Dashes` | one row per dash: `centre`, `direction`, `length`, `width` on the floor |
| `SolidLine` | `points` on the floor, `length`, `width` |
| `Paint` | `mask` (painted pixels), `dashes`, `lines` |

## 3. Detector states

```text
LOST --(new road, 3rd picture)--> TRACKING
TRACKING <--> EDGES <--> MEMORY      (as dashes, solid lines or nothing are in view)
TRACKING, EDGES, MEMORY --(a time limit)--> LOST
```

- **A new road** needs three linked dashes on blank, board-colored floor. With fewer than four, they must be painted alike and have a solid line beside them. A strong pair of dashes seen for 3 pictures may also start one. It is reported from its 3rd picture on.
- **A known road** is followed with two linked dashes.
- **Another place** is taken only after 4 pictures (12 while the known road is held by lines or single dashes), with 3 linked dashes and no solid line between.
- **Time limits**: 0.9 s with no dashes linked and no solid line matching the road; 0.8 s once the floor in front no longer looks like the board; 8 s without dashes. Single dashes alone do not restart the 0.9 s.
- `reset()` clears all of this.

## 4. Camera model (`floor_plane.py`)

One `Floor`: focal length 168.5, image center column 162, lens distortion -0.12 (for a 320x180 picture) and the horizon at 0.51 of the picture height. No road width or corner radius is part of it.

## 5. `LapTelemetry` (`lap_counter.py`)

`laps`, `lap_frames`, `lap_sources` (`"line"`, `"chequer"` or `"view"`). Saved in `meta.json` as `lap_telemetry` with `laps_completed`.
