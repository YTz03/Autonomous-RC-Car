---
description: "Task list for 002-lane-perception"
---

# Tasks: Real-Time Lane & Center-Line Perception

**Input**: [spec.md](./spec.md), [plan.md](./plan.md) | **Updated**: 2026-12-25
**Status**: Built, including following the dashes (T016 to T036). Open: the owner's approval (T037), the drive on the real car (T038) and T015.
Paths are under `src/autonomous_rc_car/` unless they start with `tests/`.

## Phase 1: Setup and foundation

- [X] T001 `perception:` settings and checks in `config/default.yaml` and `core_pipeline/config.py`
- [X] T002 `LanePerceptionResult` fields in `core_pipeline/contracts.py`

## Phase 2: Road detection (US1, US2, US3)

- [X] T003 Camera and floor model and floor odometry in `lane_perception/floor_plane.py`
- [X] T004 `RoadDetector` in `lane_perception/road_detector.py` (first version, rebuilt in T021 to T027)
- [X] T005 Yellow center line, red edges and source label in `lane_perception/overlay.py`
- [X] T006 Use it for videos, simulator, car and manual driving (`cli.py`, `web_app/session.py`, `car_bridge/manual.py`)
- [X] T007 Tests in `tests/unit/test_road_detector.py`, `tests/unit/test_road_steadying.py`, `tests/unit/test_overlay.py`, `tests/integration/test_gate2a_video.py`

## Phase 3: Robustness and laps (US4, US5, US6, US7)

- [X] T008 Other camera tilts (now one camera model, T031), tested in `tests/unit/test_road_tilt.py`
- [X] T009 Optional board check (later replaced by the floor color rule, T022)
- [X] T010 Lap counting in `lane_perception/lap_counter.py`, shown by the web app, tested in `tests/unit/test_lap_counter.py`
- [X] T011 Diagnostic text line and `--debug-overlay`

## Follow the dashes (2026-12-24 to 2026-12-25)

Design: [plan.md](./plan.md), rules and limits: [research.md](./research.md) sections 9 to 15 (results in 15). All of it is one commit, after the owner's approval. Tests are written with each step and must fail on today's detector where they describe its fault.

### Phase 4: Something to measure with

**Goal**: know how good a detector is before changing it.

- [X] T016 Choose at least 60 pictures from the recordings in `runs/`: the two drives of 2026-12-24, white class boards and pink boards, with straights, bends and places without dashes; a few of the dark mat apart from them. Save them in `tests/data/road_marks/` with everything above the floor blacked out, so that no people or rooms are in the repository. Check that this does not change what a detector finds in them
- [X] T017 Mark the dashes and the edge lines in these pictures by hand and save the points in `tests/data/road_marks/marks.json`; the coordinator checks every picture by eye
- [X] T018 Save short floor-only clips of the two drives of 2026-12-24, from before the bend until after leaving the board, one of the white class board with its start line (`20261223_125227`) and one of a bend on the pink board, in `tests/data/road_marks/`
- [X] T019 Write `tests/integration/test_marked_pictures.py`: middle on the dashes (SC-007, SC-011, white and pink apart), never on the wrong side of a line (SC-008), lost within 1 s after leaving the board (SC-009). A single picture is shown several times, because a new road needs several pictures (FR-005). Write down today's scores in `research.md`

### Phase 5: Find the lines (US2, US4)

**Goal**: the middle is on the dashes whenever they are in view. **Test**: T019, white and pink.

- [X] T020 [P] [US2] Tests in `tests/unit/test_paint.py`: dashes and solid lines are told apart, far dashes stay apart, a cut-off dash still counts, thin solid lines stay whole (FR-016)
- [X] T021 [US2] `lane_perception/paint.py`: marks from the picture, sorted into `Dash` and `SolidLine` (`data-model.md`, entities); relative strength for dashes, plain threshold for solid lines; the limits as named values at the top of the file (FR-009); uses `PerceptionConfig.contrast_threshold` (`data-model.md` section 1)
- [X] T022 [US4] Floor color rule in `lane_perception/paint.py` with tests in `tests/unit/test_paint.py`: the edge of the board and floor seams are refused on a white, a pink and a dark board (FR-012)
- [X] T023 [US2] Linking of dashes in `lane_perception/dash_chain.py`, with tests in `tests/unit/test_road_detector.py`: straight, 90 degree corner, S-bend, square outer corner, start line across the road, letters, a second road beside the first (FR-002, FR-015)
- [X] T024 [US2] Edge lines on each side, and `LanePerceptionResult.road_width_m` as twice the nearer distance (`data-model.md` section 2), in `lane_perception/road_map.py` and `lane_perception/road_detector.py`; `lane_width_m` until an edge has been seen, then the last known width; test with sides of different width (FR-002, FR-015)

