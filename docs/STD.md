# Software Test Document (STD)
**Project:** The Amazing Race · **Version:** 1.0 · **Assignment To-Do:** #8 (testing strategy)
**Related:** [SRS](SRS.md) (requirements) · [SDD](SDD.md) (design) · [EDD](EDD.md) (experiments & benchmarks)

---

## 1. Introduction

### 1.1 Purpose
This document defines the testing strategy, environment, test cases, and traceability needed to show that the System meets the [SRS](SRS.md), and that the car can **actually** be demonstrated live ("need-to-work" challenge).

### 1.2 Scope
| In scope | Out of scope |
|---|---|
| perception, control, simulator, recorder, actuators, web app, tools, end-to-end behaviour, performance, robustness, usability, field tests on the real car | the RC car firmware/hardware itself; the course-provided streaming hardware |

### 1.3 Testing principles
1. **Test pyramid:** many fast unit tests, fewer integration tests, few (expensive) real-car tests.
2. **Simulator as test oracle:** the simulator knows the ground-truth pose and lane, so perception and control can be tested automatically with exact expected values.
3. **Real data regression:** "golden frames" from the provided FPV videos guard against regressions.
4. **Safety first:** every safety feature (E-STOP, watchdog, lost-lane stop) has a dedicated test at unit, integration and field level.
5. **Everything automated** except field and usability tests; CI runs on every push.

---

## 2. Test Levels & Strategy

```mermaid
flowchart TB
    U["Unit tests (pytest)<br/>perception, control, sim, io, actuators"] --> I["Integration tests<br/>pipeline, recorder, web API, mock car"]
    I --> S["System tests<br/>gates 2a/2b, sim races, phone UI"]
    S --> P["Performance & robustness<br/>FPS, latency, randomization, failures"]
    P --> F["Field tests on real car<br/>E-STOP, trim, speed ladder"]
    F --> A["Acceptance tests<br/>AC-1 … AC-6, class demo"]
```

| Level | What | Tools | When | Automated |
|---|---|---|---|---|
| Unit (UT) | single functions/classes | pytest, NumPy test utils | every push (CI) | ✅ |
| Integration (IT) | modules together, files, API | pytest, Flask test client, mock UDP server | every push (CI) | ✅ |
| System (ST) | full use cases | scripts + manual check | before each gate / milestone | partly |
| Performance (PT) | timing, latency, endurance | `benchmark_video.py`, `benchmark_sim.py`, EDD E-3 | weekly + before race | partly |
| Robustness (RT) | degraded inputs and failures | sim randomization, image perturbations, fault injection | weekly + before race | ✅ (except RT-05 real) |
| Field (FT) | real car on the mat | race protocol (EDD §8) | TA sessions | ❌ |
| Usability (US) | non-CS student experience | observation, timing | once before submission | ❌ |
| Acceptance (AT) | SRS §6 criteria | all of the above | gates + final demo | ❌ |

---

## 3. Test Environment

### 3.1 Software
* Python 3.10 / 3.11 / 3.12; `pytest`, `pytest-cov`, `opencv-python-headless` in CI.
* GitHub Actions matrix: `ubuntu-latest`, `windows-latest`, `macos-latest`.
* Commands:
  ```bash
  pytest -q                                   # all automated tests
  pytest tests/unit -q                        # unit only
  pytest --cov=autonomous_rc_car --cov-report=html # coverage (target ≥ 70 % for perception/control/sim)
  python tools/benchmark_video.py ...         # PT-01/PT-02, B-1
  python tools/benchmark_sim.py ...           # IT-03, PT-05, RT-06, B-2
  ```

### 3.2 Test data
| Data | Location | Description |
|---|---|---|
| Short clip | `tests/data/clip_5s.mp4` | 5 s cut from a provided FPV video (CI-friendly) |
| Golden frames | `tests/data/golden/*.png` + `expected.json` | ~20 real frames with labeled center points and tolerances |
| Synthetic frames | generated on the fly by the simulator | known pose ⇒ exact expected offset/heading/curvature |
| Test track | `tests/data/track_small/` | tiny oval track for fast closed-loop tests |
| Mock car | `tests/mocks/udp_car.py` | records received commands with timestamps |

### 3.3 Hardware (field tests)
RC car, charged batteries, track mat taped to the floor, laptop, phone, tripod camera, tape measure, stopwatch (or 240 fps phone camera).

---

## 4. Test Cases

Format: **ID · Title · Requirement(s) · Procedure → Expected result**.

