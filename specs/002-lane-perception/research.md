# Research & Technical Decisions: `002-lane-perception`

**Date**: 2026-12-13 | **Updated**: 2026-12-24 | **Feature**: [spec.md](./spec.md)

## 1. Fit the whole road at once

- **Decision**: Score road shapes against all dark marks: three lines should be on marks, and the two corridors between them should be empty.
- **Rationale**: Random dark speckles (terrazzo) also fill the gaps, so they score low. Fixed shapes (straight, 90 degree corner) are hard to confuse with anything else.
- **Alternatives considered**: Following single lines and pairing them; fixed color masks; a neural network (needs labeled data).

## 2. Floor view in camera heights

- **Decision**: Model the camera (focal length, image center, lens distortion, horizon row) and work on a floor grid. The values were fitted on recordings from the car, using the 90 degree corner of the mat.
- **Rationale**: Lines stay parallel and corners have a known radius. `lane_width_m` turns camera heights into meters.
- **Alternatives considered**: A hand-picked perspective trapezoid.

## 3. Dark thin marks

- **Decision**: Black-hat filter, then a threshold (`contrast_threshold`). A tight map is used for fitting and a wider one for searching.
- **Rationale**: Finds dark lines even when lighting differs across the picture.
- **Alternatives considered**: Detecting light lines on a dark floor (not supported).

## 4. Bends and memory

- **Decision**: Where neither fixed shape fits, continue the known road as three arcs. A road of arcs fits almost anything, so it must clearly beat the fixed shapes. When lines are out of view, move the remembered road with the measured motion, for at most 4.5 camera heights of driving, or 7 in a 90 degree corner, and at most 4 s. Weak fits correct the remembered road only partly and do not extend how long it is trusted.
- **Rationale**: Covers S-bends and U-turns without guessing from nothing. In a 90 degree corner the car faces away from the lines for longer. When this was introduced (2026-12-22), the road was found in 99% instead of 92% of the first 450 pictures of `4.mp4`.
- **Alternatives considered**: Stopping as soon as the lines are gone.

## 5. Motion from floor texture

- **Decision**: Optical flow on floor corners, converted to floor points, gives sideways, forward and turn motion.
- **Rationale**: The car has no motion sensor.
- **Note**: In simulation (measured 2026-12-24) it reports only about 75-80% of the car's real turning.

## 6. Other camera tilts

- **Decision**: With `adapt_tilt`, also try a board road with the horizon at 0.47 and 0.55 of the picture height.
- **Rationale**: Other cars mount the camera differently.
- **Alternatives considered**: A calibration step for each car.

## 7. Board check

- **Decision**: Optional and off by default. A picture speaks against the board when the floor near the car is darker than the room and grainy, or, on a colored board, when its color is gone. It must last about 1 s to lower confidence and 1.5 s to drop the road.
- **Rationale**: One odd picture must not stop the car.

## 8. Lap counting

- **Decision**: Use the start line (blue band) or a chequered strip when there is one, and the view of the room from the start otherwise. The distance from commanded speed is only used to reject laps that come too early or too late.
- **Rationale**: The real car has only the camera.
- **Alternatives considered**: Counting by distance alone.
