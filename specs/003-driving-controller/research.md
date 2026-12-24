# Research & Technical Decisions: Driving Controller

**Date**: 2026-12-22 and 2026-12-24 | **Feature**: [spec.md](./spec.md)

Lengths are in camera heights (H, about 2.9 cm on the real car).

## 1. What the car can do

Measured from 19 recordings of one car (camera motion against sent commands).

| | Right side | Left side |
|---|---|---|
| Tightest radius | about 10 cm at 107 steps of steering, still getting tighter | about 21 cm, no tighter beyond 60 steps |

- Delay about 0.2 s, steering lag about 0.15 to 0.2 s, speed lag about 0.2 s.
- 20 % throttle gives about 11 cm/s, but between 0.56 and 1.5 times that from run to run. Full steering takes off about half the speed.
- **Decision**: the regular car is the right side, mirrored: about 9 cm radius at full steering. The weak left side of this car is learned, not assumed.
- **Decision**: `car.steer_half_range` is 127, so the whole steering range is used (a value of 64 used only half).

## 2. Is the course's track possible?

Best possible line, computed with the whole track known, for a car 2.5 cm wide:

| Car | Direction of the video | Other direction |
|---|---|---|
| Both sides 10 cm radius | about 1 cm to spare | about 1 cm to spare |
| The measured car (left 21 cm) | several cm over the line | 1 to 2 cm over the line |

No controller can keep the measured car inside the lines in the direction of the video. A regular car can do it in both directions, with little to spare.

## 3. Choice of the control method

- **Decision**: compare a fixed set of steering plans and refine the best ones (a library of trajectories, as in [Liniger et al., 1:43 RC cars](https://arxiv.org/pdf/1711.07300), with a second, finer look).
- **Rationale**: it can use the width of the road, always gives an answer in a fixed time, and keeps the limits of the car by construction. The lines are soft limits with a steep cost, so a turn that is too tight still gives the least bad line.
- **Alternatives considered**:
  - Stanley steering on offset, heading error and curvature (the first version) or pure pursuit: they follow the centre line, cannot use the width of the road, and the centre line of this track is too tight for the car.
  - Nonlinear MPC / MPCC with a solver: best lap times in the literature, but needs a new dependency and can fail to converge; on a real small car the computing delay decides ([F1TENTH comparison](https://www.matec-conferences.org/articles/matecconf/pdf/2024/18/matecconf_rapdasa2024_04013.pdf)).
  - Overview of methods: [F1TENTH survey](https://arxiv.org/pdf/2402.18558).

## 4. Speed

- **Decision**: full speed only with little steering and room beside the wheels; otherwise between corner speed (about 6 cm/s) and top speed (about 17 cm/s). Slowing down starts early enough for the speed lag.
- The camera often measures far too little speed on plain paper and in turns. The car is therefore quickly believed to be faster than its model, slowly to be slower, and hardly at all when the value is below half of what is expected.
- A much lower corner speed did not improve accuracy in simulation, and nobody has measured where the tyres start to slip.

## 5. Learning the car, and the trim

- **Decision**: every run starts from a regular car. A side that turns less than asked gets a stop; a small steady turn with straight wheels is learned as drift. Nothing is kept between runs.
- Drift learning is limited to 12 % of full steering, so `car.steer_trim` should be about right.
- Measured 2026-12-24, simulated regular car, 9 drives each: trim -21 finished 7 laps and trim 0 finished 8. In the 6 pairs where both finished, the average was 34.4 s against 30.1 s.

## 6. Results

**Speed of the controller** (2026-12-24, owner's Mac in Docker): about 4 ms per picture.

**Laps** (2026-12-22, with the code and simulators of that day; these simulated tracks no longer exist). Simulated copy of the course's track with camera pictures and the real detection; every test car differed in speed, turning and delay; 8 regular cars per direction, compared with the first version (Stanley):

| Regular cars | Laps done, first version | Laps done, today's method | Laps with no wheel over a line | Lap time |
|---|---|---|---|---|
| Direction of the video | 0 of 8 | 8 of 8 | 2 of 8, the others at most 2.8 cm over | 21 to 32 s |
| Other direction | 0 of 8 | 8 of 8 | 6 of 8, the others at most 1.6 cm over | 21 to 32 s |

- Cars that turn no tighter than about 10 cm radius touch the lines in the tightest corner. How tight a car can turn decides more than any setting.
- **The measured car** (weak left side): no complete lap in 6 runs per direction. It leaves the lines by several cm in the first turns that are too tight for it. Average distance driven: 63 % of a lap in the direction of the video (first version 34 %) and 81 % in the other one (46 %).
- **A simulated home mat**: not solved. Regular cars mostly stopped about half way, because in the tightest corners no line was in the picture. 1 of 8 runs completed a lap.
- **Four generated tracks** (two runs each): no lane exits, laps 10 to 18 % faster than with the first version.

Simulation is not the car. The numbers rest on the measurements above and on a track traced from a video.

## 7. Overlay and checks

- **Decision**: a small dark box top left with `Wheel: XX%` and `Speed: YY%` (red text in `FAILSAFE_STOP`), so the Gate 2a video is readable.
- **Decision**: closed-loop laps with a simple car model in the unit tests, and whole laps with the real lane detection in `004-fpv-simulator`.