### 4.1 Unit tests — Perception (`tests/unit/test_perception.py`)
| ID | Title | Req | Procedure → Expected |
|---|---|---|---|
| UT-PER-01 | White marking mask | FR-2.1 | Synthetic image: dark road + white stripes → ≥ 95 % stripe pixels in mask, ≤ 1 % road pixels |
| UT-PER-02 | Red curb mask | FR-2.7 | Synthetic red/white curb → red pixels detected, including hue wrap-around (H≈175) |
| UT-PER-03 | IPM round-trip | FR-2.2, FR-9.5 | pixel → ground → pixel for 100 random pixels below horizon → error < 0.5 px; analytic formula and `getPerspectiveTransform` agree within 1 % |
| UT-PER-04 | Centered straight lane | FR-2.3 | Sim frame, car centered and aligned → \|e_y\| < 1 cm, \|e_ψ\| < 2°, \|κ\| < 0.2 1/m |
| UT-PER-05 | Offset sign | FR-2.3 | Sim frame, car 3 cm left of center → e_y = −3 ± 1 cm (center is to the right) |
| UT-PER-06 | Curvature | FR-2.3 | Sim frame in a curve of radius R → κ within ±20 % of 1/R, correct sign |
| UT-PER-07 | Single boundary | FR-2.4 | Mask out right line → center within 2 cm of ground truth via lane-width prior; `n_boundaries == 1` |
| UT-PER-08 | No lane | FR-2.5 | Black frames → valid for ≤ `hold_frames` with decaying confidence, then `valid=False`, confidence 0 |
| UT-PER-09 | Dashed vs. solid | FR-2.7 | Synthetic BEV with dashed + solid lines → correct classification |
| UT-PER-10 | Config-driven thresholds | FR-2.6 | Change `white.v_min` in config → mask changes; no code change |
| UT-PER-11 | Golden-frame regression | FR-2.1, NFR-6 | For each golden frame, center error ≤ stored tolerance |

### 4.2 Unit tests — Control (`tests/unit/test_control.py`)
| ID | Title | Req | Procedure → Expected |
|---|---|---|---|
| UT-CTL-01 | Straight ahead | FR-3.1 | Target (0.3, 0) → wheel = 50 ± 0.5 |
| UT-CTL-02 | Steering sign | FR-3.1 | Target left (Y>0) → wheel < 50; target right → wheel > 50 |
| UT-CTL-03 | Output ranges | FR-3.1, FR-3.2 | 10 000 random lane estimates → 0 ≤ wheel ≤ 100, 0 ≤ speed ≤ `speed.max` |
| UT-CTL-04 | No reverse | FR-3.2, CON-6 | Speed never < 0 in any state |
| UT-CTL-05 | Speed policy monotonic | FR-3.3 | Speed non-increasing with κ, \|δ\|, and decreasing confidence |
| UT-CTL-06 | Lost-lane stop | FR-3.4 | `valid=False` for `lost_timeout_s` → state LOST, speed 0 |
| UT-CTL-07 | Rate limit | FR-3.5 | Step in raw wheel 50→100 → per-frame change ≤ `wheel_rate_per_s`·dt |
| UT-CTL-08 | Latency predictor | FR-3.7 | v = 0 → target unchanged; straight motion → X_t reduced by v·τ (±2 %) |
| UT-CTL-09 | E-STOP latch | FR-7.2 | After `estop()`, valid lanes still give speed 0 until `reset()` |
| UT-CTL-10 | Runtime params | FR-3.8 | `set_params(max_speed=40)` → next command speed ≤ 40 |
| UT-CTL-11 | Hysteresis | FR-3.4 | Confidence oscillating between c_low and c_high → no state flicker |

### 4.3 Unit tests — Simulator (`tests/unit/test_sim.py`)
| ID | Title | Req | Procedure → Expected |
|---|---|---|---|
| UT-SIM-01 | Bicycle kinematics | FR-6.3 | δ = 0 → straight line of length v·t (±1 %); constant δ → circle radius L/tan δ (±2 %) |
| UT-SIM-02 | Command latency | FR-6.3 | Step command → state reacts after τ (± 1 frame) |
| UT-SIM-03 | Projection geometry | FR-6.1, FR-6.2 | Horizon row equals $c_y - f_y\tan\theta$; known ground point lands on expected pixel (±1 px) |
| UT-SIM-04 | Lane exit | FR-6.5 | Pose with a wheel outside mask → exit; fully inside → no exit |
| UT-SIM-05 | Lap counting | FR-6.6 | Follow centerline 2 loops → 2 laps; drive backwards → 0; shortcut across infield → 0 |
| UT-SIM-06 | Track loading | FR-6.7 | Valid folder loads; missing `mask.png` → clear error message |
| UT-SIM-07 | Determinism | NFR-12 | Same seed & commands → identical frames (hash) and states |
| UT-SIM-08 | Effects bounds | FR-6.9 | Randomized effects keep image dtype/shape, values in [0, 255] |

