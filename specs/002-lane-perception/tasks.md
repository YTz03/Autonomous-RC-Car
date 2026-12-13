---
description: "Task list for 002-lane-perception (Real-Time Lane & Center-Line Perception)"
---

# Tasks: Real-Time Lane & Center-Line Perception

**Input**: Design documents from `/specs/002-lane-perception/`
**Prerequisites**: `plan.md` (required), `spec.md` (required for user stories), `research.md`, `data-model.md`, `contracts/`
**Execution Environment**: All code, tests, and validation commands MUST run inside the `autonomous-rc-car` Docker container (`docker compose exec app ...`).
**Tests**: Test-verified per feature per Constitution Principle VII — unit and integration `pytest` tests are written alongside implementation and verified inside Docker.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: User story label (`[US1]`–`[US5]`) for User Story phases only
- Every task includes exact file paths and explicit `data-model.md` citations for constrained fields.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Extend default YAML configuration and shared `LanePerceptionResult` contract cleanly.

- [X] T001 Add `perception:` configuration section per `contracts/config_and_cli.md` in `config/default.yaml`
- [X] T002 [P] Add optional `LanePerceptionResult.debug_info` field (default `None`, backwards-compatible with `001` per `data-model.md`) in `src/autonomous_rc_car/contracts.py`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Validate all `PerceptionConfig` settings upfront before running perception.

**⚠️ CRITICAL**: No user story implementation begins until this phase is complete.

- [X] T003 Implement `PerceptionConfig` dataclass (`PerceptionConfig.proc_width`, `PerceptionConfig.proc_height`, `PerceptionConfig.roi_top_ratio`, `PerceptionConfig.trapezoid_top_width`, `PerceptionConfig.trapezoid_bottom_width`, `PerceptionConfig.track_polarity`, `PerceptionConfig.lane_mode`, `PerceptionConfig.lane_width_m`, `PerceptionConfig.contrast_threshold`, `PerceptionConfig.smoothing_alpha`, `PerceptionConfig.hold_frames`, `PerceptionConfig.debug_overlay` per `data-model.md`, enforcing `trapezoid_top_width <= trapezoid_bottom_width`), attach `PipelineConfig.perception`, and add `perception_overrides` to `load_config()` in `src/autonomous_rc_car/config.py`
- [X] T004 [P] Update `test_override_deep_merge_and_extras_preserved` (verify `cfg.perception.lane_width_m == 0.25` and test `cfg.extras` with `control:`) and add `PerceptionConfig` fail-fast validation unit tests (out-of-range ratios, inverted trapezoid, invalid `track_polarity`/`lane_mode`, negative `lane_width_m`/`hold_frames`, unknown `perception` keys) in `tests/unit/test_config.py`

---

## Phase 3: User Story 1 - Detect Lane Center Line on Any FPV Frame & Draw Yellow Overlay (Priority: P1) 🎯 MVP

**Goal**: Detect lane markings across any high-contrast mat/line colors, compute the road center line, render it in bright yellow on `overlay.mp4`, and enable it by default in CLI video runs.

**Independent Test**: Run `python -m autonomous_rc_car --video data/videos/4.mp4` inside Docker and verify `overlay.mp4` renders a continuous yellow center line following the track.

- [X] T005 [US1] Implement color-agnostic local stripe segmentation (Black-Hat, Top-Hat, Lab chroma local contrast, automatic road-luminance polarity selection) and BEV homography warp in `src/autonomous_rc_car/perception.py`
- [X] T006 [US1] Implement multi-cue BEV line extraction (left solid, dashed center, right solid), weighted polynomial center fit, and original-resolution back-projection into `LanePerceptionResult.center_line_px` (`data-model.md`, `contracts/interfaces.md`) in `src/autonomous_rc_car/perception.py`
- [X] T007 [P] [US1] Implement `LaneOverlayRenderer` rendering bright yellow `BGR (0, 255, 255)` center polyline onto a copy of `frame.image` (`contracts/interfaces.md`) in `src/autonomous_rc_car/overlay.py`
- [X] T008 [US1] Wire `LaneDetector(cfg.perception)` and `LaneOverlayRenderer(debug_overlay=cfg.perception.debug_overlay)` as defaults for video runs (`contracts/config_and_cli.md`) in `src/autonomous_rc_car/cli.py`

**Checkpoint**: User Story 1 (MVP) draws yellow center lines on `4.mp4` and `8.mp4` end-to-end.

---

## Phase 4: User Story 2 - Output Geometric Driving Cues & Confidence (Priority: P1)

**Goal**: Populate accurate `offset_m`, `heading_rad`, `curvature` (positive-left / negative-right), `valid`, and `confidence` in `LanePerceptionResult`.

**Independent Test**: Run `LaneDetector` on synthetic centered, left/right offset, and left/right curved frames across both track polarities and assert exact sign conventions and `<= 10%` centered error.

