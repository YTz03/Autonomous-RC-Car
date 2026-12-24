# Implementation Plan: Driving Controller Upgrade

**Branch**: `007-driving-controller-upgrade` | **Date**: 2026-12-22 | **Spec**: [spec.md](./spec.md)

## Summary

Every camera frame the controller predicts where the car will be when its next command acts, rolls about 1400 steering plans forward from there, and takes the plan whose wheels stay furthest inside the lines. The speed follows from that plan. A small model of the car is corrected while driving.

```text
road ahead ─┐
speed, turn ┼─> learn the car ─> predict the pose ─> choose the line ─> choose the speed ─> Wheel %, Speed %
last commands ┘   (vehicle)         (vehicle)       (line_planner)     (speed_planner)
```

Moving outside before a corner, turning in early and running out wide are not rules in the code. They come out of comparing the plans. One small extra cost asks for the outside on a straight before a corner, because the corner may be seen too late.

## Technical Context

**Language/Version**: Python 3.11, NumPy and OpenCV (both already locked, no new dependency)
**Testing**: `pytest`; closed-loop laps in `tests/unit/test_line_driving.py`
**Performance Goals**: below 40 ms per frame; measured about 8 ms, at most 35 ms
**Constraints**: source-agnostic, no track in the code, no reverse, fail-safe stop unchanged

## Constitution Check

- **I. Container-only**: PASS, no new dependency.
- **II. Source-agnostic**: PASS. The controller sees only `LanePerceptionResult`. The car model comes from the configuration.
- **III. Assignment contracts**: PASS. Wheel and Speed as before, no reverse.
- **IV. Safety**: PASS. `FAILSAFE_STOP` unchanged and extended to a non-finite road path; crawl speed when unsure.
- **V. KISS**: PASS. Three modules with one job each. The driver's settings stay in `config/default.yaml`; the constants of the planner and the car model stand at the top of their modules.
- **VI. Generalizable tuning**: PASS. Tuned with several kinds of car in both directions, checked with cars that were not used for tuning.
- **VII. Verified**: PASS, see `tasks.md`.

## Project Structure

```text
src/autonomous_rc_car/
├── driving_controller/
│   ├── vehicle.py         # NEW car model, learning of weak sides and drift, prediction
│   ├── line_planner.py    # NEW choice of the line
│   ├── speed_planner.py   # NEW speed along the line and throttle for it
│   └── controller.py      # uses them when a road path is there; otherwise the law of 003
├── core_pipeline/contracts.py      # road_width_m and turn_rate_rad_s added
├── lane_perception/road_detector.py # fills them; holds the road better in tight turns
├── cli.py, web_app/session.py      # pass real_car for the car and videos
config/default.yaml                  # steer_half_range 64 -> 127
tests/unit/test_line_driving.py       # NEW
```