### 4.4 Unit tests — I/O, actuators, overlay, config
| ID | Title | Req | Procedure → Expected |
|---|---|---|---|
| UT-REC-01 | CSV format | FR-5.3 | Header exactly `time,frame,wheel,speed`; N frames written → N rows; `frame` = 0..N−1 |
| UT-REC-02 | Run folder & meta | FR-5.4, FR-5.5 | Folder name matches `YYYYMMDD_HHMMSS_<source>`; `meta.json` has config, commit, summary |
| UT-REC-03 | Skipped frames (live) | FR-5.3 | Frames skipped by the processor still produce a row with the last command |
| UT-ACT-01 | % → 16-byte UDP packet | FR-7.4 | wheel 50 → byte 9 = 128 + trim; wheel 0/100 → 64/192 (or inverted); speed 0 → byte 10 = 128 (0x80); speed > 0 → ≥ deadband; byte 14 = byte 9 ^ byte 10 ^ byte 11; `stop()` emits repeated neutral packets |
| UT-ACT-02 | Watchdog | FR-7.3 | No `send()` for > `watchdog_timeout_s` → stop command transmitted (mock transport) |
| UT-VIZ-01 | Yellow center line | FR-4.1 | Overlay contains BGR (0,255,255) pixels along the projected center points |
| UT-VIZ-02 | Command text | FR-4.2 | Text `Wheel: 55%` / `Speed: 60%` rendered (region differs from input; string formatting tested) |
| UT-CFG-01 | Config validation | FR-2.6 | Invalid values (e.g. `speed.max = 150`) rejected with a readable error |

### 4.5 Integration tests (`tests/integration/`)
| ID | Title | Req | Procedure → Expected |
|---|---|---|---|
| IT-01 | Video pipeline end-to-end | FR-1.1, FR-4, FR-5 | Run `video` mode on `clip_5s.mp4` (non-realtime) → completes, creates `raw.mp4`, `overlay.mp4`, `log.csv`, `meta.json` |
| IT-02 | Recording integrity | FR-5.1–5.3 | frames(raw) = frames(overlay) = rows(log.csv) = frames(input); `time[k] = k/fps` (±1 ms) |
| IT-03 | Sim closed loop | FR-6, FR-3.6, AC-2 | 60 s headless race on `track_small` and T1 with default config → ≥ 1 lap, 0 exits |
| IT-04 | Same controller in all modes | FR-3.6 | Pipeline built for video/sim/car uses the same `LaneDetector` & `Controller` classes and config sections |
| IT-05 | Web API run lifecycle | FR-8.2, FR-8.6, FR-8.7 | Flask client: `POST /api/start` (video) → `/api/status` updates → `POST /api/stop` → summary; run appears in `/api/runs`; files downloadable |
| IT-06 | E-STOP through web | FR-7.2, FR-8.4 | During sim run, `POST /api/estop` → next command speed 0, state ESTOP, car stops in sim within 1 cycle + latency |
| IT-07 | Live parameter update | FR-8.5, FR-3.8 | `POST /api/params {max_speed: 30}` → commands ≤ 30 from the next cycle |
| IT-08 | Car command link (mock) | FR-7.1, FR-7.4 | `RCCarActuator` → mock UDP car receives ≥ 20 msgs/s with correct native values |
| IT-09 | MJPEG stream | FR-8.3 | `/stream` yields valid JPEG parts with increasing content |
| IT-10 | Deterministic replay | NFR-12 | Replay mode on a recorded `raw.mp4` with the same config reproduces `log.csv` exactly |

### 4.6 System tests
| ID | Title | Req | Procedure → Expected |
|---|---|---|---|
| ST-01 | Gate 2a on all provided videos | AC-1, FR-4.3 | `run.py --source video` in realtime mode for every video → yellow line follows the lane visually, Wheel/Speed shown, FPS ≥ video fps |
| ST-02 | Gate 2b in simulator | AC-2, NFR-13 | Sim with display on T1 → ≥ 1 lap, 0 exits; E-5 report: IoU ≥ 0.6; side-by-side video produced |
| ST-03 | Real car, one lap | AC-3 | Race protocol (EDD §8) → lap < 60 s, 0 exits, no human input |
| ST-04 | Phone UI | FR-8.1–8.6 | Android Chrome + iOS Safari on same Wi-Fi: open page, select source, Start, sliders, E-STOP, telemetry all work |
| ST-05 | Track change | CON-5 | Run sim on held-out T4 and (if available) a different real layout without code changes → completes ≥ 1 lap |

