# Implementation Plan: FPV Car and Track Simulator (Gate 2b)

**Branch**: `004-fpv-simulator` | **Date**: 2026-12-13 | **Updated**: 2026-12-24 | **Spec**: [spec.md](./spec.md)

## Summary

`RoomTrackSimulator` is both the camera (`FrameSource`) and the car (`CommandSink`) of `001-core-pipeline`. It draws what the car's camera sees on the white or pink board in its room, drives the car from the same bytes as the real one, and scores the run. Road detection (`RoadDetector`, `002-lane-perception`) and the controller (`003-driving-controller`) run unchanged.

## Technical Context

**Language/Version**: Python 3.11, in the `autonomous-rc-car` Docker container
**Primary Dependencies**: NumPy, OpenCV, PyYAML (no new ones)
**Storage**: track assets in `src/autonomous_rc_car/fpv_simulator/assets/`, settings in `config/default.yaml` (`sim:`), run folders under `runs/`
**Testing**: pytest; the replay path is in `tests/data/replay/092756.csv`
**Target Platform**: Docker on the owner's Mac, CPU only
**Project Type**: Python package with a CLI and a web app
**Performance Goals**: the real camera's rate (24.8 pictures per second) while watched
**Constraints**: deterministic when not paced; the controller never sees the true position
**Scale/Scope**: two boards, two directions, one regular car

### How it works

- **Scene** (`room_scene.py`): a top view of the floor, walls and furniture as upright textured rectangles, the camera's lens, mounting and brightness, fitted on real recordings.
- **Car** (`room_track.py`): a bicycle model with the rear axle 2.8 cm behind the camera. `Wheel` and `Speed` become bytes through `map_wheel_byte` and `map_throttle_byte`; the bytes give curvature and speed by laws fitted on recording 092756. Commands act after 0.15 s (±0.05 s per seed), then steering and speed follow with a lag.
- **Realism** (`sim.realism`): the seed draws the car's steering, delay, speed, start pose and camera tilt; each picture gets brightness change, grain, JPEG compression, motion smear and small shake.
- **Score**: progress along the centre line gives laps; the outline of each wheel against the outer and inner lines gives exits.
- **Real time**: with `draw_ahead=True` (web app) the next picture is drawn on a second thread while the current one is used. `Pipeline` calls `keep_up(clock_s)` when paced; late pictures are passed over, not drawn, and counted in `skipped`.
- **View from above**: `render_topdown()` draws floor, path and car; the web app streams it and the recorder saves it as `topdown.mp4`.

## Constitution Check

- **I. Container only**: PASS.
- **II. Source-agnostic core**: PASS. Same detector and controller as the car, checked by a test.
- **III. Real-time and assignment contracts**: PARTLY. Recording and overlay are in place; real time over a whole 60 s is not yet measured.
- **V. KISS**: PASS. One simulator class, settings in YAML, track chosen in the app or CLI.
- **VI. Realistic simulation**: PARTLY. Fitted on real recordings; the replay target is not reached and a new drive is not compared.
- **VII. Verification**: PASS for what is claimed. The pink lap and the replay target are marked as expected failures in the tests.

## Project Structure

### Documentation (this feature)

```text
specs/004-fpv-simulator/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── tasks.md
├── contracts/
│   ├── interfaces.md
│   └── config_and_cli.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
config/default.yaml
src/autonomous_rc_car/
├── cli.py
├── core_pipeline/{config,pipeline,recorder}.py
├── fpv_simulator/
│   ├── __init__.py        # make_simulator
│   ├── room_scene.py      # camera picture
│   ├── room_track.py      # car, score, view from above
│   ├── telemetry.py       # VehicleState, RaceTelemetry
│   └── assets/{white,pink}/
└── web_app/               # see 006-web-app
tests/
├── unit/{test_room_track,test_replay,test_sim_checks}.py
├── integration/{test_gate2b_sim,test_full_lap}.py
└── data/replay/092756.csv
```

**Structure Decision**: Picture, car and score stay in `fpv_simulator/`; the web app only shows them.

## Complexity Tracking

No violations to justify.
