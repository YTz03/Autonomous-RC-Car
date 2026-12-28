# Implementation Plan: Training and Benchmark

**Branch**: `dev` | **Date**: 2026-12-25 | **Spec**: [spec.md](./spec.md)
**Status**: Built. The first long training (8 hours, 2026-12-25) found no settings worth keeping. The new scoring (User Story 6) was built on 2026-12-26. The 2.5-hour training of 2026-12-27 with the new scoring found faster settings, and the ones two thirds of the way towards the fastest are in use after a separate exam ([RESULTS §9](../../docs/RESULTS.md#9-training)).

## Summary

One program measures how well the car drives, and a second one uses it to search for better controller settings overnight. Both run whole laps in the simulator, from the camera picture to the command. The search changes 7 numbers in rounds: it tries variations around a middle, learns from all drives which changes make the car faster and which cost clean laps, and moves the middle. At the end an exam on unseen starts compares old and new. The owner accepts or refuses.

Everything here was tried in throwaway scripts first; the numbers are in [research.md](./research.md).

## Technical Context

**Language/Version**: Python 3.11 in Docker (`uv`, `pyproject.toml`, `uv.lock`)
**Primary Dependencies**: NumPy, PyYAML, matplotlib (chart in the report). No new ones
**Storage**: `control:` section of `config/default.yaml`; one folder per training under `trainings/` (not in git)
**Testing**: `pytest` in the `autonomous-rc-car` container
**Target Platform**: Linux container, CPU only
**Project Type**: Python package under `src/autonomous_rc_car/`
**Performance Goals**: full training with exam within 8 hours, short trial within 10 minutes
**Constraints**: the computer stays usable: 2 drives at once unless the owner asks for more, at low priority
**Scale/Scope**: one new subpackage, `training_benchmark/`; 7 new `control:` settings

## Design

```text
settings in use -> [ round: 16 variations x 4 starts -> fits over ALL drives -> new middle ] -> confirmation -> exam -> report -> owner accepts
                        ^                                      |
                        '---------- as many rounds as the time allows <-----------'
```

| Step | What it does | Requirement |
|---|---|---|
| 1. Settings | The 7 numbers that are constants in the controller today become `control:` settings with limits. Their defaults are today's values, so the car drives exactly as before | FR-007, SC-007 |
| 2. Drive (`drives.py`) | One lap with the normal detector, controller and simulator, no video. Ends after a lap, a second exit, standing still, or 60 s | FR-001, FR-004 |
| 3. Measure (`drives.py`) | Many drives, some at once; a table per track; the rule of FR-005: safer before faster | FR-002, FR-003, FR-005 |
| 4. Train (`training.py`) | Rounds of 16 variations with 4 starts each; new starts every round, the same for all variations of the round; the start settings drive every round; two fits over all drives move the middle | FR-006, FR-008 to FR-013, FR-023, FR-024, FR-026 |
| 5. Confirmation and exam (`training.py`) | Confirmation: the start settings and 3 steps towards the middle on 80 new starts each; the fastest allowed one goes to the exam. Exam: old and new settings on 80 unseen starts each, chosen anew for every training | FR-014, FR-015, FR-025 |
| 6. Report (`report.py`) | What changed, a chart, the exam table, the recommendation | FR-018 |
| 7. Accept or undo (`accept.py`) | Writes the 8 numbers into `config/default.yaml`, and keeps the old ones for one step back | FR-016, FR-017 |

**What it may change**: `straight_speed`, `corner_speed`, `line_distance`, `line_weight`, `full_speed_room`, `corner_ease` and `brake_distance` ([data-model.md](./data-model.md)). `max_speed` keeps its value (FR-026).

### Agreed with the owner (2026-12-25)

- **No fast mode for now.** It is about 6 times faster but does not tell which settings stay on the road ([research.md](./research.md), section 3). One night has time enough for normal drives. FR-019 to FR-021, SC-009, SC-010, user story 5 and FR-015 of `004-fpv-simulator` are marked as later.
- **Safer before faster.** Clean laps come first, and speed only decides when the number of clean laps and of finished laps is the same. Settings with more than 2 clean laps fewer in total are never recommended, and 1 or 2 fewer only when they are at least 3 s faster per lap (FR-015, decided 2026-12-26). The price: good, faster settings can be refused because of one unlucky lap. The report shows the counts, and the owner can still decide otherwise.

### Built 2026-12-26: a scoring that luck cannot decide (User Story 6)

Replaces the way a round is judged and the last choice. The picture and steps 4 and 5 above describe the new version. The old version ran 12 variations with 8 starts, took the best 4 as the new middle, and compared three candidates on 40 starts each (the "last choice").

```text
round: 16 variations x 4 starts -> learn from ALL drives so far -> move towards faster, no clean laps lost -> next round
end:   start settings and 3 steps on the way, 80 new starts each -> fastest that is as clean -> exam (80 starts) -> report
```

| Change | File | Requirement |
|---|---|---|
| Two straight-line fits over all variations: effect of each number on lap time and on clean laps | `training.py` (`learn`) | FR-023 |
| The start settings drive in every round and in the confirmation | `training.py` | FR-024 |
| Confirmation on 80 starts instead of 40, with the rule of the exam; if no candidate passes, the start settings are kept and no exam is driven | `training.py` | FR-025 |
| "Best so far" in the progress line, the chart and `best.yaml` comes from all drives, not from the 4 of one round | `training.py`, `report.py` | FR-009, FR-011 |
| `max_speed` keeps its value; 7 numbers are varied | `training.py`, `report.py`, `accept.py` | FR-026 |
| Exam rule: up to 2 of 80 clean laps fewer if at least 3 s faster; at most 2 fewer on one track (was 1) | `training.py` (`judge`) | FR-015 |
| Report: lost laps in the first sentence, a table of what each number did, why the top speed stayed | `report.py` | FR-015, FR-018, FR-026 |

- The detector, controller, simulator and benchmark do not change. `better` (FR-005) stays for the benchmark.
- Trainings started before the change cannot be continued; the fingerprint already refuses them.
- `accept` keeps working with the finished training of 2026-12-25.
- The training with the new scoring gets 2.5 hours: about 5 rounds expected in Codespaces, where 2 hours give only 2. It managed 9 on 2026-12-27.
- Tests: the made-up worlds of [research.md](./research.md), section 8, with fixed random numbers (`test_free_speed_is_found`, `test_speed_that_costs_clean_laps_is_rarely_recommended`); the exam rule at its limits (`test_the_exam_rule_at_its_limits`); a stopped training continues the same (`test_stopping_and_continuing_gives_the_same`).

### Risks

| Risk | Answer |
|---|---|
| Luck: the same settings get a different number of clean laps on other starts | New starts every round, fits over all drives instead of the single winner, a confirmation on 80 starts, and a separate exam of 80 starts |
| Settings that are quick in the simulator but slip on the real car | The owner accepts them, and drives the class board carefully first (SC-008) |
| Top speeds above about 35 % throttle cannot be told apart in the simulator | `max_speed` is not varied (FR-026): it keeps its value, and the report says so |
| The web app saves other settings during the night | The training works with its own copy of all settings from its start |
| The container stops during the night | Progress is saved after every round, and the training continues |

## Constitution Check

- **Container-only**: PASS. Everything runs in Docker.
- **Source-agnostic core**: PASS. The controller gets settings, never a track.
- **Real-time and contracts**: PASS. Commands, overlay and recordings do not change.
- **Safety**: PASS. Stop limits, watchdog and E-STOP cannot be trained. Trained settings need the owner's yes.
- **KISS**: PASS. The new scoring replaces the old one and adds no module and no dependency. One package with four small modules, no new dependency, no neural network.
- **Settings in configuration**: PASS. This moves 7 numbers from the code to the configuration. The other constants of the controller stay in the code, because changing them showed no clear effect.
- **Realistic simulation and generalization**: PASS WITH NOTE. Judged on all four tracks together and on unseen starts. There are only two boards, so an unknown track is not tested; the owner chose to practise on both.
- **Verification**: PASS. Tests are written with each part, and SC-003 is checked with made-up results.

Checked again after the design, and on 2026-12-26 for the new scoring: no change.

## Project Structure

### Documentation (this feature)

```text
specs/007-training-benchmark/
├── spec.md, plan.md, research.md, data-model.md, quickstart.md
├── contracts/        # interfaces_and_cli.md
├── checklists/       # requirements.md
└── tasks.md
```

### Source Code (repository root)

```text
src/autonomous_rc_car/training_benchmark/
├── __main__.py        # commands: measure, train, accept, undo
├── drives.py          # one drive, many drives, table, which is better
├── training.py        # rounds, saving, continuing, exam
├── report.py          # report.md and its chart
└── accept.py          # settings into config/default.yaml, and back

src/autonomous_rc_car/core_pipeline/config.py              # 7 new control: settings
src/autonomous_rc_car/driving_controller/                  # reads them instead of constants
config/default.yaml                                        # the same 7, now with the trained values
.gitignore                                                 # trainings/

tests/unit/test_training_benchmark.py                      # rule, limits, saving, accept and undo
tests/unit/test_config.py, test_line_driving.py            # new settings; same commands as before
tests/integration/test_training_trial.py                   # one tiny training from start to report
```

**Structure Decision**: a new subpackage as named in the constitution. The controller and configuration only get the new settings.

## Complexity Tracking

No violations.
