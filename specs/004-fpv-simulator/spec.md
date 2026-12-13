# Feature Specification: Realistic FPV Car & Track Simulator (Gate 2b)

**Feature Branch**: `004-fpv-simulator`
**Created**: 2026-12-13
**Status**: Draft
**Input**: User description: "004-fpv-simulator: Realistic low-mounted FPV car and track simulator closely matching physical video and mini RC car behavior, driven in closed loop by 002-lane-perception and 003-driving-controller across multiple changeable tracks with lap/lane-exit telemetry (Gate 2b)."

## Clarifications

### Session 2026-12-13

- Q: Which track appearance should the simulator use by default? → A: White mat with black solid edges and black dashed center on a dark floor (matching `4.mp4`/`8.mp4`), with dark-mat light/colored markings selectable in configuration.
- Q: Which track layouts should the simulator support? → A: 3 built-in closed-loop tracks (`oval`, `s_curve`, `hairpin`) plus optional custom top-down mat image loading via configuration.
- Q: Should camera/lighting realism effects (mild blur, noise, brightness, slight camera jitter) be enabled by default? → A: Mild camera realism ON by default (subtle blur, noise, brightness, and camera jitter matching real FPV footage), toggleable off via configuration.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Closed-Loop Autonomous Driving via Same Pipeline (Priority: P1)

As a student demonstrating Gate 2b, I want the simulator to plug directly into the existing pipeline so that the exact same lane perception (`002`) and driving controller (`003`) drive the virtual RC car in closed loop, complete autonomous laps without human intervention, and record `raw.mp4`, `overlay.mp4`, `log.csv`, and `meta.json`.

**Why this priority**: Demonstrating an FPV simulation closely matching physical video/car behavior driven by the same control solution is the core deliverable of Assignment Milestone Gate 2b.

**Independent Test**: Can be fully tested by running the pipeline with `--source sim` inside the project container and verifying the car completes at least 1 full lap in under 60 simulated seconds with zero lane exits while recording 1:1 `raw.mp4`, `overlay.mp4`, `log.csv`, and `meta.json`.

**Acceptance Scenarios**:

1. **Given** the default simulated track and unchanged `002` perception + `003` controller, **When** a closed-loop simulation runs for up to 60 simulated seconds, **Then** the virtual car completes at least 1 full lap with 0 lane exits and never leaves the track.
2. **Given** recording is enabled during a simulated run, **When** the run completes, **Then** `raw.mp4`, `overlay.mp4` (showing the yellow center line and `Wheel`/`Speed` box), `log.csv`, and `meta.json` are saved with 100% 1:1 frame parity.

---

### User Story 2 - Realistic Mini RC Car Dynamics (Priority: P1)

As a developer validating control behavior before touching the physical car, I want the virtual car to respond realistically to `Wheel %` (`0%` left, `50%` straight, `100%` right) and `Speed %` (`0%` stop, forward only) including steering geometry, actuator lag, and command latency so that gains tuned in simulation transfer reliably to the real car.

**Why this priority**: Without realistic steering limits, response lag, and Wi-Fi/actuator latency, controllers that look good in naive math fail when deployed on the physical RC car.

**Independent Test**: Can be fully tested by sending deterministic open-loop `Wheel` and `Speed` commands into the simulator and verifying directional turning, zero motion at `Speed = 0%`, measurable command latency delay, and smooth actuator lag response.

**Acceptance Scenarios**:

1. **Given** a stationary car commanded with `Speed = 0%` (or `stop()`), **When** frames advance, **Then** the car remains stationary without drifting forward or reversing.
2. **Given** forward throttle (`Speed > 0%`) with `Wheel < 50%` (or `Wheel > 50%`), **When** frames advance, **Then** the car turns smoothly left (or right) after the configured command latency delay and actuator lag, whereas `Wheel = 50%` drives straight.

---

### User Story 3 - Realistic FPV Camera & Changeable Track Layouts (Priority: P1)

As a student preparing for unseen competition tracks, I want the simulator to render low-mounted FPV camera views resembling the real classroom mat across multiple distinct track layouts, track color styles, and optional lighting/camera perturbations so that perception and control are tested on realistic, varied scenes.

**Why this priority**: The assignment states that the actual race track may change and requires the FPV simulation to resemble the real video as closely as possible.

**Independent Test**: Can be fully tested by rendering FPV frames across multiple built-in tracks and both track color polarities (dark-on-light and light-on-dark), feeding them into `002-lane-perception`, and verifying `>= 95%` valid lane detection on clean frames.

