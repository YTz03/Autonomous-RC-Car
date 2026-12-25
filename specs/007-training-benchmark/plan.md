# Implementation Plan: Training and Benchmark

**Branch**: `dev` | **Date**: 2026-12-25 | **Spec**: [spec.md](./spec.md)
**Status**: Built. Open: a two-hour training from slower settings, and the owner's first full night (both in GitHub Codespaces).

## Summary

One program measures how well the car drives, and a second one uses it to search for better controller settings overnight. Both run whole laps in the simulator, from the camera picture to the command. The search changes 8 numbers in rounds: it tries variations around the best settings, keeps the good ones, and moves towards them. At the end an exam on unseen starts compares old and new. The owner accepts or refuses.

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
settings in use -> [ round: 12 variations x 8 starts -> best 4 -> new middle ] -> best -> exam -> report -> owner accepts
                        ^                                      |
                        '---------- about 31 times <-----------'
```

| Step | What it does | Requirement |
|---|---|---|
| 1. Settings | The 7 numbers that are constants in the controller today become `control:` settings with limits. Their defaults are today's values, so the car drives exactly as before | FR-007, SC-007 |
| 2. Drive (`drives.py`) | One lap with the normal detector, controller and simulator, no video. Ends after a lap, a second exit, standing still, or 60 s | FR-001, FR-004 |
| 3. Measure (`drives.py`) | Many drives, some at once; a table per track; the rule of FR-005: safer before faster | FR-002, FR-003, FR-005 |
| 4. Train (`training.py`) | Rounds of variations; new starts every round, the same for all variations of the round | FR-006, FR-008 to FR-013, FR-022 |
| 5. Exam (`training.py`) | Old and new settings on 80 unseen starts each, chosen anew for every training | FR-014, FR-015 |
| 6. Report (`report.py`) | What changed, a chart, the exam table, the recommendation | FR-018 |
| 7. Accept or undo (`accept.py`) | Writes the 8 numbers into `config/default.yaml`, and keeps the old ones for one step back | FR-016, FR-017 |

**What it may change**: `max_speed`, `straight_speed`, `corner_speed`, `line_distance`, `line_weight`, `full_speed_room`, `corner_ease` and `brake_distance` ([data-model.md](./data-model.md)).

### Agreed with the owner (2026-12-25)

- **No fast mode for now.** It is about 6 times faster but does not tell which settings stay on the road ([research.md](./research.md), section 3). One night has time enough for normal drives. FR-019 to FR-021, SC-009, SC-010, user story 5 and FR-015 of `004-fpv-simulator` are marked as later.
- **Safer before faster.** Clean laps come first, and speed only decides when the number of clean laps and of finished laps is the same. Settings with fewer clean laps in total are never recommended. The price: good, faster settings can be refused because of one unlucky lap. The report shows the counts, and the owner can still decide otherwise.

### Risks

| Risk | Answer |
|---|---|
| Luck: the same settings get a different number of clean laps on other starts | New starts every round, the average of the best 4 instead of the single winner, and a separate exam of 80 starts |
| Settings that are quick in the simulator but slip on the real car | The owner accepts them, and drives both boards carefully first (SC-008) |
| Top speeds above about 35 % throttle cannot be told apart in the simulator | Of equally good settings the lower top speed is kept, and the report says so |
| The web app saves other settings during the night | The training works with its own copy of all settings from its start |
| The container stops during the night | Progress is saved after every round, and the training continues |

## Constitution Check

- **Container-only**: PASS. Everything runs in Docker.
- **Source-agnostic core**: PASS. The controller gets settings, never a track.
- **Real-time and contracts**: PASS. Commands, overlay and recordings do not change.
- **Safety**: PASS. Stop limits, watchdog and E-STOP cannot be trained. Trained settings need the owner's yes.
- **KISS**: PASS. One package with four small modules, no new dependency, no neural network.
- **Settings in configuration**: PASS. This moves 7 numbers from the code to the configuration. The other constants of the controller stay in the code, because changing them showed no clear effect.
- **Realistic simulation and generalization**: PASS WITH NOTE. Judged on all four tracks together and on unseen starts. There are only two boards, so an unknown track is not tested; the owner chose to practise on both.
- **Verification**: PASS. Tests are written with each part, and SC-003 is checked by a short training from slower settings.

Checked again after the design: no change.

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
config/default.yaml                                        # the same 7, with today's values
.gitignore                                                 # trainings/

tests/unit/test_training_benchmark.py                      # rule, limits, saving, accept and undo
tests/unit/test_config.py, test_line_driving.py            # new settings; same commands as before
tests/integration/test_training_trial.py                   # one tiny training from start to report
```

**Structure Decision**: a new subpackage as named in the constitution. The controller and configuration only get the new settings.

## Complexity Tracking

No violations.
