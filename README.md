# 🏁 The Amazing Race — Real-time Autonomous Control of an FPV RC Car

> Ex4 · Ariel University · End-to-end autonomous driving framework for a mini RC car
> **Goal:** drive as many laps as possible in **1 minute** using only the car's FPV video — no human in the loop — without leaving the lane.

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
| 2 | **Controller** | Plan the line and speed through the road ahead, give Wheel % and Speed % commands, with fail-safe. |
| 3 | **Overlay & recorder** | Draw center line + `Wheel: XX% Speed: YY%` on video; save original video, overlay video and a CSV `<time, frame, wheel, speed>` at the original frame rate. |
| 4 | **Simulator** | FPV car simulator of our two real boards in their rooms, built from photos, taking the same commands as the real car. |
| 5 | **Car interface** | Camera stream and commands of the physical RC car; manual driving, emergency stop & watchdog. |
| 6 | **Web app (KISS)** | Smartphone-friendly web page: choose source, Start/Stop, E-STOP, live view, manual driving, settings, recorded runs. |
| 7 | **Training & benchmark** | Measures the controller on the simulator and trains its settings overnight. Built, with one 8-hour training run. |
| 8 | **Testing** | Automated unit and integration tests; system, performance and field tests. |

### Out of scope
* Reverse driving, obstacle avoidance, multi-car interaction/overtaking.
* Changing the RC car hardware beyond what is required to send commands.
* End-to-end deep learning as the primary method (optional extension only).

## 3. Quick Start (Docker)

All development, simulation, and real-car execution run inside the project's Docker container.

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

### A. Run the Simulator (Interactive Track Picker)
```bash
docker compose exec app python -m autonomous_rc_car --source sim
```

- **Interactive prompt**: lets you choose a single track (`white`, `white_reverse`, `pink`, `pink_reverse`: the two real boards, each in both directions) or all of them. Use `--config <file>` to simulate a different controller configuration (default: `config/default.yaml`).
- The simulated camera picture goes through the same lane detection and controller as the real car.
- **Non-interactive example**:
  ```bash
  docker compose exec app python -m autonomous_rc_car --source sim --track all --no-prompt
  ```
- Each simulated track run creates `runs/sim_<track>/` containing:
  - `raw.mp4` — first-person view (FPV) without HUD
  - `overlay.mp4` — FPV with yellow lane center line + Wheel/Speed box
  - `topdown.mp4` — view from above with the car, its path, timer, lap and exit counters
  - `log.csv` — one row per frame: `time,frame,wheel,speed`
  - `meta.json` — configuration snapshot and `race_telemetry` summary
- A second run of the same track gets a number (`runs/sim_white_01/`). Useful options: `--seed`, `--no-realism`, `--max-duration`, `--no-record`.
- Command-line runs are not paced to the clock. To watch a drive live, use the web app.

### B. Drive the Real RC Car

Verify Wi-Fi / RTSP camera connectivity to the RC car:
```powershell
docker compose exec app python -m autonomous_rc_car --source car --check
```

Dry-run (vision + controller + recording with 0 UDP packets sent):
```powershell
docker compose exec app python -m autonomous_rc_car --source car --dry-run
```

Manual terminal driving mode (bench / steering-trim testing; `--no-camera` drives without video):
```powershell
docker compose exec app python -m autonomous_rc_car --source car --manual
```

Autonomous driving (`Ctrl+C` stops):
```powershell
docker compose exec app python -m autonomous_rc_car --source car
```

`config/default.yaml` sets `car.steer_trim: -21` for the car we use now; another car needs its own value. On macOS, Docker needs the Local Network permission to reach the car. On macOS and Linux `./drive.sh` starts the container and passes the options on, for example `./drive.sh --check`.

### C. Web App

```bash
docker compose exec app python -m autonomous_rc_car --web
```

Open `http://localhost:8000` on the computer, or `http://<computer-ip>:8000` from a phone on the same Wi-Fi.

### D. Analyze a Recorded Video & Run Tests

Analyze a recorded FPV video:
```powershell
docker compose exec app python -m autonomous_rc_car --source video --video tests/data/videos/4.mp4
```

Run the test suite:
```powershell
docker compose exec app pytest
```

### E. Measure and Train the Controller Settings

Measure the settings in `config/default.yaml` on all tracks (a table of finished laps, clean laps and lap times):
```bash
docker compose exec app python -m autonomous_rc_car.training_benchmark measure
```

Check that the training works (a few minutes; it never recommends settings):
```bash
docker compose exec app python -m autonomous_rc_car.training_benchmark train --trial
```

Full training with its exam (up to about 8 hours; `Ctrl+C` stops it, `train --continue` goes on):
```bash
docker compose exec app python -m autonomous_rc_car.training_benchmark train --hours 8
```
The next long training is planned as `--hours 2.5` in GitHub Codespaces (about 5 rounds).

