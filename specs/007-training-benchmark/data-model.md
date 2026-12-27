# Data Model: Training and Benchmark

**Feature**: [spec.md](./spec.md) | **Updated**: 2026-12-26

## 1. Trained numbers (`control:` in `config/default.yaml`)

| Setting | Default in the code | Limits | What it does | Name in the code before |
|---|---|---|---|---|
| `max_speed` | 70 | 20 to 100 | Highest speed %, a ceiling. Not varied by the search (FR-026) | setting already |
| `straight_speed` | 6.0 | 4 to 16 | Speed on a free straight, in camera heights per second | `straight_mps` |
| `corner_speed` | 2.1 | 1.4 to 3.4 | Speed in the tightest turn, same unit | `corner_mps` |
| `line_distance` | 0.30 | 0.15 to 0.42 | How far the wheels should stay inside the lines, share of the road width | `_COMFORT` |
| `line_weight` | 12 | 4 to 40 | How much it minds coming closer than that | `_NEAR_COST` |
| `full_speed_room` | 0.14 | 0.06 to 0.30 | Free room beside the wheels that allows full speed, share of the road width | `_ROOM` |
| `corner_ease` | 1.25 | 0.8 to 2.2 | How soon it speeds up when a turn gets less tight | factor in `safe_speed` |
| `brake_distance` | 1.6 | 1.0 to 3.0 | How early it slows down before a corner | factor in `safe_speed` |

- The search varies 7 of these numbers. `max_speed` keeps the value of the settings in use.
- The limits hold for the training and are checked before every run. Only `max_speed` may be 0 to 100 in a run; a training keeps it as it is.
- One camera height is 0.30 / 2.258 path metres, as in `vehicle.py`.
- Never trained: `min_confidence`, `caution_confidence`, everything in `car:`, `sim:` and `perception:`.

## 2. `Start`

`track` and `seed`. The seed fixes the small differences of car, camera and run.

| Used for | Seeds |
|---|---|
| Benchmark (`measure`) | 1 to 10 |
| Exam | 20 numbers between 1001 and 9999, drawn once when a training starts, none used by an earlier training in `trainings/` |
| Training | from 10001, new ones every round |

## 3. `DriveResult`

`track`, `seed`, `finished`, `clean` (finished with no exit), `lap_time_s` (none if not finished), `exits`, `mean_offset_m`, `error` (text, if the drive failed; counts as not finished).

## 4. Which settings are better (FR-005)

Safer before faster. Compared on the same starts, in this order; the next line only counts if the one before is exactly equal:

1. More clean laps.
2. More finished laps.
3. The shorter mean lap time, over the starts that both finished.
4. The lower `max_speed`.

The rounds are not sorted by this rule. In the fits, a variation without any finished lap counts as the mean of its round, so it says nothing about speed.

**Recommended** (FR-015): better by this rule in the exam, or at least 3 s faster per lap with at most 2 clean and at most 2 finished laps fewer in total. In both cases at most 2 clean laps fewer on any single track. Never for a trial.

### Judging in practice and in the exam (built 2026-12-26)

- **Round**: 16 variations, 4 starts (one per track). One variation is the middle, one the start settings, 14 are random around the middle. Clean share and mean lap time of each are kept for all rounds and fitted together; each older round counts 0.85 times as much.
- **Confirmation**: the start settings and 3 steps towards the last middle (1/3, 2/3 and all of the way), 80 new starts each, so 320 drives. Allowed is what FR-015 would recommend against the start settings. The fastest allowed one goes to the exam. If none is allowed, the start settings are kept and there is no exam. A trial has no confirmation.
- **Recommended**: as above. The rule is the same in the confirmation and in the exam.
- **Best so far**: the middle that all drives so far point to, with the expected change in lap time and clean laps. `best.yaml` and the progress line use it.
- **Search details** (scaling, fit, spread): [research.md](./research.md), section 8.
- **Trained**: 7 numbers. `max_speed` is copied from the start settings.

## 5. Training folder `trainings/<date>_<time>/`

| File | Content |
|---|---|
| `state.json` | Phase, round, middle and spread of the search, all rounds' rows and history, best settings, the expected change, random state, limits, exam starts, hours used, the confirmation and exam results with the chosen settings, errors, fingerprint of the code |
| `settings.yaml` | Copy of all settings from the moment the training started. Every drive uses it |
| `rounds.csv` | One line per variation: round, the 8 numbers, clean, finished, time |
| `best.yaml` | Best settings so far, as a `control:` section |
| `report.md`, `progress.png` | Written at the end |

- `state.json` is replaced in one step after each round, so a stop never leaves half a file.
- The fingerprint covers the code of `lane_perception/`, `driving_controller/`, `fpv_simulator/`, `core_pipeline/`, the car's command bytes (`car_bridge/protocol.py`) and the training itself. If it differs, the training does not continue and says why.

## 6. States

```text
training --(time is up)--> confirmation --> exam --> report --> waiting for the owner --> accepted --> undone
   ^  |
   |  '-(stopped)
   '---- continue
```

If the confirmation allows no candidate, no exam is driven and the report is written (User Story 6). A trial skips the confirmation.

`trainings/previous.yaml` holds the 8 numbers from before the last accept, for one step back.
