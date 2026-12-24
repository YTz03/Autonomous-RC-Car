# Implementation Plan: Real-Time Lane & Center-Line Perception

**Branch**: `002-lane-perception` | **Date**: 2026-12-13 | **Updated**: 2026-12-24 | **Spec**: [spec.md](./spec.md)
**Status**: Implemented; open items are in [tasks.md](./tasks.md).
**Input**: Feature specification from `specs/002-lane-perception/spec.md`

## Summary

`RoadDetector` turns each picture into a floor view in units of camera height, finds thin dark marks, and fits the whole road (both solid edges and the dashed center line) as one shape: straight, 90 degree corner, or chain of arcs. Between pictures it follows the car's motion, measured from the floor texture. `LaneOverlayRenderer` draws the result, and `LapCounter` counts the real car's laps.

## Technical Context

**Language/Version**: Python 3.11 in Docker (`uv`, `pyproject.toml`, `uv.lock`)
**Primary Dependencies**: OpenCV, NumPy, SciPy (sparse matrices for the wide search), PyYAML
**Storage**: `perception:` section of `config/default.yaml`; run recordings from the core pipeline
**Testing**: `pytest` in the `autonomous-rc-car` container
**Target Platform**: Linux container, CPU only, headless
**Project Type**: Python package under `src/autonomous_rc_car/`
**Performance Goals**: 30 frames per second or more for the whole pipeline on `4.mp4`
**Constraints**: No source-specific code; camera model fitted to the real car
**Scale/Scope**: One subpackage, `lane_perception/`

## Constitution Check

- **Container-only**: PASS. Everything runs in Docker.
- **Source-agnostic core**: PASS. The detector reads only the picture and its timestamp.
- **Real-time and contracts**: PASS. Yellow center line at original resolution; recording parity is kept.
- **Safety**: PASS. A lost road is reported as invalid, so the controller can stop.
- **KISS**: PASS WITH NOTE. No learned model, but the road fit is more complex than simple line finding. See Complexity Tracking.
- **Verification**: PASS for unit and video tests. Open problems are listed in [tasks.md](./tasks.md).

## Project Structure

### Documentation (this feature)

```text
specs/002-lane-perception/
├── spec.md, plan.md, research.md, data-model.md, quickstart.md, tasks.md
├── contracts/        # interfaces.md, config_and_cli.md
└── checklists/       # requirements.md
```

### Source Code (repository root)

```text
src/autonomous_rc_car/lane_perception/
├── road_detector.py   # RoadDetector: tracking, searching, memory, output
├── floor_plane.py     # camera and floor model, road shapes, fit scores, FloorOdometry
├── off_board.py       # BoardWatch (perception.off_board_check)
├── lap_counter.py     # LapCounter, LapTelemetry (used by web_app/session.py)
└── overlay.py         # LaneOverlayRenderer

tests/unit/            # test_road_detector, test_road_tilt, test_road_steadying,
                       # test_off_board, test_lap_counter, test_overlay
tests/integration/     # test_gate2a_video.py
```

**Structure Decision**: Keep all perception code in one subpackage. The pipeline, the simulator, the car and manual driving use the same detector.

## Complexity Tracking

| Choice | Why needed | Simpler option rejected because |
|---|---|---|
| Fit the whole road shape, with memory and motion tracking | Speckled floor and lines out of view in corners | Finding single lines picks up floor speckles and loses the road in corners |
