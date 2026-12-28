# Software Design Document (SDD)
**Project:** The Amazing Race — Real-time Autonomous Control of an FPV RC Car
**Version:** 2.0 · **Updated:** 2026-12-25 · **Related:** [SRS](SRS.md) · [ALGORITHMS](ALGORITHMS.md) · [STD](STD.md)

---

## 1. Introduction

### 1.1 Purpose
This document describes how the program is built: architecture, packages, data types, threads, settings, web API and error handling. The math is in [ALGORITHMS.md](ALGORITHMS.md), the requirements in the [SRS](SRS.md).

### 1.2 Design goals
| Goal | How the design achieves it |
|---|---|
| **One pipeline, three worlds** (FR-3.6) | Recording, simulator and real car all give frames and take commands through the same two interfaces. The same detector and controller drive all three. |
| **KISS** (CON-1) | Plain Python, one YAML file, CPU only. No ROS, no GPU, no game engine. |
| **Real time** (NFR-1, NFR-2) | The detector looks for paint in a 640×360 picture, the newest camera picture wins, video encoding and sending run in their own threads. |
| **Safety** (NFR-7) | No usable road means stop. E-STOP, watchdog and stop bursts do not depend on the detector. |
| **Testability** (NFR-11) | Every stage is a small object that can be replaced by a fake; the simulator knows the truth. |

### 1.3 Technology stack
| Layer | Choice | Used for |
|---|---|---|
| Language | Python ≥ 3.11 | Everything |
| Environment | Docker (`Dockerfile`, `docker-compose.yml`), `uv` with `uv.lock` | Same setup on every computer |
| Vision | OpenCV, NumPy | Detection, planning maps, simulator pictures, video files |
| Web | Flask, MJPEG, Server-Sent Events, plain HTML/CSS/JS | Phone and laptop app, no build step |
| Camera link | Own small RTSP client, OpenCV/FFmpeg to decode | Low delay |
| Car link | UDP socket | 16-byte command packets |
| Config | PyYAML | One readable file |
| Tests | pytest, pytest-cov | `tests/unit`, `tests/integration` |

---

## 2. Architecture Overview

### 2.1 Layered view
```mermaid
flowchart TB
    subgraph UI["Presentation"]
        WEB["web_app<br/>Flask, phone UI"]
        CLI["cli<br/>command line"]
    end
    subgraph CORE["core_pipeline"]
        PIPE["Pipeline loop"]
        REC["RunRecorder"]
        CFG["config loader"]
    end
    subgraph BRAIN["Stages"]
        PER["lane_perception<br/>RoadDetector, overlay"]
        CTL["driving_controller<br/>DrivingController"]
    end
    subgraph WORLD["Worlds"]
        VID["Recorded video"]
        SIM["fpv_simulator<br/>RoomTrackSimulator"]
        CAR["car_bridge<br/>camera and commands"]
    end
    YAML["config/default.yaml"] -.-> CFG
    WEB --> PIPE
    CLI --> PIPE
    VID --> PIPE
    SIM <--> PIPE
    CAR <--> PIPE
    PIPE --> PER
    PIPE --> CTL
    PIPE --> REC
```

### 2.2 Runtime data flow (one picture)
```mermaid
sequenceDiagram
    participant S as FrameSource
    participant L as Pipeline
    participant P as RoadDetector
    participant C as DrivingController
    participant A as CommandSink
    participant O as Overlay
    participant R as RunRecorder
    L->>S: read()
    S-->>L: Frame
    L->>P: process(frame)
    P-->>L: LanePerceptionResult
    L->>C: update(result, time)
    C-->>L: DrivingCommand
    L->>A: send(command)
    L->>O: render(frame, result, command)
    O-->>L: picture with lines and text
    L->>R: write_frame(frame, picture, command)
    L->>L: frame_callback (web stream, lap counter)
```

The command is sent before the overlay is drawn, so drawing and recording add no delay to steering.

### 2.3 Operating modes
| Mode | Frames from | Commands go to | Time of a picture | Purpose |
|---|---|---|---|---|
| `video` | `VideoFileSource` | `NullCommandSink` (nothing moves) | picture number / video rate | Watch detection and commands on a recording (Gate 2a) |
| `sim` | `RoomTrackSimulator` | the same simulator object | simulated time | Test driving (Gate 2b) |
| `car` | `CarCameraSource` | `RCCarActuator` (`--dry-run` sends nothing) | clock time | Real driving |
| Manual | camera (optional) | `ManualDriveSession` → `RCCarActuator` | clock time | Drive by hand; reverse allowed only here |

