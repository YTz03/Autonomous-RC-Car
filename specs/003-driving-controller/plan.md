# Implementation Plan: Real-Time Autonomous Driving Controller & Gate 2a Controls Overlay

**Branch**: `003-driving-controller` | **Date**: 2026-12-13 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `/workspace/specs/003-driving-controller/spec.md`

## Summary

Implement `DrivingController` (`src/autonomous_rc_car/controller.py`) plugging directly into `001-core-pipeline`'s `ControlStage` contract, extend `LaneOverlayRenderer` (`src/autonomous_rc_car/overlay.py`) with a clean Gate 2a `Wheel: XX%` / `Speed: YY%` corner box, add validated `ControlConfig` (`src/autonomous_rc_car/config.py` + `config/default.yaml`), and wire `DrivingController` as the default controller in `cli.py`. Using a Stanley + curvature-feedforward steering law, hyperbolic curve/offset speed modulation, confidence-gated caution/fail-safe stopping, and `dt`-aware anti-chatter smoothing + rate limiting, the system delivers complete **Gate 2a** output at `>= 30 FPS` on CPU and is verified in closed loop against a kinematic bicycle model as well as on `data/videos/4.mp4` and `data/videos/8.mp4`.

## Technical Context

**Language/Version**: Python 3.11+ (managed via `uv` + `pyproject.toml` + `uv.lock` in `/opt/venv`)
**Primary Dependencies**: Python standard library (`math`), `numpy` (for tests/vector checks), `opencv-python` (for `LaneOverlayRenderer` corner card text), `PyYAML` (via `001` config loader)
**Storage**: YAML configuration (`config/default.yaml` `control:` section) + `001` run recordings (`overlay.mp4`, `raw.mp4`, `log.csv`, `meta.json`)
**Testing**: `pytest` + `pytest-cov` inside `autonomous-rc-car` Docker container
**Target Platform**: `autonomous-rc-car` Linux Docker container (CPU only, headless, no X11/`cv2.imshow()`)
**Project Type**: Modular Python package extension under `src/autonomous_rc_car/`
**Performance Goals**: `>= 30 FPS` end-to-end perception + driving control + Gate 2a overlay + recording on `848x478` videos (`SC-005`)
**Constraints**: Source-agnostic `ControlStage` (`0%` left, `50%` straight, `100%` right, no reverse), deterministic `FAILSAFE_STOP` on invalid/non-finite/low-confidence inputs, backwards-compatible with all `001` and `002` tests
**Scale/Scope**: 1 new core module (`controller.py`), 4 targeted updates (`config.py`, `overlay.py`, `cli.py`, `__init__.py`), `config/default.yaml`, 2 new test files (`test_controller.py`, `test_gate2a_video.py`), and compatibility updates to `test_config.py` and `test_overlay.py`

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

- **I. Container-Only & Reproducible Environment:** PASS — Uses zero new external dependencies outside `uv.lock`; runs 100% headless inside `autonomous-rc-car` Docker.
- **II. Source-Agnostic Autonomous Core:** PASS — `DrivingController` implements `ControlStage` using only `LanePerceptionResult` and `timestamp_s`; zero source or track-layout branching.
- **III. Real-Time Autonomy & Assignment Contracts:** PASS — `wheel ∈ [0, 100]` (`50%` = straight), `speed ∈ [0, 100]` (no reverse), renders yellow center line + `Wheel: XX%` / `Speed: YY%` onto `overlay.mp4`, and logs 1:1 `<time, frame, wheel, speed>` to `log.csv` at `>= 30 FPS`.
- **IV. Safety & Fail-Safe Operation:** PASS — Immediate `FAILSAFE_STOP` (`speed=0.0`, `wheel=50.0`) on `valid=False`, `confidence < min_confidence`, or non-finite inputs, plus `CAUTION` slowdown on reduced confidence.
- **V. KISS & Student Accessibility:** PASS — Simple physics-based Stanley + curvature law with all 15 tunable parameters externalized in `config/default.yaml` (`control:`).
- **VI. Realistic Simulation & Generalizable Tuning:** PASS — Source-agnostic controller transfers directly to `004-fpv-simulator` (Gate 2b) and `006-car-bridge`, verified in closed loop with a kinematic bicycle test.
- **VII. Verification Before Advancement (test-verified per feature):** PASS — Unit tests (polarity, speed slowdown, fail-safe, `NaN`/`dt` edge cases, anti-chatter, closed-loop bicycle convergence), config validation tests, overlay tests, and `4.mp4`/`8.mp4` Gate 2a integration tests executed inside Docker.
- **Fixed Constraints (`src/autonomous_rc_car/`):** PASS — All modules live under `src/autonomous_rc_car/`.

*Post-Phase 1 re-check:* All gates remain PASS; `PipelineConfig.control` defaults cleanly when `control:` is absent, preserving backwards compatibility.

## Project Structure

### Documentation (this feature)

```text
specs/003-driving-controller/
├── plan.md              # This file (/speckit-plan command output)
├── research.md          # Phase 0 output (/speckit-plan command)
├── data-model.md        # Phase 1 output (/speckit-plan command)
├── quickstart.md        # Phase 1 output (/speckit-plan command)
├── contracts/           # Phase 1 output (/speckit-plan command)
│   ├── interfaces.md    # DrivingController & Gate 2a LaneOverlayRenderer contracts
│   └── config_and_cli.md # control: YAML schema & CLI default wiring
└── tasks.md             # Phase 2 output (/speckit-tasks command - NOT created by /speckit-plan)
```

### Source Code (repository root)

```text
config/
└── default.yaml                           # Add control: section

src/autonomous_rc_car/
├── __init__.py                            # Export DrivingController, ControlConfig
├── config.py                              # Add ControlConfig dataclass + validation
├── controller.py                          # NEW: Stanley + curvature DrivingController (ControlStage)
├── overlay.py                             # Add clean Gate 2a Wheel/Speed corner box (+ state in debug)
└── cli.py                                 # Wire DrivingController(cfg.control) as default controller

tests/
├── unit/
│   ├── test_config.py                     # Update extras test (use sim:) + ControlConfig fail-fast tests
│   ├── test_controller.py                 # NEW: Steering/speed, fail-safe, dt, anti-chatter, bicycle closed-loop
│   └── test_overlay.py                    # Verify Gate 2a Wheel/Speed corner box & debug HUD placement
└── integration/
    └── test_gate2a_video.py               # NEW: End-to-end Gate 2a on 4.mp4 & 8.mp4 (overlay + log.csv + FPS)
```

**Structure Decision**: Add one focused module (`controller.py`) under `src/autonomous_rc_car/` and extend `config.py`, `overlay.py`, and `cli.py`, preserving the flat KISS layout from `001` and `002`.

## Complexity Tracking

> No Constitution Check violations; nothing to justify.
