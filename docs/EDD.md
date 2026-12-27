# Experiment Design Document (EDD)
**Project:** The Amazing Race · **Version:** 2.0 · **Updated:** 2026-12-26
**Covers assignment To-Do:** #4 (sim fidelity), #7 (training mechanism & benchmark), #9 (races & recording), #10 (demo)
**Related:** [SRS](SRS.md) · [ALGORITHMS](ALGORITHMS.md) · [STD](STD.md) · [RESULTS](RESULTS.md)

---

## 1. Purpose
This document says how we measure the real car and camera, check the simulator against reality, benchmark the program, and run and record races and the class demo. Measured values are in [RESULTS](RESULTS.md). What was never measured is marked **not measured yet**.

## 2. Experiment Map
```mermaid
flowchart LR
    REC["Recordings from the car"] --> E1["E-1 Steering"]
    REC --> E2["E-2 Speed"]
    REC --> E3["E-3 Latency"]
    REC --> E4["E-4 Camera"]
    E1 --> SIM["Simulator"]
    E2 --> SIM
    E3 --> SIM
    E4 --> SIM
    SIM --> E5["E-5 Sim-to-real check"]
    VID["tests/data/videos/4.mp4"] --> B1["B-1 Perception benchmark"]
    SIM --> B2["B-2 Simulator laps"]
    B1 --> T["Training (built, one long run done)"]
    B2 --> T
    B2 --> B3["B-3 Real-car races"]
    B3 --> DEMO["Class demo"]
```

## 3. Setup

### 3.1 Hardware & environment
| Item | Value |
|---|---|
| RC car | Wi-Fi RC car of the course, 2.5 cm wide; no motion sensors; USB only charges |
| FPV camera | on the car, about 25 pictures/s; `tests/data/videos/4.mp4` is 848×478 at 25.04 fps |
| Link | the car's own Wi-Fi (`172.16.11.1`): video over RTSP (TCP 554), commands over UDP (port 23458) at 20 Hz |
| Computer | the owner's Mac, running the program in Docker |
| Boards | a white and a pink board; 10 cm from solid line to solid line. A colored dark mat can also be raced on |
| Wi-Fi channel, lighting, battery level | not recorded yet; write them down at every session |

### 3.2 Software
The program runs in the project's Docker container (Python 3.11, OpenCV). Every recorded run saves its settings in `meta.json`. The git commit is **not** saved, so write it down by hand.

### 3.3 Datasets
| ID | Dataset | Content | Use |
|---|---|---|---|
| D-1 | Recorded FPV video | `tests/data/videos/4.mp4`, 818 pictures | perception development and B-1 |
| D-2 | Hand-marked pictures and clips | `tests/data/road_marks`: dashes and edge lines marked by hand | lane perception tests; the pixel error in B-1 is not computed yet |
| D-3 | Simulator tracks | `white`, `white_reverse`, `pink`, `pink_reverse` (two boards, both directions) | B-2 |
| D-4 | Run recordings | folders under `runs/` | B-3, analysis |
| D-5 | Replay path | `tests/data/replay/092756.csv`: commands and measured path of one real drive | E-5 |

There is no held-out track. Keep this in mind when reading B-2 results.

---

## 4. Car & Camera Characterization Experiments

The values below were measured from **recordings made with the car** (the camera motion compared with the commands that were sent), not with a ruler or a phone video of the car.

### E-1 Steering map
**Goal:** how `Wheel` turns the car.
**How:** 19 recordings of one car; turning measured from the camera motion for each steering byte. The simulator's steering law was fitted on the path of recording 092756.
**Result:**
* The right side of that car turns down to about 10 cm radius at 107 steps from straight, still getting tighter. Its left side only reaches about 21 cm, and no tighter beyond 60 steps.
* The controller takes a regular car to be the good side on both sides: about 9 cm radius at full steering.
* The car now in use pulls right at byte 128 (floor roll test), so `car.steer_trim` is `-21`. A new car needs its own value.

* In two later drives (2026-12-25) the turning radius at full steering, estimated from the floor motion, was about 13 cm to the right and about 25 cm to the left (12.7 and 26.0 cm). Not checked with a ruler.

A direct measurement (driven circles with a measured diameter) is not done yet.

### E-2 Speed map
**Goal:** how `Speed` becomes real speed.
**How:** same recordings.
**Result:** 20 % throttle gives about 11 cm/s on average, but between 0.56 and 1.5 times that from run to run. Full steering takes off about half the speed. The controller treats less than 7 % as not moving. A timed straight and the real dead-band are not measured yet.

