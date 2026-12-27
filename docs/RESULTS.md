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
| A simulation close to the real video, driven by the same controller | built from photos of our own boards; clean laps on the white board in both directions (§3, §5, §9) |
| Training mechanism and benchmark | built; two long trainings with 3,384 simulated drives; the settings in use come from the second one (§9) |
| Recordings: original video, overlay video, CSV | saved for the real lap (§6) and for every new recorded run |
| Tests | all 268 pass |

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
The real detector and controller, 20 starts per track, each with a slightly different car. Measured on 2026-12-26 with the hand-set settings; the settings now in use are compared with them in §9:

| Track | Finished laps | Without leaving the lane |
|---|---|---|
| `white` | 20 of 20 | 20 of 20 |
| `white_reverse` | 20 of 20 | 20 of 20 |
| `pink_reverse` | 18 of 20 | 17 of 20 |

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
* In the simulator, the settings in use gave a clean lap in 38 of 40 starts on the white board, and trained driving is about 7 s faster per lap than the hand-set one (§9).
* The same detector and controller, with the same settings, are used for the video, the simulator and the real car.

**Limits.** The real lap was driven before the last rebuild of the program (§6).

## 9. Training
**2026-12-25, 8 hours.** 2,488 simulated drives. The best settings found and the hand-set ones then drove the same 80 new starts: 61 against 59 clean laps, and 26.4 s against 27.4 s per lap. They had 2 clean laps fewer on one track, where the rule allowed 1, so the hand-set settings were kept. The scoring was then improved: it learns from all drives together, so that luck decides less ([ALGORITHMS §5](ALGORITHMS.md#5-training-parameter-tuning)).

**2026-12-27, 2.5 hours, new scoring.** 896 simulated drives. It found settings that are 4.7 to 10.1 s faster per lap. Two steps towards the fastest ones, one third and two thirds of the way, were compared in a separate exam with the hand-set settings on the same 60 new starts on `white`, `white_reverse` and `pink_reverse`:

| | Hand-set settings | One third | Two thirds, in use |
|---|---|---|---|
| Clean laps | 56 of 60 | 57 of 60 | 58 of 60 |
| Finished laps | 58 of 60 | 59 of 60 | 60 of 60 |
| Mean lap time, on the starts finished with these and the hand-set ones | 26.7 s | 22.3 s | 19.4 s |
| Clean laps on `white` / `white_reverse` / `pink_reverse`, 20 starts each | 20 / 18 / 18 | 19 / 18 / 20 | 20 / 18 / 20 |

So the settings in use are about 7 s faster per lap and about as safe on these tracks; a difference of one or two clean laps can be luck. They are tested in the simulator only, not yet on the real car.

## 10. Lessons Learned & Future Work
**Lessons**
* Check the car itself (steering on both sides, trim) before blaming the software.
* Note mode, car and track with every recorded lap.
* Compare settings over many drives, because a few drives reward luck.

**Future work**
* Laps with the trained settings on the real car.
* Other tracks, such as the colored dark mat, and more cars.
