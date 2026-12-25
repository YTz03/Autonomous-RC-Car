---
description: "Task list for 007-training-benchmark"
---

# Tasks: Training and Benchmark

**Input**: [spec.md](./spec.md), [plan.md](./plan.md), [data-model.md](./data-model.md), [contracts](./contracts/interfaces_and_cli.md) | **Updated**: 2026-12-25
**Status**: Planned. Nothing is built.
Paths are under `src/autonomous_rc_car/` unless they start with `tests/`, `docs/`, `specs/` or `config/`. All of it is one commit on `dev`, after the owner's approval. Fast mode (user story 5) is not part of it.

## Phase 1: Setup

- [X] T001 Save the commands of today's controller for the comparison after T004: `white` and `pink`, seed 1, `max_speed` 70, all steps of one lap. The file stays outside the project, because another computer may round differently
- [X] T002 [P] Create `training_benchmark/__init__.py`; add `trainings/` to `.gitignore`

## Phase 2: The numbers become settings (blocks everything else)

**Goal**: the 7 numbers can be set from outside, and the car drives exactly as before.

- [X] T003 Add the 7 settings of `data-model.md` section 1 to `ControlConfig`, `ALLOWED_CONTROL_KEYS`, `to_dict` and the checks in `core_pipeline/config.py`, and with today's values to `config/default.yaml`. The owner's own uncommitted changes in that file (`max_speed`, `record`) stay and are not committed (FR-007)
- [X] T004 Use them in `driving_controller/controller.py`, `line_planner.py`, `speed_planner.py` and `vehicle.py` in place of the constants, and remove those constants. `corner_speed` and `straight_speed` replace the fixed speeds of the car model
- [X] T005 Tests: valid, unknown and wrong values in `tests/unit/test_config.py`; the defaults are the values of `data-model.md` section 1; each setting changes the driving the way it says, in `tests/unit/test_line_driving.py`

**Stop and check**: all existing tests pass and the commands are exactly those of T001 (SC-007).

## Phase 3: Measure (US1, P1)

**Goal**: one command gives a fair table. **Test**: `measure` twice gives the same table.

- [X] T006 [US1] `Start`, `DriveResult` and `drive()` in `training_benchmark/drives.py`: normal detector, controller and simulator, no video or map, no waiting; ends after one lap, a second exit, 6 s without progress or 60 s; an error becomes a result (FR-001, FR-004; `data-model.md` sections 2 and 3)
- [X] T007 [US1] `measure()` in `training_benchmark/drives.py`: several drives at once (default 2) at low priority; the result does not depend on how many run at once (FR-002, FR-013)
- [X] T008 [US1] `rank()`, `better()` and `table()` in `training_benchmark/drives.py` (FR-003, FR-005; `data-model.md` section 4)
- [X] T009 [US1] Command `measure` with `--config`, `--against` and `--at-once` in `training_benchmark/__main__.py`
- [X] T010 [US1] Tests in `tests/unit/test_training_benchmark.py`: safer before faster (one clean lap more wins although 10 s slower, one fewer loses although 10 s faster, speed decides only at equal counts); a drive that fails; the same drive twice, alone and beside another, is identical (SC-001)

**Stop and check**: `measure` with today's settings, and today's against the quick settings of `research.md` section 2.

## Phase 4: Train (US2, P1)

**Goal**: start in the evening, better settings in the morning. **Test**: a short training from slower settings finds better ones (SC-003).

