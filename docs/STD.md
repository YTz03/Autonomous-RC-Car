# Software Test Document (STD)
**Project:** The Amazing Race · **Version:** 2.0 · **Updated:** 2026-12-27 · **Assignment To-Do:** #8 (testing strategy)
**Related:** [SRS](SRS.md) (requirements) · [SDD](SDD.md) (design) · [EDD](EDD.md) (experiments)

---

## 1. Introduction

### 1.1 Purpose
This document describes how the system is tested: the automated tests that exist, what they cover, what they do not cover, and the manual tests still to be done.

### 1.2 Scope
| In scope | Out of scope |
|---|---|
| core pipeline, lane perception, driving controller, simulator, car bridge, web app; field and usability tests | the RC car firmware and hardware |

### 1.3 Testing principles
1. **Many fast unit tests**, fewer integration tests, few real-car tests.
2. **No car needed** for automated tests: a stand-in camera and local network sockets take its place.
3. **Real data:** the provided video `tests/data/videos/4.mp4` and one measured real drive are used as checks.
4. **Safety first:** stop, watchdog, lost-road stop and dry run have automated tests.
5. **Everything runs inside the Docker container.** There is no automatic server that runs the tests; run them by hand before a change is accepted.

---

## 2. Test Levels & Strategy

```mermaid
flowchart TB
    U["Unit tests (tests/unit)"] --> I["Integration tests (tests/integration)"]
    I --> F["Field tests on the real car (manual)"]
    F --> A["Acceptance: SRS AC-1 to AC-6"]
```

| Level | What | Tools | Automated |
|---|---|---|---|
| Unit | one component, including closed-loop checks in small simulations | pytest | yes |
| Integration | command line, pipeline, recording, web API, car loopback, whole simulated laps | pytest, Flask test client, local sockets | yes |
| Field (FT) | real car on the board | manual procedure | no |
| Usability (US) | a student who has never used it | observation | no |
| Acceptance (AT) | SRS §6 | all of the above | no |

---

## 3. Test Environment

### 3.1 Software
The container `autonomous-rc-car` (Python 3.11, pytest, pytest-cov, ffmpeg). Start it once with `docker compose up -d --build`.

```bash
docker compose exec app pytest                                   # everything
docker compose exec app pytest tests/unit                        # unit tests
docker compose exec app pytest tests/integration                 # integration tests
docker compose exec app pytest tests/unit/test_road_detector.py  # one file
docker compose exec app pytest -k web                            # tests whose name contains "web"
docker compose exec app pytest -rx                               # show why tests are expected to fail
docker compose exec app pytest --collect-only -q                 # list tests without running them
docker compose exec app pytest --cov=autonomous_rc_car           # coverage
```

### 3.2 Test data
| Data | Location | Use |
|---|---|---|
| Real FPV video | `tests/data/videos/4.mp4` (818 pictures, 848×478) | Gate 2a, pipeline, car loopback |
| Measured real drive | `tests/data/replay/092756.csv` | simulator replay check |
| Drawn roads and floors | made inside the tests (`tests/unit/road_drawing.py` for the road) | lane perception, lap counter |
| Hand-marked pictures and clips | `tests/data/road_marks` (floor only) | lane perception on real recordings |
| Small closed tracks | made inside the tests | driving controller |
| Stand-in camera and UDP receiver | made inside the tests | car bridge |

Tests write their runs to temporary folders, apart from short command-line cases in `test_car_loopback.py` that run with `--no-record`.

### 3.3 Hardware (field tests)
RC car, charged battery, the board, laptop, phone, camera on a tripod, tape measure, stopwatch.

---

## 4. Test Cases

265 tests are collected: 238 unit and 27 integration. A test with several parameter values counts once per value.

