# Data Model: `006-web-app`

## 1. `WebSessionState` (Runtime State Machine in `session.py`)
| Field | Type | Default | Constraints |
| --- | --- | --- | --- |
| `mode` | `str` | `"IDLE"` | One of `{"IDLE", "AUTONOMOUS", "MANUAL", "ESTOP"}` |
| `source` | `str | None` | `None` | One of `{"video", "sim", "car"}` or `None` when `IDLE`/`ESTOP` |
| `dry_run` | `bool` | `False` | Boolean |
| `camera_active` | `bool` | `False` | Boolean |
| `error` | `str | None` | `None` | Last user-facing error message or `None` |
| `run_dir` | `str | None` | `None` | Active/last run directory path or `None` |

### State Transitions (`SessionManager`)
- `IDLE` → `AUTONOMOUS` (`POST /api/autonomous/start`): validates `RunLaunchRequest`, starts background `Pipeline` thread. Mode switching is **locked** (`409`) until stopped.
- `IDLE` → `MANUAL` (`POST /api/manual/start`): opens `RCCarActuator` + `ManualDriveSession` + optional `CarCameraSource`, starts `50 ms` watchdog tick thread. Mode switching is **locked** (`409`) until stopped.
- `AUTONOMOUS` → `IDLE`: on `POST /api/stop`, natural `EOF`/`duration_limit`, or error (always calls `sink.stop()` / `close()`).
- `MANUAL` → `IDLE`: on `POST /api/stop` (calls `ManualDriveSession.close()`).
- `*` (`IDLE` | `AUTONOMOUS` | `MANUAL` | `ESTOP`) → `ESTOP` (`POST /api/estop`): immediately sets `stop_event` / calls `ManualDriveSession.estop()`, halts hardware within `< 0.2 s`. Starting a new run transitions cleanly out of `ESTOP` once active threads have joined.

## 2. `RunLaunchRequest` (`POST /api/autonomous/start`)
| Field | Type | Default | Constraints |
| --- | --- | --- | --- |
| `source` | `str` | `"sim"` | One of `{"video", "sim", "car"}` |
| `video_path` | `str | None` | `None` | Must exist inside workspace when `source == "video"` |
| `track` | `str` | `"oval"` | One of `{"oval", "s_curve", "hairpin", "tight_circuit"}` |
| `dry_run` | `bool` | `False` | Boolean (used when `source == "car"`) |
| `record` | `bool | None` | `None` | Optional override for `run.record` |
| `debug_overlay` | `bool | None` | `None` | Optional override for `perception.debug_overlay` |
| `realtime` | `bool` | `True` | Boolean (`True` paces `video`/`sim` for live browser viewing) |
| `max_duration_s` | `float | None` | `None` | `> 0.0` or `None` |

## 3. `TelemetrySnapshot` (`GET /api/state` & `GET /api/events`)
| Field | Type | Constraints |
| --- | --- | --- |
| `mode` | `str` | `{"IDLE", "AUTONOMOUS", "MANUAL", "ESTOP"}` |
| `source` | `str | None` | Active source or `None` |
| `frames` | `int` | `>= 0` |
| `fps` | `float` | `>= 0.0` |
| `wheel` | `float` | `0.0 <= wheel <= 100.0` (`50.0` = straight) |
| `speed` | `float` | `0.0 <= speed <= 100.0` |
| `command_state` | `str` | `"IDLE"`, `"DRIVING"`, `"CAUTION"`, `"FAILSAFE_STOP"`, `"MANUAL"`, `"MANUAL_REVERSE"`, `"ESTOP"` |
| `confidence` | `float` | `0.0 <= confidence <= 1.0` |
| `elapsed_s` | `float` | `>= 0.0` |
| `laps_completed` | `int` | `>= 0` (simulator runs) |
| `lane_exits` | `int` | `>= 0` (simulator runs) |
| `steer_trim` | `int` | `-64 <= steer_trim <= 64` |
| `manual_speed_cap` | `float` | `5.0 <= manual_speed_cap <= 100.0` |
| `camera_active` | `bool` | Boolean |
| `dry_run` | `bool` | Boolean |
| `run_dir` | `str | None` | Path string or `None` |
| `error` | `str | None` | Error string or `None` |

## 4. `ManualInputEvent` (`POST /api/manual/input`)
| Field | Type | Default | Constraints |
| --- | --- | --- | --- |
| `wheel` | `float` | `50.0` | Finite float clamped to `[0.0, 100.0]` (`50.0` = straight) |
| `speed` | `float` | `0.0` | Finite float clamped to `[0.0, 100.0]` (bounded by `manual_speed_cap`) |
| `reverse` | `bool` | `False` | Boolean (`True` only allowed in `MANUAL` mode) |

## 5. `ConfigUpdateRequest` (`POST /api/config` & `POST /api/config/save`)
Validated subset of tunable YAML parameters (all validated by `core_pipeline.config.load_config()`):
- `control.max_speed` (`10.0..100.0`), `control.min_speed` (`0.0..control.max_speed`), `control.k_offset` (`>= 0.0`), `control.k_heading` (`>= 0.0`), `control.steer_smoothing` (`(0.0..1.0]`)
- `perception.debug_overlay` (`bool`)
- `run.record` (`bool`)
- `car.steer_trim` (`int` in `[-64..64]`), `car.manual_speed_pct` (`5.0..100.0`)

## 6. `RecordedRunSummary` (`GET /api/runs`)
| Field | Type | Constraints |
| --- | --- | --- |
| `run_id` | `str` | Single directory name inside `runs/` (no `/` or `..`) |
| `source` | `str` | Source name from `meta.json` (or `"unknown"`) |
| `created_at` | `str` | ISO timestamp or directory mtime |
| `frames` | `int` | `>= 0` |
| `duration_s` | `float` | `>= 0.0` |
| `mean_fps` | `float` | `>= 0.0` |
| `laps_completed` | `int | None` | Optional sim metric |
| `lane_exits` | `int | None` | Optional sim metric |
| `files` | `list[str]` | Subset of `["raw.mp4", "overlay.mp4", "topdown.mp4", "log.csv", "meta.json"]` present on disk |
