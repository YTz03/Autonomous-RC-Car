# Software Design Document (SDD)
**Project:** The Amazing Race — Real-time Autonomous Control of an FPV RC Car
**Version:** 1.0 · **Related:** [SRS](SRS.md) · [ALGORITHMS](ALGORITHMS.md) · [STD](STD.md)

---

## 1. Introduction

### 1.1 Purpose
This document describes the architecture, modules, interfaces, data structures and runtime behaviour of the System specified in the [SRS](SRS.md). The algorithms themselves (math, parameters) are detailed in [ALGORITHMS.md](ALGORITHMS.md).

### 1.2 Design goals
| Goal | How the design achieves it |
|---|---|
| **One pipeline, three worlds** (FR-3.6) | Video, simulator and real car are plugged in via the same `FrameSource` / `Actuator` interfaces; perception and control never know which world they run in. |
| **KISS** (CON-1) | Pure Python + OpenCV + NumPy + Flask; one `run.py`; one YAML config. No ROS, no GPU, no game engine. |
| **Real time** (NFR-1..3) | Downscaled processing, vectorized NumPy, latest-frame capture thread, no blocking I/O in the control loop. |
| **Safety** (NFR-7) | Controller state machine, watchdog in the actuator, E-STOP path independent from perception. |
| **Testability** (NFR-11) | Pure functions for perception/control, dependency injection, simulator provides ground truth. |

### 1.3 Technology stack
| Layer | Choice | Reason |
|---|---|---|
| Language | Python ≥ 3.11 (`uv` + `pyproject.toml` + `uv.lock` in Docker) | Reproducible, fast installs inside the container |
| Vision | OpenCV (`opencv-python`), NumPy | Fast, standard, CPU only |
| Simulator rendering | OpenCV `warpPerspective` (flat-ground homography) | Photorealistic from a real photo of the mat, tiny code size |
| Web | Flask + MJPEG stream + vanilla HTML/JS | Zero front-end build step; runs on any phone or browser (incl. interactive calibration/labeling tools, no X11 needed) |
| Config | PyYAML | Human-readable |
| Tests | pytest, pytest-cov, GitHub Actions | Standard |
| Optional | Optuna (tuning), Matplotlib (plots) | Only for developers |

---

## 2. Architecture Overview

### 2.1 Layered view
```mermaid
flowchart TB
    subgraph UI["Presentation"]
        WEB["Web app (Flask)<br/>phone UI, MJPEG, REST"]
        CLI["CLI / desktop window"]
    end
    subgraph CORE["Core pipeline (pipeline.py)"]
        SRC["FrameSource"]
        PER["LaneDetector"]
        CTL["Controller + SafetyFSM"]
        ACT["Actuator"]
        VIZ["Overlay"]
        REC["Recorder"]
    end
    subgraph WORLD["Worlds"]
        VID["Video file"]
        SIM["Simulator<br/>(track, camera, car model)"]
        CAR["RC car<br/>(camera stream + command link)"]
    end
    CFG["config/default.yaml"]
    WEB --> CORE
    CLI --> CORE
    SRC --> PER --> CTL --> ACT
    PER --> VIZ
    CTL --> VIZ --> REC
    VID --> SRC
    SIM --> SRC
    CAR --> SRC
    ACT --> SIM
    ACT --> CAR
    CFG -.-> CORE
```

### 2.2 Runtime data flow (one control cycle)
```mermaid
sequenceDiagram
    participant S as FrameSource
    participant P as LaneDetector
    participant C as Controller
    participant A as Actuator
    participant V as Overlay
    participant R as Recorder
    participant W as Web stream
    S->>P: Frame(image, index, t)
    P->>C: LaneEstimate(offset, heading, curvature, target, confidence)
    C->>A: Command(wheel %, speed %)
    A-->>A: map % → native, watchdog kick
    P->>V: center line, boundaries
    C->>V: command, state
    V->>R: raw frame + overlay frame + command
    V->>W: latest JPEG
```

