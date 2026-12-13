---
description: "Task list for 003-driving-controller (Real-Time Autonomous Driving Controller & Gate 2a Controls Overlay)"
---

# Tasks: Real-Time Autonomous Driving Controller & Gate 2a Controls Overlay

**Input**: Design documents from `/specs/003-driving-controller/`
**Prerequisites**: `plan.md` (required), `spec.md` (required for user stories), `research.md`, `data-model.md`, `contracts/`
**Execution Environment**: All code, tests, and validation commands MUST run inside the `autonomous-rc-car` Docker container (`docker compose exec app ...`).
**Tests**: Test-verified per feature per Constitution Principle VII — unit and integration `pytest` tests are written alongside implementation and verified inside Docker.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: User story label (`[US1]`–`[US5]`) for User Story phases only
- Every task includes exact file paths and explicit `data-model.md` citations for constrained fields.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Extend default YAML configuration with the `control:` section cleanly.

- [X] T001 Add `control:` configuration section per `contracts/config_and_cli.md` in `config/default.yaml`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Validate all `ControlConfig` settings upfront before running control.

**⚠️ CRITICAL**: No user story implementation begins until this phase is complete.

- [X] T002 Implement `ControlConfig` dataclass (`ControlConfig.k_offset`, `ControlConfig.k_heading`, `ControlConfig.k_curvature`, `ControlConfig.max_steer_rad`, `ControlConfig.min_speed`, `ControlConfig.max_speed`, `ControlConfig.k_speed_curvature`, `ControlConfig.k_speed_offset`, `ControlConfig.k_speed_steer`, `ControlConfig.steer_smoothing`, `ControlConfig.max_steer_rate_per_s`, `ControlConfig.max_accel_rate_per_s`, `ControlConfig.max_decel_rate_per_s`, `ControlConfig.min_confidence`, `ControlConfig.caution_confidence` per `data-model.md`, enforcing `min_speed <= max_speed` and `min_confidence < caution_confidence`), attach `PipelineConfig.control`, and add `control_overrides` to `load_config()` in `src/autonomous_rc_car/config.py`
- [X] T003 [P] Update `test_override_deep_merge_and_extras_preserved` (verify `cfg.control.max_speed == 60.0` and test `cfg.extras` with `sim:`) and add `ControlConfig` fail-fast validation unit tests (`min_speed > max_speed`, `max_speed > 100`, `min_confidence >= caution_confidence`, negative gains/rate limits, `steer_smoothing` out of range, unknown `control:` keys) in `tests/unit/test_config.py`

---

## Phase 3: User Story 1 - Compute Steering (`Wheel %`) & Forward Speed (`Speed %`) from Lane Geometry (Priority: P1) 🎯 MVP

**Goal**: Translate `LanePerceptionResult` into bounded `DrivingCommand(wheel, speed, state)` with `0%` = full left, `50%` = straight, `100%` = full right, and automatic curve/offset speed reduction.

**Independent Test**: Feed synthetic straight, left/right offset, left/right curved, and combined off-center + tight-curve perception inputs into `DrivingController` and verify exact steering polarity, centered neutral output, `[0, 100]` bounds, and `>= 20%` curve speed reduction.

- [X] T004 [US1] Implement `DrivingController` (`ControlStage`) with Stanley + curvature feedforward steering (`0%` left, `50%` straight, `100%` right) and hyperbolic curve/offset/steer forward speed modulation (`contracts/interfaces.md`, `data-model.md`) in `src/autonomous_rc_car/controller.py`
- [X] T005 [P] [US1] Add unit tests verifying centered straight neutrality (`50% ± 2%`), left/right offset & curvature polarity, `[0, 100]` bounds, and `>= 20%` sharp-curve speed reduction in `tests/unit/test_controller.py`

**Checkpoint**: User Story 1 (MVP) computes accurate steering and forward speed from lane geometry.

---

## Phase 4: User Story 2 - Display Real-Time `Wheel` & `Speed` on Overlay Video & Enable by Default (Priority: P1)

