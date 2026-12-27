# Artifact, Configuration & CLI Contracts: Core Pipeline

## 1. Run folder

- CLI: `runs/<source>/`, for the simulator `runs/sim_<track>/`; with `--config`, the file name is added (`_<name>`). Manual recordings from the terminal: `runs/<date>_<time>_car_manual/`.
- Web app: `runs/<YYYYMMDD_HHMMSS>_<source>/` (`..._sim_<track>` for the simulator).
- If the folder exists, `_01`, `_02`, ... is appended.

| File | Contract |
|---|---|
| `raw.mp4` | `mp4v`, source pictures with nothing drawn, source size and rate; for the real car `car.camera_fps` |
| `overlay.mp4` | `mp4v`, drawn pictures, same size and rate |
| `topdown.mp4` | simulator only: view from above, 640x480 |
| `log.csv` | header `time,frame,wheel,speed`; `time` with 3 decimals, `wheel` and `speed` with 1; one row per video picture |
| `meta.json` | `source`, `frames`, `duration_s`, `mean_fps`, `source_fps`, `fps_fallback_used`, `stopped_reason`, `run_dir`, `created_at`, `config`; simulator runs add `race_telemetry`, web runs on the car add `lap_telemetry` |

`frames` counts processed pictures. In a run with skipped pictures the videos and `log.csv` are longer by the filled places.

## 2. Configuration file

`config/default.yaml` has the sections `run`, `perception`, `control`, `sim`, `car`; `app` is also allowed and not checked. Unknown sections or keys are errors.

```yaml
run:
  source: "video"
  video_path: "tests/data/videos/4.mp4"
  realtime: false
  max_duration_s: null
  record: true
  runs_dir: "runs"
  default_fps: 25.0
```

`--config PATH` merges a second file over it.

## 3. CLI (`python -m autonomous_rc_car`)

| Option | Meaning |
|---|---|
| `--config PATH` | override file |
| `--source video\|sim\|car` | where pictures come from |
| `--video PATH` | `run.video_path` |
| `--max-duration S` | `run.max_duration_s` |
| `--realtime` | pace a video at its frame rate |
| `--no-record` | save nothing |
| `--runs-dir PATH` | base folder |
| `--debug-overlay` | diagnostics on the overlay |
| `--track`, `--no-prompt`, `--seed`, `--no-realism` | simulator, see `004-fpv-simulator` |
| `--dry-run`, `--manual`, `--no-camera`, `--stream-url`, `--check`, `--check-streams` | car, see `005-car-bridge` |
| `--web`, `--host`, `--port` | web app, see `006-web-app` |

Exit code `0` after a finished run (also Ctrl-C); non-zero with one error message for bad settings, unreadable input or a failed run.
