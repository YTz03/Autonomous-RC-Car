# Results & Conclusions
**Project:** The Amazing Race · **Assignment To-Do:** #9 (races), #10 (demo), #11 (conclusions)
**Version:** 2.0 · **Updated:** 2026-12-24
**Status:** simulator and recorded-video results; no real-car races yet. Metrics are defined in [EDD](EDD.md).

Unless said otherwise, results are from 2026-12-24 with today's code and default settings. "Simulated" means a simulated regular car, not the real one. Test suite: **160 passed, 2 expected failures** (the replay target and the lap on `pink`).

**Note (2026-12-25):** the lane detector was rebuilt after these results, so what is said here about lane detection, simulated laps and tests is out of date. New results: [002 research §15](../specs/002-lane-perception/research.md#15-results).

---

## 1. Summary
| Item | Result |
|---|---|
| Gate 2a (overlay on real video) | works on `tests/data/videos/4.mp4` in our tests; official pass not recorded |
| Gate 2b (simulator) | built; clean lap on 3 of 4 tracks with the default seed; official pass not recorded |
| Pass criterion (1 lap < 60 s, no exit) | met in simulation on 3 of 4 tracks; **not tried on the real car** |
| Best race: laps in 60 s | no real races yet |
| Best lap time (real car) | not measured yet |
| Success rate (real races without exit) | not measured yet |

## 2. Car & Camera Characterization (EDD §4)
Measured from recordings of the car, before 2026-12-24 runs.

| Experiment | Result |
|---|---|
| E-1 Steering, trim | good side about 10 cm radius at 107 steering steps; weak side about 21 cm; car in use needs trim `-21` |
| E-2 Speed, dead-band | 20 % throttle about 11 cm/s (0.56 to 1.5 times that between runs); dead-band not measured yet |
| E-3 Latency | about 0.2 s command to motion; processing median about 16 ms; camera delay alone not measured yet |
| E-4 Camera | model fitted on recordings; reprojection error not measured |

## 3. Simulator Fidelity (EDD §5)
| Metric | Target | Result |
|---|---|---|
| Mean marking-mask IoU | ≥ 0.6 | not measured yet |
| Horizon difference | ≤ 5 % | not measured yet |
| Replay of recording 092756: share of 3 s pieces within 5 cm | ≥ 80 % | **74 %** of 70 pieces; median error 3.0 cm |
| Lap-time difference, sim against real car | ≤ 15 % | not measured yet |

The simulated car was fitted on the recording that is replayed.

**Real time (web app in Docker on the owner's Mac, recording on):** a 51 s simulator drive ran at 24.9 pictures/s on average; no picture had been skipped when checked at 35 s. A whole 60 s was not timed.

## 4. B-1 Perception Benchmark (real video)
`tests/data/videos/4.mp4` (848×478, 25.04 fps). There is no train/test split and no hand labels.

| Pictures | Detection rate (confidence ≥ 0.5) | Median line change between pictures (px) | Center error (px) |
|---|---|---|---|
| first 675 (the drive) | 99.4 % | 4.7 | not measured yet |
| all 818 | 99.3 % | 3.0 | not measured yet |

The line position is taken at 85 % of the picture height; it was there in 96 % (first 675) and 95 % (all) of the pictures.

**Time per picture** (owner's Mac, Docker, 400 pictures of `4.mp4`): detector about 12 ms, controller about 4 ms; together median about 16 ms, slowest 31 ms. One camera picture lasts 40 ms.

## 5. B-2 Closed-loop Simulator Benchmark
**Default seed 42**, limit 45 s, the real detector and controller:

| Track | Lap time (s) | Exits | Result |
|---|---|---|---|
| `white` | 33.5 | 0 | clean lap |
| `white_reverse` | 30.0 | 0 | clean lap |
| `pink` | — | — | no lap: the road is lost in the first tight U-turn |
| `pink_reverse` | 32.2 | 0 | clean lap |

**Other seeds**, limit 40 s:

| Track | Seed | Lap time (s) | Exits |
|---|---|---|---|
| `white` | 1 | no lap | 2 |
| `white` | 2 | 33.9 | 1 |
| `white_reverse` | 1 | 25.7 | 0 |
| `pink` | 1 | no lap | 3 |
| `pink` | 2 | 32.3 | 1 |
| `pink_reverse` | 1 | no lap | 0 |

Of these six runs, three finished a lap and one did so without an exit. 10 seeds per track, mean distance from the center and steering smoothness: not measured yet.

**Steering trim** (simulated regular car that *does* receive `car.steer_trim`, 9 drives each):

| Trim | Laps finished (of 9) | Exits (total) | Average lap in the 6 pairs where both finished (s) |
|---|---|---|---|
| -21 | 7 | 6 | 34.4 |
| 0 | 8 | 4 | 30.1 |

So a car that does not need the trim drives worse with it. The normal simulator gives the simulated car no trim.

**Today's settings against faster settings** (normal drives, 8 starts on each of the 4 tracks, `max_speed` 70). Measured 2026-12-25 in the plan phase of feature 007 with throwaway scripts, not with the training code ([research §2](../specs/007-training-benchmark/research.md#2-todays-settings-can-be-beaten)):

| Settings | Clean | Finished | Mean lap time |
|---|---|---|---|
| Today's | 25 of 32 | 28 of 32 | 27.2 s |
| Quick (corner 2.8, straight 8.5, line distance 0.18) | 26 of 32 | 28 of 32 | about 18.3 s |

The quick settings are just as clean and about 9 s faster. Almost all failures are on `pink`. The one clean lap of difference is within luck.

Baselines and ablations: not implemented yet.

## 6. B-3 Real-car Races
**None with today's controller.**

| Run ID | Date | Settings | Laps | Exits | Best lap (s) | Notes | Files |
|---|---|---|---|---|---|---|---|
| — | — | — | — | — | — | not raced yet | — |

**Recordings of the real car up to 2026-12-24 play too fast:** they were saved at 30 pictures/s, but only about 21 to 25 were processed. In 29 recordings of 2026-12-23 (each with more than 250 pictures) the drive lasted 1.2 to 1.4 times as long as its video. The times in `log.csv` are right. This is fixed for new recordings: with the picture times of the same 29 drives, no picture is left out and the video length is at most 0.11 s off. Not yet tried with the real camera.

**Emergency stop:** a fault found on 2026-12-24 is fixed: one or two old driving commands could follow the stop (14 of 20 tries with a stand-in for the car). Now none follow (50 stops in the automated test). Not yet tried on the real car.

## 7. Class Demo
| Item | Value |
|---|---|
| Date | not held yet |
| Result | — |
| Recordings | — |

## 8. Conclusions
These are interim: they come from simulation and one recorded video.

* **What works:** the whole chain (camera picture, road detection, planned line and speed, recording, web app) runs well within the camera's frame time. The yellow line is found on almost every picture of the recorded video. With the default seed the simulated car drives a clean lap on three of the four tracks.
* **What does not work yet:** the main weakness is **losing the road in tight U-turns**. It stops the lap on `pink`, and with other seeds some cars also fail on other boards. So the car is not yet reliable.
* **Tied to our roads:** the detector looks for dark lines on a light floor and has the road widths and corner sizes of our two kinds of track built in. With the colors of `4.mp4` reversed it still reported a road in 77 % of the first 675 pictures; whether it was in the right place was not checked. A track with light lines or other sizes is not proven.
* **Sim-to-real gap:** the replay reaches 74 % against a target of 80 %, on the drive the car was fitted on. Nothing is proven for a new drive.
* **Important parameters:** how tight the car can turn and how right the steering trim is. A speed result on the real car is missing.

## 9. Training of 2026-12-25 (8 hours)
Simulator only. No settings were taken, and nothing was driven on the real car.

| Exam: old and new settings, same 80 starts | Old | New |
|---|---|---|
| Clean laps | 59 of 80 | 61 of 80 |
| Finished laps | 62 of 80 | 67 of 80 |
| Mean lap time, on the 60 starts both finished | 27.4 s | 26.4 s |

The training ran 23 rounds and 2,488 drives in 7.8 hours, with the scoring of that time (12 variations of 8 starts each). Its report recommended keeping the old settings: the new ones had 2 clean laps fewer on `white_reverse`, and the rule then allowed 1 on one track.

What it taught:
* Sorted by `corner_speed`, 75 % to 81 % of the 2,208 practice drives were clean in every group, from the slowest corners to the fastest. The mean lap time fell from 29 s to 20 s. The slowest and the fastest group are small (32 and 40 drives).
* So the search had driven much faster settings that were about as clean, but it judged each one on 8 drives with clean laps first. One lucky lap decided, and speed almost never counted.
* The old rule refused the new settings over 2 clean laps lost on one track, a loss that luck can cause with 20 starts.
* On 2026-12-26 the scoring and this rule were changed ([ALGORITHMS §5](ALGORITHMS.md#5-training-parameter-tuning)).

Caution: the same exam numbers under the new rule would recommend the new settings (61 clean laps against 59, and at most 2 lost on one track). That is a calculation on the same drives, after the rule was changed with them in view, so it does not show that the new settings are better. The new scoring has only been tested with made-up results and unit tests. It has not yet been used in a real long training.

## 10. Lessons Learned & Future Work
* Next: try E-STOP on the real car; keep the road in tight U-turns; drive today's controller on the real car; compare a new real drive with the simulator.
* Run a long training with the new scoring in GitHub Codespaces (`train --hours 2.5`), and check its exam ([EDD §6](EDD.md#6-training-mechanism)).
* Measure the camera delay, visual similarity and a second car.
