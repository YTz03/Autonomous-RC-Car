---
description: "Task list for 001-core-pipeline"
---

# Tasks: Core Pipeline, Contracts, Configuration & Run Recorder

**Input**: [spec.md](./spec.md), [plan.md](./plan.md), [research.md](./research.md), [data-model.md](./data-model.md), `contracts/`
**Updated**: 2026-12-24

Code paths are under `src/autonomous_rc_car/`. Tests run in the container (`docker compose exec app pytest`).

## Phase 1: Foundation

- [X] T001 Data types, protocols, command limiting and neutral stages (`core_pipeline/contracts.py`)
- [X] T002 Default settings, overrides and checks, unknown keys rejected (`core_pipeline/config.py`, `config/default.yaml`)

## Phase 2: Loop and source (US1, US4)

- [X] T003 [US1] `VideoFileSource` (`core_pipeline/sources.py`)
- [X] T004 [US1] Driving loop with time limit, stop request, clean shutdown and per-picture callback (`core_pipeline/pipeline.py`)
- [X] T005 [US1] Command line entry point (`cli.py`, `__main__.py`)

## Phase 3: Recording (US2)

- [X] T006 [US2] Run folder, videos, log and `meta.json`, with `topdown.mp4` for the simulator (`core_pipeline/recorder.py`)
- [X] T007 [US2] Writer thread with limited queue and error reporting (`core_pipeline/recorder.py`)
- [X] T008 [US2] Skipped pictures in paced runs: `keep_up` and repeated rows (`core_pipeline/pipeline.py`)

## Phase 4: Verification

- [X] T009 `tests/unit/test_contracts.py`, `test_config.py`, `test_recorder.py`
- [X] T010 `tests/integration/test_pipeline_video.py`, `test_cli.py`

## Open

None.