To study an old run, replay its `raw.mp4` in `video` mode.

---

## 3. Repository & Package Structure

```
.
├── drive.sh                  # runs the command line inside the Docker container
├── Dockerfile, docker-compose.yml, pyproject.toml, uv.lock
├── config/default.yaml       # all settings (§7)
├── src/autonomous_rc_car/
│   ├── __init__.py, __main__.py
│   ├── cli.py                # command line
│   ├── core_pipeline/        # contracts, config, sources, pipeline, recorder
│   ├── lane_perception/      # road_detector, paint, dash_chain, road_map, floor_plane, lap_counter, overlay
│   ├── driving_controller/   # controller, line_planner, speed_planner, vehicle
│   ├── fpv_simulator/        # room_track, room_scene, telemetry
│   │   └── assets/           # white/ and pink/: scene.json, photos, centre/inner/outer.csv
│   ├── car_bridge/           # rtsp, camera, protocol, actuator, manual
│   └── web_app/              # server, session, broadcaster, config_store, runs_store
│       └── static/           # index.html, app.js, style.css
├── tests/                    # unit/, integration/, data/ (replay/, road_marks/, videos/)
├── runs/                     # saved runs
├── trainings/                # training folders, not in git
├── specs/                    # feature specifications 001-007
└── docs/
```

---

## 4. Core Data Types (`core_pipeline/contracts.py`)

All are frozen dataclasses.

| Type | Fields | Notes |
|---|---|---|
| `Frame` | `image`, `frame_index`, `timestamp_s` | BGR picture at its original size (FR-1.4) |
| `LanePerceptionResult` | `valid`, `confidence`, `center_line_px`, `offset_m`, `heading_rad`, `curvature`, `path_m`, `road_width_m`, `speed_mps`, `turn_rate_rad_s`, `next_corner`, `debug_info` | `path_m` is the road centre ahead as (right, forward) points from the camera. Positive offset, heading, curvature and turn rate mean left. `next_corner`: -1 left, 1 right, 0 unknown |
| `DrivingCommand` | `wheel`, `speed`, `state` | Percent. `wheel` 50 is straight, lower is left. No reverse field |
| `RunSummary` | `source`, `frames`, `duration_s`, `mean_fps`, `source_fps`, `fps_fallback_used`, `stopped_reason`, `run_dir` | Returned by `Pipeline.run()` |

`NEUTRAL_STOP` is wheel 50, speed 0, state `STOP`. `clamp_command()` limits both values to 0..100 and turns a non-finite value into a safe stop (`SAFE_STOP`).

Interfaces (Python protocols):

| Protocol | Methods |
|---|---|
| `FrameSource` | `name`, `fps`, `size`, `read() -> Frame or None`, `close()` |
| `CommandSink` | `send(cmd)`, `stop()`, `close()` |
| `PerceptionStage` | `process(frame) -> LanePerceptionResult` |
| `ControlStage` | `update(perception, timestamp_s) -> DrivingCommand` |
| `OverlayStage` | `render(frame, perception, cmd) -> image` |

Neutral defaults (`PassThroughPerception`, `NeutralController`, `PassThroughOverlay`, `NullCommandSink`) let the loop run without the real stages.

---

## 5. Module Design

