# Experiment Design Document (EDD)
**Project:** The Amazing Race · **Version:** 1.0
**Covers assignment To-Do:** #4 (sim fidelity), #7 (training mechanism & benchmark), #9 (races & recording), #10 (demo)
**Related:** [SRS](SRS.md) · [ALGORITHMS](ALGORITHMS.md) · [STD](STD.md) · [RESULTS](RESULTS.md)

---

## 1. Purpose
This document defines **every experiment** we run: how we measure the real car and camera, how we make the simulator match reality, how we train (tune) the system, how we benchmark it in simulation and on real videos, and how races and the class demo are conducted and recorded. The goal is that results are **measurable, repeatable and honest**.

## 2. Experiment Map
```mermaid
flowchart LR
    E1["E-1 Steering map"] --> SIM["Calibrated simulator"]
    E2["E-2 Speed map"] --> SIM
    E3["E-3 Latency"] --> SIM
    E4["E-4 Camera calibration"] --> SIM
    SIM --> E5["E-5 Sim-to-real validation"]
    D1["Real FPV videos"] --> B1["B-1 Perception benchmark"]
    B1 --> T1["Stage 1: perception tuning"]
    E5 --> T2["Stage 2: controller tuning in sim"]
    T1 --> T2
    T2 --> B2["B-2 Closed-loop sim benchmark"]
    B2 --> T3["Stage 3: real-car fine-tuning"]
    T3 --> R["R: Races (B-3)"]
    R --> DEMO["Class demo"]
```

## 3. Setup

### 3.1 Hardware & environment
| Item | Specification (fill in) |
|---|---|
| RC car | model: ___ , wheelbase: ___ m, track width: ___ m |
| FPV camera | resolution: ___ , fps: ___ , stream type: ___ |
| Laptop | CPU: ___ , RAM: ___ , OS: ___ |
| Network | Wi-Fi channel / band: ___ |
| Track mat | size: ___ × ___ m, lane width (road): ___ m, single lane: ___ m |
| Lighting | room, time of day, lights on/off |
| Battery | type, charge level at start of each session |

### 3.2 Software
Exact versions are recorded automatically in every `meta.json` (git commit, Python, OpenCV, config hash).

### 3.3 Datasets
| ID | Dataset | Content | Use |
|---|---|---|---|
| D-1 | Provided FPV videos | all videos from the course folder (`data/videos/`) | perception development & benchmark |
| D-2 | Labeled frames | ≥ 50 frames per video: uniform sampling + hard cases (sharp curves, glare, blur); per frame the lane-center x-pixel at 5 fixed image rows, labeled with `tools/label_frames.py` → `data/videos/labels/*.json` | B-1 ground truth |
| D-3 | Simulator tracks | **T1** class-track replica (train), **T2** oval (train), **T3** hairpin/S-curve (train), **T4** held-out layout, e.g. the second assignment layout or a mirrored T1 (test only) | tuning & B-2 |
| D-4 | Real race recordings | `runs/*_car/` (raw, overlay, CSV, debug, meta) | B-3, offline analysis |

Rule: **T4 and the D-2 test split are never used for tuning** (avoid over-fitting to one track, since "the actual track may change").

---

## 4. Car & Camera Characterization Experiments

### E-1 Steering map
**Goal:** relation wheel % → steering angle δ (and trim).
**Procedure:** for wheel ∈ {0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100} drive at low constant speed (e.g. 30 %) for 2 full circles; measure circle diameter $D$ on the floor (tape marks). Repeat 2×.
**Computation:** $R = D/2$, $\delta = \arctan(L/R)$. Fit a linear (or piecewise-linear) map; the wheel value giving a straight line is the **trim**.
**Output:** `car.steer` (sim and car config), `control.max_steer_deg`.

### E-2 Speed map
**Goal:** relation speed % → real speed (m/s) and motor dead-band.
**Procedure:** for speed ∈ {10, 20, …, 100} measure the time to cover a 2 m straight after a 1 m run-up (phone video at 60/240 fps); 3 repetitions each; note the lowest % that moves the car (dead-band). Record battery level.
**Output:** speed-map table (`sim.car.speed_map`), `control.speed.min_moving`, `car.throttle.deadband`.

