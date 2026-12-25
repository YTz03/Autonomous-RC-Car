# Documentation Index
**Version:** 2.0 · **Updated:** 2026-12-24

`docs/` describes the whole project for the course: requirements, design, algorithms, experiments, tests and results. [`specs/`](../specs/) holds one detailed specification per feature (001 to 006), with its plan, decisions and tasks. Both describe the program as it is now.

| # | Document | Answers the question | Assignment To-Do |
|---|---|---|---|
| 1 | [SRS.md](SRS.md) | *What* must the system do? | #1, #2 |
| 2 | [SIM_REVIEW.md](SIM_REVIEW.md) | Which simulator should we use and why? | #3, #4 |
| 3 | [SDD.md](SDD.md) | *How* is the software structured? | #4, #5, #6 |
| 4 | [ALGORITHMS.md](ALGORITHMS.md) | *How* do lane detection, control and simulation work (math)? | #5, #6 |
| 5 | [EDD.md](EDD.md) | How do we measure, benchmark and race? How will we train? | #7, #9, #10 |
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
| CSV log | `time,frame,wheel,speed`, one row per picture of `raw.mp4` |
| Requirement IDs | `FR-x.y` functional, `NFR-x` non-functional, `AC-x` acceptance |
| Test IDs | `FT-` field, `US-` usability, `AT-` acceptance; automated tests go by their file name |
| Experiment IDs | `E-x` characterization, `B-x` benchmark, `R-x` race |

## Glossary
| Term | Meaning |
|---|---|
| FPV | First-Person View – camera mounted on the car |
| Floor view | the picture mapped onto the floor seen from above |
| Road detector | the part that finds the dashed middle line and the edge lines, and remembers the road |
| Line planner | the part of the controller that chooses the path and speed through the road ahead |
| Trim | steering correction so this car drives straight |
| Lane exit | a whole wheel goes completely past a solid line |
| Lap | one full loop of the track; successful when under 60 s with no exit |
| E-STOP | Emergency stop: speed forced to 0 immediately |
| Seed | number that picks one slightly different simulated car and run |
| Dry run | the real car's camera is used but no command is sent |
| Sim-to-real gap | difference between simulator and the real world in appearance or behaviour |