### 5.1 `core_pipeline` — loop, sources, config, recorder (FR-1, FR-5)
* **`Pipeline(source, sink, perception, control, overlay, recorder, max_duration_s, default_fps, frame_callback, realtime_fps)`**. `run(stop_event)` loops until the source ends (`eof`), the time limit is reached (`duration_limit`), it is stopped (`stopped`) or an error occurs (`error`). In every case it ends with `sink.stop()`, closes the source and closes the recorder. `realtime_fps` slows a recording or simulation to real speed; a source with `keep_up()` (the simulator) is told the clock time so it can pass pictures that are already too late.
* **`VideoFileSource(path, realtime, default_fps)`** reads the video in order at its own frame rate; `default_fps` is used when the file has none.
* **`load_config()`** merges `config/default.yaml`, an optional override file and command line values, and checks everything before a run starts. Unknown sections or keys and out-of-range values raise `ConfigError`.
* **`RunRecorder`** (FR-5) writes into one run folder:
  * `raw.mp4` and `overlay.mp4` (`mp4v`) at the source frame rate; for the real car `car.camera_fps` (25), and `topdown.mp4` for simulator runs;
  * `log.csv` with `time,frame,wheel,speed`, one row per picture. A gap in picture numbers (a simulator picture passed over, or one the car's camera missed) is filled with repeated rows and pictures;
  * `meta.json` with the run summary, the full configuration and, if present, `race_telemetry` (simulator) or `lap_telemetry` (real car in the web app).

  A writer thread does the encoding. Its queue holds 60 pictures; only when it is full does the loop wait.
* **Run folders** (`make_unique_run_dir`): the web app uses `<date>_<time>_<source>[_<track>]`, the command line `<source>[_<track>][_<config name>]`, command line manual mode `<date>_<time>_car_manual`. A number is added when the name exists.

### 5.2 `lane_perception` — road detection and overlay (FR-2, FR-4)
* **`RoadDetector(cfg)`** is the perception stage. It finds the painted marks, links the dashes into the middle of the road, finds the solid edge lines beside it, and remembers the road for a short time when the lines leave the view. `reset()` starts over.
* **`floor_plane`** holds the camera and floor model (`Floor`) and `FloorOdometry` (speed and turning from the floor texture).
* **`paint`** finds the dashes and solid lines of one picture and checks the floor around them against the board's colour.
* **`dash_chain`** links the dashes into a row, the middle of the road.
* **`road_map.RoadMap`** keeps the middle and the solid lines, moves them with the car and matches them to the picture.
* **`LapCounter`** counts laps of the real car from the picture: `update(image, speed_pct, timestamp_s)`.
* **`LaneOverlayRenderer`** draws on a copy of the picture: centre line in **yellow** (FR-4.1, dashed while it is remembered), edge lines in view in red, `Wheel: XX%` and `Speed: YY%` top left (FR-4.2), the source name top right, and with `debug_overlay` one line with state, confidence, offset and curvature.

Details: [ALGORITHMS §2](ALGORITHMS.md#2-lane-detection).

### 5.3 `driving_controller` — control (FR-3)
* **`DrivingController(cfg, vehicle)`** is the control stage. `real_car(car_config)` builds the car model it plans with.
* Inside: the car model (`vehicle.py`) with `TurnLearner`, which learns a weak side or a drift of this car; `LinePlanner`, which compares many steering plans; `speed_planner` with `safe_speed` and `SpeedControl`.
* Seven of its numbers come from `control:` and are no longer constants: `with_speeds(vehicle, cfg)` sets `straight_speed` and `corner_speed`; `LinePlanner(vehicle, cfg)` uses `line_distance` and `line_weight`; `safe_speed(plan, vehicle, width, cfg)` uses `full_speed_room`, `corner_ease` and `brake_distance`. The defaults in the code are the values set by hand before the training; the values in use are in `config/default.yaml`.
* States in the command: `DRIVING`, `CAUTION` (confidence below `caution_confidence`), `FAILSAFE_STOP` (wheel 50, speed 0; see §9).
* It gets the same information from a recording, the simulator and the car.

Details: [ALGORITHMS §3](ALGORITHMS.md#3-control).

### 5.4 `car_bridge` — the real car (FR-1.3, FR-1.5, FR-7)
| Part | Behaviour |
|---|---|
| `rtsp.RtspStream`, `RtspCapture` | Receives H.264/H.265 over the RTSP TCP connection and hands each picture to the decoder as soon as its last packet arrives. `describe_streams()` measures the car's streams. |
| `camera.CarCameraSource(cfg)` | First checks TCP reachability, then a thread keeps only the newest picture. `read()` waits at most `stream_timeout_s` and then returns `None`. If the own receiver cannot be used, OpenCV's receiver is used (TCP, then UDP). |
| `protocol` | Builds the 16-byte packet from `packet_base_hex`: byte 9 steering, byte 10 throttle, byte 14 = byte 9 XOR byte 10 XOR byte 11. |
| `actuator.RCCarActuator(cfg, dry_run)` | UDP sender to `host:port`. Sends 5 neutral packets to arm, sends each new command at once and repeats the last one `send_hz` times per second. Watchdog and stop bursts, see §9. |
| `manual.ManualDriveSession` | Hand driving with a speed cap, trim, and automatic release of throttle and steering after `manual_idle_timeout_s`. `run_terminal_manual()` is the keyboard version. |

Mapping (FR-7.4), with `sign` = -1 if `steer_invert` else 1:

```
steer    = clamp(round(center + sign * (wheel - 50)/50 * half_range + trim), min_byte, max_byte)
throttle = throttle_stop                                             if speed <= 0
         = clamp(round(deadband + speed/100 * (max - deadband)), stop, max)   otherwise
```
In manual reverse the throttle range is mirrored below `throttle_stop`.

### 5.5 `sim` — Simulator (FR-6)
The package is `fpv_simulator`. `RoomTrackSimulator(sim_cfg, car_cfg, draw_ahead=False)` is both the frame source and the command sink. It shows the two real boards in their room, from the car's camera, and drives a car that answers the **same bytes** as the real one.

| Part | Job |
|---|---|
| `room_scene.RoomScene` | Draws the camera picture: floor photo and upright pictures of walls and furniture |
| `room_track` | Car model, delay, lane exits, laps, view from above |
| `telemetry` | `VehicleState`, `RaceTelemetry` |
| `assets/white`, `assets/pink` | `scene.json`, photos, and the centre, outer and inner lines of the road |

Tracks: `white`, `white_reverse`, `pink`, `pink_reverse`. `make_simulator()` creates one. Details: [ALGORITHMS §4](ALGORITHMS.md#4-simulator).

### 5.6 `web_app` — browser app (FR-8)
| Part | Job |
|---|---|
| `server.create_app()`, `run_web_server()` | Flask routes (§8) |
| `session.SessionManager` | One session at a time: `IDLE`, `AUTONOMOUS`, `MANUAL`, `ESTOP`. Builds the pipeline and runs it in a thread |
| `broadcaster.FrameBroadcaster` | Keeps the newest JPEG (at most 640 pixels wide); one for the camera view, one for the simulator map |
| `config_store.ConfigStore` | Session-only setting changes, with explicit save or reset |
| `runs_store.RunsStore` | Lists runs and serves their files, safe against path tricks |

### 5.7 `cli` — command line
`python -m autonomous_rc_car` (or `./drive.sh`). Main options:

| Option | Meaning |
|---|---|
| `--source video\|sim\|car`, `--video PATH` | Where frames come from |
| `--config FILE` | Extra YAML merged over the default |
| `--web`, `--host`, `--port` | Start the web app (other options are then ignored) |
| `--manual`, `--no-camera` | Drive by hand from the terminal |
| `--dry-run` | Car source or manual: send no packets |
| `--check`, `--check-streams`, `--stream-url` | Camera connection test, stream measurement, other stream address |
| `--track NAME\|all`, `--no-prompt`, `--seed`, `--no-realism` | Simulator choices |
| `--max-duration`, `--realtime`, `--no-record`, `--runs-dir`, `--debug-overlay` | Run control (`--realtime` paces a video file) |

### 5.8 Threading model
| Thread | Job | Communication |
|---|---|---|
| Flask request threads | HTTP, MJPEG and event streams | Latest-JPEG slot, small event queues, a lock in `SessionManager` |
| `web-autonomous` | The pipeline of a web run | Stop event, frame callback |
| `web-manual` | Ticks the manual session every 0.05 s | Session, stop event |
| `web-manual-cam` | Camera and overlay in manual mode | Broadcaster |
| `rc-car-camera` | Camera receiver | Newest picture under a condition variable |
| `rc-car-actuator` | Heartbeat and watchdog | Last command under a lock |
| `rc-recorder` | Encodes videos and writes the CSV | Bounded queue |
| `sim-picture` | Draws the next simulator picture ahead (watched runs) | Future |

The command line runs the pipeline in the main thread.

### 5.9 `training_benchmark` — measuring and training the settings (FR-9)
| Part | Job |
|---|---|
| `drives.py` | One drive of one start, with the normal detector and controller and no video. `measure` runs many drives in worker processes (`--at-once`, default 2). `better` applies the rule of safer before faster |
| `training.py` | Rounds of 16 variations with 4 starts each, fitted over all drives so far (`learn`), saved after every round, so a training can be stopped and continued. Confirmation of the settings in use and 3 steps towards the last middle on 80 starts, then the exam (`judge` applies FR-015). Each training keeps its own copy of the settings in `trainings/<date>_<time>/` |
| `report.py` | `report.md` with the changes, the exam table and the recommendation, and a progress chart |
| `accept.py` | `accept` writes the 8 numbers into `control:` of `config/default.yaml` and leaves the rest of the file as it is. `undo` puts back the numbers from before |
| `__main__.py` | Commands `measure`, `train [--trial] [--hours] [--continue]`, `accept`, `undo` |

Details: [ALGORITHMS §5](ALGORITHMS.md#5-training-parameter-tuning). Design: [specs/007-training-benchmark](../specs/007-training-benchmark/plan.md).

---

## 6. Simulator ↔ Real-World Calibration Design
The simulator was fitted on recordings from the real car made on 2026-12-23.

| Aspect | From the real world | Where it lives |
|---|---|---|
| Track and room | Photos and measured positions | `assets/<board>/` |
| Camera | Focal length, lens distortion, tilt, roll, height, sharpening | `CAMERA`, `SHARPEN` in `room_scene.py`; brightness and colour in `scene.json` |
| Steering | Straight byte, curvature per byte and its limit, per side | `_CAR` in `room_track.py` |
| Speed and delay | Speed law, lag, command delay | `room_track.py` |
| Bytes | The same mapping as for the real car (trim set to 0) | `car_bridge/protocol.py` |

Experiments: [EDD](EDD.md).

---

## 7. Configuration (`config/default.yaml`)
The file [config/default.yaml](../config/default.yaml) is the single place for settings and has short comments. Some built-in defaults in `config.py` differ from it (for example `steer_trim` 0 and `steer_half_range` 64).

| Section | Settings (value in `default.yaml`) |
|---|---|
| `run` | `source` video, `video_path` tests/data/videos/4.mp4, `realtime` false, `max_duration_s` null, `record` true, `runs_dir` runs, `default_fps` 25 |
| `perception` | `lane_width_m` 0.30, `contrast_threshold` 25, `debug_overlay` false |
| `control` | `max_speed` 70, `max_steer_rate_per_s` 220, `max_accel_rate_per_s` 120, `max_decel_rate_per_s` 250, `min_confidence` 0.30, `caution_confidence` 0.65, `straight_speed` 6.461, `corner_speed` 2.89, `line_distance` 0.23, `line_weight` 7.658, `full_speed_room` 0.103, `corner_ease` 1.817, `brake_distance` 1.247 (the last seven are trained, see [EDD §6](EDD.md#6-training-mechanism)) |
| `sim` | `track` white, `width` 640, `height` 360, `fps` 25, `lane_width_m` 0.30, `realism` true, `camera_tilt_spread_deg` 1.5, `seed` 42, `max_duration_s` 60 |
| `car` link | `stream_url` rtsp://172.16.11.1/live/ch00_1, `host` 172.16.11.1, `port` 23458, `send_hz` 20, `watchdog_timeout_s` 0.30, `stream_timeout_s` 1.50, `camera_fps` 25, `stop_burst_count` 10, `stop_burst_interval_s` 0.05, `packet_base_hex` |
| `car` steering | `steer_invert` false, `steer_trim` -21, `steer_center` 128, `steer_half_range` 127, `steer_min_byte` 0, `steer_max_byte` 255 |
| `car` throttle and manual | `throttle_stop` 128, `throttle_deadband` 138, `throttle_max` 180, `manual_speed_pct` 40 (terminal manual mode only), `manual_idle_timeout_s` 0.45 |

`sim.fps` is checked but not used: the simulator runs at the camera's rate of 24.8 pictures per second.

---

## 8. Web Application & API

### 8.1 UI layout
```
┌───────────────────────────────────────┐
│ Autonomous RC-Car [mode]     [E-STOP] │
│ source banner                         │
│ ┌──────────────┐ ┌──────────────────┐ │
│ │ camera view  │ │ map (simulator)  │ │
│ └──────────────┘ └──────────────────┘ │
│ FPS  Wheel  Speed  Conf  Timer  Laps  │
│ [Autonomous] [Manual] [Tuning] [Runs] │
└───────────────────────────────────────┘
```
* **Autonomous:** source, track or video file, stop after (seconds, optional), record, debug overlay, dry run; Start, Stop, Check Car.
* **Manual:** Enter/Exit, dry run, no camera; hold buttons (or keys W A S D).
* **Tuning:** max speed (autonomous and manual) and steering trim; Apply (Session), Save to Config, Reset. Locked during an autonomous run.
* **Runs:** saved runs with download links (FR-8.7).

Space is E-STOP while anything is not idle. There are no steering gain or look-ahead settings.

### 8.2 HTTP API
| Method | Path | Body / query | Response |
|---|---|---|---|
| GET | `/` | | The page |
| GET | `/api/state` | | State snapshot: `mode`, `source`, `track`, `frames`, `fps`, `skipped`, `wheel`, `speed`, `command_state`, `confidence`, `elapsed_s`, `laps_completed`, `lane_exits`, `steer_trim`, `max_speed`, `camera_active`, `dry_run`, `run_dir`, `error` |
| GET | `/api/events` | `once=1` optional | Server-Sent Events with snapshots |
| GET | `/api/video.mjpg` | `max_frames` optional | MJPEG of the overlay picture |
| GET | `/api/map.mjpg` | `max_frames` optional | MJPEG of the simulator view from above |
| GET | `/api/options` | | `videos`, `tracks`, `config` |
| POST | `/api/car/check` | | `{ok, message}` |
| POST | `/api/autonomous/start` | `source` (default sim), `track`, `video_path`, `record`, `debug_overlay`, `dry_run`, `realtime` (default true), `max_duration_s` | Snapshot |
| POST | `/api/manual/start` | `dry_run`, `no_camera` | Snapshot |
| POST | `/api/manual/input` | `wheel`, `speed`, `reverse` | Snapshot |
| POST | `/api/manual/trim` | `steer_trim` (-64..64) | Snapshot |
| POST | `/api/stop` | | Snapshot (`IDLE`) |
| POST | `/api/estop` | | Snapshot (`ESTOP`) |
| POST | `/api/config` | setting changes, e.g. `{"control.max_speed": 60}` | Tunable settings |
| POST | `/api/config/save` | | `{saved, config}` |
| POST | `/api/config/reset` | | Tunable settings |
| GET | `/api/runs` | | `{runs: [...]}` |
| GET | `/api/runs/<run_id>/<filename>` | | `raw.mp4`, `overlay.mp4`, `topdown.mp4`, `log.csv` or `meta.json` |

Errors: 409 wrong mode, 400 bad value, 502 car or camera failure on start, 404 missing file. Config changes are refused during an autonomous run. There is no login: use it only on your own network.

---

## 9. Error Handling and Fail-safe
| Situation | Reaction |
|---|---|
| No valid road, path shorter than 4 points, non-finite number, or confidence below `min_confidence` | `FAILSAFE_STOP`: wheel 50, speed 0 at once |
| Non-finite command value | `clamp_command` turns it into a stop |
| No new command for `watchdog_timeout_s` while driving (FR-7.3) | Actuator sends a stop burst and holds neutral until a new command arrives |
| Stop, end of run, or error in the loop | `sink.stop()`: for the car, `stop_burst_count` neutral packets |
| E-STOP (FR-7.2) | Stop burst at once, the session ends, mode `ESTOP`; no driving command follows, because the sender of a stopped run ignores them. Driving again means a new start |
| Camera gives no picture for `stream_timeout_s` | `read()` returns `None`, the run ends and the car is stopped. No automatic reconnect |
| Camera cannot be opened | Run does not start; manual mode continues without a picture |
| UDP send fails | The error is ignored; the heartbeat sends again |
| Video file or config wrong | Error message, no run |
| Recording fails | The next write raises and the run stops |
| Manual input stops arriving (page hidden, browser closed) | Throttle and steering are released after `manual_idle_timeout_s` |

**Closing the browser stops manual driving only. It does not stop an autonomous run**: that run continues until Stop, E-STOP, its time limit or the end of the server. No source has a time limit unless one is entered in the Autonomous tab or `run.max_duration_s` is set (`sim.max_duration_s` is only for the terminal); a recording also ends with its last picture.

---

## 10. Design Decisions (ADR summary)
| # | Decision | Alternatives | Why |
|---|---|---|---|
| D-1 | **Link the dashes** of the middle line and keep a small map of the road | Fitting a whole road of known shapes (used before); a neural network | The lines need not run side by side, and no road width or corner size is needed. No training data needed |
| D-2 | **Compare steering plans** and keep the one whose wheels stay furthest inside | Following the centre line (Pure Pursuit, Stanley); a solver-based MPC | It uses the width of the road and respects what the car can do, with a fixed computing time |
| D-3 | Simulator uses the **same command bytes** as the car | Commands in physical units | Trim, range and dead-band are tested too, and the controller needs no special case |
| D-4 | **Own RTSP receiver** | FFmpeg's reader | FFmpeg only knows a picture is complete when the next one starts, which costs one picture of delay |
| D-5 | Own simulator from photos of the real room | Game engines, robot simulators | Looks like the real boards, small, pure Python |
| D-6 | Flask + MJPEG | FastAPI + WebRTC, native app | Simplest thing that works on every phone |
| D-7 | One YAML file, checked at start | Many flags | Readable, and mistakes show before the car moves |
| D-8 | Commands in percent at all interfaces | Radians or raw bytes | Matches the assignment; car bytes stay in `car_bridge` |