### E-3 End-to-end latency
**Goal:** measure τ = photon → car reaction.
1. **Camera + stream latency:** point the FPV camera at the laptop screen displaying a millisecond clock (`tools/latency_clock.py`). The program receiving the stream shows the received frame next to the live clock; a screenshot (or automatic OCR-free method: the clock is drawn as a binary code pattern) gives `t_now − t_in_frame`. 20 samples → mean, p95.
2. **Command → motion latency:** the program toggles the steering between 30 % and 70 % every 2 s and flashes a white square on screen at the moment of sending; a phone films both the screen and the wheels at 240 fps; latency = frames between flash and wheel motion start ÷ 240. 10 samples.
3. **Processing latency:** logged per frame by the pipeline.
**Output:** τ = sum of the three means → `control.latency_s`, `sim.car.latency_s`. Acceptance NFR-3: ≤ 150 ms.

### E-4 Camera calibration
**Intrinsics & distortion:** print a checkerboard (9×6, 2.5 cm squares), capture ≥ 20 views through the FPV stream, run `tools/calibrate_camera.py` (OpenCV `calibrateCamera`, or the fisheye model if HFOV > 120°). Report the reprojection error (< 1 px target).
**Extrinsics:** measure camera height $h$ (ruler) and mount offset $d$; estimate pitch θ by placing a rectangle of known size on the mat in front of the car and fitting the IPM (`tools/calibrate_ipm.py`), which also yields the BEV homography.
**Output:** `sim.camera.*`, `perception.ipm.*`.

### E-4b Actuator step response (optional)
From 240 fps video, measure the 63 % rise time of steering (wheel step 50 → 80 %) and of speed (0 → 60 %) → `tau_steer_s`, `tau_speed_s`.

---

## 5. Simulator Fidelity (E-5 Sim-to-Real Validation)
**Goal:** prove that "the simulation is as close as possible to the physical video" (assignment 2b, NFR-13).

### 5.1 Visual similarity
1. Place the real car at 5 marked poses on the mat (straight, entry of curve, mid-curve, near edge, angled); record one frame each.
2. Render the simulator at the same poses (`tools/sim2real_compare.py`).
3. Apply the **same** marking segmentation to both images; compute **IoU** of the binary marking masks inside the ROI.
4. Grid-search pitch (±5°), height (±20 %), HFOV (±10°) to maximize mean IoU; keep the best.
5. Compare the mean HSV of road and marking pixels; adjust `effects` color gains.

| Metric | Target |
|---|---|
| Mean marking-mask IoU (5 poses) | ≥ 0.6 |
| Horizon row difference | ≤ 5 % of image height |
| Lane width in image at bottom row | within 10 % |

**Deliverable:** side-by-side image grid (real | sim | mask overlay) in `docs/media/sim2real.png` and a side-by-side video of the same controller on a real video and in the sim.

### 5.2 Behavioural similarity
Run the same controller and parameters at speed 40 % and 60 % on the real car and in the simulator (T1). Compare from `debug.csv`:
* oscillation period and amplitude of $e_y$ on the straights (target: within 25 %),
* lap time (target: within 15 %),
* speed at which the first exit occurs (sim must not be more optimistic than reality by > 10 %).
If they differ, adjust latency, actuator lags and the speed map (in that order) and repeat.

---

## 6. Training Mechanism