Read `report.md` in the newest folder of `trainings/`. Then, only if you agree:
```bash
docker compose exec app python -m autonomous_rc_car.training_benchmark accept
```
`accept` asks for a yes and writes the 8 trained numbers into `control:`. `undo` puts the numbers from before back. Nothing changes until you accept. Long trainings are meant to run in GitHub Codespaces; see [EDD §6](docs/EDD.md#6-training-mechanism).

### F. Stop Docker & Reclaim Resources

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
├── .dockerignore
├── drive.sh                  ← start the container and run the program
├── pyproject.toml
├── uv.lock
├── config/default.yaml       ← all tunable parameters
├── docs/                     ← all project documentation (see below)
├── specs/                    ← one specification per feature
├── src/autonomous_rc_car/
│   ├── cli.py                ← command line entry point
│   ├── core_pipeline/        ← real-time loop, configuration, frame sources, recorder
│   ├── lane_perception/      ← road detection, lap counting, overlay drawing
│   ├── driving_controller/   ← line and speed planning, fail-safe
│   ├── training_benchmark/   ← measure and train the controller settings
│   ├── fpv_simulator/        ← FPV simulator of the two real boards in their rooms
│   ├── car_bridge/           ← car camera, command sender, manual driving
│   └── web_app/              ← web server + phone UI
├── tests/                    ← pytest test-suite; recorded FPV video in data/videos/4.mp4
├── runs/                     ← generated run recordings (not in git)
└── trainings/                ← training folders (not in git)
```

## 5. Documentation

| Document | Purpose |
|---|---|
| [docs/README.md](docs/README.md) | Documentation index |
| [docs/SRS.md](docs/SRS.md) | **Software Requirements Specification** – what the system must do |
| [docs/SDD.md](docs/SDD.md) | **Software Design Document** – architecture, modules, interfaces |
| [docs/ALGORITHMS.md](docs/ALGORITHMS.md) | Lane detection, control and simulator algorithms (with math) |
| [docs/EDD.md](docs/EDD.md) | **Experiment Design Document** – measurements, benchmarks, race protocol, training of the controller settings |
| [docs/STD.md](docs/STD.md) | **Software Test Document** – test strategy, test cases, traceability |
| [docs/SIM_REVIEW.md](docs/SIM_REVIEW.md) | Technical review of related simulators |
| [docs/RESULTS.md](docs/RESULTS.md) | Race results & conclusions |

## 6. Assignment Progress

| To-Do (assignment) | Status | Where |
|---|---|---|
| 1. Repository, problem & scope | ✅ | this README |
| 2. SRS | ✅ | [SRS](docs/SRS.md) |
| 3. Technical review of simulations | ✅ | [SIM_REVIEW](docs/SIM_REVIEW.md) |
| 4. Optimal simulation | ✅ built and compared with a real drive | `src/autonomous_rc_car/fpv_simulator/`, [SIM_REVIEW](docs/SIM_REVIEW.md) |
| 5. Control loop in simulation | ✅ clean laps on the white board in both directions ([RESULTS](docs/RESULTS.md#5-b-2-closed-loop-simulator-benchmark)) | `src/autonomous_rc_car/driving_controller/` |
| 6. Overlay on real video | ✅ | `src/autonomous_rc_car/lane_perception/overlay.py` |
| 7. Training mechanism & benchmark | ✅ training built, 8-hour training run; benchmarks in the simulator and on real video | [EDD](docs/EDD.md), [RESULTS](docs/RESULTS.md) |
| 8. Testing strategy | ✅ all 265 tests pass | [STD](docs/STD.md) |
| 9. Races recorded (raw, overlay, CSV) | ✅ clean real lap in about 39 s (program of 2026-12-23) | `runs/`, [RESULTS](docs/RESULTS.md#6-b-3-real-car-laps) |
| 10. Live demo in class | ⬜ planned for 2026-12-27 | [EDD](docs/EDD.md), [RESULTS](docs/RESULTS.md#7-class-demo) |
| 11. Conclusions | ✅ written; demo result to be added | [RESULTS](docs/RESULTS.md#8-conclusions) |

Preliminary gates (needed to receive the car):
- [x] **Gate 2a** – yellow center line + Wheel/Speed on a recorded FPV video, in real time (our tests)
- [ ] **Gate 2b** – same controller driving in a simulator that resembles the real video (built, laps driven on the white board; the live demo is open)

**Next:** class demo on the white board (planned for 2026-12-27). Later ideas: [RESULTS §10](docs/RESULTS.md#10-lessons-learned--future-work).

**Real car:** a full lap in about 39 s without leaving the lane, on 2026-12-23 with the program of that day. Today's version has not driven a full real lap yet ([RESULTS](docs/RESULTS.md#6-b-3-real-car-laps)).

## 7. Team

| Name | Role | Email |
|---|---|---|
| *TBD* | Perception & overlay | |
| *TBD* | Simulator, tuning & benchmark | |
| *TBD* | Control, car interface & web app | |

## 8. License
MIT (educational use).