- [X] T011 [US2] Limits of the 8 numbers and the search of one round in `training_benchmark/training.py`: 12 variations, 2 new starts per track, the middle moves to the weighted best 4 (FR-006, FR-008, FR-022; `research.md` section 5)
- [X] T012 [US2] Rounds, best settings so far, and saving after each round in `training_benchmark/training.py`: a copy of all settings at the start, used by every drive; `state.json` replaced in one step, `rounds.csv`, `best.yaml` (FR-009, FR-010; `data-model.md` section 5)
- [X] T013 [US2] Time limit that keeps room for the last choice and the exam, progress line, continuing, and the fingerprint that refuses to continue after a code change (FR-010, FR-011, FR-012)
- [X] T014 [US2] The last middle and the 2 best ones drive 40 more starts each, and the best goes to the exam, in `training_benchmark/training.py`
- [X] T015 [US2] Command `train` with `--hours`, `--trial`, `--continue` and `--at-once` in `training_benchmark/__main__.py`; `--trial` ends within 10 minutes (SC-004)
- [X] T016 [US2] Tests in `tests/unit/test_training_benchmark.py`, with a made-up drive result instead of the simulator: the search finds a known best, stays inside the limits and changes nothing else; stopping and continuing gives the same as not stopping (SC-005); a changed fingerprint is refused; settings saved elsewhere during a training do not change it; practice, benchmark and exam starts never overlap, and a second training gets other exam starts (FR-014)

## Phase 5: Exam and decision (US3, P1)

**Goal**: only honest improvements are recommended, and nothing is used without a yes. **Test**: settings that are good only on practice starts are not recommended.

- [X] T017 [US3] `exam()` in `training_benchmark/training.py`: 20 unseen starts per track, drawn for this training and the same for old and new, and the recommendation (FR-014, FR-015, SC-002)
- [X] T018 [US3] `accept` and `undo` in `training_benchmark/accept.py` and `__main__.py`: show old and new, ask for a yes, write only the 8 numbers in `control:` in one step, keep the previous ones (FR-016)
- [X] T019 [US3] Tests in `tests/unit/test_training_benchmark.py`: recommended and refused cases: one clean lap fewer in total but much faster, worse on one track only, a trial; a training changes no settings file (SC-007); accept then undo gives the old values back and leaves every other setting alone; `meta.json` of a run contains the accepted numbers (FR-017)

## Phase 6: Report (US4, P2)

**Goal**: understandable without the code.

- [X] T020 [US4] `report.md` and `progress.png` in `training_benchmark/report.py`: recommendation first, exam table old against new with the real counts, each changed number with old and new value and one plain sentence, a chart over the rounds, and the note about top speeds above 35 % throttle (FR-018)
- [X] T021 [US4] Test in `tests/integration/test_training_trial.py`: one tiny training with real drives from start to report, stopped once and continued

## Phase 7: Finish

- [X] T022 Break the rules on purpose (exam starts equal practice starts, accept without a yes, a number outside its limits, speed before clean laps) and see a test fail each time
- [X] T023 Run all tests and `train --trial` (SC-004)
- [X] T024 [P] Update `docs/EDD.md` section 6, `docs/SRS.md` FR-9, `docs/SDD.md`, `docs/STD.md`, `docs/ALGORITHMS.md` section 5, `docs/RESULTS.md` and `README.md`
- [X] T025 [P] Update `specs/003-driving-controller/` (new settings in `data-model.md`, `contracts/config_and_cli.md`, `contracts/interfaces.md` and `plan.md`; two of them say today that these numbers are not settings)
- [X] T026 Show the result and the commit message to the owner; commit only after the approval
- [ ] T029 After the commit, in GitHub Codespaces (`quickstart.md`): `train --trial` to compare the speed with the Mac, then a two-hour training from slower settings (SC-003)
- [ ] T027 Owner: a full night in Codespaces, then read the report and decide (SC-006)
- [ ] T028 Owner: with accepted settings, drive the real car carefully on the white and the pink board before any race (SC-008)

## Order

```text
T001-T002 -> T003-T005 -> T006-T010 -> T011-T016 -> T017-T019 -> T020-T021 -> T022-T026 -> T029 -> T027 -> T028
```

- T002 can run beside T001. T024 and T025 touch different files and can run at the same time.
- Everything else is in order, because the parts build on each other and share files.
- **Useful early**: after T010 the benchmark works without any training.
- Sonnet does T003 to T021, Haiku T001, T002, T024, T025 and the test runs; the coordinator checks each phase and does T022.