"Training" = staged parameter tuning (details and math in [ALGORITHMS §5](ALGORITHMS.md#5-training-parameter-tuning)).

### 6.1 Overview
| Stage | Where | What is tuned | Data | Method | Exit criterion |
|---|---|---|---|---|---|
| 1 | Real videos | color thresholds, ROI, IPM, lane width | D-2 train split | grid search, objective: detection rate − λ·error | B-1 targets met on the train split |
| 2 | Simulator | look-ahead, gains, speed policy, smoothing | T1–T3 + domain randomization | random search → local refinement → robustness selection → speed ladder | 0 exits on T4 (10 seeds) |
| 3 | Real car | trim, latency, max speed | practice track | speed ladder with 3-lap confirmation | 3 consecutive clean laps |

### 6.2 Stage 1 — perception tuning
* Split D-2 into 70 % train / 30 % test **by video** (not by frame).
* Grid: `white.s_max` ∈ {40, 50, 60, 70}, `adaptive_v_percentile` ∈ {94, 96, 97, 98}, `red.s_min` ∈ {70, 90, 110}, ROI top ∈ {0.5, 0.55, 0.6}.
* Choose the configuration maximizing `detection_rate − 2·mean_error_norm`; report the test-split result in B-1.

### 6.3 Stage 2 — evolutionary controller training in the simulator
Implemented in `src/autonomous_rc_car/training/` (`python -m autonomous_rc_car.training`):

* **Software-only parameter genome (`genome.py`)**: Mutates only `ControlConfig` software parameters (`k_offset`, `k_heading`, `k_curvature`, software throttle `%` targets `min_speed`/`max_speed`, speed penalties, smoothing, slew rates, and confidence thresholds) within safe bounds and ordering invariants (`min_speed <= max_speed`, `min_confidence < caution_confidence`). Physical hardware parameters (`sim.max_speed_mps`, `sim.wheelbase_m`, `control.max_steer_rad`, `car.throttle_*`) are never mutated.
* **Multi-track headless evaluation (`trainer.py`)**: Every candidate in every generation is evaluated headlessly (zero `.mp4` or per-car `log.csv` clutter) across **all 4 built-in tracks** (`oval`, `s_curve`, `hairpin`, `tight_circuit`) with early off-track termination (`max_off_track_frames = 25`), optional fast `320×180` training render, and multi-core `ProcessPoolExecutor` parallelism.
* **Fitness scoring (`scoring.py`)**: Mean score across all evaluated tracks:
  $$\text{score} = 10.0 \cdot \text{distance\_m} + 100.0 \cdot \text{laps} - 1.5 \cdot \text{elapsed\_s} - 150.0 \cdot \text{lane\_exits} - 5.0 \cdot \text{off\_track\_frames} - 10.0 \cdot \text{mean\_abs\_offset\_m}$$
* **Elitism, continuous execution & emergency stop**: Keeps the top `elite_count` candidates each generation, fills the rest with Gaussian mutations, and runs continuously until **`Ctrl+C`** (immediate worker termination with all completed progress preserved).
* **Outputs & adaptive retention (`runs/training/`)**:
  * `original_config.yaml` — untouched baseline saved before training.
  * `best_config.yaml` — overall highest-scoring algorithm found.
  * `history.csv` — per-generation best/mean score, distance, laps, and lane exits.
  * `generations/gen_XXX_best.yaml` — retains the last 5 generations plus an adaptive stride (every 10 up to gen 100, every 20 up to gen 200, every 30 up to gen 300, etc.). Re-running automatically resumes from the highest remaining saved generation.

### 6.4 Stage 3 — real-car fine-tuning
1. Start at 60 % of the sim-selected `speed.max`.
2. Check the straight-line drift → adjust `car.steer.trim`.
3. If the car oscillates (weaving) → increase look-ahead or `latency_s` by 20 ms steps; if it cuts corners → decrease look-ahead.
4. Increase `speed.max` by 5 % after every 3 consecutive clean laps; on the first exit go back one step and **lock** the configuration (commit with tag `race-config-vX`).

---

## 7. Benchmarks

### B-1 Perception benchmark (real videos)
`python tools/benchmark_video.py --videos data/videos --labels data/videos/labels`

| Metric | Definition | Target |
|---|---|---|
| Detection rate | % frames with confidence ≥ 0.5 | ≥ 95 % |
| Center error (px) | mean / p95 of \|x_pred − x_label\| over the 5 rows | report |
| Normalized center error | center error ÷ lane width in pixels at that row | ≤ 10 % mean |
| Jitter | std of frame-to-frame change of $e_y$ on straight segments | report (lower is better) |
| Processing FPS | frames ÷ processing time | ≥ 30 |

Per-video results + overall; failure examples saved to `bench/b1/failures/`.

### B-2 Closed-loop simulator benchmark
`python tools/benchmark_sim.py --tracks T1 T2 T3 T4 --seeds 10 --config <cfg>`

| Metric | Definition |
|---|---|
| Laps / 60 s | completed laps (+ progress fraction) |
| Best / mean lap time | s |
| Exits | count of lane exits (target 0) |
| Mean / max \|e_y\| | **ground-truth** lateral error from the simulator (m and % of lane width) |
| Steering smoothness | mean \|Δwheel\| per frame (%) |
| Robustness | % of seeds with 0 exits |
| Degraded / lost time | % frames in DEGRADED / LOST |

**Baselines** (same tracks and seeds):
| ID | Controller |
|---|---|
| BL-1 | Proportional steering on image-space center offset, constant speed 40 % |
| BL-2 | Pure Pursuit, constant speed 40 % |
| OURS | Pure Pursuit + latency compensation + curvature speed policy (tuned) |
| (opt) BC | Behavioral-cloning CNN (ALGORITHMS §5.4) |

**Ablations:** OURS without latency compensation; without speed policy (constant max safe speed); without domain randomization during tuning.

### B-3 Real-car race benchmark
Same metrics as B-2 where measurable (laps, lap times, exits, smoothness, confidence), from race recordings and the external observer. ≥ 5 races per configuration; report **all** races (mean ± std, best).

### B-4 Real-video control consistency (sanity)
On the provided videos (open loop), check that commands are plausible: wheel > 50 % on right bends and < 50 % on left bends (manually annotated bend segments), speed lower in bends than on straights. Metric: % of bend frames with the correct steering sign (target ≥ 95 %).

---

## 8. Race Protocol (R)

### 8.1 Pre-race checklist
- [ ] Battery fully charged (record level)
- [ ] Stream connected; HUD shows ≥ 30 FPS; confidence > 0.7 at the start position
- [ ] E-STOP tested (wheels stop within 0.2 s)
- [ ] Trim check on a 1 m straight
- [ ] Race config committed and tagged; `meta.json` will record the commit
- [ ] External camera (phone on tripod) recording the whole track
- [ ] Recording enabled in the app

### 8.2 Procedure
1. Place the car at the start line, in the lane, in the driving direction.
2. Start the external video; announce run ID.
3. Press **START** in the phone app → 60 s race timer starts at the first non-zero speed command. **No human input until the timer ends** (except E-STOP for safety, which counts as a failed run).
4. After 60 s the car stops automatically; the run folder is finalized.
5. Observer fills in the race log (below). Lane-exit definition follows the official class rules (OI-4); default: any wheel fully outside the lane boundary.

### 8.3 Race log (`runs/race_log.csv`)
| Field | Example |
|---|---|
| run_id | 20261220_141503_car |
| date / session | 2026-12-20 TA session |
| track | class layout A |
| config tag | race-config-v3 |
| battery % | 100 |
| laps (observer) | 3 |
| laps (system) | 3 |
| exits | 0 |
| best lap (s) | 17.8 |
| notes | slight weave after the hairpin |

### 8.4 Recording specification (assignment To-Do 9)
Each run folder contains:

| File | Spec |
|---|---|
| `raw.mp4` | original FPV frames, original resolution and frame rate, unmodified |
| `overlay.mp4` | same frames + yellow center line + `Wheel: XX%` `Speed: YY%` + HUD |
| `log.csv` | `time,frame,wheel,speed` — **exactly one row per frame of `raw.mp4`** |
| `debug.csv` | `time,frame,offset_m,heading_rad,curvature,confidence,state,proc_ms` |
| `meta.json` | config snapshot, git commit, source, date, summary (laps, exits, fps) |
| `external.mp4` | (manually added) external view of the race |

Integrity check (automated, test IT-02): `frames(raw.mp4) == frames(overlay.mp4) == rows(log.csv)`.

---

## 9. Class Demo Plan (To-Do 10)
| Step | Time | Content |
|---|---|---|
| 1 | 1 min | Problem and architecture (one slide) |
| 2 | 1 min | Gate 2a: real FPV video with live overlay |
| 3 | 1 min | Gate 2b: simulator, side-by-side with a real frame |
| 4 | 2 min | **Live race**: phone app → START → 60 s autonomous driving, overlay shown on the projector |
| 5 | 1 min | Show the recorded files (raw, overlay, CSV) and the results table |

Backup: if the live race fails due to external factors (Wi-Fi, battery), show the best recorded race (all files) and repeat after resolving. The demo is filmed by a team member (external view) + screen recording (overlay).

---

## 10. Analysis & Reporting
* `tools/analyze_run.py <run>` → plots: wheel & speed vs. time, $e_y$ & confidence vs. time, lap-time bars, state timeline.
* `tools/aggregate.py runs/` → summary table (mean ± std per configuration) used in [RESULTS](RESULTS.md).
* Statistical comparison of OURS vs. baselines in B-2: mean laps with 95 % confidence interval over seeds.

## 11. Threats to Validity
| Threat | Mitigation |
|---|---|
| Battery level changes speed | Record battery, charge before each session, re-check E-2 occasionally |
| Lighting differs between practice and race | Adaptive thresholds, randomization, quick perception check before racing |
| Over-fitting to one track | Held-out T4, held-out video split |
| Wi-Fi interference / latency spikes | Measure latency at the venue, fixed channel, watchdog |
| Track mat wrinkles / position changes | Tape the mat down; re-photograph for the sim if changed |
| Observer error in counting laps/exits | External video + system lap counter |
