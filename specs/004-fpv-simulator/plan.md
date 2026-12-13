# Implementation Plan: Realistic FPV Car & Track Simulator (Gate 2b)

**Branch**: `004-fpv-simulator` | **Date**: 2026-12-13 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `/workspace/specs/004-fpv-simulator/spec.md`

## Summary

Implement `TrackLayout` / `build_track` (`src/autonomous_rc_car/tracks.py`) and `FpvSimulator` (`src/autonomous_rc_car/sim.py`) plugging directly into `001-core-pipeline`'s `FrameSource` and `CommandSink` contracts so the exact unchanged `002-lane-perception` and `003-driving-controller` drive the simulated mini RC car in closed loop. Using flat-world ground-plane homography rendering across 3 built-in closed-loop tracks (`oval`, `s_curve`, `hairpin`) plus optional custom top-down mat photos, dark-on-light (`4.mp4`/`8.mp4` style) and light-on-dark appearances, mild seeded camera realism, kinematic bicycle dynamics with steering/throttle lag and command latency, and ground-truth lap/lane-exit telemetry, `004-fpv-simulator` delivers **Gate 2b** at `>= 30 FPS` headless on CPU.

## Technical Context

**Language/Version**: Python 3.11+ (managed via `uv` + `pyproject.toml` + `uv.lock` in `/opt/venv`)
**Primary Dependencies**: `opencv-python` (`warpPerspective`, track canvas drawing, Gaussian blur), `numpy` (homography math, bicycle kinematics, polyline projection, seeded noise), `PyYAML` (via `001` config loader)
**Storage**: YAML configuration (`config/default.yaml` `sim:` section) + `001` run recordings (`overlay.mp4`, `raw.mp4`, `log.csv`, `meta.json` with `race_telemetry`)
**Testing**: `pytest` + `pytest-cov` inside `autonomous-rc-car` Docker container
**Target Platform**: `autonomous-rc-car` Linux Docker container (CPU only, headless, no X11/GPU)
**Project Type**: Modular Python package extension under `src/autonomous_rc_car/`
**Performance Goals**: `>= 30 FPS` headless closed-loop simulation (`sim` + `002` + `003` + `overlay` + recording) on CPU (`SC-006`)
**Constraints**: Implements `FrameSource` + `CommandSink`, deterministic seeded execution, `0%` left / `50%` straight / `100%` right / no reverse, backwards-compatible with all `001`–`003` tests
**Scale/Scope**: 2 new core modules (`tracks.py`, `sim.py`), 5 targeted updates (`config.py`, `recorder.py`, `cli.py`, `__init__.py`, `config/default.yaml`), 2 new test files (`test_sim.py`, `test_gate2b_sim.py`), and compatibility update to `test_config.py`

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

- **I. Container-Only & Reproducible Environment:** PASS — Uses only `opencv-python`, `numpy`, and `PyYAML` already locked in `uv.lock`; runs 100% headless inside `autonomous-rc-car` Docker.
- **II. Source-Agnostic Autonomous Core:** PASS — `FpvSimulator` implements `FrameSource` and `CommandSink`; `002` perception and `003` controller run completely unchanged without source branching.
- **III. Real-Time Autonomy & Assignment Contracts:** PASS — Zero human in the loop, `Wheel` (`50%` straight) / forward `Speed`, `>= 30 FPS`, and 1:1 `raw.mp4`/`overlay.mp4`/`log.csv`/`meta.json` recording.
- **IV. Safety & Fail-Safe Operation:** PASS — `stop()` and `Speed = 0%` halt vehicle motion cleanly; `close()` releases resources cleanly.
- **V. KISS & Student Accessibility:** PASS — Simple ~350-line flat-world homography + bicycle simulator, all 20 parameters externalized in `config/default.yaml` (`sim:`), runnable with `--source sim`.
- **VI. Realistic Simulation & Generalizable Tuning:** PASS — Matches `4.mp4`/`8.mp4` low-mounted FPV perspective, includes actuator lag + command latency + mild camera realism, and provides 3 distinct tracks + custom mat loading.
- **VII. Verification Before Advancement (test-verified per feature):** PASS — Unit tests (open-loop physics, lag/latency, telemetry laps/exits, determinism, `002` transfer across both polarities) + closed-loop Gate 2b integration tests across all 3 tracks inside Docker.
- **Fixed Constraints (`src/autonomous_rc_car/`):** PASS — All modules live under `src/autonomous_rc_car/`.

*Post-Phase 1 re-check:* All gates remain PASS; `RunRecorder.close(summary, extra_meta=...)` keeps `extra_meta` optional (`None` default) so all `001`–`003` callers remain 100% backwards-compatible.

## Project Structure

### Documentation (this feature)

```text
specs/004-fpv-simulator/
├── plan.md              # This file (/speckit-plan command output)
├── research.md          # Phase 0 output (/speckit-plan command)
├── data-model.md        # Phase 1 output (/speckit-plan command)
├── quickstart.md        # Phase 1 output (/speckit-plan command)
├── contracts/           # Phase 1 output (/speckit-plan command)
│   ├── interfaces.md    # TrackLayout & FpvSimulator contracts
│   └── config_and_cli.md # sim: YAML schema & CLI --source sim contract
└── tasks.md             # Phase 2 output (/speckit-tasks command - NOT created by /speckit-plan)
```

### Source Code (repository root)

```text
config/
└── default.yaml                           # Add sim: section

src/autonomous_rc_car/
├── __init__.py                            # Export FpvSimulator, RaceTelemetry, SimConfig, TrackLayout, VehicleState
├── config.py                              # Add SimConfig, ALLOWED_SOURCES += "sim", sim_overrides
├── tracks.py                              # NEW: 3 built-in closed-loop tracks, custom mat loader, map canvas
├── sim.py                                 # NEW: Ground-homography FPV renderer, bicycle+lag+latency, telemetry
├── recorder.py                            # Add optional extra_meta to RunRecorder.close() for race_telemetry
└── cli.py                                 # Wire --source sim, --track, --sim-style, --seed, --no-realism

tests/
├── unit/
│   ├── test_config.py                     # Update extras test (use car:) + SimConfig fail-fast tests
│   └── test_sim.py                        # NEW: Physics, lag/latency, telemetry, determinism, 002 perception transfer
└── integration/
    └── test_gate2b_sim.py                 # NEW: Closed-loop Gate 2b across oval, s_curve, hairpin + CLI --source sim
```

**Structure Decision**: Keep track generation (`tracks.py`) cleanly separated from physics + FPV homography rendering (`sim.py`) under `src/autonomous_rc_car/`, maintaining KISS modularity.

## Complexity Tracking

> No Constitution Check violations; nothing to justify.