### 2.3 Operating modes
| Mode | FrameSource | Actuator | Clock | Purpose |
|---|---|---|---|---|
| `video` | `VideoFileSource` | `NullActuator` | video timestamps (`frame/fps`) | Gate 2a, perception benchmark |
| `sim` | `SimSource` | `SimActuator` | simulated (`dt = 1/fps`), real-time or fast | Gate 2b, tuning, sim benchmark |
| `car` | `CarCameraSource` | `RCCarActuator` | wall clock | Real races |
| `replay` | `VideoFileSource` (raw.mp4 of a race) | `NullActuator` | video timestamps | Offline analysis of a race |

---

## 3. Repository & Package Structure

```
autonomous-rc-car/
├── run.py                         # entry point: CLI args → web app or headless run
├── pyproject.toml
├── uv.lock
├── config/
│   ├── default.yaml               # all parameters (see §9)
│   └── car_<name>.yaml            # per-car overrides (trim, dead-band, stream URL)
├── src/autonomous_rc_car/
│   ├── __init__.py
│   ├── types.py                   # Frame, LaneEstimate, Command, CarState, RunSummary
│   ├── config.py                  # load/merge/validate YAML → dataclasses
│   ├── pipeline.py                # Pipeline: the real-time loop (+ thread wrapper)
│   ├── sources/
│   │   ├── base.py                # FrameSource (ABC)
│   │   ├── video_file.py          # VideoFileSource
│   │   ├── sim_source.py          # SimSource (wraps Simulator)
│   │   └── car_camera.py          # CarCameraSource (threaded latest-frame grabber)
│   ├── perception/
│   │   ├── lane_detector.py       # LaneDetector.process()
│   │   ├── preprocess.py          # resize, ROI, color masks
│   │   ├── ipm.py                 # bird's-eye homography helpers
│   │   ├── line_fit.py            # sliding window, polynomial fit, role assignment
│   │   └── tracker.py             # temporal smoothing, confidence, hold logic
│   ├── control/
│   │   ├── controller.py          # Controller.update()
│   │   ├── pure_pursuit.py        # steering law
│   │   ├── speed_policy.py        # curvature/confidence-based speed
│   │   ├── safety.py              # SafetyFSM (RUN / DEGRADED / LOST / ESTOP)
│   │   └── filters.py             # rate limiter, low-pass, latency predictor
│   ├── actuators/
│   │   ├── base.py                # Actuator (ABC) with watchdog
│   │   ├── null.py                # NullActuator (video mode)
│   │   ├── sim_actuator.py        # SimActuator
│   │   └── rc_car.py              # RCCarActuator (protocol from course starting point)
│   ├── sim/
│   │   ├── track.py               # Track: texture, mask, centerline, start pose
│   │   ├── camera.py              # FPV camera model + ground homography renderer
│   │   ├── car_model.py           # kinematic bicycle + lag + latency + noise
│   │   ├── effects.py             # distortion, blur, noise, lighting randomization
│   │   ├── referee.py             # lane-exit detection, lap counting, race timer
│   │   └── simulator.py           # Simulator.step(cmd) → (frame, state)
│   ├── viz/
│   │   └── overlay.py             # draw center line (yellow), text, HUD, debug panel
│   ├── io/
│   │   └── recorder.py            # raw.mp4, overlay.mp4, log.csv, debug.csv, meta.json
│   └── app/
│       ├── server.py              # Flask routes, MJPEG generator
│       ├── controller_api.py      # start/stop/estop/params bridge to Pipeline thread
│       └── static/ (index.html, app.js, style.css)
├── tools/
│   ├── calibrate_ipm.py           # click 4 points → homography in config
│   ├── calibrate_camera.py        # checkerboard → intrinsics & distortion
│   ├── make_track.py              # top-down photo → texture, mask, centerline
│   ├── label_frames.py            # click lane-center points → labels.json
│   ├── benchmark_video.py         # perception benchmark (B-1)
│   ├── benchmark_sim.py           # closed-loop benchmark (B-2)
│   ├── tune.py                    # automatic parameter search in sim
│   ├── sim2real_compare.py        # side-by-side + IoU (E-5)
│   ├── latency_clock.py           # on-screen clock for latency measurement (E-3)
│   ├── analyze_run.py             # plots from log.csv/debug.csv
│   └── aggregate.py               # summary table over many runs
├── tracks/
│   └── class_track/ (texture.png, mask.png, centerline.csv, track.yaml)
├── data/videos/                   # provided FPV videos (+ labels/)
├── tests/                         # unit/, integration/, data/ (golden frames)
└── runs/                          # generated recordings
```

