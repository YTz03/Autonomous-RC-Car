# Feature Specification: Real-Time Autonomous Driving Controller & Gate 2a Controls Overlay

**Feature Branch**: `003-driving-controller`
**Created**: 2026-12-13
**Status**: Draft

> The steering and speed law described here was replaced by `007-driving-controller-upgrade`.
**Input**: User description: "003-driving-controller: Real-time steering (Wheel: 0-100%, 50% straight) and forward speed (Speed: 0-100%, no reverse) control from lane perception cues, curve slowdown, lost-lane fail-safe stop, anti-chatter smoothing, and Gate 2a Wheel/Speed overlay rendering."

## Clarifications

### Session 2026-12-13

- Q: Which steering direction convention should Wheel % use? → A: `0%` = full left, `50%` = straight, `100%` = full right (consistent with `docs/SRS.md` and standard RC steering).
- Q: How should the controller react when lane confidence drops or the lane is lost? → A: Slow down smoothly during low confidence (`CAUTION`), then stop immediately (`Speed = 0%`, `Wheel = 50%`, `FAILSAFE_STOP`) as soon as perception reports `valid = False` (since `002-lane-perception` already holds briefly before declaring lost).
- Q: What should the default Gate 2a video overlay show alongside the yellow center line? → A: Clean readable corner box showing `Wheel: XX%` and `Speed: YY%` by default, with extra controller state/diagnostics only under `--debug-overlay`.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Compute Steering (`Wheel %`) & Forward Speed (`Speed %`) from Lane Geometry (Priority: P1)

As a student demonstrating Gate 2a, I want the system to translate each frame's detected lane geometry (lateral offset, heading error, road curvature, validity, and confidence) into bounded steering (`Wheel: 0–100%`, `50%` = straight) and forward speed (`Speed: 0–100%`, no reverse) commands so that the car steers smoothly toward the lane center and slows down appropriately for curves.

**Why this priority**: Translating lane perception into steering and forward throttle is the core autonomous driving capability required for Gate 2a and all downstream simulation (`004`) and physical car (`006`) stages.

**Independent Test**: Can be fully tested by feeding synthetic straight, off-center, curved, and combined off-center + curved lane perception inputs into the controller and verifying exact steering polarity, centered neutral output (`50%`), bounded `[0, 100]` percentages, and measurable speed reduction on sharp turns.

**Acceptance Scenarios**:

1. **Given** a valid, high-confidence straight lane (`offset_m = 0`, `heading_rad = 0`, `curvature = 0`), **When** the controller computes a driving command, **Then** it outputs neutral steering (`wheel` within `50% ± 2%`) and forward cruise speed within the configured `[min_speed, max_speed]` range.
2. **Given** a valid lane shifted or curving to the left (`+offset_m`, `+heading_rad`, or `+curvature`), **When** the controller computes a driving command, **Then** steering moves left (`wheel < 50%`, toward `0%`); when shifted or curving to the right (`-`), steering moves right (`wheel > 50%`, toward `100%`).
3. **Given** a sharp curve or large lateral offset, **When** the controller computes a driving command, **Then** forward `speed` decreases smoothly relative to straight-line cruise speed without ever commanding reverse (`speed >= 0%`).

---

### User Story 2 - Display Real-Time `Wheel` & `Speed` on Overlay Video & Enable by Default (Priority: P1)

As a student submitting Gate 2a, I want `overlay.mp4` to display clear, readable `Wheel: XX%` and `Speed: YY%` control readouts alongside the yellow lane center line and log every command to `log.csv` during default CLI runs so that Gate 2a deliverables are complete out of the box.

**Why this priority**: Displaying real-time `Wheel` and `Speed` controls alongside the yellow lane center line on FPV videos (`4.mp4`, `8.mp4`) is the exact completion gate for Assignment Milestone Gate 2a.