**Acceptance Scenarios**:

1. **Given** any of the 3 built-in closed-loop track layouts (`oval`, `s_curve`, `hairpin`) or an optional custom top-down mat image configured externally, **When** the simulator renders FPV frames from the car's low-mounted camera, **Then** each track produces distinct perspective road views with solid outer boundaries, optional dashed center line, surrounding floor, and horizon background.
2. **Given** the default white-mat (`dark_on_light`) or selectable dark-mat (`light_on_dark`) appearance style and mild camera realism effects (ON by default, toggleable via configuration), **When** `002-lane-perception` processes rendered frames, **Then** perception detects the lane cleanly across both polarities (`>= 95%` valid rate).

---

### User Story 4 - Race Telemetry, Lap Counter & Lane-Exit Scoring (Priority: P2)

As a race engineer preparing for automated tuning (`005`), I want the simulator to automatically measure completed laps, lap times, lane-exit events, lateral error from the center line, and distance traveled so that every simulated race produces objective pass/fail and speed metrics.

**Why this priority**: Objective lap-time and lane-exit telemetry turns visual simulation into an automated benchmark for Gate 2b and `005-training-benchmark`.

**Independent Test**: Can be fully tested by driving controlled paths inside the simulator (completing laps and deliberately steering off-track) and asserting accurate lap increments, lap times, lateral errors, and lane-exit counts.

**Acceptance Scenarios**:

1. **Given** a car completing full circuits around a closed-loop track, **When** it crosses the start/finish line in the forward direction, **Then** the lap counter increments accurately and records each lap's duration.
2. **Given** a car steering outside the lane boundaries, **When** its center/wheels leave the drivable mat width, **Then** a lane-exit event is counted and lateral error is recorded accurately without crashing the simulation.

---

### User Story 5 - External Config, Deterministic Seeds & Headless Speed (Priority: P2)

As a student running experiments inside the headless container, I want all simulator settings in external YAML configuration, reproducible seeded runs, CLI `--source sim` support, and faster-than-real-time headless execution (`>= 30 FPS`) so that races are easy to run and repeat.

**Why this priority**: Fast, deterministic headless execution via CLI and external config is required by Constitution Principles I, V, and VI and enables batch tuning in `005`.

**Independent Test**: Can be fully tested by running two seeded CLI simulations with `--source sim` inside Docker, verifying identical outputs, fast headless throughput (`>= 30 FPS`), and upfront fail-fast rejection of invalid `sim:` settings.

**Acceptance Scenarios**:

1. **Given** identical `sim:` configuration and random `seed`, **When** two headless runs execute back-to-back, **Then** both produce identical race telemetry and command logs.
2. **Given** invalid `sim:` settings (such as unknown keys, unknown track name, non-positive FPS/dimensions, or negative lag/latency), **When** configuration is validated, **Then** the system rejects the run upfront with a clear error naming the invalid setting.

---

### Edge Cases

