---
description: "Task list for 007-training-benchmark"
---

# Tasks: Training and Benchmark

**Input**: [spec.md](./spec.md), [plan.md](./plan.md), [data-model.md](./data-model.md), [contracts](./contracts/interfaces_and_cli.md) | **Updated**: 2026-12-26
**Status**: Phases 1 to 7 are built, and one long training was done. Phase 8 (User Story 6) is built; the owner's approval and the real training are open.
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
- [X] T029 In GitHub Codespaces: `train --trial` to compare the speed with the Mac. The two-hour training from slower settings (SC-003) was not done; T030 checks it with made-up results
- [X] T027 Owner: a full night in Codespaces (2026-12-25, 8 hours). The report recommended keeping the old settings (SC-006)
- [ ] T028 Owner: with accepted settings, drive the real car carefully on the white and the pink board before any race (SC-008)

## Phase 8: A scoring that luck cannot decide (US6, P1)

**Goal**: settings that are as clean and clearly faster are found and recommended. **Test**: the made-up worlds of `research.md` section 8. One commit of its own on `dev`, after the owner's approval. Detector, controller and simulator do not change.

- [X] T030 [US6] Tests first, in `tests/unit/test_training_benchmark.py`: the worlds "free", "price" and "edge" as a made-up `measure`, with fixed random numbers. In "free" a plan of 5 rounds chooses settings at least 3 s faster in 9 of 10 trainings; in "price" at most 1 of 10 recommends settings over 3 points less clean (SC-011). From settings made worse on purpose it finds better ones (SC-003). Today's code must fail in "free"
- [X] T031 [US6] In `training_benchmark/training.py`: a round has 16 variations and 4 starts (one per track); the first is the middle, the second the start settings, in every round (FR-024)
- [X] T032 [US6] In `training_benchmark/training.py`: `learn(rows)` fits the effect of each number on clean laps and on lap time over all rounds, older rounds count 0.85 times as much; the middle moves half way to the fastest nearby settings without an expected loss of clean laps. Remove the weighted best 4. All details as in `research.md` section 8. `best.yaml` and the progress line show the new middle and what all drives expect of it, never the best of one round (FR-009, FR-011, FR-023)
- [X] T033 [US6] Confirmation in `training_benchmark/training.py`: the start settings and one third, two thirds and all of the way to the last middle, 20 new starts per track, saved piece by piece. The fastest that FR-015 allows goes to the exam, checked with the same function as in the exam (after T035). If none is allowed: no exam, the start settings are kept, `accept` has nothing to accept and says so. Tests for both ways, also stopped and continued (FR-025, SC-006)
- [X] T034 [US6] `max_speed` is copied from the start settings and not varied; still written by `accept` (FR-026)
- [X] T035 [US6] `judge()` in `training_benchmark/training.py`: the new exam rule. Tests at its limits: 2 and 3 clean laps fewer, 2.9 and 3.0 s faster, 2 and 3 finished laps fewer, 2 and 3 fewer on one track, a trial (FR-015)
- [X] T036 [US6] Time limit and trial fit the new sizes: 64 drives per round, 320 for the confirmation, 160 for the exam; 2.5 hours give at least 5 rounds on 11 s per drive; the trial still ends within 10 minutes. A stopped training continues the same (FR-010, FR-012, SC-004, SC-005)
- [X] T037 [US6] `training_benchmark/report.py`: lost clean or finished laps in the first sentence, a table of what each number did to lap time and clean laps, why the top speed stayed, the confirmation. The report and `accept` still work with the training of 2026-12-25 (FR-015, FR-018, FR-026)
- [X] T043 [US6] Change the existing tests that check the old scoring: the search with a known best (`max_speed` is not varied, the fit needs an effect that goes one way), the plan's `weights` in `tests/unit/test_training_benchmark.py` and `tests/integration/test_training_trial.py`, the refusal on one track (now 3 laps). `better` stays for the benchmark and keeps its tests; `rank` is removed, because nothing uses it any more; no other test may be weakened
- [X] T038 [US6] Break the rules on purpose (judge a round on its own laps only, leave out the start settings, allow 3 laps, vary `max_speed`) and see a test fail each time
- [X] T039 [US6] Run all tests and `train --trial` on the Mac with one drive at a time
- [X] T040 [P] [US6] Update `contracts/interfaces_and_cli.md`, `quickstart.md` (also its wrong free hours), `plan.md`, `data-model.md`, `docs/EDD.md`, `docs/SRS.md`, `docs/SDD.md`, `docs/STD.md`, `docs/ALGORITHMS.md`, `docs/RESULTS.md` (with the training of 2026-12-25) and `README.md`
- [X] T041 [US6] Show the result and the commit message to the owner; commit only after the approval
- [X] T042 [US6] After the commit, in GitHub Codespaces: a training of 2.5 hours from the settings in use, then the owner reads the report and decides (SC-012)

| Requirement | Steps |
|---|---|
| FR-009, FR-011 | T032, T037 |
| FR-015 | T033, T035, T037 |
| FR-023 | T030, T032, T038 |
| FR-024 | T031, T038 |
| FR-025 | T033 |
| FR-026 | T034, T037, T038 |
| SC-003, SC-011 | T030 |
| SC-006 | T033, T037 |
| SC-012 | T042 |

## Order

```text
T001-T002 -> T003-T005 -> T006-T010 -> T011-T016 -> T017-T019 -> T020-T021 -> T022-T026 -> T029 -> T027
T030 -> T031-T032 -> T034 -> T035 -> T033 -> T036-T037 -> T043 -> T038-T039 -> T040 -> T041 -> T042 -> T028
```

- T002 can run beside T001. T024 and T025 touch different files and can run at the same time.
- Everything else is in order, because the parts build on each other and share files.
- **Useful early**: after T010 the benchmark works without any training.
- Sonnet does T003 to T021, Haiku T001, T002, T024, T025 and the test runs; the coordinator checks each phase and does T022.
- Phase 8: Sonnet does T030 to T037 and T043 in one go, because they share files; Haiku T039 and T040; the coordinator checks and does T038.
