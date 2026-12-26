# Tasks: FPV Car and Track Simulator (Gate 2b)

**Spec**: [spec.md](./spec.md) | **Updated**: 2026-12-24

## Built

- [X] T001 `sim:` settings with checks in `core_pipeline/config.py` and `config/default.yaml`
- [X] T002 Track assets and camera picture for the white and pink boards in `fpv_simulator/room_scene.py`
- [X] T003 Car model fitted on recorded drives, both directions, in `fpv_simulator/room_track.py`
- [X] T004 Realism by seed: car, start, camera tilt, noise, video-link damage
- [X] T005 Laps, lap times and line exits by the owner's lap rule, in `fpv_simulator/telemetry.py` and `room_track.py`
- [X] T006 View from above, saved as `topdown.mp4` and shown live in the web app
- [X] T007 Real time: draw ahead, skip and count late pictures
- [X] T008 Source names on views and saved runs
- [X] T009 Command line: `--source sim`, `--track` (or `all`), `--seed`, `--no-realism`
- [X] T010 Tests: detector on every track, seeds, lap rule, laps, drive without `data/` and `runs/`, same settings as the real car
- [X] T011 Replay test against recording 092756 (`tests/data/replay/092756.csv`)

## Open

- [X] T012 Measure how close the simulated car stays to a real drive: 74 % of the 3 s pieces within 5 cm; the test warns below 70 %
- [X] T013 Measure the laps on `pink`: 10 of 20 starts clean, 17 of 20 in reverse
- [ ] T014 Run the laps with several seeds and record which cars fail
- [ ] T015 Measure the clock time of 60 simulated seconds on the owner's Mac (SC-002)
- [ ] T016 Compare with a new real drive the car was not fitted on