**Goal**: Render a clean, readable `Wheel: XX%` / `Speed: YY%` corner box alongside the yellow center line by default and wire `DrivingController` as the default `ControlStage` in CLI video runs (completing **Gate 2a**).

**Independent Test**: Run `python -m autonomous_rc_car --video data/videos/4.mp4` inside Docker and verify `overlay.mp4` displays both the yellow center line and readable `Wheel: XX%` / `Speed: YY%` text while `log.csv` records dynamic per-frame commands with 1:1 parity.

- [X] T006 [US2] Extend `LaneOverlayRenderer` (`show_controls: bool = True`) to render a clean semi-transparent top-left corner box with `Wheel: XX%` and `Speed: YY%` without mutating `frame.image`, and position `--debug-overlay` HUD below it including `cmd.state` (`contracts/interfaces.md`) in `src/autonomous_rc_car/overlay.py`
- [X] T007 [US2] Wire `DrivingController(cfg.control)` as the default `ControlStage` for video runs (`contracts/config_and_cli.md`) in `src/autonomous_rc_car/cli.py`
- [X] T008 [P] [US2] Add unit tests verifying Gate 2a `Wheel: XX%` / `Speed: YY%` corner box rendering, frame immutability, `valid=False` behavior (`yellow_mask == 0` when `show_controls=True` and exact pixel equality when `show_controls=False`), and `--debug-overlay` HUD non-overlap in `tests/unit/test_overlay.py`

**Checkpoint**: Complete **Gate 2a** visual overlay (`yellow center line` + `Wheel` / `Speed`) works end-to-end by default.

---

## Phase 5: User Story 3 - Deterministic Lost-Lane & Low-Confidence Fail-Safe Stop (Priority: P1)

**Goal**: Slow down in `CAUTION` on reduced confidence, immediately emit `FAILSAFE_STOP` (`wheel=50.0`, `speed=0.0`) on `valid=False`, `confidence < min_confidence`, or non-finite inputs, and recover smoothly when tracking returns.

**Independent Test**: Feed valid frames followed by low-confidence, `valid=False`, `NaN`/`inf`, and recovered frames into `DrivingController` and assert `CAUTION` slowdown, immediate `FAILSAFE_STOP`, and clean state `reset()`.

- [X] T009 [US3] Implement `ControllerState` transitions (`DRIVING` ↔ `CAUTION` ↔ `FAILSAFE_STOP` per `data-model.md`), non-finite (`NaN`/`inf`) safety guard, immediate zero-throttle stop on `valid=False` or `confidence < min_confidence`, and `reset()` (`contracts/interfaces.md`) in `src/autonomous_rc_car/controller.py`
- [X] T010 [P] [US3] Add unit tests for first-frame invalid, `CAUTION` slowdown, `valid=False` immediate stop, `NaN`/`inf` handling, smooth recovery ramp, and `reset()` in `tests/unit/test_controller.py`

**Checkpoint**: Safety-critical fail-safe stopping and recovery verified.

---

## Phase 6: User Story 4 - Anti-Chatter Steering & Off-Center Curve Recovery (Priority: P2)

**Goal**: Suppress high-frequency steering chatter with `dt`-aware EMA smoothing + rate limiting, handle zero/huge `dt` safely, and prove closed-loop convergence on straight and curved paths.

**Independent Test**: Run noisy straight-lane sequences, irregular/duplicate `timestamp_s` intervals, combined off-center + tight-curve inputs, and a 2D kinematic bicycle closed-loop simulation in `tests/unit/test_controller.py`.

- [X] T011 [US4] Implement safe `dt` clamping, steering EMA (`steer_smoothing`) + rate limiting (`max_steer_rate_per_s`), and asymmetric speed ramps (`max_accel_rate_per_s`, `max_decel_rate_per_s` per `data-model.md`) in `src/autonomous_rc_car/controller.py`
- [X] T012 [P] [US4] Add unit tests for anti-chatter smoothing, combined off-center + tight-curve recovery, zero/large `dt` safety, and 2D kinematic bicycle closed-loop convergence (off-center straight + circular curve) in `tests/unit/test_controller.py`