- [X] T009 [US2] Compute `LanePerceptionResult.valid`, `LanePerceptionResult.confidence`, `LanePerceptionResult.offset_m`, `LanePerceptionResult.heading_rad`, and `LanePerceptionResult.curvature` with positive-left / negative-right signs (`data-model.md`, `contracts/interfaces.md`) in `src/autonomous_rc_car/perception.py`
- [X] T010 [P] [US2] Add unit tests verifying geometric signs, `<= 10%` centered error, and accuracy across dark-on-light, light-on-dark, and colored-line synthetic frames in `tests/unit/test_perception.py`

**Checkpoint**: Geometric perception outputs ready for `003-driving-controller`.

---

## Phase 5: User Story 3 - Handle Single-Boundary Visibility, Curves, Glare, Blur & Temporary Loss (Priority: P2)

**Goal**: Reconstruct the center line from one visible boundary using `lane_width_m`, reject off-track clutter/neighboring loops, smooth jitter, and transition cleanly through `HOLDING -> LOST` on blank frames.

**Independent Test**: Run synthetic single-boundary, clutter, and blank-frame sequences plus real videos `4.mp4` and `8.mp4` (`>= 90%` valid rate, `>= 30 FPS`, 1:1 parity).

- [X] T011 [US3] Implement single-boundary `lane_width_m` fallback, ego-corridor outlier gating, EMA smoothing (`smoothing_alpha`), `LaneTrackState` (`INIT -> TRACKING -> HOLDING -> LOST` per `data-model.md`) with `hold_frames` confidence decay, and `reset()` (`contracts/interfaces.md`) in `src/autonomous_rc_car/perception.py`
- [X] T012 [P] [US3] Add unit tests for single-boundary reconstruction (`<= 15%` lane-width error), off-track clutter rejection, EMA smoothing, and `hold_frames` transition to `valid=False, confidence=0.0` in `tests/unit/test_perception.py`
- [X] T013 [P] [US3] Add real-video integration tests on `data/videos/4.mp4` and `data/videos/8.mp4` verifying `>= 90%` valid detection (`confidence >= 0.4`), `>= 30 FPS` throughput, and 1:1 `raw.mp4`/`overlay.mp4`/`log.csv` parity in `tests/integration/test_perception_video.py`

**Checkpoint**: Perception handles real-world curves, clutter, and temporary loss reliably.

---

## Phase 6: User Story 4 - Configure Perception Externally (`lane_mode`, `track_polarity`, Resolutions) (Priority: P2)

**Goal**: Support configurable `lane_mode` (`road`, `right_lane`, `left_lane`), `track_polarity`, and arbitrary input frame resolutions without code edits.

**Independent Test**: Run `LaneDetector` under `road`, `right_lane`, and `left_lane` modes and multiple input resolutions (`640x480`, `848x478`), asserting expected target shifts and original-resolution `center_line_px`.

- [X] T014 [US4] Implement `lane_mode` (`road`, `right_lane`, `left_lane`), explicit `track_polarity` (`dark_on_light`, `light_on_dark`), and resolution-independent `center_line_px` scaling (`data-model.md`) in `src/autonomous_rc_car/perception.py`
- [X] T015 [P] [US4] Add unit tests for `lane_mode` (`road` vs. `right_lane` vs. `left_lane`), explicit `track_polarity`, and `640x480` / `848x478` resolution scaling in `tests/unit/test_perception.py`

**Checkpoint**: External configuration handles track and lane-rule changes without code edits.

---

## Phase 7: User Story 5 - Optional Diagnostic Visual Overlay (Priority: P3)

**Goal**: Populate diagnostic metadata and render optional boundary lines, road region, and confidence HUD onto `overlay.mp4` when `debug_overlay` or `--debug-overlay` is enabled.

**Independent Test**: Compare `LaneOverlayRenderer(debug_overlay=False)` vs. `LaneOverlayRenderer(debug_overlay=True)` and verify CLI `--debug-overlay` flag works end-to-end.

- [X] T016 [US5] Populate `LanePerceptionResult.debug_info` (`left_line_px`, `right_line_px`, `roi_polygon_px`, `polarity_used`, `n_boundaries`, `held_frames` per `data-model.md`) in `src/autonomous_rc_car/perception.py`
- [X] T017 [P] [US5] Render optional diagnostic boundaries, ROI outline, and confidence/status HUD when `debug_overlay=True` (`contracts/interfaces.md`) in `src/autonomous_rc_car/overlay.py` and wire `--debug-overlay` via `load_config(..., perception_overrides=...)` (`contracts/config_and_cli.md`) in `src/autonomous_rc_car/cli.py`
- [X] T018 [P] [US5] Add unit tests for clean vs. diagnostic `LaneOverlayRenderer` and frame immutability in `tests/unit/test_overlay.py`, plus `--debug-overlay` CLI integration test in `tests/integration/test_perception_video.py`