### 4.1 Unit tests (`tests/unit/`)
| File | Tests | What it checks |
|---|---|---|
| `test_config.py` | 34 | default settings, override files, rejection of unknown keys and bad values |
| `test_contracts.py` | 2 | commands limited to 0–100, non-numbers become a safe stop, neutral default stages |
| `test_recorder.py` | 2 | unique run folders; videos, CSV rows (also for skipped pictures) and `meta.json` |
| `test_overlay.py` | 2 | yellow center line (dashed while remembered), red edge lines, Wheel/Speed box, debug text, input not changed |
| `test_paint.py` | 9 | dashes and solid lines told apart; light paint; floor seams and the edge of the board refused |
| `test_road_detector.py` | 30 | straights, 90° corners and an S-bend; start line, letters and a second road; road width and confidence; speckled floor is no road; light dashes; forward motion |
| `test_road_steadying.py` | 7 | memory and its limits, solid lines holding the road, leaving the board, no jumps |
| `test_road_tilt.py` | 5 | the road is found at other camera tilts |
| `test_lap_counter.py` | 11 | start view and start line counting on made-up pictures, no double or false laps |
| `test_controller.py` | 5 | safe stop, caution, unusable path, smooth steering, odd time steps, reset |
| `test_line_driving.py` | 28 | car model, learning a weak side, line before a corner, speed planning and adaptation, laps inside the lines on a small closed track |
| `test_room_track.py` | 21 | detector finds the road at the start of all four tracks; seed and tilt; no trim in the simulator; lap and exit rules; late pictures |
| `test_replay.py` | 1 | simulated car against a measured real drive |
| `test_sim_checks.py` | 2 | simulator works without recordings; simulator and car get the same perception and controller settings |
| `test_car_bridge.py` | 10 | packet bytes and checksum, heartbeat, watchdog, stop burst, no driving command after a stop (50 stops at different moments), dry run, camera newest picture and timeout, car videos keep real time with uneven and missing pictures, connection check, manual driving |
| `test_rtsp.py` | 8 | the low-delay camera receiver against a stand-in camera (H264 and H265); stream measurement |
| `test_web_app.py` | 8 | video stream, settings save and reset, run list and unsafe paths, mode lock, E-STOP, also when an old run ends late, manual auto-stop, lap count |
| `test_training_benchmark.py` | 53 | safer before faster (clean laps, then finished laps, then lap time); a lap off the road is not clean; a failed drive counts as not finished; a killed drive process is replaced; same result alone and beside another; search stays inside the limits and only goes where no clean laps are lost against the start; a setting without a finished lap does not break the fits; made-up worlds where speed is free or costs clean laps; settings made worse on purpose are improved; stop and continue; 2.5 hours give five rounds; too little time starts nothing; no exam when nothing is confirmed; the fastest allowed settings go to the exam; exam starts never overlap; changed code refused; the recommendation rule and its limits; settings good only on practice starts are not recommended; accept and undo keep the rest of the file |

### 4.2 Integration tests (`tests/integration/`)
| File | Tests | What it checks |
|---|---|---|
| `test_pipeline_video.py` | 4 | 818 pictures give 818 frames in both videos and 818 CSV rows; real-time pacing; replaceable stages; clamping, time limit, stop request and clean-up after an error |
| `test_gate2a_video.py` | 3 | on `4.mp4`: road trusted in at least 90 % of the driving pictures, steady line and commands, 30 pictures per second or more; speed cap override; debug flag saved |
| `test_cli.py` | 2 | time limit from an override file, `--no-record`, missing video or bad values leave no run folder |
| `test_gate2b_sim.py` | 1 | two equal simulator runs give the same `log.csv`; unknown track rejected |
| `test_marked_pictures.py` | 6 | the middle is on the hand-marked dashes (white and pink boards) and never changes sides in four recorded clips |
| `test_full_lap.py` | 3 | the real car's detector and controller drive a whole simulated lap on `white`, `white_reverse` and `pink_reverse` (45 s limit, at most 1 exit) |
| `test_car_loopback.py` | 4 | camera to UDP packets and recording on this computer; car recordings as long as the drive, autonomous and manual; dry run sends nothing; `--manual`, `--stream-url`, `--check` |
| `test_web_api.py` | 3 | web pages and API: start, streams, mode lock, E-STOP, manual input, settings, run downloads |
| `test_training_trial.py` | 1 | a tiny training is stopped and continued |

### 4.3 Known limits
No test is expected to fail. Two results are measured and reported, but are not goals:

* **Laps on `pink`:** about half are clean (10 of 20 starts), so a single lap says nothing and there is no test for it. White, white in reverse and pink in reverse are tested.
* **Simulated against real car:** 74 % of the 3 s pieces end within 5 cm. `test_replay.py` fails below 70 %, as an alarm. The car model was fitted on this same drive.

Tests in `test_rtsp.py` that need to encode video are skipped if ffmpeg cannot do it.

