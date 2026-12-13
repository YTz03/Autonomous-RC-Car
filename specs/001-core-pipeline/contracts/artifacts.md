# Artifact, Configuration & CLI Contracts: `001-core-pipeline`

## 1. Per-Run Output Directory (`runs/<YYYYMMDD_HHMMSS>_<source>/`)
If a directory with the same timestamp and source already exists, append `_01`, `_02`, ... so no run ever overwrites another.

| File | Format | Exact Contract |
|---|---|---|
| `raw.mp4` | MP4 (`mp4v`) | Unmodified source frames at exact source `(W, H)` and `source_fps`. |
| `overlay.mp4` | MP4 (`mp4v`) | Rendered overlay frames at exact source `(W, H)` and `source_fps`. |
| `log.csv` | UTF-8 CSV | Header `time,frame,wheel,speed`; 1 row per frame in `raw.mp4`; `time` formatted `:.3f`, `frame` integer `0..N-1`, `wheel` and `speed` formatted `:.1f` in `[0.0, 100.0]`. |
| `meta.json` | UTF-8 JSON | `source`, `frames`, `duration_s`, `mean_fps`, `source_fps`, `fps_fallback_used`, `stopped_reason`, `created_at`, `config` snapshot. |

**Parity invariant**: `frame_count(raw.mp4) == frame_count(overlay.mp4) == data_rows(log.csv)`.

## 2. Configuration File (`config/default.yaml`)
```yaml
run:
  source: "video"
  video_path: "data/videos/4.mp4"
  realtime: false
  max_duration_s: null
  record: true
  runs_dir: "runs"
  default_fps: 30.0
```
- Unknown keys inside `run:` are rejected with a clear error naming the invalid key.
- Optional override YAML file (`--config path/to/override.yaml`) deep-merges over `config/default.yaml`.

## 3. CLI Contract (`python -m autonomous_rc_car`)
```text
python -m autonomous_rc_car [OPTIONS]
  --config PATH          Optional YAML override file
  --video PATH           Override run.video_path
  --max-duration FLOAT   Maximum source-time duration in seconds (> 0)
  --realtime             Pace playback to native source FPS
  --no-record            Disable saving run artifacts
  --runs-dir PATH        Override base runs output directory
```
- Exit code `0` on clean run completion (`eof`, `duration_limit`, or graceful stop).
- Non-zero exit code with a single clear human-readable message on invalid configuration, missing/unreadable video, or processing error.
