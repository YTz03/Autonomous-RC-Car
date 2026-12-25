# Research: Training and Benchmark

**Feature**: [spec.md](./spec.md) | **Date**: 2026-12-25

All numbers were measured on 2026-12-25 with throwaway scripts on the owner's Mac in Docker, on the committed code `88dcc92`, with `max_speed` 70 unless noted. "Clean" means: lap finished without leaving the road. A drive ended after one lap, a second exit, about 6 s without progress, or 45 s.

## 1. Which numbers to train

- **Decision**: 8 numbers: `max_speed`, straight speed, corner speed, distance to the lines, its weight, room for full speed, corner ease and brake distance.
- **Rationale**: Each of 19 numbers was set low and high, 20 fast drives each. Lap time moved clearly with corner speed (30.9 to 23.2 s), straight speed (30.0 to 25.4 s), distance to the lines (25.3 to 29.2 s) and corner ease (29.3 to 26.8 s). Fewer numbers need fewer drives. Weight, room and brake distance showed no clear effect alone; they are included because they work together with the four above.
- **Limit of this test**: it was done in fast mode, which section 3 shows is right about lap times but not about clean laps.
- **Alternatives considered**: All 19 numbers. The others (steering costs, rates of change, speed learning) showed nothing beyond luck.

**`max_speed` alone does nothing today.** The planned straight speed needs only about 28 % throttle (median 24 %, highest 51 %). 70 and 100 gave identical drives. The straight speed really decides, and it was not a setting. Both are trained, so `max_speed` no longer hides or blocks anything.

**The simulator knows speeds only up to 35 % throttle.** Above that it drives as at 35 %, because the recordings say little about more. So it cannot tell 40 from 100. Of equally good settings the lower top speed is kept. Real drives at higher throttle would be needed to do better (`004-fpv-simulator`).

## 2. Today's settings can be beaten

Normal drives, 8 starts on each of the 4 tracks:

| Settings | Clean | Finished | Mean lap time |
|---|---|---|---|
| Today's | 25 of 32 | 28 of 32 | 27.2 s |
| Quick (corner 2.8, straight 8.5, line distance 0.18) | 26 of 32 | 28 of 32 | about 18.3 s |

- The quick settings were meant to be worse. They are just as clean and about 9 s faster.
- Almost all failures are on `pink`, with both. Whether other numbers can solve that lap is open.
- On the first 16 starts the quick settings looked better (15 clean against 13), on the next 16 worse (11 against 12). Differences this small are luck.

## 3. Fast mode: right about time, wrong about the road

- **Tried**: the controller got the road from the track map, only as far as the camera sees, with errors like those of the detector in 8 normal drives (6,136 pictures, compared with the true road).
- **Speed**: about 4.6 ms per step instead of 24: 5 to 6 times as many drives (SC-009 would be met).
- **Lap times**: within about 1.5 s of normal drives for all six settings tried.
- **Clean laps**: not usable. Quick settings on `white_reverse`: 8 of 8 clean in normal drives, 1 to 3 of 8 in fast mode. Of the five pairs that differed by 2 or more clean laps of 16 in normal drives, fast mode picked the same winner in one (SC-010 asks for 80 %; with 16 drives each this is a rough number).
- **Repairs tried**: smaller, slower and no errors of the line; tying speed and turning errors together; leaving out the errors of visible length, road width or turning. None made both settings agree with normal drives.
- **Decision** (owner, 2026-12-25): leave fast mode out for now.
- **Alternatives considered**: Fast mode only to throw out slow settings. That is what it can do, but normal drives show it too, and it would be a second simulator to keep correct.

## 4. How much a night can do

| Drives at once | Simulated seconds per second |
|---|---|
| 1 | 1.6 |
| 2 | 2.8 |
| 3 | 3.7 |
| 4 | 4.2 |

- **Decision**: 2 at once by default, at low priority; the owner can choose more.
- **Rationale**: 4 give only 1.5 times as much as 2, and the owner noticed the load. At 2 a drive of about 24 s takes 8.6 s, so 8 hours are about 3,300 drives: 160 for the exam, 120 for the last choice before it, and about 31 rounds of 96.
- **Memory**: about 170 MB per drive, at most about 310 MB, and it did not grow over 8 drives in a row. The container once stopped during these trials and was marked as out of memory. The cause was not found; the whole Docker machine had restarted. That is why progress is saved after every round.

## 5. How to search

- **Decision**: Rounds. 12 variations around the middle (one is the middle itself), 8 starts each (2 per track, new every round). The middle moves to the weighted average of the best 4, and the spread shrinks with them but never to zero. Numbers are varied as ratios, inside their limits.
- **Rationale**: Luck is large: 20 drives of the same settings can differ by several clean laps. An average of several good variations is less a lucky winner than the single best one. It is about 20 lines of NumPy and easy to explain.
- **Best of the training**: at the end, the last middle and the best middles of the training drive 40 more starts each, and the best of these goes to the exam. A lucky single variation is never used.
- **Alternatives considered**: Trying numbers one at a time (misses combinations), a grid (8 numbers with 3 values are 6,561 settings), Bayesian optimisation or CMA-ES from a library (new dependency, harder to explain), a neural network (the owner decided against it).

**Small trial of the search**: started from slower settings (corner 1.5, straight 4.3, line distance 0.40), 4 rounds of 12 variations with 8 starts, in fast mode to save time. Checked in 16 normal drives on unseen starts:

| Settings | Clean | Mean lap time |
|---|---|---|
| Slow start | 15 of 16 | 36.5 s |
| After 4 rounds | 14 of 16 | 30.7 s |

It raised corner and straight speed again and won back most of the lost time, in 11 minutes. One clean lap less is within luck, but by the strict rule the slow settings would win. The owner prefers that: slower but safer (FR-005). So the search works for lap time; that it also finds more clean laps is **not shown yet**. A training in normal drives has not been tried.

## 6. Exam

- **Decision**: 20 unseen starts per track for old and new, 80 drives each, the same starts for both.
- **Rationale**: Twice the 40 that SC-002 asks for. With 80 drives and 80 % clean, luck is still about 4 laps up or down, so one unlucky lap can refuse good settings. The owner chose the safe side: fewer clean laps are never recommended (FR-005). The report shows the real numbers.
- **New starts for every training**: choosing by the same exam night after night would slowly fit the settings to it.
- **Alternatives considered**: 10 starts per track (luck too large), 50 (takes over an hour); counting up to 2 of 80 clean laps fewer as equal, so that speed decides (refused by the owner).

## 7. Where the settings live

- **Decision**: In `control:` of `config/default.yaml`, like all others. `accept` writes the 8 numbers, `undo` puts the previous ones back.
- **Rationale**: The owner wants the trained top speed in the settings file and to be able to change it later. The simulator, the web app and the car already read this file.
- **Alternatives considered**: A separate file of trained settings that is added at every start; then two files could say different things.