**Stop and check** before going on: SC-007 is met on the marked pictures, and dashes are found with the horizon at 0.468 to 0.555 (SC-006).

### Phase 6: Keep the road (US3)

**Goal**: no jumps, and a road that is kept through tight bends. **Test**: T019 clips and `tests/integration/test_full_lap.py`.

- [X] T025 [US3] Remembered road in `lane_perception/road_map.py`, with its time limits in `lane_perception/road_detector.py`: moves with the car, is corrected in place and direction by single dashes and solid lines, goes on around the bend, stays in order from near to far, lasts at most 1 s once the floor in front no longer looks like the board, and never crosses a solid line (FR-005, FR-006, FR-017). Includes T012 and corrects what T013 describes
- [X] T026 [US3] States and `LanePerceptionResult.confidence` from what is really seen (`data-model.md`, confidence, and section 3), in `lane_perception/road_detector.py`; a new road needs several pictures (FR-005, FR-018)
- [X] T027 [US2] Curvature in every bend, `next_corner` and the other fields of `LanePerceptionResult` (`data-model.md` section 2) in `lane_perception/road_detector.py`, with the signs and the 2 cm of SC-003 tested on drawn roads (FR-003, FR-004). Includes T014
- [X] T028 [US3] Tests in `tests/unit/test_road_detector.py` and `tests/unit/test_road_steadying.py`: memory and its limits (long in a U-turn on the board, at most 1 s off it), no change of side, the lines in view win over memory, a wrong motion estimate wears off
- [X] T029 [US3] `tests/integration/test_full_lap.py`: one lap on each of the four tracks. The pink lap stays an expected failure, because the simulated car swings wide in the right-hand U-turn; five starting places per track are measured in `research.md` section 15 (SC-010)

### Phase 7: Show it, and other cars (US1, US5)

- [X] T030 [P] [US1] `lane_perception/overlay.py`: a remembered middle is drawn dashed and stays yellow, edge lines only when in view; tests in `tests/unit/test_overlay.py` (FR-007)
- [X] T031 [US5] `tests/unit/test_road_tilt.py`: the road is found with the horizon at 0.468 to 0.555 with one camera model (SC-006)
- [X] T032 [US5] Light dashes on a dark floor in `lane_perception/paint.py`: chosen from the picture. Measure on the dark mat; leave it out if the white or pink scores fall (FR-019)

### Phase 8: Clean up and prove it

- [X] T033 Remove what is replaced: road shapes, fit scores and built-in floors in `lane_perception/floor_plane.py` (the scale that `fpv_simulator/room_track.py` needed is now kept there; `lane_width_m` keeps the same scale of meters), `lane_perception/off_board.py`, `tests/unit/test_off_board.py`, and the settings `off_board_check` and `adapt_tilt` in `config/default.yaml` and `core_pipeline/config.py`
- [X] T034 Check `4.mp4` (SC-001, SC-002) and speckled floors (SC-004), and measure the speed (SC-005), with `tests/integration/test_gate2a_video.py` and `tests/unit/test_road_detector.py`
- [X] T035 Run the whole test suite; break the main rules on purpose (color, crossing a line, relative strength) and see the tests fail
- [X] T036 Update `spec.md`, `plan.md`, `research.md`, `data-model.md`, `contracts/` and `quickstart.md` to the built detector, and `docs/SRS.md`, `docs/SDD.md`, `docs/STD.md` and `docs/ALGORITHMS.md`. Remove what still describes fixed road shapes, and put the new lap results into `specs/004-fpv-simulator/spec.md`
- [ ] T037 Show the result and the commit message to the owner for approval
- [ ] T038 The owner drives the real car on the white and on the pink board (`quickstart.md` section 4)

### Order

- T016 to T019 come first; nothing in the detector changes before them.
- Then T020 to T024, T025 to T029, and T030 to T037 in order. T038 is last and needs the car.
- At the same time: T020 with T018, and T030 with T025 to T028. `road_detector.py` is edited by one thread at a time.
- Smallest useful result: Phases 4 to 6.

## Open tasks

Measured 2026-12-24 in simulation:

- [X] T012 (done by T025) Keep the road in tight U-turns where little more than the outer line is in view (the pink lap still fails, see T029)
- [X] T013 (done by T025) The odometry measures only about 75-80% of the car's real turning. It is still too small, but the remembered road is now corrected from the lines in view
- [X] T014 (done by T027) Report curvature in gentle bends

Found in the code:

- [ ] T015 Make a lap confirmed only as the drive stops reach the app's count and `meta.json` (`web_app/session.py`)
