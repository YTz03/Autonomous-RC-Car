---
description: "Task list for 003-driving-controller"
---

# Tasks: Driving Controller

**Input**: [spec.md](./spec.md), [plan.md](./plan.md), [research.md](./research.md), [data-model.md](./data-model.md), `contracts/`
**Updated**: 2026-12-24

Code paths are under `src/autonomous_rc_car/`. Tests run in the container (`docker compose exec app pytest`).

## Phase 1: Foundation

- [X] T001 `ControlConfig`, its checks, and the `control:` section (`core_pipeline/config.py`, `config/default.yaml`)
- [X] T002 Road fields of the perception result, including `road_width_m` and `turn_rate_rad_s` (`core_pipeline/contracts.py`)
- [X] T003 Measure turning, delay and speed of the real car from recordings (`research.md` 1) and check which turns are possible (`research.md` 2)

## Phase 2: Line, speed and car (US1 to US3)

- [X] T004 [US3] Car model, learning and prediction (`driving_controller/vehicle.py`)
- [X] T005 [US1] Line planner (`driving_controller/line_planner.py`)
- [X] T006 [US2] Speed planner and throttle (`driving_controller/speed_planner.py`)

## Phase 3: Controller and safety (US4)

- [X] T007 [US4] `DrivingController`: safe stop, caution, rate limits, odd picture times, reset (`driving_controller/controller.py`)

## Phase 4: Wiring, overlay and settings (US5, US6)

- [X] T008 [US5] `Wheel`/`Speed` corner box (`lane_perception/overlay.py`)
- [X] T009 [US5] Use the controller with `real_car(cfg.car)` in `cli.py` and `web_app/session.py`

## Phase 5: Verification

- [X] T010 `tests/unit/test_controller.py` and `tests/unit/test_line_driving.py`
- [X] T011 `tests/integration/test_gate2a_video.py` and `tests/integration/test_full_lap.py`
- [X] T012 Comparison with the first version in simulation (`research.md` 6)

## Open

- [ ] T013 Drive the real car in both directions and compare the speed and turning model with the recording
- [ ] T014 Measure a second, regular car
- [ ] T015 Complete the simulator lap on `pink` (the simulated car swings wide in the right-hand U-turn and leaves the board)
