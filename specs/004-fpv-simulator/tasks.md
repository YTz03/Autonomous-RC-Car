---
description: "Task list for 004-fpv-simulator (Realistic FPV Car & Track Simulator — Gate 2b)"
---

# Tasks: Realistic FPV Car & Track Simulator (Gate 2b)

**Input**: Design documents from `/specs/004-fpv-simulator/`
**Prerequisites**: `plan.md` (required), `spec.md` (required for user stories), `research.md`, `data-model.md`, `contracts/`
**Execution Environment**: All code, tests, and validation commands MUST run inside the `autonomous-rc-car` Docker container (`docker compose exec app ...`).
**Tests**: Test-verified per feature per Constitution Principle VII — unit and integration `pytest` tests are written alongside implementation and verified inside Docker.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: User story label (`[US1]`–`[US5]`) for User Story phases only
- Every task includes exact file paths and explicit `data-model.md` citations for constrained fields.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Extend default YAML configuration with the `sim:` section cleanly.

- [X] T001 Add `sim:` configuration section per `contracts/config_and_cli.md` in `config/default.yaml`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Validate all `SimConfig` settings upfront and support `race_telemetry` persistence in `RunRecorder`.

**⚠️ CRITICAL**: No user story implementation begins until this phase is complete.

- [X] T002 Implement `SimConfig` dataclass (`SimConfig.track`, `SimConfig.style`, `SimConfig.custom_mat_path`, `SimConfig.custom_mat_width_m`, `SimConfig.width`, `SimConfig.height`, `SimConfig.fps`, `SimConfig.lane_width_m`, `SimConfig.wheelbase_m`, `SimConfig.max_speed_mps`, `SimConfig.max_steer_rad`, `SimConfig.steer_lag_s`, `SimConfig.speed_lag_s`, `SimConfig.latency_s`, `SimConfig.cam_height_m`, `SimConfig.cam_pitch_deg`, `SimConfig.cam_hfov_deg`, `SimConfig.realism`, `SimConfig.seed`, `SimConfig.max_duration_s` per `data-model.md`), add `"sim"` to `ALLOWED_SOURCES`, attach `PipelineConfig.sim`, and add `sim_overrides` to `load_config()` in `src/autonomous_rc_car/config.py`
- [X] T003 [P] Update `test_override_deep_merge_and_extras_preserved` (verify `cfg.sim.fps == 30.0` and test `cfg.extras` with `car:`) and add `SimConfig` fail-fast validation unit tests (unknown `sim:` keys, invalid `track`/`style`, missing `custom_mat_path`, non-positive FPS/dimensions, negative lag/latency/seed) in `tests/unit/test_config.py`
- [X] T004 [P] Add optional `extra_meta_provider: Callable[[], dict[str, Any]] | None = None` to `RunRecorder.__init__()` and optional `extra_meta: dict[str, Any] | None = None` to `RunRecorder.close()` (preserving 100% backwards compatibility with `001`–`003`) so simulated runs persist `race_telemetry` into `meta.json` in `src/autonomous_rc_car/recorder.py`

---

## Phase 3: User Story 3 - Realistic FPV Camera & Changeable Track Layouts (Priority: P1)

**Goal**: Generate 3 built-in closed-loop tracks (`oval`, `s_curve`, `hairpin`), support `dark_on_light`/`light_on_dark` styles and optional `custom_mat_path`, and render low-mounted pinhole homography FPV frames with toggleable mild realism.

**Independent Test**: Render simulated FPV frames across `oval`, `s_curve`, `hairpin`, custom mat image, and both polarities (`dark_on_light`, `light_on_dark`), verifying `002-lane-perception` achieves `>= 95%` valid detection rate with realism ON and OFF.

- [X] T005 [US3] Implement `TrackLayout` (`data-model.md`, `contracts/interfaces.md`) and `build_track()` supporting 3 built-in closed-loop tracks (`oval`, `s_curve`, `hairpin`), `dark_on_light` and `light_on_dark` visual styles, optional `custom_mat_path` top-down image loading, and `project_pose(x, y)` in `src/autonomous_rc_car/tracks.py`
- [X] T006 [US3] Implement low-mounted pinhole ground-plane homography FPV renderer, classroom horizon/wall compositing, and seeded mild camera realism perturbations (`realism=True/False`) in `src/autonomous_rc_car/sim.py`
- [X] T007 [P] [US3] Add unit tests verifying all 3 tracks (`oval`, `s_curve`, `hairpin`), custom top-down mat image loading, and `>= 95%` `002-lane-perception` valid detection transfer across `dark_on_light` and `light_on_dark` (with realism ON and OFF) in `tests/unit/test_sim.py`