---

## 4. Core Data Types (`types.py`)

```python
@dataclass(frozen=True)
class Frame:
    image: np.ndarray        # BGR uint8, H×W×3, original resolution
    index: int               # 0-based frame index in the source
    t: float                 # seconds since run start (source clock)

@dataclass
class LaneEstimate:
    valid: bool                      # at least one boundary detected (or held)
    confidence: float                # 0..1
    center_img: np.ndarray | None    # N×2 pixel points of the center line (for overlay)
    left_img: np.ndarray | None      # N×2 pixel points (debug)
    right_img: np.ndarray | None
    center_poly: np.ndarray | None   # [a, b, c] : Y = aX² + bX + c in vehicle frame (m)
    offset_m: float                  # lateral offset of center line at X = x_near (+ = left)
    heading_rad: float               # heading of center line at x_near (+ = left)
    curvature: float                 # 1/m at look-ahead (+ = left turn)
    target_xy: tuple[float, float]   # look-ahead point (X, Y) in vehicle frame (m)
    n_boundaries: int                # 0, 1 or 2
    held_frames: int                 # frames since last real detection

@dataclass
class Command:
    wheel: float     # 0..100 %, 50 = straight
    speed: float     # 0..100 %
    state: str       # "IDLE" | "RUN" | "DEGRADED" | "LOST" | "ESTOP"

@dataclass
class CarState:          # simulator ground truth
    x: float; y: float; yaw: float      # world pose (m, rad)
    v: float; steer: float              # actual speed (m/s), steering angle (rad)
    s: float                            # progress along centerline (m)
    lap: int; lap_times: list[float]
    off_track: bool; exits: int

@dataclass
class RunSummary:
    source: str; frames: int; duration_s: float; mean_fps: float
    laps: int | None; best_lap_s: float | None; exits: int | None
    mean_abs_offset_m: float | None; lost_frames: int
```

---

## 5. Module Design

### 5.1 `sources` — Frame acquisition (FR-1)
```python
class FrameSource(ABC):
    fps: float                       # nominal frame rate
    size: tuple[int, int]            # (W, H)
    is_live: bool                    # True → drop stale frames
    @abstractmethod
    def read(self) -> Frame | None   # None = end of stream
    def close(self) -> None
```
| Class | Notes |
|---|---|
| `VideoFileSource(path, realtime=True)` | `cv2.VideoCapture`; `t = index / fps`; if `realtime`, sleeps to emulate the native rate (Gate 2a demo); `realtime=False` for benchmarks. |
| `SimSource(simulator)` | `read()` returns `simulator.render()`; stepping is driven by `SimActuator` so that the command of frame *k* affects frame *k+1*. |
| `CarCameraSource(url)` | Background thread continuously grabs from `cv2.VideoCapture(url)` (starter RTSP: `rtsp://172.16.11.1/live/ch00_1` with `CAP_PROP_BUFFERSIZE = 1` to prevent frame queuing) and keeps **only the latest** frame (FR-1.5); `read()` returns it with a wall-clock timestamp; raises `StreamLost` after `stream_timeout`. |

