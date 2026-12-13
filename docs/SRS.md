# Software Requirements Specification (SRS)
**Project:** The Amazing Race — Real-time Autonomous Control of an FPV RC Car
**Version:** 1.0 · **Status:** Draft for review · **Standard:** adapted from IEEE 830 / ISO/IEC/IEEE 29148

| Version | Date | Author | Change |
|---|---|---|---|
| 1.0 | 2026-12-13 | Team | Initial version |

---

## 1. Introduction

### 1.1 Purpose
This document specifies the requirements of a software framework that autonomously drives a mini RC car around a printed track using only the video of the car's on-board FPV camera. It is the reference for design ([SDD](SDD.md)), testing ([STD](STD.md)) and evaluation ([EDD](EDD.md)).

### 1.2 Intended audience
Development team, course staff (lecturer/TAs), and future students who reuse the repository.

### 1.3 Product scope
The product ("the System") receives FPV frames from one of three sources — a **recorded video**, a **simulator**, or the **live RC-car camera** — detects the lane, computes the lane center line, and outputs **Wheel %** and **Speed %** commands in real time. It overlays the results on the video, records all runs, offers a smartphone web interface, and includes a simulator plus tools for tuning, benchmarking and testing.

**Primary objective:** maximize the number of laps completed in 60 s without leaving the lane.
**Minimum objective (pass):** one full lap in < 60 s without leaving the lane.