**Independent Test**: Can be fully tested by running the default CLI pipeline on `data/videos/4.mp4` and `data/videos/8.mp4` inside the project container and verifying `overlay.mp4` displays both the yellow center line and readable `Wheel: XX%` / `Speed: YY%` text while `log.csv` records dynamic, non-neutral per-frame commands with 1:1 parity.

**Acceptance Scenarios**:

1. **Given** a recorded FPV video (`data/videos/4.mp4` or `data/videos/8.mp4`) and default settings, **When** the CLI pipeline runs end-to-end, **Then** `overlay.mp4` renders both the bright yellow lane center line and a clean, readable corner box showing `Wheel: XX%` and `Speed: YY%` on every frame (with extra controller state and diagnostics shown only under `--debug-overlay`) without mutating `raw.mp4`.
2. **Given** a completed run, **When** `log.csv` is inspected alongside `overlay.mp4` and `raw.mp4`, **Then** every frame's logged `wheel` and `speed` values match the controller's output with 100% 1:1 frame parity.

---

### User Story 3 - Deterministic Lost-Lane & Low-Confidence Fail-Safe Stop (Priority: P1)

As a race operator, I want the controller to slow down when perception confidence drops and command a deterministic safe stop (`speed = 0%`, neutral `wheel = 50%`) whenever lane tracking is lost or invalid so that the car never drives blindly off-track or crashes into furniture.

**Why this priority**: Safe stopping on lane loss is a non-negotiable safety principle (Constitution IV) required before physical car testing and race tuning.

**Independent Test**: Can be fully tested by feeding sequences of valid frames followed by low-confidence, `valid = False`, and non-finite (`NaN`/`inf`) perception inputs, verifying deterministic transition into `FAILSAFE_STOP` (`speed = 0%`, `wheel = 50%`) and smooth recovery when valid tracking returns.

**Acceptance Scenarios**:

1. **Given** an invalid lane perception input (`valid = False`), confidence below the minimum cutoff, or non-finite values (`NaN`/`inf`), **When** the controller updates, **Then** it immediately enters `FAILSAFE_STOP` with no extra lost-lane grace timer, outputting `speed = 0.0%` and neutral steering `wheel = 50.0%`.
2. **Given** reduced perception confidence below the caution threshold, **When** the controller updates, **Then** it enters a caution state that reduces forward speed proportionally before reaching full stop if confidence drops below the minimum cutoff.
3. **Given** a recovery from `FAILSAFE_STOP` back to valid high-confidence lane tracking, **When** the controller updates, **Then** it resumes driving smoothly without sudden steering or throttle spikes.

---

### User Story 4 - Anti-Chatter Steering & Off-Center Curve Recovery (Priority: P2)

As a race operator tuning for fast laps, I want steering commands to be smoothed and rate-limited against frame-to-frame noise while still responding decisively when the car is both off-center and entering a tight curve so that the car neither oscillates wildly on straights nor runs wide on hairpins.

**Why this priority**: Raw per-frame perception noise causes servo chatter on straights, while overly damped smoothing causes understeer on tight corners; balancing both is essential for smooth lap completion.

**Independent Test**: Can be fully tested with noisy straight-lane sequences (verifying bounded frame-to-frame delta and low steering chatter) and combined off-center + tight-curve sequences (verifying decisive steering correction and speed reduction without violent full-lock ping-ponging).

**Acceptance Scenarios**:

1. **Given** a straight-lane sequence with alternating small lateral jitter, **When** the controller updates across consecutive frames, **Then** frame-to-frame steering changes stay bounded and smooth rather than oscillating back and forth.
2. **Given** a frame where the car is simultaneously far off-center and rounding a tight curve with moderate confidence, **When** the controller updates, **Then** it steers decisively toward the lane center, lowers speed for the turn, and keeps commands bounded within `[0, 100]`.

---

### User Story 5 - Configure Driving Parameters Externally with Fail-Fast Validation (Priority: P2)