### E-3 End-to-end latency
**Goal:** time from the picture to the car's reaction.
**Result:** about 0.2 s from command to motion (from the recordings). The controller plans with 0.20 s; the simulator draws 0.10 to 0.20 s. Processing takes a median of about 16 ms per picture ([RESULTS](RESULTS.md), earlier detector). Camera and stream delay alone: not measured yet.

### E-4 Camera calibration
**How:** a camera model (focal length, image center, lens distortion, horizon) fitted on recordings from the car, using the 90 degree corner of the mat. The simulator has its own fit of the camera and floor on recordings of 2026-12-23.
**Result:** the values are constants in `lane_perception/floor_plane.py` (detector) and `fpv_simulator/room_scene.py` (simulator, camera 3.68 cm above the floor). A checkerboard calibration and a ruler measurement are not done yet.

### E-4b Actuator step response (optional)
From the recordings: steering lag about 0.15 to 0.2 s, speed lag about 0.2 s. A high-speed video measurement is not done.

---

## 5. Simulator Fidelity (E-5 Sim-to-Real Validation)
**Goal:** show that the simulation is close to the physical car (assignment 2b, NFR-13).

### 5.1 Visual similarity
The simulator builds its pictures from photos of our two boards and their rooms, and adds noise and video-link damage. A number for the similarity is **not measured yet**. Planned method: place the real car at 5 marked poses, render the same poses, segment the lines in both pictures the same way and compare.

| Metric | Target | State |
|---|---|---|
| Mean marking-mask IoU (5 poses) | ≥ 0.6 | not measured yet |
| Horizon row difference | ≤ 5 % of image height | not measured yet |
| Lane width in image at bottom row | within 10 % | not measured yet |

### 5.2 Behavioural similarity
Done by **replay**, in `tests/unit/test_replay.py`:
1. Take the recorded commands of a real drive (recording 092756, 2026-12-23, white board).
2. For every moving 3 s piece, start the simulated car (realism off) where the real one was, after 1.5 s of warm-up.
3. Send the same steering and throttle and compare the positions after 3 s.

Measured: 74 % of the pieces end within 5 cm, median error 3.0 cm. The assignment gives no number for this, so it is a measurement and not a goal. The test fails below 70 %, as an alarm that a change made the simulated car less like the real one.

```bash
docker compose exec app pytest tests/unit/test_replay.py -s
```

**Limit:** the simulated car was fitted on this same drive, so this says nothing about a new drive. Comparing lap times and weaving of the same controller on the real car and in the simulator is not done yet.

---

## 6. Training Mechanism

