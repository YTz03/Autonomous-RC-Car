---
description: "Task list for 001-core-pipeline (Core Pipeline, Contracts, Configuration & Run Recorder)"
---

# Tasks: Core Pipeline, Contracts, Configuration & Run Recorder

**Input**: Design documents from `/specs/001-core-pipeline/`
**Prerequisites**: `plan.md` (required), `spec.md` (required for user stories), `research.md`, `data-model.md`, `contracts/`
**Execution Environment**: All code, tests, and validation commands MUST run inside the `autonomous-rc-car` Docker container (`docker compose exec app ...`).
**Tests**: Test-verified per feature per Constitution Principle VII — unit and integration `pytest` tests are written alongside each phase and verified inside Docker.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: User story label (`[US1]`–`[US5]`) for User Story phases only
- Every task includes exact file paths and explicit `data-model.md` field citations where constrained fields are implemented.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Initialize package, config, test, and run-output directory layout per `plan.md`.

- [X] T001 Create package, config, test, and run directories (`src/autonomous_rc_car/`, `config/`, `tests/unit/`, `tests/integration/`, `runs/.gitkeep`)
- [X] T002 [P] Initialize package marker in `src/autonomous_rc_car/__init__.py`
- [X] T003 [P] Create default pipeline configuration YAML per `contracts/artifacts.md` in `config/default.yaml`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Shared data models, bounds clamping, and source/sink/stage contracts required by every user story.

**⚠️ CRITICAL**: No user story implementation begins until this phase is complete.

- [X] T004 Implement core entities (`Frame` with `Frame.image`, `Frame.frame_index`, `Frame.timestamp_s`; `LanePerceptionResult` with `LanePerceptionResult.valid`, `LanePerceptionResult.confidence`, `LanePerceptionResult.center_line_px`, `LanePerceptionResult.offset_m`, `LanePerceptionResult.heading_rad`, `LanePerceptionResult.curvature`; `DrivingCommand` with `DrivingCommand.wheel`, `DrivingCommand.speed`, `DrivingCommand.state`; `RunSummary` with `RunSummary.source`, `RunSummary.frames`, `RunSummary.duration_s`, `RunSummary.mean_fps`, `RunSummary.source_fps`, `RunSummary.fps_fallback_used`, `RunSummary.stopped_reason`, `RunSummary.run_dir` per `data-model.md`) and `clamp_command()` in `src/autonomous_rc_car/contracts.py`
- [X] T005 Implement `FrameSource`, `CommandSink`, `PerceptionStage`, `ControlStage`, `OverlayStage` protocols plus default neutral stages (`NullCommandSink`, `PassThroughPerception`, `NeutralController`, `PassThroughOverlay` per `contracts/interfaces.md`) in `src/autonomous_rc_car/contracts.py`
- [X] T006 [P] Add unit tests for command bounds clamping, `NaN`/`Inf` safe-stop fallback, neutral default stages, and `NullCommandSink` in `tests/unit/test_contracts.py`

**Checkpoint**: Foundation ready — user story phases can now proceed.

---

## Phase 3: User Story 1 - Process Recorded FPV Video Through a Source-Agnostic Pipeline (Priority: P1) 🎯 MVP

**Goal**: Read recorded FPV videos sequentially with native timestamps and run frames end-to-end through pluggable perception, control, overlay, and command sink stages using neutral pass-through defaults.

**Independent Test**: Run `python -m autonomous_rc_car --video data/videos/4.mp4 --no-record` inside Docker and verify all 818 frames are read sequentially with monotonic timestamps and neutral commands (`wheel=50.0, speed=0.0`).

- [X] T007 [P] [US1] Implement `VideoFileSource` (file existence/readability/non-empty validation, native `(W, H)` and fractional FPS preservation, `default_fps` fallback with `fps_fallback_used` property, unpaced and `realtime` playback, sequential `Frame.frame_index` and `Frame.timestamp_s` per `data-model.md` and `contracts/interfaces.md`) in `src/autonomous_rc_car/sources.py`
- [X] T008 [US1] Implement core `Pipeline.run()` sequential loop (acquire frame, run perception, compute command, forward command to `CommandSink`, render overlay, return `RunSummary` per `contracts/interfaces.md` and `data-model.md`) in `src/autonomous_rc_car/pipeline.py`
- [X] T009 [US1] Implement initial CLI entry point with inline defaults (`--video`, `--realtime`, `--no-record`, `--max-duration`, `--runs-dir`) in `src/autonomous_rc_car/cli.py` and `src/autonomous_rc_car/__main__.py`
- [X] T010 [P] [US1] Add integration test running `Pipeline` on `data/videos/4.mp4` with default neutral stages (verifying frame count, monotonic timestamps, and `RunSummary`) plus a short synthetic `realtime=True` pacing test in `tests/integration/test_pipeline_video.py`

**Checkpoint**: User Story 1 (MVP) works standalone on real sample videos.

---

## Phase 4: User Story 2 - Record Complete Per-Run Artifacts at Native Frame Rate (Priority: P1)