As a student tuning speed and steering for a new track or simulator run, I want all controller parameters (speed limits, steering sensitivity, curve/offset slowdown, smoothing/rate limits, and fail-safe thresholds) to live in external configuration and fail fast on invalid settings before a run starts.

**Why this priority**: External validated configuration keeps tuning accessible without editing source code (Constitution V) and prevents unsafe runs caused by typos or out-of-range parameters.

**Independent Test**: Can be fully tested by loading default and overridden control configurations (including invalid cases such as `min_speed > max_speed`, speeds outside `[0, 100]`, negative gains, or unknown keys) and asserting upfront validation errors.

**Acceptance Scenarios**:

1. **Given** an external configuration overriding speed bounds, steering sensitivity, or fail-safe thresholds, **When** configuration is loaded, **Then** the controller uses those values without code changes.
2. **Given** invalid control settings (such as `min_speed > max_speed`, `max_speed > 100`, negative rate limits, or unknown `control:` keys), **When** configuration is validated, **Then** the system rejects the configuration immediately with a clear error naming the invalid setting.

---

### Edge Cases

- **First frame invalid**: If the very first frame has `valid = False`, the controller immediately emits `FAILSAFE_STOP` (`wheel = 50%`, `speed = 0%`) without assuming prior state.
- **Non-finite (`NaN`/`inf`) perception values**: Any `NaN` or infinite `offset_m`, `heading_rad`, `curvature`, or `confidence` triggers immediate safe stop (`wheel = 50%`, `speed = 0%`).
- **Zero or huge timestamp intervals (`dt <= 0` or stream stall)**: Duplicate timestamps (`dt = 0`), negative time jumps, or multi-second stalls never cause division-by-zero, infinite derivatives, or wild integral windup.
- **Rapid `valid`/`invalid` flickering**: Hysteresis or smooth recovery prevents harsh throttle jolts when lane visibility flickers for a single frame.
- **Picked-up / flipped camera ending (`4.mp4` frames ~685–818)**: When perception reports `HOLDING` with decaying confidence or `LOST`, the controller smoothly slows down and stops safely.
- **Multi-run reuse (`reset()`)**: Calling reset clears steering smoothing memory, previous timestamp, and fail-safe state cleanly between runs.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The driving controller MUST implement the `ControlStage` contract from `001-core-pipeline` (`update(perception, timestamp_s) -> DrivingCommand`) so it operates identically on perception outputs from recorded videos, future simulators, and future live cameras without source-specific branching or hard-coded track layouts.
- **FR-002**: The controller MUST compute bounded steering `wheel` in `[0.0, 100.0]` using the convention `0.0%` = full left, `50.0%` = straight ahead, `100.0%` = full right, responding proportionally and directionally to lateral offset (`+offset_m` -> `< 50%`), heading error (`+heading_rad` -> `< 50%`), and path curvature (`+curvature` -> `< 50%`).
- **FR-003**: The controller MUST compute bounded forward throttle `speed` in `[0.0, 100.0]` (no reverse) operating within configured `[min_speed, max_speed]` on clean straights and reducing speed smoothly in response to sharp curvature, large lateral offsets, and reduced perception confidence.
- **FR-004**: The controller MUST enforce anti-chatter steering smoothness (bounded steering rate/smoothing) so high-frequency perception noise does not cause violent frame-to-frame steering oscillations.
- **FR-005**: The controller MUST enforce deterministic fail-safe stopping with no extra lost-lane grace timer: enter `CAUTION` slow-down when confidence falls below the caution threshold, and immediately emit `FAILSAFE_STOP` (`speed = 0.0%`, neutral `wheel = 50.0%`) whenever `valid` is false, confidence falls below the minimum cutoff, or any perception input is non-finite, recovering smoothly when valid tracking returns.
- **FR-006**: The controller MUST handle arbitrary frame rates and irregular `timestamp_s` intervals safely (`dt <= 0` or large gaps clamped cleanly) and provide a `reset()` method to clear internal state between runs.
- **FR-007**: Overlay rendering MUST display a clean, high-contrast corner box with real-time `Wheel: XX%` and `Speed: YY%` text onto `overlay.mp4` alongside `002`'s bright yellow center line at the input video's original resolution by default (with extra controller state `DRIVING`/`CAUTION`/`FAILSAFE_STOP` and perception diagnostics shown only when `--debug-overlay` is enabled) without mutating `frame.image`.
- **FR-008**: The pipeline MUST record exact per-frame computed `wheel` and `speed` values into `001`'s `log.csv` with 100% 1:1 parity across `raw.mp4`, `overlay.mp4`, `log.csv`, and `meta.json`.
- **FR-009**: All controller parameters MUST be loaded from external configuration (`control:` section) and validated upfront (including bounds and cross-field invariants) before creating any run directory.
- **FR-010**: The CLI entry point MUST wire the autonomous driving controller as the default `ControlStage` for video runs (replacing `NeutralController`), delivering complete Gate 2a output by default.
- **FR-011**: End-to-end perception + driving control + Gate 2a overlay + recording MUST run in real time on CPU inside the project container (`>= 30 FPS` on standard `848x478` FPV videos).

