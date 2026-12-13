# Data Model: `001-core-pipeline`

**Feature**: [spec.md](./spec.md) | **Date**: 2026-12-13

## 1. Core Entities

### `Frame`
Single visual observation emitted by a `FrameSource`.
- `image: np.ndarray` — `uint8` BGR image of shape `(H, W, 3)`, non-empty (`H > 0, W > 0`).
- `frame_index: int` — 0-based sequential index (`>= 0`).
- `timestamp_s: float` — seconds since run start (`>= 0.0`, monotonically non-decreasing; for recorded video: `frame_index / fps`).

### `LanePerceptionResult`
Output of a `PerceptionStage` for a single `Frame`.
- `valid: bool` — whether a lane estimate is available.
- `confidence: float = 0.0` — `[0.0, 1.0]`.
- `center_line_px: np.ndarray | None = None` — optional `(N, 2)` pixel coordinates for overlay rendering (`002`).
- `offset_m: float = 0.0` — lateral offset from center (m).
- `heading_rad: float = 0.0` — heading error (rad).
- `curvature: float = 0.0` — path curvature (1/m).

### `DrivingCommand`
Canonical actuator command exchanged between `ControlStage`, `Pipeline`, `CommandSink`, and `RunRecorder`.
- `wheel: float` — steering percentage in `[0.0, 100.0]`; `50.0` = straight, `< 50.0` = left, `> 50.0` = right.
- `speed: float` — forward throttle percentage in `[0.0, 100.0]`; `0.0` = stop (no reverse).
- `state: str = "NEUTRAL"` — pipeline/controller state label (e.g., `"NEUTRAL"`, `"RUN"`, `"STOP"`, `"SAFE_STOP"`).

**Invariant**: Before reaching `CommandSink` or `log.csv`, `Pipeline` enforces finite values and clamps `wheel` and `speed` to `[0.0, 100.0]` (`NaN`/`Inf` → neutral stop `wheel=50.0, speed=0.0, state="SAFE_STOP"`).

### `RunConfig` & `PipelineConfig`
Validated configuration loaded from `config/default.yaml` + optional override YAML + CLI flags.
- `run.source: str` — `"video"` (only active source in `001`; `"sim"` / `"car"` reserved for `004`/`006`).
- `run.video_path: str` — path to input video file (required and must exist & be readable when `source == "video"`).
- `run.realtime: bool = False` — if `True`, pace loop to native frame intervals; if `False`, run unpaced.
- `run.max_duration_s: float | None = None` — optional duration limit measured against `frame.timestamp_s` (`> 0.0` if set; `None` = unlimited).
- `run.record: bool = True` — enable/disable saving run artifacts.
- `run.runs_dir: str = "runs"` — base directory for run folders.
- `run.default_fps: float = 30.0` — fallback FPS if a source reports `<= 0` (`> 0.0`).
- `extras: dict[str, Any]` — pass-through sections (`perception`, `control`, `sim`, `car`, `app`) preserved in `meta.json` for downstream features.

### `RunSummary`
Aggregate outcome returned when `Pipeline.run()` finishes.
- `source: str` — source identifier (e.g., `"video"`).
- `frames: int` — total source frames processed/captured (`>= 0`).
- `duration_s: float` — final frame timestamp or elapsed source duration (`>= 0.0`).
- `mean_fps: float` — average wall-clock throughput (`frames / wall_elapsed_s`).
- `source_fps: float` — effective FPS used for output video/timestamps.
- `fps_fallback_used: bool` — `True` if source reported invalid FPS and `default_fps` was used.
- `stopped_reason: str` — `"eof" | "duration_limit" | "stopped" | "error"`.
- `run_dir: str | None` — path to created run folder (`None` if `record == False`).

## 2. Pipeline Execution State Machine

```text
INIT ──► VALIDATING ──(invalid config / missing video)──► FAILED (no run_dir created)
              │
              ▼ (valid; open source & optional RunRecorder)
           RUNNING ──(EOF / timestamp >= max_duration_s / stop_event / exception)──► STOPPING
                                                                                         │
                                                ┌────────────────────────────────────────┘
                                                ▼
                                     [finally: sink.stop() (wheel=50, speed=0),
                                      source.close(), recorder.close(summary)]
                                                │
                                                ▼
                                    COMPLETED | INTERRUPTED | FAILED
```
