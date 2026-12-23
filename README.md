# 🏁 The Amazing Race — Real-time Autonomous Control of an FPV RC Car

> Ex4 · Ariel University · End-to-end autonomous driving framework for a mini RC car
> **Goal:** drive as many laps as possible in **1 minute** using only the car's FPV video — no human in the loop — without leaving the lane.

<!-- Replace with real demo GIFs once recorded -->
| Real FPV + overlay | Simulator | Phone app |
|---|---|---|
| *(docs/media/overlay_demo.gif)* | *(docs/media/sim_demo.gif)* | *(docs/media/app.png)* |

---

## 1. Problem Definition

A mini RC car carries a small FPV (first-person-view) camera. Its video is streamed to a computer.
We must build a **real-time closed control loop**:

```
camera frame ──► detect lane ──► compute center line ──► compute Wheel % & Speed % ──► send to car
     ▲                                                                                  │
     └──────────────────────────────── car moves ◄──────────────────────────────────────┘
```

* **Wheel** – steering command in percent: `0% = full left`, `50% = straight`, `100% = full right`
  (e.g. `55%` = slightly right).
* **Speed** – throttle command in percent: `0% = stop`, `100% = max`. **No reverse.**

**Pass criterion:** one full lap of the given track in **under 60 s** without leaving the lane.
**Competition criterion:** maximum number of laps in 60 s without leaving the lane.

## 2. Scope

### In scope
| # | Component | Description |
|---|---|---|
| 1 | **Video analysis (perception)** | Detect lane boundaries in FPV video, compute the lane center line, mark it in **yellow**. |
| 2 | **Controller** | Convert lane geometry into Wheel % and Speed % commands, with fail-safe. |
| 3 | **Overlay & recorder** | Draw center line + `Wheel: XX% Speed: YY%` on video; save original video, overlay video and a CSV `<time, frame, wheel, speed>` at the original frame rate. |
| 4 | **Simulator** | FPV car simulator that looks and behaves as close as possible to the real car/track (built from a photo of the real track mat). |
| 5 | **Car interface** | Send commands to the physical RC car; emergency stop & watchdog. |
| 6 | **Web app (KISS)** | Smartphone-friendly web page: choose source, Start/Stop, E-STOP, live overlay, tuning sliders. |
| 7 | **Training & benchmark** | Automatic parameter tuning in simulation + benchmarks on simulation and real videos. |
| 8 | **Testing** | Unit, integration, system, performance and field tests. |

### Out of scope
* Reverse driving, obstacle avoidance, multi-car interaction/overtaking.
* Changing the RC car hardware beyond what is required to send commands.
* End-to-end deep learning as the primary method (optional extension only).

## 3. Quick Start (Docker)

All development, simulation, training, and real-car execution run inside the project's Docker container.

> **Prerequisite:** Make sure **Docker Desktop** (or the Docker daemon on Linux) is open and running before executing the commands below.

1. Clone the repository (skip if you already have the folder):
```powershell
git clone https://github.com/YTz03/Autonomous-RC-Car.git
```

2. Enter the project folder:
```powershell
cd Autonomous-RC-Car
```

3. Build and start the container (once):
```powershell
docker compose up -d --build
```

### A. Train the Driving Algorithm (Headless Evolutionary Trainer)
Optimizes `DrivingController` software parameters across **all 4 tracks** (the two real boards, each in both directions) (`white`, `white_reverse`, `pink`, `pink_reverse`) with zero `.mp4` clutter during training:

```bash
docker compose exec app python -m autonomous_rc_car.training
```

- **Interactive prompts**: asks for cars per generation (recommended `12–24`) and a computing resource profile (`Standard`, `Balanced`, `Max Speed` across all CPU cores + fast `320×180` render, or `Custom`).
- **Continuous & resumable**: runs continuously until you press **`Ctrl+C`** (immediate emergency stop that terminates workers and preserves all progress). Re-running automatically resumes from the highest saved generation in `runs/training/generations/`.
- **Saved outputs (`runs/training/`)**:
  - `original_config.yaml` — untouched baseline before training
  - `best_config.yaml` — overall highest-scoring algorithm found
  - `history.csv` — per-generation score, distance, laps, and lane exits
  - `generations/gen_XXX_best.yaml` — keeps the last 5 generations plus an adaptive stride (every 10 up to gen 100, every 20 up to gen 200, every 30 up to gen 300, etc.)

### B. Run the Simulator (Interactive Track & Algorithm Picker)
```bash
docker compose exec app python -m autonomous_rc_car --source sim
```

- **Interactive prompts**: lets you choose a single track (`white`, `white_reverse`, `pink`, `pink_reverse`) or **All available tracks**, and pick which algorithm to test (`Default`, `Original baseline`, `Best trained`, or any saved generation).
- **Non-interactive example**:
  ```bash
  docker compose exec app python -m autonomous_rc_car --source sim --track all --config runs/training/best_config.yaml --no-prompt
  ```
- Each simulated track run creates `runs/sim_<track>_<algorithm>/` containing:
  - `raw.mp4` — first-person view (FPV) without HUD
  - `overlay.mp4` — FPV with yellow lane center line + Wheel/Speed HUD
  - `topdown.mp4` — top-down bird's-eye view with start/finish line, scaled rectangular car footprint, live timer, lap counter, and exit counter
  - `log.csv` — one row per frame: `time,frame,wheel,speed`
  - `meta.json` — configuration snapshot and `race_telemetry` summary

