# Implementation Plan: Real-Time Lane & Center-Line Perception

**Branch**: `002-lane-perception` | **Date**: 2026-12-13 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `/workspace/specs/002-lane-perception/spec.md`

## Summary

Implement `LaneDetector` (`src/autonomous_rc_car/perception.py`) and `LaneOverlayRenderer` (`src/autonomous_rc_car/overlay.py`) plugging directly into `001-core-pipeline`'s `PerceptionStage` and `OverlayStage` contracts. Using color-agnostic local horizontal stripe contrast (Black-Hat, Top-Hat, and Lab chroma contrast with hysteresis-stabilized automatic or explicit track-polarity selection and ROI obstruction guard), BEV perspective warping, predictive steep-curve band tracing with solid-vs-dashed classification, triplet-locked adaptive road-width & temporal hypothesis scoring, normalized BEV ridge fitting (`u(s)`), perpendicular normal-vector offsets, and clamped continuous rendering, the detector tracks straight and curved roads accurately even when off-center across `4.mp4`/`8.mp4` (black-on-white), dark-mat competition tracks, and arbitrary high-contrast track colors at `>= 30 FPS` on CPU, rendering the yellow center line onto `overlay.mp4` by default via `python -m autonomous_rc_car`.

## Technical Context

**Language/Version**: Python 3.11+ (managed via `uv` + `pyproject.toml` + `uv.lock` in `/opt/venv`)
**Primary Dependencies**: `opencv-python` (`4.14.0`, morphological contrast, `cvtColor`, `getPerspectiveTransform`, `warpPerspective`, `polylines`), `numpy` (histogram/sliding-window extraction, weighted polynomial fitting, EMA), `PyYAML` (via `001` config loader)
**Storage**: YAML configuration (`config/default.yaml` `perception:` section) + `001` run recordings (`overlay.mp4`, `raw.mp4`, `log.csv`, `meta.json`)
**Testing**: `pytest` + `pytest-cov` inside `autonomous-rc-car` Docker container
**Target Platform**: `autonomous-rc-car` Linux Docker container (CPU only, headless, no X11/`cv2.imshow()`)
**Project Type**: Modular Python package extension under `src/autonomous_rc_car/`
**Performance Goals**: `>= 30 FPS` end-to-end perception + yellow center-line overlay + recording on `848x478` videos (`SC-005`)
**Constraints**: Color-agnostic contrast detection (works on both dark-on-light and light-on-dark mats + colored curbs), zero hard-coded track layouts, backwards-compatible with all `001` contracts and tests
**Scale/Scope**: 2 new core modules (`perception.py`, `overlay.py`), 4 targeted extensions (`contracts.py`, `config.py`, `cli.py`, `__init__.py`), `config/default.yaml`, and 3 new test files

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

- **I. Container-Only & Reproducible Environment:** PASS — Uses only `opencv-python`, `numpy`, `PyYAML`, and `pytest` already locked in `uv.lock`; diagnostic visuals render into `overlay.mp4` with `--debug-overlay` (zero X11/`cv2.imshow()`).
- **II. Source-Agnostic Autonomous Core:** PASS — `LaneDetector` implements `PerceptionStage` using only `frame.image`; zero track geometry or source branching.
- **III. Real-Time Autonomy & Assignment Contracts:** PASS — Targets `>= 30 FPS`, renders yellow center line (`BGR (0, 255, 255)`) at original resolution, and preserves `001`'s 1:1 `raw.mp4`/`overlay.mp4`/`log.csv`/`meta.json` contract.
- **IV. Safety & Fail-Safe Operation:** PASS — Transitions cleanly to `valid=False, confidence=0.0` after `hold_frames` on obstructed/blank frames so `003` can trigger lost-lane stop.
- **V. KISS & Student Accessibility:** PASS — Pure OpenCV + NumPy, all parameters in `config/default.yaml`, enabled automatically on CLI runs with optional `--debug-overlay`.
- **VI. Realistic Simulation & Generalizable Tuning:** PASS — Color-agnostic stripe contrast + configurable `lane_mode` and `track_polarity` generalize across unseen mats and simulator frames.
- **VII. Verification Before Advancement (test-verified per feature):** PASS — Unit + integration tests in `tests/unit/` and `tests/integration/` covering both track polarities, signs, single-boundary fallback, hold expiry, and `4.mp4`/`8.mp4` real videos.
- **Fixed Constraints (`src/autonomous_rc_car/`):** PASS — All modules live under `src/autonomous_rc_car/`.

*Post-Phase 1 re-check:* All gates remain PASS; `LanePerceptionResult.debug_info` defaults to `None` so `001` remains 100% backwards-compatible.

## Project Structure

### Documentation (this feature)

```text
specs/002-lane-perception/
├── plan.md              # This file (/speckit-plan command output)
├── research.md          # Phase 0 output (/speckit-plan command)
├── data-model.md        # Phase 1 output (/speckit-plan command)
├── quickstart.md        # Phase 1 output (/speckit-plan command)
├── contracts/           # Phase 1 output (/speckit-plan command)
│   ├── interfaces.md    # LaneDetector & LaneOverlayRenderer contracts
│   └── config_and_cli.md # perception: YAML schema & CLI --debug-overlay contract
└── tasks.md             # Phase 2 output (/speckit-tasks command - NOT created by /speckit-plan)
```

### Source Code (repository root)

```text
config/
└── default.yaml                           # Add perception: section

src/autonomous_rc_car/
├── __init__.py                            # Export LaneDetector, LaneOverlayRenderer, PerceptionConfig
├── contracts.py                           # Add optional debug_info field to LanePerceptionResult
├── config.py                              # Add PerceptionConfig dataclass + validation
├── perception.py                          # NEW: color-agnostic contrast + BEV + multi-cue LaneDetector
├── overlay.py                             # NEW: LaneOverlayRenderer (yellow center line + --debug-overlay)
└── cli.py                                 # Wire LaneDetector & LaneOverlayRenderer + --debug-overlay flag

tests/
├── unit/
│   ├── test_perception.py                 # Synthetic straight/offset/curve, both polarities, single-line, hold/loss
│   └── test_overlay.py                    # Yellow BGR(0,255,255) line, immutability, debug_overlay toggle
└── integration/
    └── test_perception_video.py           # Real videos 4.mp4 & 8.mp4 (>=90% valid, >=30 FPS, 1:1 parity)
```

**Structure Decision**: Add two focused modules (`perception.py` and `overlay.py`) alongside the existing `001` modules under `src/autonomous_rc_car/`, keeping the flat KISS structure established in `001`.

## Complexity Tracking

> No Constitution Check violations; nothing to justify.