**Checkpoint**: Simulated FPV frames visually match real classroom mat footage and transfer cleanly to `002-lane-perception`.

---

## Phase 4: User Story 2 - Realistic Mini RC Car Dynamics (Priority: P1)

**Goal**: Simulate realistic Ackermann bicycle motion with first-order steering/throttle lag, FIFO command latency queue, zero motion at `Speed = 0%` / `stop()`, and clean `reset()`.

**Independent Test**: Send deterministic open-loop `Wheel` and `Speed` commands into `FpvSimulator` and assert directional turning, zero drift at `Speed = 0%`, measurable command latency delay, and smooth actuator lag.

- [X] T008 [US2] Implement `VehicleState` (`data-model.md`), 4-substep kinematic bicycle physics, first-order steering/speed lag (`steer_lag_s`, `speed_lag_s`), FIFO command latency queue (`latency_s`), and clean `stop()`/`close()`/`reset()` in `src/autonomous_rc_car/sim.py`
- [X] T009 [P] [US2] Add unit tests verifying directional turning (`wheel < 50%` left, `> 50%` right, `50%` straight), zero motion at `speed = 0%` / `stop()`, measurable command latency delay, and smooth actuator lag in `tests/unit/test_sim.py`

**Checkpoint**: Vehicle physics accurately mirror mini RC car steering, lag, and command delay.

---

## Phase 5: User Story 4 - Race Telemetry, Lap Counter & Lane-Exit Scoring (Priority: P2)

**Goal**: Measure ground-truth completed laps, lap durations, lane-exit events, lateral error, distance traveled, and `passed_min_goal` deterministically.

**Independent Test**: Drive controlled paths inside `FpvSimulator` and verify lap increments (`0 -> 1 -> 2`), lap times, lane-exit increments on deliberate off-track steering, and identical seeded rollouts.

- [X] T010 [US4] Implement `RaceTelemetry` (`data-model.md`), forward wrap-around lap counting with `> 50%` midpoint gate, lap timers, lane-exit excursion counting with reentry hysteresis, mean/max lateral error, distance traveled, and `passed_min_goal` in `src/autonomous_rc_car/sim.py`
- [X] T011 [P] [US4] Add unit tests verifying lap counter increments (`0 -> 1 -> 2`), lap timing, lateral error accuracy, lane-exit counting on deliberate off-track steering, and deterministic seeded reproducibility in `tests/unit/test_sim.py`

**Checkpoint**: Automated competition scoring (`laps_completed`, `lane_exits`, `passed_min_goal`) ready for Gate 2b and `005`.

---

## Phase 6: User Story 1 - Closed-Loop Autonomous Driving via Same Pipeline (Priority: P1) 🎯 MVP

**Goal**: Plug `FpvSimulator` (`FrameSource` + `CommandSink`) directly into `001`'s `Pipeline` so unchanged `002` + `003` completes autonomous laps `< 60 s` with `0` exits across all 3 tracks (**Gate 2b**).

**Independent Test**: Run `Pipeline(source=sim, sink=sim, perception=LaneDetector(...), control=DrivingController(...), overlay=LaneOverlayRenderer(...), recorder=...)` across `oval`, `s_curve`, and `hairpin` inside Docker.

- [X] T012 [US1] Complete `FpvSimulator` `FrameSource` + `CommandSink` interface (`name`, `fps`, `size`, `read()`, `send()`, `telemetry()`, `state()` per `contracts/interfaces.md`) in `src/autonomous_rc_car/sim.py`
- [X] T013 [US1] Add Gate 2b closed-loop integration tests driving unchanged `002-lane-perception` + `003-driving-controller` across `oval`, `s_curve`, and `hairpin` (verifying `>= 1` full lap `< 60 s` with `0` lane exits on default track, lap completion across all 3 tracks, `>= 30 FPS`, and 1:1 `raw.mp4`/`overlay.mp4`/`log.csv` parity) in `tests/integration/test_gate2b_sim.py`