**Status: built, and trained settings are in use since 2026-12-27.** The first long training (8 hours, 2026-12-25) recommended keeping the hand-set settings. The scoring was then changed (see 6.2). The second one (2.5 hours, 2026-12-27) found faster settings. Two steps towards them then passed a separate exam against the hand-set ones, and the faster one is in use. Its result on `white`, `white_reverse` and `pink_reverse`: 58 against 56 of 60 clean laps, and about 7 s faster per lap ([RESULTS §9](RESULTS.md#9-training)). This is checked in the simulator only.

### 6.1 Goal
Find controller settings automatically in the simulator, so the car completes laps reliably, without line exits, and then faster. The training changes 7 numbers in `control:` of `config/default.yaml`, which were fixed in the code until now (`straight_speed`, `corner_speed`, `line_distance`, `line_weight`, `full_speed_room`, `corner_ease`, `brake_distance`). `max_speed` keeps its value: the simulator cannot show what it does above about 35 % throttle (FR-026). It does not change the road detector, the simulator or any safety limit, and it uses no neural network. See [ALGORITHMS](ALGORITHMS.md) section 5 for how the search works, and [specs/007-training-benchmark](../specs/007-training-benchmark/spec.md) for the full specification.

In short:
1. It starts from the settings in use and drives laps in the simulator on all four tracks. Every round uses new starts.
2. Each round tries 16 variations around its middle, with 4 starts each (one per track). The settings in use drive in every round. Two straight-line fits over all drives so far say how each number changes the lap time and the clean laps. The middle moves towards the fastest settings that the fit expects to be as clean as the settings in use.
3. At the end, the settings in use and 3 steps towards the last middle drive 80 new starts each (320 drives). The fastest one that the rule allows goes to the exam. If none is allowed, the settings in use are kept and there is no exam.
4. The exam uses 20 starts per track that the training never used, 80 in all. Old and new settings drive the same starts.

Run it inside Docker:
```bash
docker compose exec app python -m autonomous_rc_car.training_benchmark measure
docker compose exec app python -m autonomous_rc_car.training_benchmark train --trial
docker compose exec app python -m autonomous_rc_car.training_benchmark train --hours 8
docker compose exec app python -m autonomous_rc_car.training_benchmark train --continue
docker compose exec app python -m autonomous_rc_car.training_benchmark accept
docker compose exec app python -m autonomous_rc_car.training_benchmark undo
```
* `measure` drives all tracks and prints a table of finished laps, clean laps and lap times.
* `train --trial` goes through every step in a few minutes. It never recommends settings.
* `train --hours 8` is a full training with its exam, about one night. `Ctrl+C` stops it; `train --continue` goes on later. `train --hours 2.5` in Codespaces gave 9 rounds on 2026-12-27.
* `accept` writes the trained numbers into `config/default.yaml` after a yes from the owner. `undo` puts the numbers from before back. Nothing changes until the owner accepts.

Each training gets a folder in `trainings/` (not in git) with a `report.md`. The long training is meant to run in GitHub Codespaces, so the owner's Mac stays free. The same commands also work on the Mac. Two drives run at once by default (`--at-once`).

### 6.2 Rule and benchmark it must beat
Settings are better in this order, safer before faster:
1. more laps without leaving the road (clean laps);
2. more finished laps;
3. shorter lap times, on the starts that both settings finished.

Safer comes first, with one narrow exception. Settings with more than 2 clean laps fewer in total are never recommended. Settings that are at least 3 s faster per lap may have 1 or 2 clean laps fewer, and at most 2 finished laps fewer. The exam recommends new settings only if they are better in this order, or are that much faster, and have at most 2 clean laps fewer on any one track. A short trial never recommends settings.

The hand-set program in B-2 is the starting point to beat. It was measured 2026-12-25 ([002 research §15](../specs/002-lane-perception/research.md#15-results)), seeds 1, 2, 3, 7 and 42, at most 45 s. Finished laps / laps finished without leaving the road:
* `white` 5 / 5, `white_reverse` 5 / 4, `pink_reverse` 5 / 5.

The benchmark (`measure`) uses seeds 1 to 10 on all tracks. The exam uses starts that the training never used.

### 6.3 Data
Simulator tracks (D-3) and the recorded video (D-1).

### 6.4 Stage 3 — real-car fine-tuning
Done by hand. With trained settings accepted, the first drives are careful ones:
1. Set `car.steer_trim` so the car drives straight in Manual mode at `Wheel` 50 %.
2. Start with a low `control.max_speed` and drive both boards with E-STOP ready. The simulator cannot tell speeds above about 35 % throttle apart, so the top speed must be checked on the real car.
3. Raise it in small steps while laps stay clean; on the first exit go back one step.
4. Save the file and note the git commit and the training folder the settings came from.

---

## 7. Benchmarks

### B-1 Perception benchmark (real videos)
Video: `tests/data/videos/4.mp4`.

```bash
docker compose exec app python -m autonomous_rc_car --source video --video tests/data/videos/4.mp4
docker compose exec app pytest tests/integration/test_gate2a_video.py
```

| Metric | Definition | Target |
|---|---|---|
| Detection rate | % of pictures with a valid road and confidence ≥ 0.5 | ≥ 95 % |
| Center error (px) | distance to a hand-labeled center line | report; needs labels |
| Jitter | change of the yellow line's position from picture to picture | report (lower is better) |
| Processing speed | pictures per second | ≥ 30 |

The test itself asks for less on detection (≥ 90 % of the first 675 pictures, confidence ≥ 0.4) and also limits jitter of the line, `Wheel` and `Speed`.

### B-2 Closed-loop simulator benchmark
The real detector and controller drive the simulator. Run every track with several seeds; each seed is a slightly different car and run.

```bash
docker compose exec app python -m autonomous_rc_car --source sim --track all --no-prompt
docker compose exec app python -m autonomous_rc_car --source sim --track all --no-prompt --seed 1 --max-duration 40
docker compose exec app pytest tests/integration/test_full_lap.py -s -rxs
```

| Metric (from `race_telemetry`) | Meaning |
|---|---|
| `laps_completed`, `lap_times_s` | laps and their times |
| `successful_laps` | under 60 s with no exit |
| `lane_exits` | times a whole wheel went past a solid line |
| `mean_abs_offset_m`, `max_abs_offset_m` | distance from the road's center |

Comparison with simple baseline controllers and ablations: not implemented yet.

### B-3 Real-car race benchmark
Laps, lap times and exits from the recordings and an external observer. At least 5 races per setting; report **all** of them.

### B-4 Real-video control consistency (sanity)
On the recorded video (nothing is steered), check that `Wheel` is above 50 in right bends and below 50 in left bends, and that `Speed` drops in bends. A measured share of correct pictures: not measured yet.

---

## 8. Race Protocol (R)

### 8.1 Pre-race checklist
- [ ] Battery charged (note the level)
- [ ] Computer on the car's Wi-Fi; `./drive.sh --check` says OK
- [ ] Dry run sees the road: `./drive.sh --source car --dry-run --max-duration 10`
- [ ] Trim checked in Manual mode on a straight
- [ ] E-STOP tried with the wheels off the ground
- [ ] Settings file and git commit noted
- [ ] External camera (phone on tripod) films the whole board
- [ ] Recording is on

### 8.2 Procedure
1. Put the car at the start, in the lane, in the driving direction.
2. Start the external video and say the run number.
3. In the web app (`./drive.sh --web`) choose **Real RC car** and tap **Start Autonomous**. No human input after that, except **E-STOP** for safety (the run then counts as failed).
4. After 60 s tap **Stop**, or enter 65 in **Stop after (seconds)** before the start: the car then stops by itself, and a lap finished just before 60 s is still counted. From the command line, `./drive.sh --source car --max-duration 60` stops by itself, but it does not count laps.
5. The observer fills in the race log. A lap is successful when it takes under 60 s and no wheel goes completely past a solid line.

### 8.3 Race log (`runs/race_log.csv`)
Filled in by hand.

| Field | Meaning |
|---|---|
| run_id | name of the run folder |
| date / session | when |
| track | board and direction |
| settings / commit | settings file and git commit |
| battery % | at the start |
| laps (observer) | counted by a person |
| laps (system) | from the web app |
| exits | counted by a person |
| best lap (s) | from the external video |
| notes | free text |

### 8.4 Recording specification (assignment To-Do 9)
Each run has a folder under `runs/`: `<date>_<time>_<source>` from the web app (and the track in the simulator), `<source>` (and track) from the command line, `<date>_<time>_car_manual` from manual driving in the terminal.

| File | Content |
|---|---|
| `raw.mp4` | the camera pictures, nothing drawn on them |
| `overlay.mp4` | the same pictures with the yellow center line, red edges, the `Wheel`/`Speed` box and the source name |
| `log.csv` | `time,frame,wheel,speed`, one row per picture of `raw.mp4` |
| `meta.json` | settings, source, frame count and rate, why the run stopped; laps (`lap_telemetry`) for real-car web runs |
| `topdown.mp4` | simulator runs only: view from above |

Recordings made up to 2026-12-24 play too fast ([RESULTS §6](RESULTS.md#6-b-3-real-car-laps)). For those, use the times in `log.csv`; newer ones play at real speed.

The external video is added by hand. Pictures, overlay pictures and log rows have the same count.

---

## 9. Class Demo Plan (To-Do 10)
Planned for 2026-12-27 on the white board. The result goes into [RESULTS §7](RESULTS.md#7-class-demo).

| Step | Time | Content |
|---|---|---|
| 1 | 1 min | Problem and architecture (one slide) |
| 2 | 1 min | Gate 2a: `./drive.sh --source video --video tests/data/videos/4.mp4`, show `overlay.mp4` |
| 3 | 1 min | Gate 2b: `./drive.sh --web`, simulator on `white`, camera view and map |
| 4 | 2 min | **Live race**: web app, **Real RC car**, **Start Autonomous**, 60 s, **Stop** |
| 5 | 1 min | Recorded files (**Runs** tab) and the results table |

Backup: if the live race fails for outside reasons (Wi-Fi, battery), show a recorded run and try again after fixing it.

---

## 10. Analysis & Reporting
Use `log.csv` and `meta.json` of each run; the simulator also prints a `race_telemetry:` line. There are no analysis scripts yet. Put the numbers in [RESULTS](RESULTS.md) with date and conditions.

## 11. Threats to Validity
| Threat | What to do |
|---|---|
| The simulated car was fitted on the same recording that is replayed | check against a new real drive |
| The automatic lap tests use only the default seed | run more seeds (B-2) |
| Cars differ: the recorded car of 2026-12-25 turned much less to the left than to the right, and no second car was measured | estimate the turning of the car before racing it |
| Today's version has not driven a full real lap yet | drive one before the demo |
| The detector is proven on our white and pink boards only | race on the white board; do a dry run first |
| Battery level changes the speed | note the level, charge before a session |
| Lighting differs between practice and race | do a dry run at the venue |
| Wi-Fi delay | measure at the venue; watchdog stops the car |
| Observer errors in counting | external video |
