# Implementation Plan: Real-Time Lane & Center-Line Perception

**Branch**: `002-lane-perception` | **Date**: 2026-12-13 | **Updated**: 2026-12-25 | **Spec**: [spec.md](./spec.md)
**Status**: Built, including following the dashes. Waiting for the owner's drive on the real car (T038).
**Input**: Feature specification from `specs/002-lane-perception/spec.md`

## Summary

`RoadDetector` finds each painted mark, places it on the floor, sorts the marks into dashes and solid lines, and links the dashes to a row. That row is the middle of the road. The solid lines beside it are the edges. They hold the middle in place when too few dashes are in view. Between pictures the remembered road moves with the car's motion, measured from the floor texture. `LaneOverlayRenderer` draws the result, and `LapCounter` counts the real car's laps.

The earlier detector fitted one fixed three-line road. It failed on the real board because the outer line does not run beside the dashes in the bends ([research.md](./research.md), section 9).

## Technical Context

**Language/Version**: Python 3.11 in Docker (`uv`, `pyproject.toml`, `uv.lock`)
**Primary Dependencies**: OpenCV, NumPy, PyYAML
**Storage**: `perception:` section of `config/default.yaml`; run recordings from the core pipeline
**Testing**: `pytest` in the `autonomous-rc-car` container
**Target Platform**: Linux container, CPU only, headless
**Project Type**: Python package under `src/autonomous_rc_car/`
**Performance Goals**: 30 frames per second or more for the whole pipeline on `4.mp4`
**Constraints**: No source-specific code; camera model fitted to the real car
**Scale/Scope**: One subpackage, `lane_perception/`

## Design

```text
picture -> marks -> dashes + solid lines -> row of dashes = middle -> edges -> result
                                               ^                         |
                                               '--- remembered road <----'
```

| Step | What it does | Requirement |
|---|---|---|
| 1. Marks (`paint.py`) | Thin marks that stand out from the floor, placed on the floor | FR-019 |
| 2. Sort (`paint.py`) | Short marks with the same floor color on both sides are dashes; long ones are solid lines | FR-012, FR-016 |
| 3. Link (`dash_chain.py`) | The best row of dashes: each points at the next, with similar gaps, blank floor beside it and no solid line crossed | FR-015, FR-017 |
| 4. Edges (`road_map.py`) | The nearest solid line on each side, and its distance from the middle | FR-002, FR-015 |
| 5. Remember (`road_map.py`, `road_detector.py`) | Move the road with the car. Without enough dashes, single dashes and solid lines correct its place and direction. The road is dropped after 0.9 s with no solid line matching it, after 0.8 s once the floor in front no longer looks like the board, and after 8 s without dashes | FR-005, FR-017 |
| 6. Report (`road_detector.py`) | Middle, edges, width and confidence from what was really seen | FR-003, FR-018 |

**The driving controller did not change.** It gets the middle and one road width. The width is twice the distance to the nearer edge, so its path stays between the lines although the sides differ (details in [data-model.md](./data-model.md), section 2). Until an edge line has been seen the width is `lane_width_m`, which is narrower than the boards. How to take a corner stays its decision.

### Agreed with the owner (2026-12-24)

The optional board check (`off_board.py`, `off_board_check`) was replaced by the floor color rule of step 2, which is always on (FR-012).

### Risks

| Risk | Answer |
|---|---|
| Tight U-turns, where the dashes leave the picture | The memory of step 5. The pink lap in simulation is still an expected failure: the car swings wide in the right-hand U-turn |
| No dashes on a track at all | Solid lines only hold a road that was found by its dashes. A track without dashes is not supported; ask what the race track looks like |
| Recordings prove the lines, not the driving | New drives on the real car by the owner, on the white and the pink board (T038) |

## Constitution Check

- **Container-only**: PASS. Everything runs in Docker.
- **Source-agnostic core**: PASS. The detector reads only the picture and its timestamp.
- **Real-time and contracts**: PASS. Yellow center line at original resolution, seen or remembered; recording parity is kept.
- **Safety**: PASS. A lost road is reported as invalid, so the controller can stop.
- **KISS**: PASS WITH NOTE. No learned model. The road shapes, the tilt search and the separate board check are gone; one linking step was added. See Complexity Tracking.
- **No built-in track geometry**: PASS. No road width or corner radius is built in. Only broad limits for the size and spacing of dashes remain.
- **Settings in configuration**: PASS WITH NOTE. These limits are named values at the top of the modules that use them (mostly `paint.py`, `dash_chain.py`, `road_map.py` and `road_detector.py`), not settings. They hold for every board measured, and offering them would invite tuning for one track.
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
├── road_detector.py   # RoadDetector: what each picture shows, when the road is kept, output
├── paint.py           # marks, sorted into dashes and solid lines; floor color rule
├── dash_chain.py      # links dashes to a row
├── road_map.py        # RoadMap: remembered middle, edge lines and paint
├── floor_plane.py     # camera and floor model, FloorOdometry
├── lap_counter.py     # LapCounter, LapTelemetry (used by web_app/session.py)
└── overlay.py         # LaneOverlayRenderer

tests/unit/            # test_paint, test_road_detector, test_road_tilt, test_road_steadying,
                       # test_lap_counter, test_overlay; road_drawing.py draws the roads
tests/integration/     # test_gate2a_video.py, test_marked_pictures.py, test_full_lap.py
tests/data/road_marks/ # small floor-only pictures and clips with marked points
```

**Structure Decision**: Keep all perception code in one subpackage. The pipeline, the simulator, the car and manual driving use the same detector.

## Complexity Tracking

| Choice | Why needed | Simpler option rejected because |
|---|---|---|
| Link dashes to a row instead of taking the nearest marks | Speckled floors, letters, floor seams and other parts of the track also give short marks | Taking the nearest marks jumped to such marks in the trial |
| Memory and motion tracking | Dashes leave the picture in tight bends | Without memory the car stops in every U-turn |
