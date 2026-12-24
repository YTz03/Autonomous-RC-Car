# Research & Technical Decisions: Driving Controller Upgrade

**Date**: 2026-12-22. Lengths are in camera heights (H, about 2.9 cm on the real car).

## 1. What the car can do

Measured from 19 recordings of one car (camera motion against sent commands).

| | Right side | Left side |
|---|---|---|
| Tightest radius | about 10 cm at 107 steps of steering, still getting tighter | about 21 cm, no tighter beyond 60 steps |

- Delay about 0.2 s, steering lag about 0.15 to 0.2 s, speed lag about 0.2 s.
- 20 % throttle gives about 11 cm/s, but between 0.56 and 1.5 times that from run to run. Full steering takes off about half the speed.
- **Decision**: the healthy car is the right side, mirrored: about 9 cm radius at full steering. The weak left side of this car is learned, not assumed.
- **Finding**: `steer_half_range: 64` used only half of the steering. It is 127 now.

## 2. Is the course's track possible?

Best possible line, computed with the whole track known, for a car 2.5 cm wide:

| Car | Direction of the video | Other direction |
|---|---|---|
| Both sides 10 cm radius | about 1 cm to spare | about 1 cm to spare |
| This car (left 21 cm) | several cm over the line | 1 to 2 cm over the line |

No controller can keep this car inside the lines in the direction of the video. A healthy car can do it in both directions, with little to spare.

## 3. Choice of the control method

- **Pure pursuit / Stanley**: follow the centre line. They cannot use the width of the road, and the centre line of this track is too tight for the car.
- **Nonlinear MPC / MPCC with a solver**: best lap times in the literature ([Liniger et al., 1:43 RC cars](https://arxiv.org/pdf/1711.07300)), but needs a solver as a new dependency and can fail to converge. On a real small car the computing delay decides ([comparison on F1TENTH](https://www.matec-conferences.org/articles/matecconf/pdf/2024/18/matecconf_rapdasa2024_04013.pdf)).
- **Decision**: compare a fixed set of steering plans and refine the best ones. That is the library-of-trajectories approach of Liniger et al. with a finer second look. It always gives an answer, in a fixed time, and the limits of the car are kept by construction. The lines are soft limits with a steep cost, so a turn that is too tight still gives the least bad line.
- Overview of methods: [F1TENTH survey](https://arxiv.org/pdf/2402.18558).

## 4. Speed

- The camera often measures far too little speed on plain paper and in turns. The car is therefore quickly believed to be faster than its model, slowly to be slower, and not at all when the value is below half of what is expected.
- Corner speed about 6 cm/s, top speed about 17 cm/s. A much lower corner speed did not improve accuracy in simulation, and nobody has measured where the tyres start to slip.

## 5. Changes in the lane detection that the tight turns needed

- On the course's road weak fits are normal in tight turns. They no longer use up the memory of the road at full rate.
- The course's road is expected to bend anywhere, so a bend is no longer read as a straight. A lone bend only counts in the search where such a road was already found, so the home mat is not mistaken for the course.
- In a 90 degree corner the road is remembered for 7 H instead of 4.5 H, because a healthy car faces away from the lines for that long.
- Replayed on all 23 recordings and `4.mp4`: the road is found at least as often in each, `4.mp4` goes from 92 % to 99 % of the first 450 frames.

## 6. Results

Note: the simulated tracks and the home mat used here are no longer in the project, and neither is the old controller. The simulator now drives with the new controller on the `white` and `pink` boards.

Simulated copy of the course's track, with camera pictures and the real detection. Every test car differs in speed, turning and delay. The same 8 healthy cars per direction drove with the old controller (`main` at aee9c59) and the new one:

| Healthy cars | Laps done, old | Laps done, new | New: laps with no wheel over a line | New: lap time |
|---|---|---|---|---|
| Direction of the video | 0 of 8 | 8 of 8 | 2 of 8, the others at most 2.8 cm over | 21 to 32 s |
| Other direction | 0 of 8 | 8 of 8 | 6 of 8, the others at most 1.6 cm over | 21 to 32 s |

- Cars that turn no tighter than about 10 cm radius touch the lines in the tightest corner. How tight a car can turn decides more than any setting.
- **The measured car** (weak left side): no complete lap with either controller in 6 runs per direction. It leaves the lines by several cm in the first turns that are too tight for it. Average distance driven: 63 % of a lap in the direction of the video (old 34 %) and 81 % in the other one (old 46 %).
- **The home mat**: not solved. Healthy cars mostly stop about half way, because in the tightest corners no line is in the picture and the road is lost. Only 1 of 8 runs completed a lap.
- **Generated tracks** (two runs each): no lane exits. Laps 10 to 18 % faster than before: oval 12.8 instead of 14.2 s, s_curve 17.0 instead of 18.8 s, hairpin 15.9 instead of 18.3 s, tight_circuit 20.4 instead of 24.6 s.

Simulation is not the car. The numbers rest on the measurements above and on a track traced from a video.
