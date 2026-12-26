# Data Model: `006-web-app`

**Spec**: [spec.md](./spec.md) | **Updated**: 2026-12-24

## 1. Session modes (`session.py`)

- `IDLE` → `AUTONOMOUS` or `MANUAL` (start); refused with 409 while another is active.
- `AUTONOMOUS` → `IDLE` on stop, end of video, time limit or error.
- `MANUAL` → `IDLE` on stop.
- Any mode → `ESTOP` on E-STOP. A new start or stop leaves it.

## 2. Start request (`POST /api/autonomous/start`)

| Field | Default | Rule |
|---|---|---|
| `source` | `sim` | `sim`, `video`, `car` |
| `track` | `white` | `white`, `white_reverse`, `pink`, `pink_reverse` |
| `video_path` | none | used by `video`; the file must exist |
| `dry_run` | false | car: send nothing |
| `record` | from config | boolean |
| `debug_overlay` | from config | boolean |
| `realtime` | true | pace simulator or video to the clock |
| `max_duration_s` | none | > 0; the simulator otherwise uses `sim.max_duration_s` |

## 3. Telemetry snapshot (`GET /api/state`, `GET /api/events`)

`mode`, `source`, `track` (simulator only), `frames`, `fps`, `skipped` (simulator), `wheel`, `speed`, `command_state`, `confidence`, `elapsed_s`, `laps_completed` (simulator, or real car from the camera), `lane_exits` (simulator), `steer_trim`, `manual_speed_cap`, `camera_active`, `dry_run`, `run_dir`, `error`.

## 4. Options (`GET /api/options`)

- `videos`: `.mp4`, `.avi`, `.mov` files in `tests/data/videos/`
- `tracks`: the four track names, white first
- `config`: the tunable settings below

## 5. Tunable settings

```json
{"control": {"max_speed": 70.0},
 "perception": {"debug_overlay": false},
 "run": {"record": true},
 "car": {"steer_trim": -21, "manual_speed_pct": 40.0},
 "dirty": false}
```

The page's controls: Max Speed (slider 15 to 100), Debug Overlay, Record Run, Steering Trim (-64 to 64), Manual Speed Cap (5 to 100). `POST /api/config` takes `section.key` entries or section objects, checked by `load_config()`.

## 6. Manual input (`POST /api/manual/input`)

`wheel` (default 50), `speed` (default 0, limited by the speed cap), `reverse` (default false). The page uses wheel 15 for left and 85 for right.

## 7. Recorded run (`GET /api/runs`)

`run_id`, `source`, `created_at`, `frames`, `duration_s`, `mean_fps`, `laps_completed` and `lane_exits` (simulator runs, else null), `files` (of `overlay.mp4`, `raw.mp4`, `topdown.mp4`, `log.csv`, `meta.json`).

A real-car run saves `lap_telemetry` (`laps_completed`, `lap_frames`, `lap_sources`) in `meta.json`; the runs list does not show it.

Web run folders are named `runs/<date>_<time>_<source>`, with the track added for the simulator.
