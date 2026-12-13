# Research & Technical Decisions: `001-core-pipeline`

**Date**: 2026-12-13 | **Feature**: [spec.md](./spec.md)

## 1. Video I/O & Encoding inside `autonomous-rc-car` Docker
- **Decision**: Use `opencv-python` (`cv2.VideoCapture` and `cv2.VideoWriter`) with `mp4v` FourCC for `.mp4` output, preserving the input source's resolution and fractional FPS (e.g., `25.04` for `data/videos/4.mp4`, `24.98` for `data/videos/8.mp4`).
- **Rationale**: Already installed and verified in the `autonomous-rc-car` ARM64 Docker image (`OpenCV 4.14.0`). Container probe showed `mp4v` opens, encodes, and reads back exact frame counts and fractional FPS (`25.04`), whereas `avc1` fails on ARM64 Linux (`h264_v4l2m2m` unavailable). `XVID` (`.avi`) also works and can remain an explicit fallback only if `mp4v` fails to open.
- **Alternatives considered**: Spawning external `ffmpeg` subprocesses via pipes (more complexity and process management for little gain in `001`; can be revisited only if streaming/bitrate needs arise later).

## 2. Shared Data Contracts & Stage Interfaces
- **Decision**: Define immutable/typed contracts in `src/autonomous_rc_car/contracts.py` using Python 3.11 standard-library `dataclasses` and `typing.Protocol` (or `abc.ABC`).
- **Rationale**: Zero external dependencies, IDE/type-checker friendly, and keeps `001` lightweight so `002` (`lane-perception`), `003` (`driving-controller`), `004` (`fpv-simulator`), and `006` (`car-bridge`) can implement `FrameSource`, `CommandSink`, `PerceptionStage`, `ControlStage`, and `OverlayStage` cleanly without coupling to `001` internals.
- **Alternatives considered**: Pydantic models (adds a new dependency not in `pyproject.toml`, unnecessary overhead per frame in a 30+ FPS loop).

## 3. External Configuration & Validation
- **Decision**: Load `config/default.yaml` using `PyYAML` (`yaml.safe_load`), merge an optional `--config <override.yaml>` deep-dict, apply explicit CLI overrides (`--video`, `--max-duration`, `--no-record`, `--realtime`, `--runs-dir`), and validate with explicit typed checks before opening outputs or creating run folders.
- **Rationale**: `PyYAML` is already in `pyproject.toml`. Upfront validation rejects missing files, malformed YAML, unknown keys in the `run` section, non-numeric/out-of-range values, and missing input video paths in < 1 s before creating any run directory (`SC-005`). Top-level sections for future features (`perception`, `control`, `sim`, `car`, `app`) are preserved untouched in the loaded config dict so later features plug in seamlessly.
- **Alternatives considered**: JSON-only config (less readable for non-CS students); `argparse`-only flags (violates KISS external config requirement).

## 4. Run Recording & 1:1 Frame-to-CSV Parity
- **Decision**: Implement `RunRecorder` in `src/autonomous_rc_car/recorder.py` writing `raw.mp4`, `overlay.mp4`, `log.csv` (`csv.writer` with `time,frame,wheel,speed`), and `meta.json` (`json.dump`) into a unique directory `runs/<YYYYMMDD_HHMMSS>_<source>` (appending `_01`, `_02`, ... if the directory already exists).
- **Rationale**: Synchronous writes in `001` keep shutdown/flush behavior deterministic on early stop or exceptions (`FR-012`, `SC-004`), while `opencv-python` encoding of 848×478 frames runs well above 2× real-time (`SC-002`). Including a `record_skipped_frame(frame)` method on `RunRecorder` supports `FR-010` parity for future live sources (`004`/`006`) without complicating `001`'s loop.
- **Alternatives considered**: Background `queue.Queue` writer thread (deferred until live camera/high-res profiling shows disk/encode blocking, per KISS).

## 5. Runtime Command Clamping & Non-Finite Safety
- **Decision**: Clamp `wheel` and `speed` to `[0.0, 100.0]` before sending to `CommandSink` and before writing `log.csv`. If a stage emits `NaN` or `±Inf`, replace with neutral stop (`wheel = 50.0`, `speed = 0.0`, `state = "SAFE_STOP"`).
- **Rationale**: Guarantees `0 <= wheel <= 100` and `0 <= speed <= 100` (`SC-003`) even against buggy or adversarial test stages.
- **Alternatives considered**: Raising an exception on out-of-range runtime commands (unsafe mid-run; spec explicitly requires runtime clamping).

## 6. CLI Entry Point & Testing Stack
- **Decision**: Provide `python -m autonomous_rc_car` via `src/autonomous_rc_car/__main__.py` and `cli.py` using `argparse`, and verify with `pytest` + `pytest-cov` inside `autonomous-rc-car` Docker.
- **Rationale**: `pythonpath = ["src"]` and `pytest` are already configured in `pyproject.toml`, requiring zero host setup.
- **Alternatives considered**: Adding `click` or `typer` (unnecessary extra dependency for 5 CLI flags).
