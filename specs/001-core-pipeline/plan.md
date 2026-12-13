# Implementation Plan: Core Pipeline, Contracts, Configuration & Run Recorder

**Branch**: `001-core-pipeline` | **Date**: 2026-12-13 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `/workspace/specs/001-core-pipeline/spec.md`

## Summary

Implement the foundational `src/autonomous_rc_car/` core pipeline skeleton: typed contracts for frames, perception, control, overlay, sources, and command sinks; YAML-based configuration loading and fail-fast validation; an OpenCV recorded-video frame source (`VideoFileSource`); a sequential `Pipeline` loop enforcing `[0, 100]` command bounds, source-time duration limits, and guaranteed neutral-stop cleanup; a `RunRecorder` saving `raw.mp4`, `overlay.mp4`, `log.csv` (`time,frame,wheel,speed`), and `meta.json` at exact 1:1 native FPS parity; and a `python -m autonomous_rc_car` CLI entry point, all verified with `pytest` inside the `autonomous-rc-car` Docker container.

## Technical Context

**Language/Version**: Python 3.11+ (managed via `uv` + `pyproject.toml` + `uv.lock` in `/opt/venv`)
**Primary Dependencies**: `opencv-python` (video capture/encoding), `numpy` (frame arrays), `PyYAML` (external config), Python stdlib (`dataclasses`, `typing`, `csv`, `json`, `argparse`, `threading`, `pathlib`)
**Storage**: Local filesystem (`config/default.yaml` for config, `runs/<timestamp>_<source>/` for `raw.mp4`, `overlay.mp4`, `log.csv`, `meta.json`)
**Testing**: `pytest` + `pytest-cov` executed inside `autonomous-rc-car` Docker (`docker compose exec app pytest`)
**Target Platform**: `autonomous-rc-car` Linux Docker container (`aarch64` / `x86_64`, headless, no X11/GUI required)
**Project Type**: Modular Python package (`src/autonomous_rc_car/`) + CLI (`python -m autonomous_rc_car`)
**Performance Goals**: Unpaced pipeline + recording >= 2x native video FPS on 848x478 / 640x480 video (`SC-002`)
**Constraints**: All execution/tests inside Docker; zero host Python dependencies; no reverse (`speed >= 0`); 1:1 frame-to-CSV parity at native fractional FPS (`24.98`, `25.04`)
**Scale/Scope**: Single-process sequential pipeline for `001`; 7 source modules + default config + unit/integration test suite

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

- **I. Container-Only & Reproducible Environment:** PASS — Uses only dependencies already locked in `pyproject.toml` / `uv.lock` inside `autonomous-rc-car` Docker; zero host Python or X11/`cv2.imshow()` usage.
- **II. Source-Agnostic Autonomous Core:** PASS — `Pipeline` depends solely on `FrameSource`, `CommandSink`, `PerceptionStage`, `ControlStage`, and `OverlayStage` protocols (`contracts.py`), with zero track geometry or source-specific logic.
- **III. Real-Time Autonomy & Assignment Contracts:** PASS — Canonical `wheel ∈ [0, 100]` (`50` = straight), `speed ∈ [0, 100]` (no reverse), `raw.mp4`, `overlay.mp4`, `log.csv` (`time,frame,wheel,speed`), and `meta.json` at native FPS.
- **IV. Safety & Fail-Safe Operation:** PASS — Enforces runtime clamping + `NaN`/`Inf` neutral-stop fallback and `finally`-guaranteed `sink.stop()` (`wheel=50, speed=0`).
- **V. KISS & Student Accessibility:** PASS — External `config/default.yaml` with clear validation errors and a single `python -m autonomous_rc_car` entry point.
- **VI. Realistic Simulation & Generalizable Tuning:** PASS — N/A to `001`; `PipelineConfig.extras` preserves future `sim`/`perception`/`control` sections cleanly.
- **VII. Verification Before Advancement (test-verified per feature):** PASS — Unit + integration `pytest` suite planned in `tests/unit/` and `tests/integration/` inside Docker.
- **Fixed Constraints (`src/autonomous_rc_car/`):** PASS — All code placed under `src/autonomous_rc_car/`.

*Post-Phase 1 re-check:* All gates remain PASS; no deviations or violations introduced in `data-model.md`, `contracts/`, or `quickstart.md`.

## Project Structure

### Documentation (this feature)

```text
specs/001-core-pipeline/
├── plan.md              # This file (/speckit-plan command output)
├── research.md          # Phase 0 output (/speckit-plan command)
├── data-model.md        # Phase 1 output (/speckit-plan command)
├── quickstart.md        # Phase 1 output (/speckit-plan command)
├── contracts/           # Phase 1 output (/speckit-plan command)
│   ├── interfaces.md    # Python contracts for sources, sinks, stages, recorder, pipeline
│   └── artifacts.md     # Run directory, video/CSV/JSON, config YAML, and CLI contracts
└── tasks.md             # Phase 2 output (/speckit-tasks command - NOT created by /speckit-plan)
```

### Source Code (repository root)

```text
config/
└── default.yaml                   # Default pipeline configuration

src/autonomous_rc_car/
├── __init__.py                    # Public package exports
├── __main__.py                    # `python -m autonomous_rc_car` entry point
├── contracts.py                   # Frame, LanePerceptionResult, DrivingCommand, RunSummary, Protocols, defaults
├── config.py                      # YAML loading, override merging, upfront validation
├── sources.py                     # VideoFileSource (native FPS/resolution, realtime & unpaced)
├── recorder.py                    # RunRecorder (unique dir, raw.mp4, overlay.mp4, log.csv, meta.json)
├── pipeline.py                    # Pipeline loop (bounds clamping, duration limit, guaranteed stop/close)
└── cli.py                         # CLI argument parsing and exit handling

tests/
├── unit/
│   ├── test_contracts.py          # Bounds, neutral stages, NullCommandSink
│   ├── test_config.py             # Defaults, overrides, validation errors
│   └── test_recorder.py           # Unique dirs, CSV format, skipped frames, flush on close
└── integration/
    ├── test_pipeline_video.py     # End-to-end on data/videos/4.mp4, duration limit, no-record, error cleanup
    └── test_cli.py                # CLI exit codes, overrides, fail-fast errors
```

**Structure Decision**: Single flat package under `src/autonomous_rc_car/` (7 small, single-purpose modules) rather than deep subpackages for `001`. As `002`–`007` are added, feature modules can live alongside or expand into subpackages cleanly without breaking `contracts.py` imports.

## Complexity Tracking

> No Constitution Check violations; nothing to justify.