### 5.2 `perception` — Lane detection (FR-2)
```python
class LaneDetector:
    def __init__(self, cfg: PerceptionConfig): ...
    def process(self, frame: Frame) -> LaneEstimate
    def debug_images(self) -> dict[str, np.ndarray]   # "mask", "bev", "windows"
```
Internal stages (each a pure function, unit-testable):

| Stage | Function | Output |
|---|---|---|
| 1 Pre-process | `preprocess.resize_blur(img)` | small BGR image (e.g. 320×240) |
| 2 Color masks | `preprocess.marking_mask(img_hsv, cfg)` | binary mask of white / red / yellow markings |
| 3 ROI | `preprocess.apply_roi(mask, polygon)` | mask restricted to road area |
| 4 Bird's-eye | `ipm.warp(mask, H)` | top-down binary image (metric scale) |
| 5 Line search | `line_fit.find_lines(bev, prior)` | pixel clusters per candidate line |
| 6 Role & fit | `line_fit.assign_and_fit(clusters, lane_width)` | left / right / dashed-center polynomials |
| 7 Center line | `line_fit.center_from(left, right, mode)` | center polynomial (vehicle frame) |
| 8 Tracking | `tracker.update(raw_estimate)` | smoothed estimate, confidence, hold logic |
| 9 Outputs | `tracker.geometry(poly, x_near, L_d)` | offset, heading, curvature, target point; back-projection to image points for overlay |

