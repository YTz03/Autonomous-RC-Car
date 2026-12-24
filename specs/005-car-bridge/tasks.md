---
description: "Task list for 005-car-bridge"
---

# Tasks: Real RC Car Wi-Fi Bridge, Safety Layer & Manual Mode

**Input**: [spec.md](./spec.md), [plan.md](./plan.md) | **Updated**: 2026-12-24
**Status**: Implemented; open tasks below.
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
- [ ] T016 Save the real car's videos at the rate at which pictures are really processed (now 30 per second when the camera names no rate, so they play 1.2 to 1.4 times too fast; `log.csv` is right)
- [ ] T017 Send no driving command after E-STOP or Stop: the picture still being processed sends one about 0.5 s after the stop (11 of 12 tries with a stand-in for the car, 2026-12-24). Fix before the next drive

## Dependencies

T015 needs the car and its Wi-Fi; start with the wheels off the ground ([quickstart.md](./quickstart.md)).