### 4.7 Performance tests
| ID | Title | Req | Procedure → Expected |
|---|---|---|---|
| PT-01 | Per-frame processing time | NFR-1 | All provided videos at 640×480 → mean ≤ 20 ms, p95 ≤ 33 ms (perception + control) |
| PT-02 | Throughput with recording | NFR-2 | Video mode with recording on → processing FPS ≥ source FPS |
| PT-03 | End-to-end latency | NFR-3 | EDD E-3 → τ ≤ 150 ms |
| PT-04 | Endurance | NFR-11 | 10 min sim run → memory growth < 50 MB, FPS drop < 10 % |
| PT-05 | Headless sim speed | FR-6.8 | Sim headless → ≥ 5× real time |

### 4.8 Robustness & safety tests
| ID | Title | Req | Procedure → Expected |
|---|---|---|---|
| RT-01 | Lighting changes | NFR-5 | D-2 frames with brightness ±40 % and gamma 0.6–1.6 → detection rate drop ≤ 5 percentage points |
| RT-02 | Blur, noise, compression | NFR-5 | Motion blur (9 px), noise σ = 10, JPEG q = 30 → detection rate ≥ 90 % |
| RT-03 | Frame drops | FR-1.5, FR-5.3 | Sim live mode with 20 % dropped frames → no crash, still 0 exits on T1 at reduced speed, CSV complete |
| RT-04 | Lane loss → stop | FR-3.4, NFR-7 | Insert black frames / cover camera → speed 0 within `lost_timeout_s` + 1 frame; resumes after `recover_frames` |
| RT-05 | Stream / link loss | FR-7.3, NFR-7 | Kill stream (sim: stop source; real: switch off camera Wi-Fi) → car stopped within `watchdog_timeout_s`; UI shows alert; reconnection attempted |
| RT-06 | Domain randomization sweep | NFR-4 | B-2 on T4, 10 seeds with randomization → 0 exits in ≥ 90 % of seeds |
| RT-07 | Distractors | FR-2.1 | White paper sheets next to track (sim texture and real mat) → no exit, no false boundary |
| RT-08 | Bad start pose | FR-3.1 | Start 3 cm off-center and 15° heading → back to \|e_y\| < 1 cm within 1 s, no exit |
| RT-09 | Pipeline exception | SDD §9 | Inject exception in detector → actuator stop sent, run marked failed in `meta.json` |

### 4.9 Field tests (real car)
| ID | Title | Procedure → Expected |
|---|---|---|
| FT-01 | E-STOP | Car at 50 % speed, press E-STOP on phone → wheels stop ≤ 0.2 s (240 fps video) |
| FT-02 | Trim | 1 m straight at 30 % with wheel 50 → lateral drift ≤ 3 cm |
| FT-03 | Speed ladder | EDD §6.4 → max safe speed recorded |
| FT-04 | Venue check | At the race room: lighting/confidence > 0.7 at start, FPS ≥ 30, latency ≤ 150 ms |
| FT-05 | Race repeatability | 5 consecutive races (EDD §8) → ≥ 4 pass (NFR-4) |

### 4.10 Usability tests
| ID | Title | Req | Procedure → Expected |
|---|---|---|---|
| US-01 | Fresh install by non-CS student | NFR-8, AC-5 | Student with only the README on a clean Windows or macOS laptop → app running in ≤ 15 min without help |
| US-02 | Start a race | NFR-9 | After `python run.py`: open page on phone and start with ≤ 2 taps |
| US-03 | Satisfaction (optional) | CON-1 | System Usability Scale with 3 students → score ≥ 70 |

### 4.11 Acceptance tests
| ID | SRS criterion | Covered by |
|---|---|---|
| AT-01 | AC-1 Gate 2a | ST-01, PT-01 |
| AT-02 | AC-2 Gate 2b | ST-02, IT-03 |
| AT-03 | AC-3 Pass race | ST-03, FT-05 |
| AT-04 | AC-4 Recordings | IT-02 on every race folder |
| AT-05 | AC-5 Usability | US-01 |
| AT-06 | AC-6 Documents | checklist review of `docs/` |

---

## 5. Requirements Traceability Matrix

