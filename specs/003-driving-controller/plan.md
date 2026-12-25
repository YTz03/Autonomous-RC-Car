# Implementation Plan: Driving Controller

**Branch**: `003-driving-controller` | **Date**: 2026-12-13 | **Updated**: 2026-12-24 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `specs/003-driving-controller/spec.md`
**Later**: seven constants became `control:` settings for the training of [007](../007-training-benchmark/plan.md). Their defaults are the old values.

## Summary

For every camera picture the controller predicts where the car will be when its next command acts, rolls about 1400 steering plans forward from there, and takes the plan whose wheels stay furthest inside the lines. The speed follows from that plan. A small model of the car is corrected while driving.

```text
road ahead ─┐
speed, turn ┼─> learn the car ─> predict the pose ─> choose the line ─> choose the speed ─> Wheel %, Speed %
last commands ┘   (vehicle)         (vehicle)       (line_planner)     (speed_planner)
```

Moving outside before a corner, turning in early and running out wide are not rules in the code. They come out of comparing the plans. One small extra cost asks for the outside on a straight before a corner, because the corner may be seen late.

## Technical Context

**Language/Version**: Python 3.11
**Primary Dependencies**: NumPy, OpenCV (road map in the planner and overlay text)
**Storage**: `config/default.yaml` (`control:` and `car:` sections); nothing learned is saved
**Testing**: `pytest` in the `autonomous-rc-car` container; closed-loop laps in `tests/unit/test_line_driving.py` and `tests/integration/test_full_lap.py`
**Target Platform**: Linux Docker container, CPU only, headless
**Project Type**: Package inside `src/autonomous_rc_car/`
**Performance Goals**: below 40 ms per picture; measured about 4 ms on the owner's Mac in Docker
**Constraints**: source-agnostic, no track in the code, no reverse, safe stop on a bad road
**Scale/Scope**: one controller, three helper modules

## Constitution Check

- **I. Container-only**: PASS, no extra dependency.
- **II. Source-agnostic**: PASS. The controller sees only `LanePerceptionResult` and the picture time. The car model comes from the configuration.
- **III. Assignment contracts**: PASS. Wheel and Speed percentages, no reverse.
- **IV. Safety**: PASS. `FAILSAFE_STOP` on a bad road or bad numbers, crawl speed when unsure.
- **V. KISS**: PASS. Modules with one job each. The driver's settings are in `config/default.yaml`, including seven numbers that were constants in the code until 2026-12-25 (`straight_speed`, `corner_speed`, `line_distance`, `line_weight`, `full_speed_room`, `corner_ease`, `brake_distance`). The other constants of the planner and the car model stand at the top of their modules.
- **VI. Generalizable tuning**: PASS. Tuned with several kinds of car in both directions, checked with cars not used for tuning.
- **VII. Verified**: PASS for tests and simulation; the drive on the real car is open (`tasks.md`).

## Project Structure

### Documentation (this feature)

```text
specs/003-driving-controller/
├── spec.md, plan.md, research.md, data-model.md, quickstart.md, tasks.md
├── contracts/interfaces.md, contracts/config_and_cli.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
config/default.yaml                     # control: and car: settings
src/autonomous_rc_car/
├── driving_controller/
│   ├── __init__.py                     # exports DrivingController, real_car
│   ├── controller.py                   # safe stop, rate limits, uses the three below
│   ├── vehicle.py                      # car model, learning of weak sides and drift, prediction
│   ├── line_planner.py                 # choice of the line
│   └── speed_planner.py                # speed along the line and throttle for it
├── core_pipeline/{contracts,config}.py # perception result, command, ControlConfig
├── lane_perception/overlay.py          # Wheel/Speed corner box
├── cli.py                              # DrivingController for video, sim and car
└── web_app/session.py                  # the same for web runs
tests/
├── unit/test_controller.py             # safe stop, caution, odd input, reset
├── unit/test_line_driving.py           # car model, learning, line, speed, closed-loop laps
├── integration/test_gate2a_video.py    # 4.mp4: overlay, log.csv, smoothness, speed
└── integration/test_full_lap.py        # simulator lap with real lane detection
```

**Structure Decision**: one folder `driving_controller/`; `controller.py` is the only part the rest of the program calls, together with `real_car`.

## How one update works

1. Stop at once if the road or a number is unusable.
2. Take the time step since the last picture (1/30 s if unknown, at most 0.25 s).
3. Update the steering the car is really in, the speed estimate and the learned car model.
4. Predict the pose and turn when the new command starts to act.
5. Plan the line along the path, then aim the wheel at where the plan is going after the steering lag.
6. Take the safe speed of the plan (crawl speed in `CAUTION`), turn it into throttle, and apply the rate limits and `max_speed`.

## Complexity Tracking

> No Constitution Check violations.
