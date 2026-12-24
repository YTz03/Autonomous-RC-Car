# Implementation Plan: Core Pipeline, Contracts, Configuration & Run Recorder

**Branch**: `001-core-pipeline` | **Date**: 2026-12-13 | **Updated**: 2026-12-24 | **Spec**: [spec.md](./spec.md)
**Status**: Implemented; the check with the real camera is open ([tasks.md](./tasks.md)).
**Input**: Feature specification from `specs/001-core-pipeline/spec.md`

## Summary

`core_pipeline/` holds the shared data types, the YAML configuration, the video file source, the driving loop and the run recorder. `cli.py` and the web app choose a source and a command receiver and plug the road detector, driving controller and overlay into the loop.

## Change of 2026-12-24: car videos at real speed

**Goal**: FR-014 and SC-006.

**Cause before**: car videos were saved as 30 pictures per second, while about 25 or fewer arrived, and missing pictures left no gap.

**Design**

| File | Change |
|---|---|
| `core_pipeline/config.py`, `config/default.yaml` | New setting `car.camera_fps` (`25.0`), the picture rate of car videos. |
| `car_bridge/camera.py` | `fps` is that setting. `frame_index` becomes the picture's place in the video, worked out from its time, so missing pictures leave gaps. The `default_fps` parameter goes. |
| `core_pipeline/recorder.py` | `write_frame()` fills gaps in `frame_index` with the previous picture and command. This moves here from `pipeline.py`, so manual recordings get it too. |
| `core_pipeline/pipeline.py` | Its own gap filling goes. |
| `cli.py`, `car_bridge/manual.py`, `web_app/session.py` | Open the camera without `default_fps`. |

The place of a picture taken `t` seconds after the first one is `max(last place + 1, ceil(t * camera_fps) - 1)`: never two pictures in one place, and shown at most one place early.

**Tests**: uneven, missing and almost simultaneous pictures with a controlled clock (length within 0.2 s, every picture kept and within 0.1 s, one log row per picture); a camera that reports a wrong rate or none; manual recordings; simulator recordings as before; checking of the new setting.

**Risks**: a camera that sends more than `camera_fps` pictures per second makes the video too long; `--check-streams` shows the real rate, and the setting can be changed.

## Technical Context

**Language/Version**: Python 3.11+ (`uv`, `pyproject.toml`, `uv.lock`)
**Primary Dependencies**: OpenCV, NumPy, PyYAML, standard library (`dataclasses`, `typing`, `csv`, `json`, `argparse`, `threading`, `queue`)
**Storage**: `config/default.yaml`; one folder per run under `runs/`
**Testing**: `pytest` + `pytest-cov` in the `autonomous-rc-car` container
**Target Platform**: Linux Docker container, headless
**Project Type**: Python package and command line program
**Performance Goals**: unpaced neutral pipeline with recording at least 2x the video's frame rate
**Constraints**: all execution in Docker; no reverse; same number of video pictures and log rows
**Scale/Scope**: one driving loop, one writer thread

## Constitution Check

- **I. Container-Only**: PASS.
- **II. Source-Agnostic**: PASS. The loop only uses the protocols in `contracts.py`; optional `keep_up` is looked up on the source.
- **III. Assignment Contracts**: PASS. Wheel/Speed ranges, `raw.mp4`, `overlay.mp4`, `log.csv`, `meta.json`.
- **IV. Safety**: PASS. Commands are limited, non-numbers stop, and a stop is always sent at the end.
- **V. KISS**: PASS. One settings file, one entry point.
- **VI. Simulation and tuning**: PASS. The simulator plugs in as source and receiver.
- **VII. Verified**: PASS, see `tasks.md`.

## Project Structure

### Documentation (this feature)

```text
specs/001-core-pipeline/
├── spec.md, plan.md, research.md, data-model.md, quickstart.md, tasks.md
├── contracts/interfaces.md, contracts/artifacts.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
config/default.yaml
src/autonomous_rc_car/
├── __main__.py, cli.py        # entry point and options
└── core_pipeline/
    ├── contracts.py           # data types, protocols, neutral stages
    ├── config.py              # YAML loading, merging, checks
    ├── sources.py             # VideoFileSource
    ├── pipeline.py            # the driving loop
    └── recorder.py            # run folder and files
tests/
├── unit/test_contracts.py, test_config.py, test_recorder.py
└── integration/test_pipeline_video.py, test_cli.py
```

**Structure Decision**: the shared parts live in `core_pipeline/`; each other feature has its own folder next to it.

## Complexity Tracking

> No Constitution Check violations.