**Goal**: Save `raw.mp4`, `overlay.mp4`, `log.csv` (`time,frame,wheel,speed`), and `meta.json` in a unique `runs/<YYYYMMDD_HHMMSS>_<source>/` folder with 1:1 native-FPS parity.

**Independent Test**: Run on `data/videos/4.mp4` with recording enabled and verify `frame_count(raw.mp4) == frame_count(overlay.mp4) == data_rows(log.csv) == 818`, native `25.04 FPS`, `848x478` resolution, and valid `meta.json`.

- [X] T011 [P] [US2] Implement `RunRecorder` (collision-free `runs/<YYYYMMDD_HHMMSS>_<source>` directory naming with `_01` suffix, `mp4v` `raw.mp4` and `overlay.mp4` writers, `log.csv` with `time,frame,wheel,speed`, `record_skipped_frame()` parity helper, and idempotent `close()` writing `meta.json` per `contracts/artifacts.md` and `contracts/interfaces.md`) in `src/autonomous_rc_car/recorder.py`
- [X] T012 [US2] Integrate optional `RunRecorder` into `Pipeline.run()` and `cli.py` (enforcing startup order: open `VideoFileSource` before creating `RunRecorder`, recording every processed frame, and setting `RunSummary.run_dir` per `data-model.md` and `contracts/interfaces.md`) in `src/autonomous_rc_car/pipeline.py` and `src/autonomous_rc_car/cli.py`
- [X] T013 [P] [US2] Add unit tests for `RunRecorder` (unique directory collision handling, exact `log.csv` header and precision, `record_skipped_frame()` parity, and readable `raw.mp4`/`overlay.mp4`/`meta.json` on close) in `tests/unit/test_recorder.py`
- [X] T014 [P] [US2] Add integration test verifying 1:1 frame-to-CSV parity, native FPS/resolution preservation, and `--no-record` behavior on `data/videos/4.mp4` in `tests/integration/test_pipeline_video.py`

**Checkpoint**: User Stories 1 and 2 work together — full To-Do #9 artifact recording verified.

---

## Phase 5: User Story 3 - Configure Runs Externally with Validation (Priority: P2)

**Goal**: Load `config/default.yaml`, deep-merge optional override YAML and CLI flags, and validate all fields upfront before creating any run directory.

**Independent Test**: Load valid overrides and invalid configs (unknown `run` key, negative `max_duration_s`, non-positive `default_fps`, missing override/video path) and verify fail-fast human-readable errors with zero run folders created.

- [X] T015 [US3] Implement `RunConfig` and `PipelineConfig` dataclasses, YAML loading, deep-merge overrides, and upfront validation (`RunConfig.source`, `RunConfig.video_path`, `RunConfig.realtime`, `RunConfig.max_duration_s`, `RunConfig.record`, `RunConfig.runs_dir`, `RunConfig.default_fps`, `PipelineConfig.extras` per `data-model.md` and `contracts/artifacts.md`) in `src/autonomous_rc_car/config.py`
- [X] T016 [US3] Add `--config` and wire `load_config()` + CLI overrides into `src/autonomous_rc_car/cli.py` enforcing startup order (`load_config()` -> open `VideoFileSource` -> create `RunRecorder` -> `Pipeline.run()`) so invalid configurations or unreadable videos leave zero `runs/` directories
- [X] T017 [P] [US3] Add unit tests for default config loading, YAML deep-merge overrides, preserved `PipelineConfig.extras`, and all invalid-value/unknown-key validation errors in `tests/unit/test_config.py`
- [X] T018 [P] [US3] Add CLI integration tests for `--config` overrides, missing video/config fail-fast exits, and zero partial run directories in `tests/integration/test_cli.py`

**Checkpoint**: External configuration and fail-fast validation complete.

---

## Phase 6: User Story 4 - Plug In Interchangeable Frame Sources and Command Sinks (Priority: P2)

**Goal**: Ensure `Pipeline` handles arbitrary compliant `FrameSource` and `CommandSink` implementations, varying resolutions, fractional FPS, and invalid-FPS fallback cleanly without inspecting concrete types.

**Independent Test**: Run `Pipeline` against an in-memory synthetic `FrameSource` (custom resolution + `fps=0` fallback) and custom `CommandSink` spy, verifying identical contract behavior without modifying `pipeline.py`.

- [X] T019 [US4] Audit and refine `Pipeline` (`default_fps` resolution and `RunSummary.fps_fallback_used` per `data-model.md` and `contracts/interfaces.md`) and `VideoFileSource` for arbitrary resolution pass-through and fractional FPS preservation in `src/autonomous_rc_car/pipeline.py` and `src/autonomous_rc_car/sources.py`
- [X] T020 [P] [US4] Add integration tests with synthetic `FrameSource` (varying resolution, `fps <= 0` fallback) and spy `CommandSink` / custom `PerceptionStage` & `ControlStage` in `tests/integration/test_pipeline_video.py`

**Checkpoint**: Source-agnostic plug-in contracts verified for `002`–`006`.

---

## Phase 7: User Story 5 - Enforce Safe Command Bounds, Time Limits, and Clean Shutdown (Priority: P3)