### Key Entities

- **DrivingCommand** *(from `001-core-pipeline`)*: Per-frame actuator output (`wheel` in `[0, 100]`, `speed` in `[0, 100]`, `state` label).
- **ControlConfiguration**: Validated external settings under `control:` governing speed range, steering sensitivity, curvature/offset speed reduction, steering smoothing/rate limits, and confidence/fail-safe thresholds.
- **ControllerState**: Internal state machine (`DRIVING`, `CAUTION`, `FAILSAFE_STOP`) plus smoothed command memory and previous timestamp for `dt`-aware updates.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On synthetic straight, left/right offset, left/right curved, and combined off-center + tight-curve perception inputs, the controller produces **100%** directionally correct steering (`50% ± 2%` when centered/straight, `< 50%` on left offset/curve, `> 50%` on right offset/curve) and reduces speed by **>= 20%** on sharp curves compared to straight-line cruise.
- **SC-002**: On invalid (`valid = False`), below-cutoff confidence, or non-finite (`NaN`/`inf`) perception inputs, the controller deterministically outputs `speed = 0.0%` and `wheel = 50.0%` (`FAILSAFE_STOP`) and never emits values outside `[0.0, 100.0]`.
- **SC-003**: On the on-track driving segments of `data/videos/4.mp4` (`frames 0..674`) and `data/videos/8.mp4` (`all 1455 frames`), controller outputs stay strictly within `[0, 100]`, exhibit smooth anti-chatter steering (bounded frame-to-frame steering delta and low second-difference chatter), and modulate speed dynamically between straights and corners.
- **SC-004**: Rendered `overlay.mp4` videos for `4.mp4` and `8.mp4` visibly display both the bright yellow lane center line and a clean, readable corner box with `Wheel: XX%` / `Speed: YY%` text while maintaining **100%** 1:1 parity with `log.csv` and `raw.mp4`.
- **SC-005**: End-to-end perception + control + Gate 2a overlay + recording runs at **>= 30 FPS** inside the `autonomous-rc-car` Docker container on `848x478` FPV videos (`4.mp4` and `8.mp4`).
- **SC-006**: Invalid `control:` configurations fail fast with human-readable validation errors before any run directory or artifact is created.
- **SC-007**: All automated unit and integration tests for `003-driving-controller` pass alongside all `001` and `002` tests inside the project container with zero regressions.

## Assumptions

- **Steering convention**: Standard RC servo convention where `0%` = full left, `50%` = straight, `100%` = full right (locked in `## Clarifications`).
- **Control law deferred**: Specific steering/speed mathematical formulation (gains, look-ahead weighting, smoothing filter) is chosen during `/speckit-plan`.
- **Hardware link deferred**: Translating `DrivingCommand` percentages into the RC car's UDP packet bytes belongs to `006-car-bridge`.