### 1.4 Definitions
See the glossary in [docs/README.md](README.md#glossary). Key conventions:
* **Wheel %** ∈ [0, 100]: 0 = full left, 50 = straight, 100 = full right.
* **Speed %** ∈ [0, 100]: 0 = stop, 100 = maximum forward speed. No reverse.
* **Lane:** the drivable region the car must stay in. Default: the full road between the two solid outer boundary lines; configurable to a single lane (between a boundary and the dashed center marking) — *to be confirmed with course staff* (see A-5).

### 1.5 References
1. Ex4 assignment: "The Amazing Race: Real-time Autonomous Control of RC cars", Ariel University.
2. Provided FPV videos (course folder) and the course "starting point" code for RC-car control.
3. IEEE Std 830-1998, ISO/IEC/IEEE 29148:2018.

---

## 2. Overall Description

### 2.1 Product perspective
```mermaid
flowchart LR
    subgraph Sources
      V["Recorded FPV video"]
      S["Simulator"]
      C["RC car FPV camera"]
    end
    V --> P["Perception<br/>(lane detection)"]
    S --> P
    C --> P
    P --> K["Controller<br/>(Wheel %, Speed %)"]
    K --> A{"Actuator"}
    A -->|video mode| N["None (display only)"]
    A -->|sim mode| S
    A -->|car mode| R["RC car"]
    P --> O["Overlay + Recorder"]
    K --> O
    U["Phone web app"] <--> K
    O --> U
```

### 2.2 Product functions (summary)
1. Acquire frames from video / simulator / car camera.
2. Detect lane boundaries and compute the lane center line.
3. Compute steering (Wheel %) and throttle (Speed %) commands.
4. Draw overlay (yellow center line, Wheel/Speed text) and display it live.
5. Record original video, overlay video and per-frame CSV.
6. Simulate an FPV RC car on a replica of the real track.
7. Send commands to the physical car safely (E-STOP, watchdog).
8. Provide a smartphone web UI.
9. Tune parameters automatically and benchmark performance.

### 2.3 User classes
| User | Description | Main needs |
|---|---|---|
| **Student operator** (non-CS) | Runs races / demos | One-command install & run, phone UI, big Start/E-STOP buttons |
| **Developer** (team) | Modifies algorithms | Modular code, config file, debug views, tests |
| **Course staff** (TA/lecturer) | Evaluates | Recorded evidence (videos, CSV), live demo, documentation |

### 2.4 Operating environment
* Laptop: Windows 10/11, macOS 12+, or Ubuntu 22.04+; Python ≥ 3.10; no GPU required.
* Smartphone with a modern browser on the same Wi-Fi network as the laptop.
* Mini RC car with FPV camera supplied by the course; printed track mat (see assignment images).

### 2.5 Design & implementation constraints
| ID | Constraint |
|---|---|
| CON-1 | **KISS**: usable by a typical (non-CS) student; minimal dependencies (Python, OpenCV, NumPy, Flask, PyYAML). |
| CON-2 | **No human in the loop** during a race: after pressing Start, all control is computed autonomously. |
| CON-3 | Real-time operation on a standard laptop CPU. |
| CON-4 | The car communication protocol is defined by the course "starting point" code and may not be modified. |
| CON-5 | The final track may differ from the practice track: no hard-coded track geometry in the driving logic. |
| CON-6 | No reverse commands. |

### 2.6 Assumptions & dependencies
| ID | Assumption |
|---|---|
| A-1 | The track is flat and has visible boundary markings (white lines, red/white curbs, dashed center line) on a dark surface. |
| A-2 | The FPV video can be received by the laptop with latency ≤ 150 ms. |
| A-3 | The car accepts steering and throttle commands at ≥ 20 Hz. |
| A-4 | Indoor lighting is roughly constant during a race. |
| A-5 | "Stay in the lane" means the car's wheels stay inside the drivable region defined in §1.4 (to be confirmed with staff). |
| A-6 | A top-down photo of the track mat can be taken to build the simulator. |

---

## 3. Functional Requirements

Priority: **M** = Must (needed to pass), **S** = Should (needed to compete well), **C** = Could (nice to have).

### FR-1 Frame acquisition
| ID | Requirement | Pri |
|---|---|---|
| FR-1.1 | The System shall read recorded FPV videos (MP4/AVI/MOV) frame by frame at their native frame rate. | M |
| FR-1.2 | The System shall receive rendered FPV frames from the simulator. | M |
| FR-1.3 | The System shall receive the live video stream of the RC car camera. | M |
| FR-1.4 | All sources shall implement one common interface delivering `(image, frame_index, timestamp)`. | M |
| FR-1.5 | For live sources, the System shall always process the most recent frame (drop stale frames) to minimize latency. | S |

### FR-2 Lane perception
| ID | Requirement | Pri |
|---|---|---|
| FR-2.1 | The System shall detect the lane boundaries in each frame. | M |
| FR-2.2 | The System shall compute the lane center line as a curve in image and vehicle coordinates. | M |
| FR-2.3 | The System shall output, per frame: lateral offset, heading error, curvature, a look-ahead target point, and a confidence value ∈ [0, 1]. | M |
| FR-2.4 | If only one boundary is visible, the System shall estimate the center line using a lane-width prior. | M |
| FR-2.5 | If no boundary is visible, the System shall report `valid = false` / confidence 0 and keep the last estimate for at most `hold_frames` frames. | M |
| FR-2.6 | Detection thresholds and geometry (ROI, color ranges, IPM points, lane width) shall be configurable without code changes. | M |
| FR-2.7 | The System should support the different marking types of the track: solid white lines, red/white curbs, dashed center line. | S |
| FR-2.8 | The System could offer a debug view (binary mask, bird's-eye view, detected boundaries). | C |

### FR-3 Control
| ID | Requirement | Pri |
|---|---|---|
| FR-3.1 | The System shall compute a Wheel command ∈ [0, 100] % (50 = straight). | M |
| FR-3.2 | The System shall compute a Speed command ∈ [0, 100] % with no reverse. | M |
| FR-3.3 | The Speed command shall decrease with path curvature, steering magnitude and low perception confidence. | S |
| FR-3.4 | If the lane is lost for longer than `lost_timeout` (default 0.5 s), Speed shall be set to 0. | M |
| FR-3.5 | Commands shall be rate-limited / smoothed to avoid oscillation. | S |
| FR-3.6 | The same controller code and parameters shall be used for video, simulator and real car (only the configuration may differ). | M |
| FR-3.7 | The controller should compensate for the measured end-to-end latency. | S |
| FR-3.8 | Maximum speed and steering gains shall be adjustable at runtime. | S |

### FR-4 Overlay & display
| ID | Requirement | Pri |
|---|---|---|
| FR-4.1 | The System shall draw the computed lane center line on the frame in **yellow**. | M |
| FR-4.2 | The System shall print the current commands on the frame in the format `Wheel: XX%` / `Speed: YY%`. | M |
| FR-4.3 | The overlay shall be displayed live (desktop window and/or web stream). | M |
| FR-4.4 | The overlay should show status information: FPS, confidence, controller state, lap count and race timer. | S |

### FR-5 Recording
| ID | Requirement | Pri |
|---|---|---|
| FR-5.1 | Each run shall save the **original** video (`raw.mp4`). | M |
| FR-5.2 | Each run shall save the **overlay** video (`overlay.mp4`). | M |
| FR-5.3 | Each run shall save a CSV (`log.csv`) with columns `time,frame,wheel,speed`, **one row per original frame**, at the original frame rate. | M |
| FR-5.4 | Each run shall save `meta.json` with config snapshot, software version (git commit), source, date and summary metrics. | S |
| FR-5.5 | Runs shall be stored in `runs/<YYYYMMDD_HHMMSS>_<source>/`. | S |
| FR-5.6 | The System could save an extended debug log (offset, heading, curvature, confidence, state) in `debug.csv`. | C |

### FR-6 Simulator
| ID | Requirement | Pri |
|---|---|---|
| FR-6.1 | The simulator shall render FPV frames of a flat track from a top-down texture image of the real track mat. | M |
| FR-6.2 | Camera height, pitch, field of view, resolution, frame rate and lens distortion shall be configurable and calibrated to the real FPV camera. | M |
| FR-6.3 | Vehicle motion shall follow a kinematic bicycle model with configurable wheelbase, max steering angle, max speed, actuator lag and command latency. | M |
| FR-6.4 | The simulator shall accept the same Wheel/Speed commands as the real car. | M |
| FR-6.5 | The simulator shall detect lane exits using a drivable-area mask. | M |
| FR-6.6 | The simulator shall count laps, measure lap times and support a 60 s race mode. | M |
| FR-6.7 | New tracks shall be addable as data (texture + mask + centerline + start pose) without code changes. | S |
| FR-6.8 | The simulator shall support headless, faster-than-real-time execution for tuning. | S |
| FR-6.9 | The simulator should support appearance randomization (brightness, blur, noise, camera jitter). | S |

### FR-7 Real-car interface
| ID | Requirement | Pri |
|---|---|---|
| FR-7.1 | The System shall send Wheel/Speed commands to the RC car at ≥ 20 Hz. | M |
| FR-7.2 | The System shall provide an emergency stop that sets Speed = 0 within one control cycle. | M |
| FR-7.3 | If no valid command is produced for `watchdog_timeout` (default 0.3 s) or the video stream is lost, the System shall stop the car. | M |
| FR-7.4 | The mapping from Wheel/Speed % to the car's native command values (incl. trim and dead-band) shall be configurable. | M |

### FR-8 Web application
| ID | Requirement | Pri |
|---|---|---|
| FR-8.1 | The System shall serve a web page usable on a smartphone browser on the same network. | M |
| FR-8.2 | The page shall let the user select the source (video/sim/car) and Start/Stop a run. | M |
| FR-8.3 | The page shall show the live overlay stream. | S |
| FR-8.4 | The page shall show a large, always-visible **E-STOP** button. | M |
| FR-8.5 | The page shall provide sliders for max speed, steering gain and look-ahead distance. | S |
| FR-8.6 | The page shall display telemetry: FPS, Wheel, Speed, confidence, lap count, race timer. | S |
| FR-8.7 | The page could list recorded runs and allow downloading their files. | C |

### FR-9 Training, benchmark & tools
| ID | Requirement | Pri |
|---|---|---|
| FR-9.1 | A tool shall tune controller parameters automatically in the simulator. | S |
| FR-9.2 | A tool shall benchmark closed-loop performance in the simulator (laps/min, exits, offset statistics). | M |
| FR-9.3 | A tool shall benchmark perception on real videos against hand-labeled frames. | S |
| FR-9.4 | A labeling tool shall allow clicking lane-center points on video frames. | S |
| FR-9.5 | A calibration tool shall compute the bird's-eye (IPM) transform from 4 clicked points or from camera parameters. | M |

---

## 4. Non-Functional Requirements

| ID | Category | Requirement | Measure |
|---|---|---|---|
| NFR-1 | Performance | Perception + control processing time per frame | ≤ 20 ms mean, ≤ 33 ms p95 at 640×480 on a 4-core laptop CPU |
| NFR-2 | Performance | Processing rate | ≥ source frame rate (≥ 30 FPS) |
| NFR-3 | Latency | End-to-end latency (photon → command received by car) | ≤ 150 ms (target ≤ 100 ms) |
| NFR-4 | Reliability | Pass criterion on the class track | 1 lap < 60 s, 0 exits, in ≥ 4 of 5 consecutive attempts |
| NFR-5 | Robustness | Perception detection rate on provided videos | ≥ 95 % of frames with confidence ≥ 0.5 |
| NFR-6 | Accuracy | Center-line error on labeled real frames | ≤ 10 % of lane width (mean) |
| NFR-7 | Safety | Default max speed cap; E-STOP; watchdog; lost-lane stop | Verified by tests RT-04, RT-05, IT-06 |
| NFR-8 | Usability | Install + first run by a non-CS student following the README | ≤ 15 minutes |
| NFR-9 | Usability | Number of commands to start a race | 1 (`python run.py`) + 1 tap (Start) |
| NFR-10 | Portability | Supported OS | Windows, macOS, Linux; Python ≥ 3.10 |
| NFR-11 | Maintainability | Modular design; all parameters in one YAML file | Unit-test coverage ≥ 70 % for `perception/`, `control/`, `sim/` |
| NFR-12 | Reproducibility | Every run reproducible from its `meta.json` | Config + seed + git commit stored |
| NFR-13 | Sim fidelity | Visual similarity between simulator and real frames at matched pose | Line-mask IoU ≥ 0.6 (see EDD E-5) |

---

## 5. External Interface Requirements

### 5.1 User interfaces
* **Phone web page** (FR-8): one screen — source selector, Start/Stop, E-STOP, live video, sliders, telemetry.
* **Desktop window** (optional): OpenCV window showing the overlay; keys: `space` pause, `q` quit, `d` toggle debug view.

### 5.2 Hardware interfaces
* RC car FPV camera stream (protocol per course "starting point": e.g. Wi-Fi HTTP/RTSP stream or USB video receiver).
* RC car command channel (per course "starting point": e.g. Wi-Fi/UDP, Bluetooth, or a microcontroller connected to the transmitter).

### 5.3 Software interfaces
| Interface | Format |
|---|---|
| Configuration | `config/default.yaml` (+ optional override file) |
| Track definition | folder with `texture.png`, `mask.png`, `centerline.csv`, `track.yaml` |
| Run log | `log.csv` (`time,frame,wheel,speed`), `meta.json` |
| Web API | HTTP/JSON + MJPEG stream (see [SDD §8](SDD.md#8-web-application--api)) |

### 5.4 Data requirements — CSV log
| Column | Type | Unit | Description |
|---|---|---|---|
| `time` | float | s | Time of the frame relative to run start (video mode: `frame / fps`) |
| `frame` | int | – | 0-based index of the original frame |
| `wheel` | float | % | Commanded steering, 0–100, 50 = straight |
| `speed` | float | % | Commanded throttle, 0–100 |

---

## 6. Acceptance Criteria

| ID | Criterion | Evidence |
|---|---|---|
| AC-1 | **Gate 2a**: on a provided FPV video, the System displays in real time a yellow center line and Wheel/Speed values. | Live demo + `overlay.mp4` + `log.csv` |
| AC-2 | **Gate 2b**: the same controller drives the simulated car on the replica track for ≥ 1 lap without exit; simulator frames visually resemble the real video. | Live demo + side-by-side video + IoU report |
| AC-3 | **Pass**: the real car completes 1 lap in < 60 s without leaving the lane, autonomously. | Race recording (raw, overlay, CSV) + external video |
| AC-4 | All races are recorded with raw video, overlay video and CSV at the original frame rate. | `runs/` folders |
| AC-5 | A non-CS student can install and run the System from the README. | Usability test US-01 ([STD](STD.md)) |
| AC-6 | All deliverable documents exist in the repository. | `docs/` |

---

## 7. Traceability to the Assignment

| Assignment item | Requirements |
|---|---|
| Guideline 1 – full lap < 1 min, stay in lane | FR-2, FR-3, FR-7, NFR-4, AC-3 |
| Guideline 2a – real-time middle line in yellow + controls | FR-1.1, FR-2, FR-3, FR-4, AC-1 |
| Guideline 2b – FPV simulation close to the real video | FR-6, NFR-13, AC-2 |
| Guideline 3 – maximize laps | FR-3.3, FR-3.7, FR-9.1 |
| Guideline 4 – no human in the loop | CON-2, FR-3.6, FR-7 |
| Guideline 5 – KISS & fun | CON-1, FR-8, NFR-8, NFR-9 |
| Requirement 2 – simple smartphone web app | FR-8 |
| To-Do 9 – record original, overlay, CSV | FR-5 |
| To-Do 7 – training & benchmark | FR-9, [EDD](EDD.md) |
| To-Do 8 – testing strategy | [STD](STD.md) |

## 8. Open Issues
| # | Issue | Owner |
|---|---|---|
| OI-1 | Confirm the exact definition of "the lane" (full road vs. single lane). | Team → TA |
| OI-2 | Starter protocol obtained (`naomital/my-car-control`: `rtsp://172.16.11.1/live/ch00_1`, UDP `172.16.11.1:23458`, 16-byte XOR-checksum packet); verify steering polarity (`invert`) and safe max throttle byte empirically on our physical car. | Team |
| OI-3 | Measure lane width, car wheelbase, camera height/pitch/FOV. | Team ([EDD E-1…E-4](EDD.md)) |
| OI-4 | Clarify race rules: start position, what counts as an exit, number of attempts. | TA |