### 4.4 What has no automated test
| Area | Note |
|---|---|
| Driving the real car | camera, steering range, throttle, stop on the floor |
| Lap counting on a real lap | only made-up pictures are used |
| Video speed with the real camera | tested with a stand-in camera; a filmed stopwatch is still to do |
| Phone use | the page is tested through the API, not in a phone browser |
| Page behaviour in a browser (touch pads, keys, focus loss) | only the server side is tested |
| Speed per picture (NFR-1) | measured by hand, see SRS |
| Center-line error (NFR-6) | the marked pictures only check that the middle is on the dashes |
| Training and benchmarking (FR-9) | Unit tests in `tests/unit/test_training_benchmark.py`, and one short training in `tests/integration/test_training_trial.py`. A full-length training with its exam is not tested automatically |
| Windows and Linux | no recorded run |

### 4.5 Manual and field tests (real car)
Lift the wheels or keep a hand near the car for the first try of each test. Begin with `--check`, then `--dry-run`.

| ID | Title | Procedure → Expected | Result |
|---|---|---|---|
| FT-01 | E-STOP | Car driving, press E-STOP on the phone → wheels stop within 0.2 s (slow-motion video) | works, also during a drive, owner's check (2026-12-27); 0.2 s not measured |
| FT-02 | Trim | 1 m straight with wheel 50 → drift of 3 cm or less | not done yet (`car.steer_trim` is set to -21 for the car in use; drift not recorded) |
| FT-03 | Full steering range | Manual mode, full left and full right → both work, nothing jams | works, owner's check (2026-12-26) |
| FT-04 | Lost road and lost stream | Cover the camera, then switch off the car's Wi-Fi → car stops | not done yet |
| FT-05 | One lap | Autonomous run with recording → lap under 60 s, no exit | passed once: about 39 s, no exit (2026-12-23, program of that day); to be repeated with today's version |
| FT-06 | Repeatability | 5 runs → at least 4 pass (NFR-4) | not done yet |
| FT-07 | Lap counting | Drive 3 laps → the app shows 3 | not done yet |
| FT-08 | Latency | Measure picture to car reaction → see NFR-3 | not done yet |
| FT-09 | Camera connection from Docker on macOS | `--source car --check` → `RTSP/1.0 200 OK` | done (recorded in `specs/005-car-bridge/spec.md`) |
| US-01 | Fresh install | A non-CS student with only the README → app running within 15 min | not done yet |
| US-02 | Phone | Open the app on a real phone, start a run with at most 2 taps, use E-STOP and the touch pads | not done yet |

### 4.6 Acceptance tests
| ID | SRS criterion | Covered by | Result |
|---|---|---|---|
| AT-01 | AC-1 Gate 2a | `test_gate2a_video.py` + live demo | automated part passes; demo not recorded |
| AT-02 | AC-2 Gate 2b | `test_full_lap.py`, `test_gate2b_sim.py` + live demo | laps driven on the white board; live demo open |
| AT-03 | AC-3 Pass race | FT-05, FT-06 | one clean lap recorded (program of 2026-12-23); FT-06 not done yet |
| AT-04 | AC-4 Recordings | `test_pipeline_video.py` + check of every race folder | done for the clean real lap; its `overlay.mp4` was made afterwards |
| AT-05 | AC-5 Usability | US-01 | not done yet |
| AT-06 | AC-6 Documents | review of `docs/` | not done yet |

---

## 5. Requirements Traceability Matrix

Files are in `tests/unit/` or `tests/integration/`; the names are unique.

