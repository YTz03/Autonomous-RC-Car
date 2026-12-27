---
description: "Task list for 005-car-bridge"
---

# Tasks: Real RC Car Wi-Fi Bridge, Safety Layer & Manual Mode

**Input**: [spec.md](./spec.md), [plan.md](./plan.md) | **Updated**: 2026-12-24
**Status**: Implemented, except for the open tasks below.
Paths are under `src/autonomous_rc_car/` unless stated otherwise.

## Phase 1: Setup and foundation

- [X] T001 `car:` settings in `config/default.yaml`
- [X] T002 `CarConfig`, checks and the `car` source in `core_pipeline/config.py`, tested in `tests/unit/test_config.py`

## Phase 2: Protocol and safety (US5, US2)

- [X] T003 Packet bytes and calibration in `car_bridge/protocol.py`
- [X] T004 `RCCarActuator` in `car_bridge/actuator.py`: arming, heartbeat, watchdog, stop burst, dry-run, live trim
- [X] T005 Tests in `tests/unit/test_car_bridge.py`

## Phase 3: Camera (US4)

- [X] T006 `CarCameraSource`, TCP probe and `--check` in `car_bridge/camera.py`
- [X] T007 Low-delay RTSP receiver and stream measuring in `car_bridge/rtsp.py`, with OpenCV fallback
- [X] T008 Tests in `tests/unit/test_car_bridge.py` and `tests/unit/test_rtsp.py`

## Phase 4: Manual mode (US3)

- [X] T009 `ManualDriveSession` and terminal mode in `car_bridge/manual.py`, with lane detection drawn on the recording

## Phase 5: Command line and recording (US1)

- [X] T010 `--source car`, `--dry-run`, `--manual`, `--no-camera`, `--stream-url`, `--check`, `--check-streams` in `cli.py`
- [X] T011 Video encoding beside the driving loop in `core_pipeline/recorder.py`
- [X] T012 `drive.sh` at the repository root
- [X] T013 Loopback tests in `tests/integration/test_car_loopback.py`

## Phase 6: Full steering range

- [X] T014 `steer_half_range: 127` in `config/default.yaml`
- [ ] T015 Drive the real car with the full steering range and check steering, `steer_trim` and manual feel
- [X] T016 Save the real car's videos at real speed: done through tasks T011 to T020 of [001-core-pipeline](../001-core-pipeline/tasks.md)

## Phase 7: A stop is final (US2, US3; change of 2026-12-24)

**Goal**: after a run ends, the car gets only stop commands until driving is started again (FR-016, SC-009).
**Independent test**: with a stand-in for the car, press stop at many different moments; no driving command follows.

- [X] T017 [US2] Test in `tests/unit/test_car_bridge.py`: 50 stops at different moments while another thread keeps sending; 0 driving commands after the first stop command, first stop under 0.2 s; a new sender drives again; a watchdog stop is not final
- [X] T018 [US3] Test in `tests/unit/test_car_bridge.py`: `Space` returns "quit"; afterwards keys and `set_command()` do not drive
- [X] T019 [US2] Test in `tests/unit/test_web_app.py`: an old run that ends late leaves the new run alone, and E-STOP reaches the new run
- [X] T020 [US2] Final `stop()` in `car_bridge/actuator.py`, described at `CommandSink.stop()` in `core_pipeline/contracts.py`; `web_app/session.py`: a run only clears its own record
- [X] T021 [US3] In `car_bridge/manual.py`: `Space` ends terminal manual mode, input after `estop()` is ignored, waiting keys are thrown away on exit
- [X] T022 All tests in the container; T017 to T019 fail on the old code
- [X] T023 Text about this fault in `docs/`, `README.md`, `specs/005-car-bridge/` and `specs/006-web-app/`
- [ ] T024 On the real car, wheels off the ground: [quickstart.md](./quickstart.md) step B4, and E-STOP during an autonomous run (owner; E-STOP during a drive works, 2026-12-27, step B4 is not recorded)

## Dependencies

- T024 needs the car and its Wi-Fi. T015 needs T024: no full drive before the stop is proven on the car.
- Start with the wheels off the ground ([quickstart.md](./quickstart.md)).