- **Off-center or misaligned start pose**: Starting slightly off-center or angled still renders valid FPV frames and allows `002`+`003` to recover onto the center line.
- **Zero throttle / `FAILSAFE_STOP`**: Commanding `Speed = 0%` or calling `stop()` halts forward motion cleanly without phantom drift.
- **Empty command latency queue on initial frames**: Before `latency_s` has elapsed, the car uses safe neutral steering (`50%`) and `0%` speed rather than failing or reading uninitialized memory.
- **Car drives completely off-track**: Lane exits are counted cleanly and the simulation stays bounded without crashing or hanging.
- **Duration limit & `reset()`**: Ending at `--max-duration` or calling `reset()` restores initial pose, physics state, latency buffer, and telemetry cleanly for repeated episodes.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The simulator MUST implement both `FrameSource` and `CommandSink` contracts from `001-core-pipeline` so `Pipeline` runs the unchanged `002-lane-perception` and `003-driving-controller` without source-specific branching.
- **FR-002**: Vehicle dynamics MUST respond to `Wheel %` (`0%` = full left, `50%` = straight, `100%` = full right) and `Speed %` (`0%` = stop, forward only, no reverse) with configurable wheelbase, max speed, max steering angle, actuator response lag, and command latency.
- **FR-003**: FPV camera rendering MUST project a configurable closed-loop track onto realistic low-mounted perspective frames showing road surface, solid outer boundaries, optional dashed center line, surrounding floor, and horizon background.
- **FR-004**: The simulator MUST provide 3 distinct built-in closed-loop track layouts (`oval`, `s_curve`, `hairpin`) plus optional custom top-down mat image loading (`custom_mat_path`), all selectable via external configuration or CLI without editing code.
- **FR-005**: The simulator MUST default to a white track mat with black solid edges and black dashed center on a dark floor (`dark_on_light` matching `4.mp4`/`8.mp4`), support dark-mat light/colored markings (`light_on_dark`), and apply mild seeded camera realism perturbations (subtle blur, noise, brightness, slight camera jitter) by default with a configuration toggle to disable them.
- **FR-006**: The simulator MUST compute ground-truth race telemetry during each run: completed lap count, per-lap times, lane-exit count, mean/max absolute lateral error, total distance traveled, and elapsed simulated time.
- **FR-007**: The simulator MUST support deterministic seeded execution and clean `reset()` (with optional seed or start-pose override) so identical configs and seeds yield identical rollouts.
- **FR-008**: When recording is enabled, simulated runs MUST save `raw.mp4`, `overlay.mp4`, `log.csv`, and `meta.json` (including race telemetry) with 100% 1:1 parity, while supporting `--no-record` for fast headless evaluation.
- **FR-009**: All simulator settings MUST be loaded from external YAML configuration (`sim:` section) and validated upfront before creating any run directory.
- **FR-010**: The CLI entry point MUST support `--source sim` (plus track and seed selection) running the full `002` + `003` autonomous driving stack seamlessly alongside `--source video`.
- **FR-011**: Headless closed-loop simulation (`sim` + `002` + `003` + `overlay`) MUST run at `>= 30 FPS` on CPU inside the project container.
- **FR-012**: The simulator MUST enforce clean shutdown (`stop()` halts vehicle throttle and `close()` releases all resources cleanly).

### Key Entities

- **SimConfiguration**: Validated external settings under `sim:` governing frame size, FPS, track layout, track appearance/polarity, lane dimensions, vehicle physics (wheelbase, max speed, steering angle, lag, latency), camera geometry, realism perturbations, and random seed.
- **TrackLayout**: Closed-loop track centerline geometry and road width defining drivable lane boundaries, start/finish line, and ground-truth arc-length progress.
- **VehicleState**: Simulated car pose `(x, y, yaw)`, current velocity, effective steering angle, and buffered delayed commands.
- **RaceTelemetry**: Objective per-run performance summary (`laps_completed`, `lap_times_s`, `lane_exits`, `mean_abs_offset_m`, `max_abs_offset_m`, `distance_m`, `elapsed_s`, `passed_min_goal`).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Driving the unchanged `002-lane-perception` + `003-driving-controller` in closed loop completes **>= 1 full lap in < 60 simulated seconds with 0 lane exits** on the default track, and completes laps cleanly across all **3 built-in track layouts** (`oval`, `s_curve`, `hairpin`).
- **SC-002**: `002-lane-perception` achieves **>= 95%** valid detection rate (`confidence >= 0.4`) on simulated FPV frames across both track polarities (`dark_on_light` and `light_on_dark`), both with mild default camera realism ON and with realism toggled OFF.
- **SC-003**: Open-loop physics verification confirms `100%` directional accuracy (`wheel < 50%` turns left, `wheel > 50%` turns right, `wheel = 50%` travels straight), zero motion at `speed = 0%`, measurable command latency delay, and smooth actuator lag.
- **SC-004**: Race telemetry accurately counts completed laps, measures lap durations, computes lateral error within bounded tolerance, and increments `lane_exits` when the vehicle crosses outside the lane boundaries.
- **SC-005**: Two consecutive runs with identical `sim:` configuration and `seed` produce **100% identical** race telemetry and `log.csv` command sequences.
- **SC-006**: End-to-end headless closed-loop simulation (`sim` + `002` + `003` + `overlay` + recording) runs at **>= 30 FPS** inside the `autonomous-rc-car` Docker container with 100% 1:1 `raw.mp4`/`overlay.mp4`/`log.csv` parity.
- **SC-007**: Invalid `sim:` configurations fail fast upfront, and all `004-fpv-simulator` tests pass alongside all `001`, `002`, and `003` tests inside Docker with zero regressions.

## Assumptions

- **Rendering & physics design deferred**: Choosing between ground-homography top-down mat projection vs. procedural 3D/raycast rendering and exact bicycle/lag equations belongs to `/speckit-plan`.
- **Automated parameter optimization deferred**: Multi-track hyperparameter sweeps belong to `005-training-benchmark`.
- **Hardware empirical calibration deferred**: Updating `sim:` defaults with physical car measurements belongs to `006-car-bridge`.