**Checkpoint**: Smooth, chatter-free steering and closed-loop stability verified.

---

## Phase 7: User Story 5 - External Control Config & Real-Video Gate 2a Integration (Priority: P2)

**Goal**: Verify end-to-end Gate 2a execution on `data/videos/4.mp4` and `data/videos/8.mp4` with external `control:` overrides, `>= 30 FPS`, 1:1 `log.csv` parity, smooth steering, and dynamic curve slowdown.

**Independent Test**: Run `DrivingController` + `LaneDetector` + `LaneOverlayRenderer` on `4.mp4` (`0..674`) and `8.mp4` (`0..1454`) plus CLI override run inside Docker.

- [X] T013 [US5] Add Gate 2a real-video integration tests on `data/videos/4.mp4` and `data/videos/8.mp4` (verifying `[0, 100]` command bounds, anti-chatter steering, dynamic curve speed modulation, yellow line + `Wheel`/`Speed` overlay pixels, `>= 30 FPS`, 1:1 `log.csv` parity, and `control:` overrides in `meta.json`) in `tests/integration/test_gate2a_video.py`

**Checkpoint**: All 5 user stories independently tested and working.

---

## Phase 8: Polish & Docker Verification

**Purpose**: Finalize package exports and validate full test suite + `quickstart.md` Gate 2a scenarios inside Docker.

- [X] T014 Export `DrivingController` and `ControlConfig` in `src/autonomous_rc_car/__init__.py`
- [X] T015 Run full `pytest -v --cov=autonomous_rc_car --cov-report=term-missing` inside `autonomous-rc-car` Docker (verifying zero regressions in `001` and `002` tests and all `003` tests passing)
- [X] T016 Run `specs/003-driving-controller/quickstart.md` Gate 2a scenarios inside `autonomous-rc-car` Docker on `data/videos/4.mp4` and `data/videos/8.mp4` (clean + `--debug-overlay`) and visually inspect straight, curved, off-center, and end-of-video frames

---

## Dependencies & Execution Order

### Phase Dependencies
- **Setup (Phase 1)**: Starts immediately.
- **Foundational (Phase 2)**: Depends on Setup (`T001`) — **BLOCKS** all user stories.
- **US1 (Phase 3, MVP)**: Depends on Phase 2.
- **US2 (Phase 4, Gate 2a)**: `overlay.py` (`T006`) can start after Phase 2; `cli.py` (`T007`) depends on `T004` + `T006`.
- **US3 (Phase 5)**: Extends `controller.py` after `T004`.
- **US4 (Phase 6)**: Extends `controller.py` after `T009`.
- **US5 (Phase 7)**: Integration test depends on `T001`–`T012`.
- **Polish (Phase 8)**: Depends on Phases 3–7.

### Parallel Opportunities
- `T003` (`test_config.py`) in parallel after `T002`.
- `T006` (`overlay.py`) and `T008` (`test_overlay.py`) in parallel with `T004`–`T005` (`controller.py`).
- `T005`, `T010`, `T012` test additions run alongside each `controller.py` increment.

---

## Parallel Example: User Story 1 & User Story 2 (Gate 2a MVP)

```text
T004 [US1] Implement DrivingController steering + speed in src/autonomous_rc_car/controller.py
T006 [US2] Implement Gate 2a Wheel/Speed corner box in src/autonomous_rc_car/overlay.py
```

---

## Implementation Strategy

### MVP First (User Story 1 + User Story 2 = Gate 2a)
1. Complete **Setup + Foundational** (`T001`–`T003`).
2. Complete **US1 + US2** (`T004`–`T008`) → complete Gate 2a (`yellow center line` + `Wheel: XX%` / `Speed: YY%` on `4.mp4` & `8.mp4`).
3. Layer **US3** (immediate `FAILSAFE_STOP` + `CAUTION`), **US4** (anti-chatter + `dt`-safety + closed-loop bicycle proof), **US5** (real-video integration + external `control:` overrides), and **Phase 8** visual + pytest verification inside Docker.
