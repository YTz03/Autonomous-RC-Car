# Software Requirements Specification (SRS)
**Project:** The Amazing Race — Real-time Autonomous Control of an FPV RC Car
**Version:** 2.0 · **Updated:** 2026-12-28 · **Standard:** adapted from IEEE 830 / ISO/IEC/IEEE 29148

---

## 1. Introduction

### 1.1 Purpose
This document states what the system must do and how far it does it today. It is the reference for design ([SDD](SDD.md)), testing ([STD](STD.md)) and evaluation ([EDD](EDD.md)). The detailed specification of each part is in `specs/001` to `specs/007`.

### 1.2 Intended audience
Development team, course staff (lecturer/TAs), and future students who reuse the repository.

### 1.3 Product scope
The system reads FPV pictures from one of three sources (a **recorded video**, a **simulator**, or the **live RC-car camera**), finds the road, and computes **Wheel %** and **Speed %** commands in real time. It draws the result on the video, records runs, offers a web app for phone and desktop, and can drive the car by hand.

**Primary objective:** maximize the number of laps completed in 60 s without leaving the lane.
**Minimum objective (pass):** one full lap in < 60 s without leaving the lane.

On the real car, 4 laps in 60 s without leaving the lane were recorded in two drives of the class demo on 2026-12-27 ([RESULTS](RESULTS.md#6-b-3-real-car-laps)).

### 1.4 Definitions
See the glossary in [docs/README.md](README.md#glossary). Key conventions:
* **Wheel %** in [0, 100]: 0 = full left, 50 = straight, 100 = full right.
* **Speed %** in [0, 100]: 0 = stop, 100 = maximum forward speed. No reverse when the car drives itself.
* **Lane:** the road between the two solid lines (see A-5).
* **Lane exit (simulator):** a whole wheel is past a solid line.

**Status values** used below:

| Status | Meaning |
|---|---|
| Done | Built and working |
| Built | Built and covered by automated tests |

### 1.5 References
1. Ex4 assignment: "The Amazing Race: Real-time Autonomous Control of RC cars", Ariel University.
2. Provided FPV video and the course "starting point" code for RC-car control (`naomital/my-car-control`).
3. IEEE Std 830-1998, ISO/IEC/IEEE 29148:2018.

---

## 2. Overall Description

### 2.1 Product perspective
```mermaid
flowchart LR
    subgraph Sources
      V["Recorded FPV video"]
      S["Simulator"]
      C["RC car FPV camera (RTSP)"]
    end
    V --> P["Lane perception"]
    S --> P
    C --> P
    P --> K["Driving controller<br/>(Wheel %, Speed %)"]
    K --> A{"Command receiver"}
    A -->|video| N["None (display only)"]
    A -->|sim| S
    A -->|car, UDP| R["RC car"]
    P --> O["Overlay + recorder"]
    K --> O
    U["Web app (phone or desktop)"] <--> K
    O --> U
    U -->|manual mode| R
```

### 2.2 Product functions (summary)
1. Read pictures from a video, the simulator or the car camera.
2. Find the road and its center line.
3. Plan a line and compute steering (Wheel %) and throttle (Speed %).
4. Draw the overlay (yellow center line, red edge lines, Wheel/Speed box).
5. Record the original video, the overlay video, a command CSV and run information.
6. Simulate the car's camera and motion on the two real boards.
7. Send commands to the car safely (stop, watchdog, dry run).
8. Provide a web app, including manual driving.

Automatic tuning and benchmarking (FR-9) run in the simulator, separately from driving.

### 2.3 User classes
| User | Description | Main needs |
|---|---|---|
| **Student operator** (non-CS) | Runs races and demos | One command to start, phone UI, big Start and E-STOP buttons |
| **Developer** (team) | Modifies algorithms | Separate components, config file, debug text, tests |
| **Course staff** (TA/lecturer) | Evaluates | Recorded evidence (videos, CSV), live demo, documents |

### 2.4 Operating environment
* A laptop with Docker (Docker Desktop on Windows or macOS). The program runs in the project's container with Python 3.11; no GPU is needed.
* On macOS, Docker needs the *Local Network* permission to reach the car.
* A phone with a modern browser on the same Wi-Fi network as the laptop.
* The course's mini RC car with its Wi-Fi FPV camera, and a printed or home-made track.

### 2.5 Design & implementation constraints
| ID | Constraint | Today |
|---|---|---|
| CON-1 | **KISS**: usable by a typical (non-CS) student; few dependencies (Python, OpenCV, NumPy, SciPy, Matplotlib, Flask, PyYAML). | Kept |
| CON-2 | **No human in the loop** during a race: after Start, all control is computed by the program. | Kept: the web app refuses manual input and setting changes during an autonomous run |
| CON-3 | Real-time operation on a standard laptop CPU. | Kept (see NFR-1) |
| CON-4 | The car protocol is defined by the course "starting point" code and may not be modified. | Kept |
| CON-5 | The final track may differ from the practice track: no hard-coded track geometry in the driving logic. | Kept: no road widths, corner sizes or board colors are built in (limits on dash size and spacing are). |
| CON-6 | No reverse commands in autonomous driving. | Kept. Manual mode can reverse |

### 2.6 Assumptions & dependencies
| ID | Assumption |
|---|---|
| A-1 | The track is flat, with dark lines (solid edge, dashed center, solid edge) on a lighter floor. Light lines on a dark floor are read too. |
| A-2 | The FPV video reaches the laptop with little delay. |
| A-3 | The car accepts steering and throttle commands at 20 Hz. |
| A-4 | Indoor lighting is roughly constant during a race. |
| A-5 | "Stay in the lane" means the wheels stay within the two solid lines. |
| A-6 | Photos of the real boards and their room are available to build the simulator. |

---

## 3. Functional Requirements

Priority: **M** = Must (needed to pass), **S** = Should (needed to compete well), **C** = Could (nice to have).

### FR-1 Frame acquisition
| ID | Requirement | Pri | Status |
|---|---|---|---|
| FR-1.1 | Read recorded FPV videos (MP4/AVI/MOV) picture by picture, with times at their native frame rate; real-time pacing on request. | M | Done |
| FR-1.2 | Receive rendered FPV pictures from the simulator. | M | Done |
| FR-1.3 | Receive the live RTSP video of the RC car camera. | M | Done |
| FR-1.4 | All sources share one interface that delivers `(image, frame_index, timestamp_s)`. | M | Done |
| FR-1.5 | For live sources, always process the newest picture and drop old ones. | S | Done |

### FR-2 Lane perception
| ID | Requirement | Pri | Status |
|---|---|---|---|
| FR-2.1 | Detect the lane boundaries in each picture. | M | Done: on the provided video, on hand-marked pictures of the boards and in the real drives |
| FR-2.2 | Compute the lane center line as a curve in image coordinates and in meters on the floor. | M | Done |
| FR-2.3 | Output per picture: valid flag, confidence in [0, 1], offset, heading, curvature, the road ahead in meters and the road width. | M | Done |
| FR-2.4 | If only one boundary is visible, still estimate the center line using the known road width. | M | Done: the middle is kept beside a solid line at its known distance, for at most 8 s without dashes |
| FR-2.5 | If the lines are out of view, keep the road for a limited distance and time, then report `valid = false` with confidence 0. | M | Done |
| FR-2.6 | Detection settings can be changed without code changes. | M | Done: road width, contrast and debug text are settings |
| FR-2.7 | Handle the marking types of the track: solid edge lines and a dashed center line. | S | Done: dark lines on a light floor, and light lines on a dark floor |
| FR-2.8 | Offer a debug view. | C | Done: `--debug-overlay` adds a text line (state, confidence, offset, curvature) |
| FR-2.9 | Count the real car's laps from the camera picture (start line or finish strip, otherwise the start view). | S | Built in the web app, with automated tests (`test_lap_counter.py`) |

### FR-3 Control
| ID | Requirement | Pri | Status |
|---|---|---|---|
| FR-3.1 | Compute a Wheel command in [0, 100] % (50 = straight). | M | Done |
| FR-3.2 | Compute a Speed command in [0, 100] % with no reverse. | M | Done |
| FR-3.3 | Speed decreases with the tightness of the planned line, little room beside the wheels and low confidence, and the car slows down before a corner. | S | Done |
| FR-3.4 | Stop at once (straight wheels, Speed 0) when the road is invalid, the path is missing, a value is not a number or confidence is below `control.min_confidence`; crawl below `control.caution_confidence`. | M | Done |
| FR-3.5 | Limit how fast steering and throttle change. | S | Done |
| FR-3.6 | The same controller code and settings are used for video, simulator and real car. | M | Done |
| FR-3.7 | Compensate for the delay from picture to steering. | S | Done: it plans from where the car will be |
| FR-3.8 | The maximum speed can be changed without code changes. | S | Done: set in the web app or the config file before a run |
| FR-3.9 | Choose a line over the road ahead that keeps all four wheels between the solid lines. | M | Done: 4 laps without leaving the lane on the real car, twice (see AC-3); 38 of 40 starts on a board, in both directions, in the simulator |
| FR-3.10 | Start every run from a regular car and learn weak sides, drift and speed while driving. | S | Done: tested in simulation, and in use in the demo drives |

### FR-4 Overlay & display
| ID | Requirement | Pri | Status |
|---|---|---|---|
| FR-4.1 | Draw the computed lane center line in **yellow** (and the edge lines in red) on a copy of the picture. | M | Done |
| FR-4.2 | Print the current commands on the picture as `Wheel: XX%` / `Speed: YY%`. | M | Done |
| FR-4.3 | Show the overlay live. | M | Done: in the web app (there is no desktop window) |
| FR-4.4 | Show status information: FPS, confidence, lap count and race timer. | S | Done: in the web app, beside the video |
| FR-4.5 | Every view names its source: `SIMULATOR`, `REAL CAR` or `RECORDING`. | S | Done |

### FR-5 Recording
| ID | Requirement | Pri | Status |
|---|---|---|---|
| FR-5.1 | Each recorded run saves the **original** video (`raw.mp4`), with nothing drawn on it. | M | Done |
| FR-5.2 | Each recorded run saves the **overlay** video (`overlay.mp4`). | M | Done |
| FR-5.3 | Each recorded run saves `log.csv` with columns `time,frame,wheel,speed`, **one row per video picture**, at the video frame rate. | M | Done; tested with a stand-in camera; the real drives of 2026-12-27 have one row per picture of `raw.mp4` |
| FR-5.4 | Each run saves `meta.json` with the settings, source, date and summary. | S | Done |
| FR-5.5 | Each run gets its own folder under `runs/` and never overwrites another. | S | Done |
| FR-5.7 | Simulator runs also save `topdown.mp4`, a view from above. | S | Done |

Recording can be switched off (`run.record`, `--no-record`).

### FR-6 Simulator
| ID | Requirement | Pri | Status |
|---|---|---|---|
| FR-6.1 | Render FPV pictures of the two real boards in their room, from the car's current position. | M | Done |
| FR-6.2 | The camera resembles the real FPV camera, and can be adjusted. | M | Done: fitted on recordings; picture size and tilt spread are settings |
| FR-6.3 | Vehicle motion follows the delay and turning limits of the real car. | M | Done: fitted on recordings of the car and compared with a real drive (NFR-13) |
| FR-6.4 | Accept the same Wheel/Speed commands, turned into the same bytes, as the real car. | M | Done |
| FR-6.5 | Detect lane exits (a whole wheel past a solid line). | M | Done |
| FR-6.6 | Count laps, measure lap times and support a 60 s run. | M | Done |
| FR-6.8 | Run without pacing to the clock, faster than real time. | S | Done: command-line runs are not paced |
| FR-6.9 | Vary the car and camera between runs (seed) and add noise and video-link damage; can be switched off. | S | Done |

### FR-7 Real-car interface
| ID | Requirement | Pri | Status |
|---|---|---|---|
| FR-7.1 | Send Wheel/Speed commands to the car at 20 Hz or more. | M | Done |
| FR-7.2 | Provide an emergency stop that sets Speed = 0 within one control cycle. | M | Done: the stop is sent at once (under 0.2 s in a test with a stand-in for the car) and ends the run; no driving command follows until driving is started again. Works on the real car, also during a drive (owner's check, 2026-12-27) |
| FR-7.3 | Stop the car if no new command arrives within `car.watchdog_timeout_s` (0.3 s) or the video stream is silent for `car.stream_timeout_s` (1.5 s). | M | Done |
| FR-7.4 | The mapping from Wheel/Speed % to the car's bytes (trim, dead-band, limits) is configurable. | M | Done |
| FR-7.5 | Manual driving from the terminal and the web app, stopping when the keys are released or input stops. | S | Done |
| FR-7.6 | A dry run reads the camera and records, but sends nothing to the car. | S | Done |
| FR-7.7 | Check the connection to the car (`--check`, `--check-streams`). | S | Done |

### FR-8 Web application
| ID | Requirement | Pri | Status |
|---|---|---|---|
| FR-8.1 | Serve a web page usable on a phone browser on the same network. | M | Done: built for phone and desktop; works on a real phone (owner's check, 2026-12-28) |
| FR-8.2 | Let the user select the source (simulator, recording, real car) and track, set an optional time limit, and Start/Stop a run. | M | Done |
| FR-8.3 | Show the live overlay stream, and for the simulator the map from above. | S | Done |
| FR-8.4 | Show a large, always-visible **E-STOP** button. | M | Done |
| FR-8.5 | Offer settings (maximum speed for autonomous and manual driving, steering trim, debug overlay, recording) that apply for the session, with save to `config/default.yaml` and reset. | S | Done |
| FR-8.6 | Display FPS, Wheel, Speed, confidence, timer, laps and exits. | S | Done |
| FR-8.7 | List recorded runs and allow downloading their files. | C | Done |

### FR-9 Training, benchmark & tools
The earlier training was removed on 2026-12-24. The new one is built as feature 007 ([spec](../specs/007-training-benchmark/spec.md)). A short trial and one 8-hour training ran on 2026-12-25; the scoring was changed on 2026-12-26, and a 2.5-hour training with it ran on 2026-12-27.

| ID | Requirement | Pri | Status |
|---|---|---|---|
| FR-9.1 | A tool tunes controller settings automatically in the simulator (training). | S | Built (`train`, see [EDD §6](EDD.md#6-training-mechanism)). A short trial ran on 2026-12-25 (6.5 min). The 8-hour training of 2026-12-25 recommended keeping the old settings. Its scoring was changed on 2026-12-26: the search learns from all drives together, and settings at least 3 s faster may lose up to 2 clean laps. The 2.5-hour training of 2026-12-27 found faster settings. The ones two thirds of the way towards the fastest are in use, after a separate exam on `white`, `white_reverse` and `pink_reverse` (58 against 56 of 60 clean laps, about 7 s faster per lap); the class demo was driven with them |
| FR-9.2 | A tool benchmarks closed-loop performance in the simulator (laps, exits, offset statistics). | M | Done, as `measure`: per track and in total, finished laps, clean laps, lap times, exits and distance from the middle. |

---

## 4. Non-Functional Requirements

| ID | Category | Requirement | Measure | Status |
|---|---|---|---|---|
| NFR-1 | Performance | Perception + control time per picture | 20 ms mean or less, 33 ms p95 or less on a laptop CPU | Done: 15 ms mean, 16 ms p95 on `4.mp4` (848×478, Docker on a Mac, 2026-12-25); no automated test of this limit |
| NFR-2 | Performance | Processing rate | At least the source frame rate | Done: a test requires 30 pictures per second or more on `4.mp4` with recording |
| NFR-4 | Reliability | Pass criterion on the class track | 1 lap < 60 s, 0 exits | Done: 4 laps in a 60 s drive without leaving the lane, twice (class demo, 2026-12-27) |
| NFR-5 | Robustness | Detection rate on provided videos | At least 95 % of driving pictures with confidence 0.5 or more | Done: a road in all of the first 675 pictures of `4.mp4` (2026-12-25; the test requires 90 % at 0.4) |
| NFR-6 | Accuracy | Center line on hand-marked real pictures | On the dashes in at least 95 % of the pictures | Done: 100 % on the marked pictures of both boards |
| NFR-7 | Safety | Speed cap, E-STOP, watchdog, stop on lost lane | Automated tests (see [STD](STD.md)) | Done: all four have automated tests; E-STOP and the stop on a covered camera or lost Wi-Fi also work on the real car (owner's check) |
| NFR-9 | Usability | Steps to start a run | 1 command (`./drive.sh --web`) and at most 2 taps | Done |
| NFR-10 | Portability | Supported systems | Docker; Python 3.11 or later | Done: used in Docker on macOS |
| NFR-11 | Maintainability | Separate components, settings in one YAML file | Unit-test coverage of at least 70 % for `lane_perception/`, `driving_controller/`, `fpv_simulator/` | Done: at least 94 % in every file of these folders, 87 % in all (unit tests, 2026-12-28) |
| NFR-12 | Reproducibility | A run can be reproduced from its `meta.json` | Settings and seed stored | Done: unpaced simulator runs repeat exactly |
| NFR-13 | Sim fidelity | The simulator resembles the real video and car | Measured by replaying a real drive; the assignment gives no number | Measured: within 5 cm after 3 s in 74 % of the pieces of one recording, median error 3.0 cm; visual similarity is judged by eye only |

---

## 5. External Interface Requirements

### 5.1 User interfaces
* **Web page** (FR-8), port 8000: a video view (with the map for the simulator), telemetry, E-STOP, and four tabs: Autonomous, Manual, Tuning, Runs.
    * Manual mode keys: `W` forward, `S` reverse, `A`/`D` steer, `Space` E-STOP; on phones, touch pads.
* **Command line**: `python -m autonomous_rc_car` with `--source video|sim|car`, `--video`, `--track`, `--seed`, `--no-realism`, `--no-prompt`, `--config`, `--max-duration`, `--realtime`, `--no-record`, `--runs-dir`, `--debug-overlay`, `--web`, `--host`, `--port`, and for the car `--dry-run`, `--manual`, `--no-camera`, `--stream-url`, `--check`, `--check-streams`. `./drive.sh` runs it inside the container.
* **Terminal manual mode** (`--manual`): `W`, `S`, `A`, `D`, `C` center, `+`/`-` speed cap, `[`/`]` trim, `Space` E-STOP (also ends manual mode), `Q` quit.

### 5.2 Hardware interfaces
* Camera: RTSP over the car's Wi-Fi, `rtsp://172.16.11.1/live/ch00_1` (TCP port 554).
* Commands: UDP to `172.16.11.1:23458`, 16-byte packets; byte 9 steering, byte 10 throttle, byte 14 XOR checksum of bytes 9 to 11.

### 5.3 Software interfaces
| Interface | Format |
|---|---|
| Configuration | `config/default.yaml`, sections `run`, `perception`, `control`, `sim`, `car` (+ optional `--config` override file) |
| Simulator tracks | `white`, `white_reverse`, `pink`, `pink_reverse` |
| Run folder | `raw.mp4`, `overlay.mp4`, `log.csv`, `meta.json`, and `topdown.mp4` for the simulator |
| Web API | HTTP/JSON, server-sent events (`/api/events`) and MJPEG streams (`/api/video.mjpg`, `/api/map.mjpg`); see [SDD](SDD.md) |

### 5.4 Data requirements — CSV log
| Column | Type | Unit | Description |
|---|---|---|---|
| `time` | float | s | Time of the picture from the source's start |
| `frame` | int | – | 0-based picture number |
| `wheel` | float | % | Commanded steering, 0–100, 50 = straight |
| `speed` | float | % | Commanded throttle, 0–100 |

---

## 6. Acceptance Criteria

| ID | Criterion | Evidence | State |
|---|---|---|---|
| AC-1 | **Gate 2a**: on a provided FPV video, the system shows in real time a yellow center line and Wheel/Speed values. | Live demo + `overlay.mp4` + `log.csv` | Works on `tests/data/videos/4.mp4` |
| AC-2 | **Gate 2b**: the same controller drives the simulated car for at least 1 lap without exit; simulator pictures resemble the real video. | Live demo + simulator run folder | Laps without exit driven on a board in both directions, 38 of 40 starts with the settings in use ([RESULTS](RESULTS.md)) |
| AC-3 | **Pass**: the real car completes 1 lap in < 60 s without leaving the lane, on its own. | Race recording (raw, overlay, CSV) + external video | Reached: 4 laps in a 60 s drive without leaving the lane, twice (class demo, 2026-12-27, [RESULTS](RESULTS.md#6-b-3-real-car-laps)); the second drive was also filmed from above |
| AC-4 | All races are recorded with original video, overlay video and CSV. | [docs/demo](demo/) | Done: `raw.mp4`, `overlay.mp4` and `log.csv` recorded for both demo drives; the first drive is in the repository |
| AC-6 | All deliverable documents exist in the repository. | `docs/` | Present |

---

## 7. Traceability to the Assignment

| Assignment item | Requirements | State |
|---|---|---|
| Guideline 1 – full lap < 1 min, stay in lane | FR-2, FR-3, FR-7, NFR-4, AC-3 | Reached: 4 laps in 60 s, best lap about 12 s (see AC-3) |
| Guideline 2a – real-time middle line in yellow + controls | FR-1.1, FR-2, FR-3, FR-4, AC-1 | Done |
| Guideline 2b – FPV simulation close to the real video | FR-6, NFR-13, AC-2 | Built from photos of our boards and compared with a real drive (see NFR-13); clean laps driven |
| Guideline 3 – maximize laps | FR-3.3, FR-3.7, FR-3.9, FR-9.1 | Done: the controller plans line and speed for fast laps, a training tool tunes them, and the real car drove 4 laps in 60 s |
| Guideline 4 – no human in the loop | CON-2, FR-3.6, FR-7 | Done |
| Guideline 5 – KISS & fun | CON-1, FR-8, NFR-9 | Done: one command to start, a web app with large buttons |
| Requirement 2 – simple smartphone web app | FR-8 | Done; works on a real phone (owner's check) |
| To-Do 1 – repository, problem and scope | [README](../README.md) | Done |
| To-Do 2 – SRS | this document | Done |
| To-Do 3 – review of simulators | [SIM_REVIEW](SIM_REVIEW.md) | Done |
| To-Do 4 – optimal simulation | FR-6, [SIM_REVIEW](SIM_REVIEW.md) | Done |
| To-Do 5 – control loop in simulation | FR-3, FR-6, AC-2 | Done |
| To-Do 6 – overlay on real video | FR-4, AC-1 | Done |
| To-Do 7 – training & benchmark | FR-9, [EDD](EDD.md) | Built: training, an 8-hour and a 2.5-hour run, benchmarks in the simulator and on real video ([RESULTS](RESULTS.md)) |
| To-Do 8 – testing strategy | [STD](STD.md) | Done |
| To-Do 9 – record original, overlay, CSV | FR-5 | Done |
| To-Do 10 – live demo in class | AC-3, [RESULTS](RESULTS.md#7-class-demo) | Done (2026-12-27) |
| To-Do 11 – conclusions | [RESULTS](RESULTS.md#8-conclusions) | Done |