**Goal**: Clamp all runtime commands to `[0, 100]`, stop cleanly when `frame.timestamp_s >= max_duration_s` or `stop_event` triggers, and guarantee `sink.stop()` (`wheel=50, speed=0`), `source.close()`, and `recorder.close()` in a `finally` block even on stage errors.

**Independent Test**: Inject out-of-range/`NaN` commands, a `max_duration_s` limit, and a mid-run stage exception; verify bounded CSV/sink commands, final neutral stop on `CommandSink`, and readable finalized recordings.

- [X] T021 [US5] Enforce runtime command clamping (`clamp_command()`), source-time `max_duration_s` cutoff, `stop_event` check, and `finally`-guaranteed `sink.stop()` / `source.close()` / `recorder.close()` with `RunSummary.stopped_reason` (`"eof" | "duration_limit" | "stopped" | "error"` per `data-model.md`) in `src/autonomous_rc_car/pipeline.py`
- [X] T022 [P] [US5] Add integration tests for out-of-range/`NaN` command clamping, `max_duration_s` source-time cutoff, `stop_event` stop, and mid-run exception cleanup in `tests/integration/test_pipeline_video.py`
- [X] T023 [P] [US5] Add CLI integration test for `--max-duration` stopping cleanly with readable `raw.mp4`, `overlay.mp4`, `log.csv`, and `meta.json` in `tests/integration/test_cli.py`

**Checkpoint**: All 5 user stories independently functional and safe.

---

## Phase 8: Polish & Cross-Cutting Verification

**Purpose**: Finalize exports and verify full test suite + `quickstart.md` scenarios inside the `autonomous-rc-car` Docker container.

- [X] T024 Export public API symbols (`Frame`, `LanePerceptionResult`, `DrivingCommand`, `RunSummary`, `Pipeline`, `VideoFileSource`, `NullCommandSink`, `RunRecorder`, `load_config`) in `src/autonomous_rc_car/__init__.py`
- [X] T025 Run full `pytest` + coverage suite (`docker compose exec app pytest -v --cov=autonomous_rc_car`) inside `autonomous-rc-car` Docker and resolve any failures
- [X] T026 Run all `specs/001-core-pipeline/quickstart.md` validation scenarios inside `autonomous-rc-car` Docker (`data/videos/4.mp4`, `data/videos/8.mp4`, throughput >= 2x native FPS, `--max-duration`, `--no-record`, invalid input fail-fast)

---

## Dependencies & Execution Order

### Phase Dependencies
- **Setup (Phase 1)**: No dependencies — starts immediately.
- **Foundational (Phase 2)**: Depends on Setup — **BLOCKS** all user stories.
- **User Story 1 (Phase 3, P1)**: Depends on Foundational.
- **User Story 2 (Phase 4, P1)**: Depends on Foundational; integrates with US1 `Pipeline` and `cli.py` (`T012`).
- **User Story 3 (Phase 5, P2)**: Depends on Foundational; wires into `cli.py` (`T016`) after US1/US2.
- **User Story 4 (Phase 6, P2)**: Depends on US1/US2 (`pipeline.py`, `sources.py`).
- **User Story 5 (Phase 7, P3)**: Depends on US1/US2 (`pipeline.py`, `recorder.py`).
- **Polish (Phase 8)**: Depends on Phases 3–7.

### Parallel Opportunities
- **Phase 1**: `T002` and `T003` can run in parallel after `T001`.
- **Phase 2**: `T006` can run alongside/immediately after `T004`–`T005`.
- **Phase 3**: `T007` (`sources.py`) and `T010` test scaffolding can run in parallel with `T008`–`T009`.
- **Phase 4**: `T011` (`recorder.py`), `T013` (`test_recorder.py`), and `T014` (`test_pipeline_video.py`) touch separate files.
- **Phase 5**: `T017` (`test_config.py`) and `T018` (`test_cli.py`) run in parallel once `T015`–`T016` land.
- **Phase 7**: `T022` and `T023` run in parallel after `T021`.

---

## Parallel Example: User Story 2 (`US2`)

```text
# Build RunRecorder and unit/integration tests across separate files:
T011 [P] [US2] Implement RunRecorder in src/autonomous_rc_car/recorder.py
T013 [P] [US2] Unit tests in tests/unit/test_recorder.py
T014 [P] [US2] Integration parity tests in tests/integration/test_pipeline_video.py
```

---

## Implementation Strategy

### MVP First (User Story 1 + User Story 2)
1. Complete **Phase 1 (Setup)** + **Phase 2 (Foundational)** (`T001`–`T006`).
2. Complete **Phase 3 (US1)** (`T007`–`T010`) → runnable pipeline on `data/videos/4.mp4`.
3. Complete **Phase 4 (US2)** (`T011`–`T014`) → full `raw.mp4`, `overlay.mp4`, `log.csv`, `meta.json` recording verified.
4. Layer **US3** (config), **US4** (plug-in verification), **US5** (bounds/timer/cleanup), and **Phase 8** (full Docker verification).
