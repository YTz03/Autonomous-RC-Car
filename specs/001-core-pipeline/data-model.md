# Data Model: Core Pipeline

**Feature**: [spec.md](./spec.md) | **Updated**: 2026-12-24

Code: `src/autonomous_rc_car/core_pipeline/`.

## 1. Picture and command (`contracts.py`, frozen)

**`Frame`**: `image` (BGR array), `frame_index` (from 0; the place in the video, with gaps where pictures are missing), `timestamp_s` (seconds since the run began).

**`LanePerceptionResult`**

| Field | Meaning |
|---|---|
| `valid`, `confidence` | a road was found; how sure |
| `center_line_px` | centre line in the picture, for the overlay |
| `offset_m`, `heading_rad`, `curvature` | where the road is relative to the car |
| `path_m` | road centre ahead, (right, forward) metres from the camera |
| `road_width_m` | twice the distance to the nearer edge line (`lane_width_m` until one was seen) |
| `speed_mps` | measured speed of the car, when known |
| `turn_rate_rad_s` | measured turning, positive to the left, when known |
| `next_corner` | side the path ahead clearly bends to: -1 left, 1 right, 0 neither |
| `debug_info` | extra data for the diagnostic overlay |

**`DrivingCommand`**: `wheel` (0 to 100, 50 straight), `speed` (0 to 100), `state` (default `NEUTRAL`). `NEUTRAL_STOP` is Wheel 50, Speed 0, `STOP`.

**`RunSummary`**: `source`, `frames` (pictures processed, without filled places), `duration_s` (time of the last one), `mean_fps`, `source_fps`, `fps_fallback_used`, `stopped_reason` (`eof`, `duration_limit`, `stopped`, `error`; terminal manual recordings: `manual_exit`), `run_dir`.

## 2. `RunConfig` (`run:`, `config.py`)

| Key | Default | Rule |
|---|---|---|
| `source` | `"video"` | `video`, `sim` or `car` |
| `video_path` | `"tests/data/videos/4.mp4"` | not empty; must exist when `source` is `video` |
| `realtime` | `false` | boolean |
| `max_duration_s` | `null` | `null` or `> 0` |
| `record` | `true` | boolean |
| `runs_dir` | `"runs"` | not empty |
| `default_fps` | `30.0` (`25.0` in `config/default.yaml`) | `> 0` |

`PipelineConfig` = `run`, `perception` (`002`), `control` (`003`), `sim` (`004`), `car` (`005`), and `extras` (the `app` section).

## 3. Run states

```text
load settings ─> open source ─> create run folder (if recording) ─> running ─> stopping
running ends on: end of source | time limit | stop request | error
stopping (always): send neutral stop, close source, finish recording
```