| Requirement | Tests |
|---|---|
| FR-1.1 | IT-01, ST-01 |
| FR-1.2 | IT-03, ST-02 |
| FR-1.3 | ST-03, FT-04 |
| FR-1.4 | IT-04 |
| FR-1.5 | RT-03 |
| FR-2.1 | UT-PER-01, UT-PER-11, RT-07 |
| FR-2.2 | UT-PER-03, UT-PER-04 |
| FR-2.3 | UT-PER-04, UT-PER-05, UT-PER-06 |
| FR-2.4 | UT-PER-07 |
| FR-2.5 | UT-PER-08 |
| FR-2.6 | UT-PER-10, UT-CFG-01 |
| FR-2.7 | UT-PER-02, UT-PER-09 |
| FR-2.8 | manual (ST-01 with debug view) |
| FR-3.1 / 3.2 | UT-CTL-01…04, RT-08 |
| FR-3.3 | UT-CTL-05 |
| FR-3.4 | UT-CTL-06, UT-CTL-11, RT-04 |
| FR-3.5 | UT-CTL-07 |
| FR-3.6 | IT-03, IT-04 |
| FR-3.7 | UT-CTL-08 |
| FR-3.8 | UT-CTL-10, IT-07 |
| FR-4.1 / 4.2 | UT-VIZ-01, UT-VIZ-02, ST-01 |
| FR-4.3 / 4.4 | ST-01, ST-04 |
| FR-5.1–5.3 | UT-REC-01, UT-REC-03, IT-01, IT-02 |
| FR-5.4 / 5.5 | UT-REC-02 |
| FR-6.1 / 6.2 | UT-SIM-03, ST-02 |
| FR-6.3 | UT-SIM-01, UT-SIM-02 |
| FR-6.4 | IT-03 |
| FR-6.5 | UT-SIM-04 |
| FR-6.6 | UT-SIM-05 |
| FR-6.7 | UT-SIM-06, ST-05 |
| FR-6.8 | PT-05 |
| FR-6.9 | UT-SIM-08, RT-06 |
| FR-7.1 | IT-08 |
| FR-7.2 | UT-CTL-09, IT-06, FT-01 |
| FR-7.3 | UT-ACT-02, RT-05 |
| FR-7.4 | UT-ACT-01, IT-08 |
| FR-8.1–8.7 | IT-05, IT-06, IT-07, IT-09, ST-04 |
| FR-9.1–9.5 | EDD procedures (B-1, B-2, E-4) executed and reports produced |
| NFR-1 / 2 | PT-01, PT-02 |
| NFR-3 | PT-03 |
| NFR-4 | FT-05, RT-06 |
| NFR-5 / 6 | RT-01, RT-02, UT-PER-11, B-1 |
| NFR-7 | RT-04, RT-05, IT-06, FT-01 |
| NFR-8 / 9 | US-01, US-02 |
| NFR-10 | CI matrix (3 OS) |
| NFR-11 | coverage report, PT-04 |
| NFR-12 | UT-SIM-07, IT-10 |
| NFR-13 | ST-02 (EDD E-5) |

---

## 6. Entry / Exit Criteria
| Milestone | Entry | Exit (pass) |
|---|---|---|
| Gate 2a | perception + overlay implemented | UT-PER-*, UT-VIZ-*, IT-01, IT-02, ST-01, PT-01 pass |
| Gate 2b | simulator implemented & calibrated | UT-SIM-*, IT-03, ST-02 pass |
| First real drive | car received, actuator implemented | UT-ACT-*, IT-08, RT-05 (sim), FT-01, FT-02 pass |
| Race day | config locked | all automated tests green, FT-04, FT-05 pass |
| Submission | — | all AT pass; test report attached |

## 7. Defect Management
| Severity | Definition | Example | Rule |
|---|---|---|---|
| S1 Critical | Safety issue or race impossible | E-STOP not working, car does not stop on lane loss | Fix immediately; no field tests until fixed |
| S2 Major | Requirement not met | CSV row count mismatch, FPS < 30 | Fix before next milestone |
| S3 Minor | Degraded quality | overlay flicker, UI layout issue | Fix if time allows |
Defects are tracked as GitHub Issues labeled `bug` + severity; each fix adds a regression test.

## 8. Test Report Template (`docs/test_report.md`, generated per milestone)
| Field | Value |
|---|---|
| Date / commit | |
| Tests run / passed / failed / skipped | |
| Coverage (perception / control / sim) | |
| Performance (PT-01 mean / p95, PT-03 latency) | |
| Field results (FT-01…05) | |
| Open defects (S1/S2/S3) | |
| Verdict | GO / NO-GO |
