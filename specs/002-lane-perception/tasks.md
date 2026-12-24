---
description: "Task list for 002-lane-perception"
---

# Tasks: Real-Time Lane & Center-Line Perception

**Input**: [spec.md](./spec.md), [plan.md](./plan.md) | **Updated**: 2026-12-24
**Status**: Implemented; open tasks below.
Paths are under `src/autonomous_rc_car/` unless they start with `tests/`.

## Phase 1: Setup and foundation

- [X] T001 `perception:` settings and checks in `config/default.yaml` and `core_pipeline/config.py`
- [X] T002 `LanePerceptionResult` fields in `core_pipeline/contracts.py`

## Phase 2: Road detection (US1, US2, US3)

- [X] T003 Camera and floor model, road shapes, fit scores and floor odometry in `lane_perception/floor_plane.py`
- [X] T004 `RoadDetector` in `lane_perception/road_detector.py`: straights, corners, bends, search, memory, steadying
- [X] T005 Yellow center line, red edges and source label in `lane_perception/overlay.py`
- [X] T006 Use it for videos, simulator, car and manual driving (`cli.py`, `web_app/session.py`, `car_bridge/manual.py`)
- [X] T007 Tests in `tests/unit/test_road_detector.py`, `tests/unit/test_road_steadying.py`, `tests/unit/test_overlay.py`, `tests/integration/test_gate2a_video.py`

## Phase 3: Robustness and laps (US4, US5, US6, US7)

- [X] T008 Camera tilt search (`adapt_tilt`), tested in `tests/unit/test_road_tilt.py`
- [X] T009 Optional board check in `lane_perception/off_board.py`, tested in `tests/unit/test_off_board.py`
- [X] T010 Lap counting in `lane_perception/lap_counter.py`, shown by the web app, tested in `tests/unit/test_lap_counter.py`
- [X] T011 Diagnostic text line and `--debug-overlay`

## Open tasks

Measured 2026-12-24 in simulation:

- [ ] T012 Keep the road in tight U-turns where little more than the outer line is in view (lost on the pink board with the default seed after about 10 s; with other simulated cars also on other boards)
- [ ] T013 Correct the odometry: it measures only about 75-80% of the car's real turning
- [ ] T014 Report curvature in gentle bends (now 0)

Found in the code:

- [ ] T015 Make a lap confirmed only as the drive stops reach the app's count and `meta.json` (`web_app/session.py`)