### C. Drive the Real RC Car

Verify Wi-Fi / RTSP camera connectivity to the RC car:
```powershell
docker compose exec app python -m autonomous_rc_car --source car --check
```

Dry-run (vision + controller + recording with 0 UDP packets sent):
```powershell
docker compose exec app python -m autonomous_rc_car --source car --dry-run
```

Manual terminal driving mode (bench / steering-trim testing):
```powershell
docker compose exec app python -m autonomous_rc_car --source car --manual
```

Autonomous driving (optionally with a trained algorithm):
```powershell
docker compose exec app python -m autonomous_rc_car --source car --config runs/training/best_config.yaml
```

### D. Analyze a Recorded Video & Run Tests

Analyze a recorded FPV video:
```powershell
docker compose exec app python -m autonomous_rc_car --source video --video data/videos/4.mp4
```

Run the test suite:
```powershell
docker compose exec app pytest
```

### E. Stop Docker & Reclaim Resources

Stop the container:
```powershell
docker compose down
```

On Windows, quit **Docker Desktop** from the system tray and run:
```powershell
wsl --shutdown
```

Example `log.csv`:
```csv
time,frame,wheel,speed
0.000,0,50.0,0.0
0.033,1,52.4,35.0
0.067,2,55.1,40.0
```

## 4. Repository Structure

```
autonomous-rc-car/
├── README.md                 ← you are here
├── Dockerfile
├── docker-compose.yml
├── .gitignore
├── pyproject.toml
├── uv.lock
├── run.py                    ← single entry point (web app + CLI)
├── config/default.yaml       ← all tunable parameters
├── docs/                     ← all project documentation (see below)
├── src/autonomous_rc_car/
│   ├── sources/              ← video file / simulator / car camera frame sources
│   ├── perception/           ← lane detection
│   ├── control/              ← steering & speed controller, fail-safe
│   ├── actuators/            ← null / simulator / real-car command senders
│   ├── sim/                  ← FPV simulator (track, camera, car model)
│   ├── viz/                  ← overlay drawing
│   ├── io/                   ← recorder (videos + CSV + meta)
│   ├── app/                  ← web server + phone UI
│   └── pipeline.py           ← the real-time loop
├── tools/                    ← calibration, tuning, benchmarks, labeling
├── tracks/                   ← simulator tracks (texture + mask + centerline)
├── data/videos/              ← provided FPV videos
├── tests/                    ← pytest test-suite
└── runs/                     ← generated race recordings
```

## 5. Documentation

| Document | Purpose |
|---|---|
| [docs/README.md](docs/README.md) | Documentation index |
| [docs/SRS.md](docs/SRS.md) | **Software Requirements Specification** – what the system must do |
| [docs/SDD.md](docs/SDD.md) | **Software Design Document** – architecture, modules, interfaces |
| [docs/ALGORITHMS.md](docs/ALGORITHMS.md) | Lane detection, control, simulator and tuning algorithms (with math) |
| [docs/EDD.md](docs/EDD.md) | **Experiment Design Document** – training mechanism, benchmarks, race protocol |
| [docs/STD.md](docs/STD.md) | **Software Test Document** – test strategy, test cases, traceability |
| [docs/SIM_REVIEW.md](docs/SIM_REVIEW.md) | Technical review of related simulators |
| [docs/RESULTS.md](docs/RESULTS.md) | Race results & conclusions |

## 6. Assignment Progress

| To-Do (assignment) | Status | Where |
|---|---|---|
| 1. Repository, problem & scope | ✅ | this README |
| 2. SRS | ✅ | [SRS](docs/SRS.md) |
| 3. Technical review of simulations | ✅ | [SIM_REVIEW](docs/SIM_REVIEW.md) |
| 4. Optimal simulation | ⬜ | `src/autonomous_rc_car/sim/`, [SDD §6](docs/SDD.md) |
| 5. Control loop in simulation | ⬜ | `src/autonomous_rc_car/control/` |
| 6. Overlay on real video | ⬜ | `src/autonomous_rc_car/viz/` |
| 7. Training mechanism & benchmark | ✅ (design) | [EDD](docs/EDD.md) |
| 8. Testing strategy | ✅ (design) | [STD](docs/STD.md) |
| 9. Races recorded (raw, overlay, CSV) | ⬜ | `runs/`, [RESULTS](docs/RESULTS.md) |
| 10. Live demo in class | ⬜ | [RESULTS](docs/RESULTS.md) |
| 11. Conclusions | ⬜ | [RESULTS](docs/RESULTS.md) |

Preliminary gates (needed to receive the car):
- [ ] **Gate 2a** – real-time yellow center line + Wheel/Speed on a provided FPV video
- [ ] **Gate 2b** – same controller driving in a simulator that resembles the real video

## 7. Team

| Name | Role | Email |
|---|---|---|
| *TBD* | Perception & overlay | |
| *TBD* | Simulator, tuning & benchmark | |
| *TBD* | Control, car interface & web app | |

## 8. License
MIT (educational use).