**Checkpoint**: Complete **Gate 2b** closed-loop autonomous simulation works end-to-end!

---

## Phase 7: User Story 5 - CLI `--source sim` Integration & Reproducible Headless Runs (Priority: P2)

**Goal**: Expose `--source sim`, `--track`, `--sim-style`, `--seed`, and `--no-realism` in `cli.py`, persist `race_telemetry` in `meta.json`, and print race summary.

**Independent Test**: Run `python -m autonomous_rc_car --source sim` and `--no-record` CLI tests inside Docker.

- [X] T014 [US5] Wire `--source {video,sim}`, `--track`, `--sim-style`, `--seed`, and `--no-realism` flags, instantiate `FpvSimulator(cfg.sim)` as both `source` and `sink`, pass `extra_meta_provider` for `race_telemetry` in `meta.json`, use `cfg.sim.max_duration_s` when `--max-duration` is omitted, and print race telemetry summary (`contracts/config_and_cli.md`) in `src/autonomous_rc_car/cli.py`
- [X] T015 [P] [US5] Add CLI `--source sim` integration tests verifying deterministic seeded runs, `--no-record` fast headless mode, `meta.json` `race_telemetry` persistence, and invalid `--track` fail-fast errors in `tests/integration/test_gate2b_sim.py`

**Checkpoint**: All 5 user stories independently tested and working.

---

## Phase 8: Polish & Docker Verification

**Purpose**: Finalize package exports and validate full test suite + `quickstart.md` Gate 2b scenarios inside Docker.

- [X] T016 Export `FpvSimulator`, `RaceTelemetry`, `SimConfig`, `TrackLayout`, `VehicleState`, and `build_track` in `src/autonomous_rc_car/__init__.py`
- [X] T017 Run full `pytest -v --cov=autonomous_rc_car --cov-report=term-missing` inside `autonomous-rc-car` Docker verifying zero regressions across `001`, `002`, `003`, and `004`
- [X] T018 Run `specs/004-fpv-simulator/quickstart.md` Gate 2b scenarios (`oval`, `s_curve`, `hairpin`, `light_on_dark`) inside `autonomous-rc-car` Docker and visually inspect extracted simulated `overlay.mp4` frames (confirming realistic FPV perspective, yellow center line, and `Wheel`/`Speed` corner box)

---

## Dependencies & Execution Order

### Phase Dependencies
- **Setup (Phase 1)**: Starts immediately.
- **Foundational (Phase 2)**: Depends on Setup (`T001`) — **BLOCKS** all user stories.
- **US3 (Phase 3)**: Depends on Phase 2 (`tracks.py` + FPV renderer).
- **US2 (Phase 4)**: Extends `sim.py` after `T005`–`T006`.
- **US4 (Phase 5)**: Extends `sim.py` after `T008`.
- **US1 (Phase 6, Gate 2b)**: Completes `FpvSimulator` and tests full closed-loop `002`+`003` driving after `T010`.
- **US5 (Phase 7)**: Wires CLI after `T012`.
- **Polish (Phase 8)**: Depends on Phases 3–7.

### Parallel Opportunities
- `T003` (`test_config.py`) and `T004` (`recorder.py`) in parallel after `T002`.
- `T007`, `T009`, `T011` unit tests in `tests/unit/test_sim.py` run alongside their target `sim.py` increments.
- `T015` CLI tests run alongside or right after `T014`.

---

## Parallel Example: Foundational (`Phase 2`)

```text
T003 [P] Update tests/unit/test_config.py with SimConfig fail-fast tests
T004 [P] Add optional extra_meta to RunRecorder.close() in src/autonomous_rc_car/recorder.py
```

---

## Implementation Strategy

### Incremental Gate 2b Delivery
1. Complete **Setup + Foundational** (`T001`–`T004`).
2. Complete **Tracks + FPV Renderer (`US3`)** → verify `002` perception detects simulated mats (`>= 95%`).
3. Layer **Dynamics (`US2`)** + **Telemetry (`US4`)** → **Closed-Loop Gate 2b (`US1`)** → **CLI `--source sim` (`US5`)** → **Phase 8** Docker pytest & visual frame verification.