Algorithm details: [ALGORITHMS §2](ALGORITHMS.md#2-lane-detection).

### 5.3 `control` — Controller (FR-3)
```python
class Controller:
    def __init__(self, cfg: ControlConfig): ...
    def update(self, lane: LaneEstimate, t: float) -> Command
    def set_params(self, **kwargs) -> None     # runtime tuning (FR-3.8)
    def estop(self) -> None
    def reset(self) -> None
```
Inside `update()`:
1. `SafetyFSM.step(lane, t)` → state (§5.3.1).
2. Latency compensation: shift the target point by the predicted motion during `latency_s` (`filters.LatencyPredictor`).
3. Steering: `pure_pursuit.steer(target_xy, wheelbase)` → δ; optional PD term on offset/heading.
4. Speed: `speed_policy.speed(curvature, δ, confidence, state)`.
5. Mapping to %: `wheel = 50 − 50·clip(δ/δ_max, −1, 1)` (+ trim), `speed = clip(…, 0, max_speed)`.
6. Smoothing: low-pass + rate limit on wheel; acceleration limit on speed.

#### 5.3.1 Safety state machine (FR-3.4, FR-7.2)
```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> RUN: start
    RUN --> DEGRADED: confidence < c_low
    DEGRADED --> RUN: confidence ≥ c_high
    DEGRADED --> LOST: no valid lane for lost_timeout
    RUN --> LOST: no valid lane for lost_timeout
    LOST --> RUN: valid lane for recover_frames
    RUN --> IDLE: stop / race time over
    DEGRADED --> IDLE: stop
    LOST --> IDLE: stop
    IDLE --> ESTOP: estop
    RUN --> ESTOP: estop
    DEGRADED --> ESTOP: estop
    LOST --> ESTOP: estop
    ESTOP --> IDLE: reset (manual)
```
| State | Wheel | Speed |
|---|---|---|
| IDLE | 50 | 0 |
| RUN | computed | computed |
| DEGRADED | computed (held estimate) | `min(computed, degraded_speed)` |
| LOST | last wheel, decaying to 50 | 0 |
| ESTOP | 50 | 0 (latched) |

### 5.4 `actuators` — Command output (FR-7)
```python
class Actuator(ABC):
    def send(self, cmd: Command) -> None      # also kicks the watchdog
    def stop(self) -> None                    # speed 0, wheel 50
    def close(self) -> None
```
| Class | Behaviour |
|---|---|
| `NullActuator` | Stores last command (video/replay mode). |
| `SimActuator(sim)` | Calls `sim.step(cmd, dt)`; the simulator applies latency, lag and noise. |
| `RCCarActuator(cfg)` | Maps % → native byte values using `trim`, `invert`, `half_range`, `throttle.stop`, `throttle.deadband`, `throttle.max`; builds the 16-byte UDP packet from the course *starting point* (`naomital/my-car-control`: base `ca 47 d5 00 00 00 00 00 66 80 80 80 00 00 80 99`, byte 9 = steering, byte 10 = throttle, byte 14 = `packet[9] ^ packet[10] ^ packet[11]`) and transmits at a fixed heartbeat rate (≥ 20 Hz) to `172.16.11.1:23458` from its own thread inside Docker. **Watchdog & Stop:** if no `send()` for `watchdog_timeout`, or on `stop()`/E-STOP, transmits a repeated neutral burst (`stop_burst_count = 10` packets at `0.05 s`) so dropped UDP packets cannot leave the car moving. |

Native mapping (configurable per car; starter defaults `center = 128`, `half_range = 64` [`0x40..0xC0`], `stop = 128 (0x80)`, `deadband = 138 (0x8A)`, `max = 180`):
```
sign            = -1 if invert else 1
steer_native    = clamp(round(center + sign * (wheel − 50)/50 * half_range + trim), min_byte, max_byte)
throttle_native = stop                                                               if speed == 0
                = clamp(round(deadband + speed/100 * (max − deadband)), stop, max)   otherwise
```

### 5.5 `sim` — Simulator (FR-6)
```mermaid
classDiagram
    class Simulator {
        +Track track
        +FpvCamera camera
        +CarModel car
        +Referee referee
        +Effects effects
        +reset(start_pose)
        +step(cmd, dt) CarState
        +render() Frame
        +state() CarState
    }
    class Track {
        +texture: ndarray
        +mask: ndarray
        +px_per_m: float
        +centerline: ndarray
        +start_pose
        +is_drivable(x, y) bool
        +progress(x, y) float
    }
    class FpvCamera {
        +K, dist, height, pitch, size
        +ground_homography(pose) ndarray
        +render(texture, pose) ndarray
    }
    class CarModel {
        +wheelbase, max_steer, max_speed
        +tau_steer, tau_speed, latency_s
        +step(cmd, dt)
    }
    class Referee {
        +check_exit(state, track)
        +update_lap(state, track)
        +race_time_left()
    }
    class Effects {
        +apply(img, rng) ndarray
    }
    Simulator --> Track
    Simulator --> FpvCamera
    Simulator --> CarModel
    Simulator --> Referee
    Simulator --> Effects
```
* **Rendering:** the track is flat, so the FPV image of the ground is a **homography** of the top-down texture → one `cv2.warpPerspective` per frame. Above the horizon a background photo of the classroom (or a gradient) is composited. See [ALGORITHMS §4](ALGORITHMS.md#4-simulator).
* **Track data** (`tracks/<name>/`): `texture.png` (top-down, rectified photo of the mat), `mask.png` (white = drivable lane), `centerline.csv` (ordered X,Y in m, closed loop, driving direction), `track.yaml` (`px_per_m`, `start_pose`, `lane_width_m`, `direction`).
* **Headless / fast mode:** rendering at the processing resolution only, no display, no sleep → typically ≫ real time for tuning (FR-6.8).
* **Race mode:** 60 s timer; on exit the race either ends (`exit_policy: end`) or the car is reset to the centerline with a penalty (`exit_policy: reset`) — matches the class rules once confirmed (OI-4).

### 5.6 `viz` — Overlay (FR-4)
```python
def draw_overlay(img, lane: LaneEstimate, cmd: Command, hud: dict, debug: bool=False) -> np.ndarray
```
* Center line: `cv2.polylines(img, center_img, color=(0,255,255), thickness=4)` (**yellow** in BGR).
* Text: `Wheel: 55%` and `Speed: 60%` (green, bottom-right as in the assignment example).
* HUD (top-left): FPS, confidence bar, state, lap counter, race timer.
* Optional: steering gauge (arc) and debug thumbnails (mask, BEV).
* Drawing is done on the **original resolution** image (center points are scaled back from processing resolution).

### 5.7 `io` — Recorder (FR-5)
```python
class Recorder:
    def __init__(self, run_dir: Path, fps: float, size: tuple[int,int], cfg_snapshot: dict)
    def write(self, frame: Frame, overlay_img: np.ndarray, cmd: Command, lane: LaneEstimate) -> None
    def close(self, summary: RunSummary) -> None
```
* `raw.mp4` / `overlay.mp4`: `cv2.VideoWriter` with `mp4v` (fallback `MJPG` → `.avi`), **at the source fps**.
* `log.csv`: one row per **source** frame: `time,frame,wheel,speed` (3 decimals / 1 decimal).
* In live mode, if the processing loop skips a camera frame (stale-frame drop), the recorder still writes that frame to `raw.mp4` and repeats the last command in `log.csv`, so the CSV always matches the original frame rate (FR-5.3).
* Writes happen in a background writer thread with a bounded queue so disk I/O never blocks control.

### 5.8 `pipeline` — The real-time loop
```python
class Pipeline:
    def __init__(self, source, detector, controller, actuator, recorder, cfg): ...
    def run(self, stop_event: threading.Event) -> RunSummary:
        while not stop_event.is_set():
            frame = source.read()
            if frame is None: break
            lane = detector.process(frame)
            cmd  = controller.update(lane, frame.t)
            actuator.send(cmd)
            vis  = draw_overlay(frame.image, lane, cmd, hud)
            recorder.write(frame, vis, cmd, lane)
            stream.publish(vis)              # latest-JPEG buffer for web/desktop
            if race_over(): break
        actuator.stop(); recorder.close(summary)
```
`PipelineThread` wraps `Pipeline` so the web server can start/stop it; parameter changes from the UI are passed via a thread-safe queue and applied at the start of the next cycle.

### 5.9 Threading model
| Thread | Responsibility | Communication |
|---|---|---|
| Main / Flask | HTTP requests, MJPEG streaming | reads `LatestFrameBuffer`, writes `ParamQueue` |
| Pipeline | perception → control → actuator → overlay | owns detector/controller |
| Camera grabber (car mode) | continuously reads stream | `LatestFrameBuffer` (lock + overwrite) |
| Actuator sender (car mode) | sends at fixed rate, watchdog | last `Command` (lock) |
| Recorder writer | encodes videos, writes CSV | bounded `queue.Queue` |

---

## 6. Simulator ↔ Real-World Calibration Design
To make the simulator "as close as possible" (assignment To-Do 4):

| Aspect | Real-world measurement | Simulator parameter |
|---|---|---|
| Track appearance | Top-down photo of the mat, rectified with 4 corners | `texture.png`, `px_per_m` |
| Camera geometry | Height, pitch, FOV, distortion (checkerboard) | `camera.height_m`, `pitch_deg`, `hfov_deg`, `dist` |
| Image quality | Resolution, blur, noise, JPEG artefacts, colour cast of FPV camera | `effects.*` |
| Background | Photo of the classroom at camera height | `background.png` |
| Steering | Turning radius vs. wheel % | `car.max_steer_deg`, steering map |
| Speed | Speed (m/s) vs. speed %, dead-band | `car.speed_map` |
| Dynamics | Step response of steering & speed | `car.tau_steer`, `car.tau_speed` |
| Latency | Photon-to-motion delay | `car.latency_s` |

Procedures: [EDD §4–5](EDD.md#4-car--camera-characterization-experiments).

---

## 7. Configuration (`config/default.yaml`)
Values marked `# MEASURE` must be replaced with measurements of the actual car/track.

```yaml
run:
  source: video            # video | sim | car
  video_path: data/videos/fpv_01.mp4
  realtime: true
  race_seconds: 60
  record: true
  runs_dir: runs

perception:
  proc_size: [320, 240]
  roi_polygon: [[0.0, 1.0], [0.0, 0.55], [1.0, 0.55], [1.0, 1.0]]   # normalized (u, v)
  white:  {s_max: 60,  v_min: 170, adaptive_v_percentile: 97}
  red:    {h_ranges: [[0, 10], [170, 180]], s_min: 90, v_min: 70}
  yellow: {h_range: [18, 35], s_min: 80, v_min: 100, enabled: false}
  ipm:
    src_points: [[100, 240], [220, 240], [190, 150], [130, 150]]   # MEASURE (tools/calibrate_ipm.py)
    bev_size: [200, 300]
    px_per_m: 500                                                  # MEASURE
  lane_mode: road            # road | right_lane | left_lane
  lane_width_m: 0.20         # MEASURE (road or single lane, per lane_mode)
  sliding_window: {n_windows: 9, margin_px: 20, min_pix: 15}
  poly_order: 2
  smoothing_alpha: 0.4
  hold_frames: 8
  x_near_m: 0.10

control:
  wheelbase_m: 0.05          # MEASURE
  max_steer_deg: 30          # MEASURE
  steer_gain: 1.0
  lookahead: {base_m: 0.25, k_speed: 0.3, min_m: 0.15, max_m: 0.50}
  pd: {k_offset: 0.0, k_heading: 0.0}
  speed: {max: 60, min_moving: 25, curve_k: 0.6, curve_kappa_ref: 5.0, steer_k: 0.5, degraded: 30, accel_per_s: 150}
  wheel_rate_per_s: 400      # max change of wheel % per second
  wheel_lowpass_alpha: 0.6
  latency_s: 0.10            # MEASURE (E-3)
  safety: {c_low: 0.35, c_high: 0.5, lost_timeout_s: 0.5, recover_frames: 3}

car:
  stream_url: "rtsp://172.16.11.1/live/ch00_1"   # from naomital/my-car-control
  transport: udp
  address: "172.16.11.1:23458"
  send_hz: 20
  watchdog_timeout_s: 0.3
  stream_timeout_s: 0.5
  stop_burst_count: 10
  stop_burst_interval_s: 0.05
  packet:
    base_hex: "ca 47 d5 00 00 00 00 00 66 80 80 80 00 00 80 99"
    steer_offset: 9
    throttle_offset: 10
    checksum_offset: 14
    checksum_inputs: [9, 10, 11]
  steer: {center: 128, half_range: 64, min: 64, max: 192, trim: 0, invert: false}   # MEASURE polarity & trim
  throttle: {stop: 128, deadband: 138, max: 180}                                    # MEASURE deadband & safe max

sim:
  track: tracks/class_track
  fps: 30
  camera: {height_m: 0.04, pitch_deg: 12, hfov_deg: 110, size: [640, 480], dist: [0, 0, 0, 0]}  # MEASURE
  car:
    tau_steer_s: 0.08        # MEASURE (E-4b)
    tau_speed_s: 0.3         # MEASURE (E-4b)
    latency_s: 0.10          # MEASURE (E-3)
    steer_noise_deg: 0.5
    speed_map: [[0, 0.0], [20, 0.0], [30, 0.4], [60, 0.9], [100, 1.5]]   # [speed %, m/s] MEASURE (E-2)
    a_lat_max: 4.0           # m/s², slip limit
  effects: {blur: 1, noise_std: 4, brightness_jitter: 0.15, jpeg_quality: 70, vignette: 0.3}
  randomize: false
  exit_policy: end           # end | reset
  seed: 0

app:
  host: 0.0.0.0
  port: 8000
  stream_quality: 70
```

---

## 8. Web Application & API

### 8.1 UI layout (single phone screen)
```
┌───────────────────────────────┐
│  🏁 Amazing Race     ● 31 FPS │
│  [ Video ▾ ] [ ▶ START ] [■]  │
│ ┌───────────────────────────┐ │
│ │      live overlay         │ │
│ │   (MJPEG /stream)         │ │
│ └───────────────────────────┘ │
│ Wheel 55%   Speed 60%  Conf ▇▇│
│ Lap 2   Best 21.4 s   ⏱ 37 s │
│ Max speed  ───●──── 60        │
│ Steer gain ────●─── 1.0       │
│ Look-ahead ──●───── 0.25 m    │
│ ┌───────────────────────────┐ │
│ │        🛑  E-STOP          │ │
│ └───────────────────────────┘ │
└───────────────────────────────┘
```

### 8.2 HTTP API
| Method | Path | Body / Query | Response |
|---|---|---|---|
| GET | `/` | – | phone UI (HTML) |
| GET | `/stream` | – | `multipart/x-mixed-replace` MJPEG of overlay |
| GET | `/api/status` | – | `{state, fps, wheel, speed, confidence, lap, best_lap, time_left, source}` |
| POST | `/api/start` | `{source: "video"|"sim"|"car", path?, track?}` | `{ok, run_id}` |
| POST | `/api/stop` | – | `{ok, summary}` |
| POST | `/api/estop` | – | `{ok}` (handled immediately, bypasses param queue) |
| POST | `/api/reset` | – | `{ok}` (leave ESTOP) |
| GET/POST | `/api/params` | `{max_speed?, steer_gain?, lookahead_base?, ...}` | current params |
| GET | `/api/runs` | – | list of run folders + summaries |
| GET | `/runs/<run_id>/<file>` | – | download `raw.mp4`, `overlay.mp4`, `log.csv`, `meta.json` |
| GET | `/api/videos`, `/api/tracks` | – | available inputs |

The UI polls `/api/status` at 5 Hz. All endpoints are local-network only (no authentication; documented limitation).

---

## 9. Error Handling
| Situation | Detection | Reaction |
|---|---|---|
| Video file missing / unreadable | `VideoCapture.isOpened()` false | Error message in UI/CLI, no run started |
| Camera stream lost | no new frame for `stream_timeout` | `StreamLost` → actuator stop, state LOST, UI alert, auto-reconnect attempts |
| Lane lost | `LaneEstimate.valid = false` | Safety FSM (DEGRADED → LOST → stop) |
| Pipeline exception | try/except per cycle | log traceback, actuator stop, run marked failed in `meta.json` |
| Command link failure | send error / no ack | retry; watchdog on car side (if supported) stops car |
| Slow processing | cycle time > budget | HUD warning; stale frames dropped (live) |
| Disk full / writer error | writer thread exception | recording disabled, driving continues, UI warning |

---

## 10. Design Decisions (ADR summary)
| # | Decision | Alternatives | Rationale |
|---|---|---|---|
| D-1 | Classic CV lane detection (color + IPM + polynomial) | CNN segmentation, end-to-end CNN | Explainable, no training data needed, runs on CPU, robust on a high-contrast mat |
| D-2 | Pure Pursuit (+ optional PD) | PID on pixel offset, Stanley, MPC | Geometric, few parameters, naturally handles curves; latency compensation is simple |
| D-3 | Custom homography simulator | Donkey/Unity, CARLA, Webots, Gazebo | Looks like the real mat (uses its photo), tiny, pure Python, fast headless tuning — see [SIM_REVIEW](SIM_REVIEW.md) |
| D-4 | Flask + MJPEG | FastAPI + WebRTC, native app | Simplest stack working on every phone browser |
| D-5 | Single YAML config | many CLI flags | Students tweak one readable file |
| D-6 | Commands in % at all interfaces | radians / native PWM | Matches assignment ("Wheel 55%"); car-specific mapping isolated in actuator |
