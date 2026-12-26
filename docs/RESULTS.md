# Results & Conclusions
**Project:** The Amazing Race · **Assignment To-Do:** #9 (races), #10 (demo), #11 (conclusions)
**Version:** 3.0 · **Updated:** 2026-12-27

How things were measured is described in [EDD](EDD.md), the tests in [STD](STD.md).

---

## 1. Summary
| The assignment asks for | Result |
|---|---|
| A full lap in under 1 minute without leaving the lane | **about 39 s** on the real car (2026-12-23, §6) |
| Yellow middle line, Wheel and Speed on a real video, in real time | works on `tests/data/videos/4.mp4`: road found in every picture of the drive, about 15 ms per picture (§4) |
| A simulation close to the real video, driven by the same controller | built from photos of our own boards; clean laps on the white board from 40 of 40 starts (§3, §5) |
| Training mechanism and benchmark | built; an 8-hour training with 2,488 simulated drives (§9) |
| Recordings: original video, overlay video, CSV | saved for the real lap (§6) and for every new recorded run |
| Tests | all 265 pass |

## 2. Car & Camera Characterization (EDD §4)
Measured from recordings of the car.

| Experiment | Result |
|---|---|
| E-1 Steering | smallest turning radius about 10 to 13 cm on the good side; the car in use needs trim `-21` |
| E-2 Speed | 20 % throttle gives about 11 cm/s (0.56 to 1.5 times that between runs) |
| E-3 Latency | about 0.2 s from command to motion |
| E-4 Camera | camera model fitted on recordings |

## 3. Simulator Fidelity (EDD §5)
* **Pictures:** drawn from photos of our two boards and their rooms, through a model of the car's own camera.
* **Driving:** given the commands of a real drive, the simulated car ends within 5 cm of the real one in **74 %** of the 3 s pieces, median error **3.0 cm**. The car model was fitted on this drive.

## 4. B-1 Perception Benchmark (real video)
| Measurement | Result |
|---|---|
| Road found, `4.mp4`, the 675 pictures of the drive | 100 % |
| Middle line on the hand-marked dashes, real pictures of the white and pink boards | 100 % |
| Time per picture, detector and controller together | 15 ms mean, 16 ms p95; one camera picture lasts 40 ms |

## 5. B-2 Closed-loop Simulator Benchmark
The real detector and controller, 20 starts per track, each with a slightly different car (2026-12-26):

| Track | Finished laps | Without leaving the lane |
|---|---|---|
| `white` | 20 of 20 | 20 of 20 |
| `white_reverse` | 20 of 20 | 20 of 20 |
| `pink_reverse` | 18 of 20 | 17 of 20 |
| `pink` (tightest U-turns) | 11 of 20 | 10 of 20 |

Lap times on the white board, from 5 other starts in each direction, were about 23 to 30 s.

## 6. B-3 Real-car Laps
| Run ID | Date | Board | Lap time | Left the lane |
|---|---|---|---|---|
| `20261223_092756_car` | 2026-12-23 | white | about 39 s | no |

* **Program:** the version of that day. The lane detection and the controller were rebuilt afterwards; today's version has not driven a full lap on the real car yet.
* **How it was checked:** afterwards in the video, with today's detector and by eye, from 1.4 s to 40.3 s of the drive. The car was at most 3.7 cm from the middle; a wheel is past the line from about 4.5 cm.
* **Autonomous:** the recorded steering follows what the program of that day computes from the same pictures (correlation 0.94). The files do not store the mode.
* **Files:** `raw.mp4`, `overlay.mp4` and `log.csv`. The overlay was made afterwards with today's detector and the recorded commands. The recordings are not in this repository, because people can be seen in them.

**Safety:** E-STOP works on the real car, also during a drive (owner's check, 2026-12-27).

## 7. Class Demo
| Item | Value |
|---|---|
| Date | planned for 2026-12-27 |
| Track | white board |
| Car | *to be filled in* |
| Result (laps in 60 s, best lap) | *to be filled in* |
| Recordings | *to be filled in* |

## 8. Conclusions
**The framework.** One pipeline serves a recorded video, a simulator and the real car: camera picture, lane detection, planned line and speed, Wheel/Speed command, overlay and recording. Around it are a simulator of our own boards, a car link with E-STOP, a web app for the phone, automated tests and a training tool. It uses classical image processing and planning, with no neural network.

**Results**
* The real car drove a full lap in about 39 s without leaving the lane.
* The middle line, Wheel and Speed are computed more than twice as fast as the camera delivers pictures.
* In the simulator, every one of 40 starts on the white board gave a clean lap.
* The same detector and controller, with the same settings, are used for the video, the simulator and the real car.

**Limits.** The real lap was driven before the last rebuild of the program (§6). Very tight U-turns are the hardest part of a track (§5).

## 9. Training of 2026-12-25 (8 hours)
The training made 2,488 simulated drives in 23 rounds. At the end, the best settings found and the settings in use drove the same 80 new starts:

| | Settings in use | Best found |
|---|---|---|
| Clean laps | 59 of 80 | 61 of 80 |
| Finished laps | 62 of 80 | 67 of 80 |
| Mean lap time, on the 60 starts both finished | 27.4 s | 26.4 s |

The best found had 2 clean laps fewer on one of the four tracks, where the rule allowed 1, so the settings in use were kept. The scoring was then improved: it learns from all drives together, so that luck decides less ([ALGORITHMS §5](ALGORITHMS.md#5-training-parameter-tuning)). No long training has run with the new scoring yet.

## 10. Lessons Learned & Future Work
**Lessons**
* Check the car itself (steering on both sides, trim) before blaming the software.
* Note mode, car and track with every recorded lap.
* Compare settings over many drives, because a few drives reward luck.

**Future work**
* Tighter U-turns.
* A long training with the new scoring.
* Other tracks, such as the colored dark mat, and more cars.
