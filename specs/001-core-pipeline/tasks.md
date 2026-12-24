---
description: "Task list for 001-core-pipeline"
---

# Tasks: Core Pipeline, Contracts, Configuration & Run Recorder

**Input**: [spec.md](./spec.md), [plan.md](./plan.md), [research.md](./research.md), [data-model.md](./data-model.md), `contracts/`
**Updated**: 2026-12-24

Code paths are under `src/autonomous_rc_car/`. Tests run in the container (`docker compose exec app pytest`).

## Phase 1: Foundation

- [X] T001 Data types, protocols, command limiting and neutral stages (`core_pipeline/contracts.py`)
- [X] T002 Default settings, overrides and checks, unknown keys rejected (`core_pipeline/config.py`, `config/default.yaml`)

## Phase 2: Loop and source (US1, US4)

- [X] T003 [US1] `VideoFileSource` (`core_pipeline/sources.py`)
- [X] T004 [US1] Driving loop with time limit, stop request, clean shutdown and per-picture callback (`core_pipeline/pipeline.py`)
- [X] T005 [US1] Command line entry point (`cli.py`, `__main__.py`)

## Phase 3: Recording (US2)

- [X] T006 [US2] Run folder, videos, log and `meta.json`, with `topdown.mp4` for the simulator (`core_pipeline/recorder.py`)
- [X] T007 [US2] Writer thread with limited queue and error reporting (`core_pipeline/recorder.py`)
- [X] T008 [US2] Skipped pictures in paced runs: `keep_up` and repeated rows (`core_pipeline/pipeline.py`)

## Phase 4: Verification

- [X] T009 `tests/unit/test_contracts.py`, `test_config.py`, `test_recorder.py`
- [X] T010 `tests/integration/test_pipeline_video.py`, `test_cli.py`

## Phase 5: Car videos at real speed (US2; change of 2026-12-24)

**Goal**: recordings of the real car last as long as the drive (FR-014, SC-006).
**Independent test**: feed pictures with the uneven times of a real drive; the video is as long as the drive and holds every picture.

- [X] T011 [P] [US2] Test in `tests/unit/test_recorder.py`: `write_frame()` fills gaps in `frame_index` with the previous picture and command, one log row per picture; replaces the use of `record_skipped_frame()`
- [X] T012 [P] [US2] Tests in `tests/unit/test_car_bridge.py`, with a controlled clock: uneven, missing and almost simultaneous pictures for more than 10 s; every picture kept, each within 0.1 s, length within 0.2 s; a stream that reports 30, a wrong rate or none gives the same result
- [X] T013 [P] [US2] Test in `tests/unit/test_config.py`: `camera_fps`, its default and its limits (`CarConfig.camera_fps` in [data-model.md](../005-car-bridge/data-model.md) of `005-car-bridge`)
- [X] T014 [US2] Setting `camera_fps` in `core_pipeline/config.py` and `config/default.yaml`, as defined by `CarConfig.camera_fps` in [data-model.md](../005-car-bridge/data-model.md) of `005-car-bridge`
- [X] T015 [US2] Move the gap filling from `core_pipeline/pipeline.py` into `write_frame()` in `core_pipeline/recorder.py`; remove `record_skipped_frame()`
- [X] T016 [US2] In `car_bridge/camera.py`: `fps` from the setting, `frame_index` from the picture's time, no `default_fps`; adapt the callers in `cli.py`, `car_bridge/manual.py` and `web_app/session.py`, and the tests that open or replace the camera (`tests/unit/test_web_app.py`, `tests/unit/test_sim_checks.py`, `tests/integration/test_car_loopback.py`)
- [X] T017 [US2] Test in `tests/integration/test_car_loopback.py`: an autonomous and a manual recording with missing pictures; both videos and the log have the same number of pictures and last as long as the drive
- [X] T018 Run all tests in the container; check that T011 to T013 and T017 fail without the change, that a simulator recording is the same as before, and that the driving loop does not get slower
- [X] T019 Update the text about this fault: `docs/SRS.md` (FR-5.3, AC-4, OI-9), `docs/STD.md`, `docs/SDD.md`, `docs/EDD.md`, `docs/RESULTS.md`, `README.md` (To-Do 9 row, roadmap), and the status and "planned" notes in `specs/001-core-pipeline/` and `specs/005-car-bridge/`
- [ ] T020 With the real camera: [quickstart.md](./quickstart.md) step 4, a stopwatch filmed in a dry run (owner)

## Dependencies

- T020 needs the car and its Wi-Fi.