| Requirement | Tests |
|---|---|
| FR-1.1 | `test_pipeline_video.py` |
| FR-1.2 | `test_gate2b_sim.py`, `test_full_lap.py` |
| FR-1.3 | `test_car_bridge.py`, `test_rtsp.py`, `test_car_loopback.py` |
| FR-1.4 | `test_pipeline_video.py`, `test_sim_checks.py` |
| FR-1.5 | `test_car_bridge.py`, `test_room_track.py` |
| FR-2.1 – 2.3 | `test_road_detector.py`, `test_road_steadying.py`, `test_marked_pictures.py`, `test_gate2a_video.py` |
| FR-2.4 | `test_road_steadying.py` (solid lines only) |
| FR-2.5 | `test_road_steadying.py`, `test_road_detector.py` |
| FR-2.6 | `test_config.py` |
| FR-2.7 | `test_paint.py`, `test_road_detector.py` |
| FR-2.8 | `test_overlay.py`, `test_gate2a_video.py` |
| FR-2.9 | `test_lap_counter.py`, `test_web_app.py` |
| FR-3.1, 3.2 | `test_controller.py`, `test_contracts.py`, `test_gate2a_video.py` |
| FR-3.3, 3.7, 3.9, 3.10 | `test_line_driving.py`, `test_full_lap.py` |
| FR-3.4 | `test_controller.py`, `test_line_driving.py` |
| FR-3.5 | `test_controller.py` |
| FR-3.6 | `test_sim_checks.py` |
| FR-3.8 | `test_gate2a_video.py`, `test_config.py` |
| FR-4.1, 4.2 | `test_overlay.py`, `test_gate2a_video.py` |
| FR-4.3, 4.4 | `test_web_api.py`, `test_web_app.py` |
| FR-4.5 | no test checks the source label |
| FR-5.1 – 5.3 | `test_recorder.py`, `test_pipeline_video.py` |
| FR-5.4, 5.5 | `test_recorder.py`, `test_gate2a_video.py` |
| FR-5.7 | no test checks `topdown.mp4` |
| FR-6.1, 6.2, 6.4, 6.9 | `test_room_track.py` |
| FR-6.3 | `test_replay.py` |
| FR-6.5, 6.6 | `test_room_track.py` |
| FR-6.7 | none (not built) |
| FR-6.8 | no speed test; simulator tests run unpaced |
| FR-7.1, 7.3, 7.4 | `test_car_bridge.py`, `test_car_loopback.py` |
| FR-7.2 | `test_car_bridge.py`, `test_web_app.py`, `test_web_api.py` |
| FR-7.5 – 7.7 | `test_car_bridge.py`, `test_car_loopback.py`, `test_rtsp.py`, `test_web_app.py` |
| FR-8.1 – 8.7 | `test_web_app.py`, `test_web_api.py` (FR-8.1 also US-02) |
| FR-9.1, FR-9.2 | `test_training_benchmark.py`, `test_training_trial.py` |
| FR-9.3 | none (planned) |
| NFR-1 | none (measured by hand) |
| NFR-2 | `test_pipeline_video.py`, `test_gate2a_video.py`, `test_car_loopback.py` |
| NFR-3, NFR-4 | FT-08, FT-05, FT-06 |
| NFR-5 | `test_gate2a_video.py` |
| NFR-6 | `test_marked_pictures.py` (partly) |
| NFR-7 | `test_controller.py`, `test_car_bridge.py`, `test_web_app.py`; FT-01, FT-04 |
| NFR-8, NFR-9 | US-01, US-02 |
| NFR-10 | none |
| NFR-11 | coverage command in §3.1 (not measured yet) |
| NFR-12 | `test_gate2b_sim.py`, `test_room_track.py` |
| NFR-13 | `test_replay.py` |

---

## 6. Entry / Exit Criteria
| Milestone | Entry | Exit (pass) |
|---|---|---|
| A change is accepted | code and tests written | full suite passes |
| Gate 2a | pipeline, perception, overlay | `test_gate2a_video.py` passes; live demo |
| Gate 2b | simulator | `test_full_lap.py` passes; live demo |
| First autonomous drive | `--check` and dry run work | FT-01 to FT-04 pass |
| Race day | settings fixed | full suite passes, FT-05 and FT-06 pass |
| Submission | — | all AT pass; test report attached |

## 7. Defect Management
| Severity | Definition | Example | Rule |
|---|---|---|---|
| S1 Critical | Safety issue or race impossible | E-STOP not working, car does not stop on lane loss | Fix at once; no field tests until fixed |
| S2 Major | Requirement not met | CSV row count mismatch, processing too slow | Fix before the next milestone |
| S3 Minor | Lower quality | overlay flicker, layout issue | Fix if time allows |

Each fix adds a regression test.

## 8. Test Report
| Field | Value |
|---|---|
| Date of last full run | 2026-12-27, in Docker |
| Result | all 265 tests passed |
| Coverage | not measured |
| Field results (FT-01 to FT-08) | FT-01 and FT-03 work (owner's check); FT-05 passed once, with the program of 2026-12-23; FT-09 done; the others not done |
| Known open problems | the known limits of §4.3; full real lap with today's version still to be driven; see [SRS](SRS.md) §8 |