**Checkpoint**: All 5 user stories independently tested and working.

---

## Phase 8: Polish & Docker Verification

**Purpose**: Finalize package exports and validate full test suite + `quickstart.md` scenarios inside Docker.

- [X] T019 Export `LaneDetector`, `LaneOverlayRenderer`, and `PerceptionConfig` in `src/autonomous_rc_car/__init__.py`
- [X] T020 Run full `pytest -v --cov=autonomous_rc_car` inside `autonomous-rc-car` Docker (verifying zero regressions in `001` tests and all `002` tests passing)
- [X] T021 Run `specs/002-lane-perception/quickstart.md` scenarios inside `autonomous-rc-car` Docker on `data/videos/4.mp4` and `data/videos/8.mp4` (clean + `--debug-overlay`), verifying `>= 90%` valid rate, `>= 30 FPS`, and 1:1 parity
- [X] T022 Extract and visually inspect sample rendered frames from `overlay.mp4` (`4.mp4` and `8.mp4`) to confirm the yellow center line tracks the road accurately

---

## Phase 9: Real-Video Stabilization & Curve Fidelity

**Purpose**: Close spec/test gaps uncovered during full `overlay.mp4` playback (neighbor-loop rejection, polarity hysteresis, curve preservation, off-center normal offsets, and anti-jitter verification).

- [X] T023 [US3] Implement temporal polarity hysteresis + ROI obstruction guard, predictive steep-curve band tracing with deduplication and solid/dashed classification, and triplet-locked adaptive road width + temporal hypothesis scoring in `src/autonomous_rc_car/perception.py`
- [X] T024 [US1] [US2] [US3] Normalize polynomial fitting to `u(s)` with light curvature-preserving ridge regularization (`lam_a = 0.004 / 0.025`), perpendicular normal-vector offsets (`_offset_curve_normal`), measured `dashed_solid` fusion, and 24-point clamped continuous rendering in `src/autonomous_rc_car/perception.py`
- [X] T025 [P] [US2] [US3] Add unit tests for combined off-center + tight curve (`offset_m=0.08`, `curve_k=0.7`, plus `mask_left=True`) and adjacent neighboring-loop distractor rejection in `tests/unit/test_perception.py`
- [X] T026 [P] [US1] [US3] Assert `0` mid-run polarity flips, anti-jitter smoothness (`median_d1 <= 8.0 px`, `mean_d2 <= 10.0 px`), and genuine curvature fidelity (`max |curvature| >= 0.5`) on driving frames in `tests/integration/test_perception_video.py`
- [X] T027 Run full `pytest -v --cov=autonomous_rc_car --cov-report=term-missing` inside `autonomous-rc-car` Docker and inspect worst-case curved/off-center frames (`f=137, 200, 289, 308, 380, 418`)

---

## Dependencies & Execution Order

### Phase Dependencies
- **Setup (Phase 1)**: Starts immediately.
- **Foundational (Phase 2)**: Depends on Setup (`T001`–`T002`) — **BLOCKS** all user stories.
- **US1 (Phase 3, MVP)**: Depends on Phase 2.
- **US2 (Phase 4)**: Extends `perception.py` after `T005`–`T006`.
- **US3 (Phase 5)**: Extends `perception.py` after `T009`.
- **US4 (Phase 6)**: Extends `perception.py` after `T011`.
- **US5 (Phase 7)**: Extends `perception.py`, `overlay.py`, and `cli.py` after `T007`–`T008`.
- **Polish (Phase 8)**: Depends on Phases 3–7.

### Parallel Opportunities
- `T002` (`contracts.py`) and `T001` (`config/default.yaml`) in parallel.
- `T007` (`overlay.py`) can be built in parallel with `T005`–`T006` (`perception.py`).
- `T010`, `T012`, `T013`, `T015`, `T018` test files/additions run in parallel with or right after their target modules.

---

## Parallel Example: User Story 1 (`US1`)

```text
T005/T006 [US1] Implement LaneDetector contrast + BEV + center line in src/autonomous_rc_car/perception.py
T007 [P] [US1]  Implement LaneOverlayRenderer yellow polyline in src/autonomous_rc_car/overlay.py
```

---

## Implementation Strategy

### MVP First (User Story 1 + User Story 2)
1. Complete **Setup + Foundational** (`T001`–`T004`).
2. Complete **US1** (`T005`–`T008`) → yellow center line rendered on `data/videos/4.mp4` & `8.mp4`.
3. Complete **US2** (`T009`–`T010`) → verified geometric cues for `003`.
4. Layer **US3** (single-boundary/hold/real-video benchmarks), **US4** (external `lane_mode` & polarity), **US5** (`--debug-overlay`), and **Phase 8** visual + pytest verification inside Docker.
