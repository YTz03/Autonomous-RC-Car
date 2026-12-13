# Documentation Index

| # | Document | Answers the question | Assignment To-Do |
|---|---|---|---|
| 1 | [SRS.md](SRS.md) | *What* must the system do? | #1, #2 |
| 2 | [SIM_REVIEW.md](SIM_REVIEW.md) | Which simulator should we use and why? | #3, #4 |
| 3 | [SDD.md](SDD.md) | *How* is the software structured? | #4, #5, #6 |
| 4 | [ALGORITHMS.md](ALGORITHMS.md) | *How* do lane detection, control and simulation work (math)? | #5, #6 |
| 5 | [EDD.md](EDD.md) | How do we train, benchmark, calibrate and race? | #7, #9, #10 |
| 6 | [STD.md](STD.md) | How do we prove it works? | #8 |
| 7 | [RESULTS.md](RESULTS.md) | What did we achieve? | #9, #10, #11 |

## Reading order
* **New team member:** README → SRS → SDD → ALGORITHMS
* **Student who only wants to run it:** root [README](../README.md) §3 only
* **Grader:** README → SRS → SIM_REVIEW → EDD → STD → RESULTS

## Conventions used in all documents

| Item | Convention |
|---|---|
| Wheel command | `0–100 %`, **50 = straight**, < 50 left, > 50 right |
| Speed command | `0–100 %`, 0 = stop, no reverse |
| Vehicle frame | X forward, Y left, Z up (meters); yaw counter-clockwise positive |
| Image frame | u → right, v → down (pixels), origin top-left |
| Steering angle δ | positive = left turn (ISO 8855). `wheel = 50 − 50·δ/δ_max` |
| CSV log | `time,frame,wheel,speed`, one row per original video frame |
| Requirement IDs | `FR-x.y` functional, `NFR-x` non-functional, `AC-x` acceptance |
| Test IDs | `UT-` unit, `IT-` integration, `ST-` system, `PT-` performance, `RT-` robustness, `AT-` acceptance, `FT-` field |
| Experiment IDs | `E-x` characterization, `B-x` benchmark, `R-x` race |

## Glossary
| Term | Meaning |
|---|---|
| FPV | First-Person View – camera mounted on the car |
| BEV / IPM | Bird's-Eye View / Inverse Perspective Mapping – top-down warp of the road |
| ROI | Region Of Interest – the part of the image used for lane detection |
| Pure Pursuit | Geometric steering law that aims the car at a point on the path ahead |
| Lane exit | Any wheel of the car crosses the outer lane boundary |
| Lap | One full traversal of the track crossing the start/finish line in the driving direction |
| E-STOP | Emergency stop: speed forced to 0 immediately |
| Sim-to-real gap | Difference between simulator and the real world in appearance or dynamics |
