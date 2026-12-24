# Research and Technical Decisions: `004-fpv-simulator`

**Updated**: 2026-12-24 | **Spec**: [spec.md](./spec.md)

## 1. The real boards in their room, built from photos

- **Decision**: Draw the floor from a top view of each board and the room as upright textured rectangles, through a model of the car's lens and mounting fitted on recordings of 2026-12-23.
- **Rationale**: The detector meets the same kind of picture as on the car: glare, furniture, tight turns. CPU only, no new dependency.
- **Alternatives considered**: A first simulator with drawn tracks on a flat mat; it was fast and clean but did not look or behave like our boards. 3D engines (Gazebo, Webots, PyBullet, Unity) are heavy and harder to match to our room.

## 2. Same bytes, fitted car

- **Decision**: Turn `Wheel`/`Speed` into the real car's bytes and apply steering and speed laws fitted on a regular car's path (recording 092756). Each seed draws a slightly different car from measured ranges. No steering trim is added.
- **Rationale**: Byte limits and settings act as on the car; the trim only corrects the real car in use.
- **Alternatives considered**: An idealised car in physical units with chosen constants; it did not match the measured turning and speed.

## 3. Lap and exit rule

- **Decision**: A lap counts when progress along the centre line reaches the road's length. An exit counts when a whole wheel is past a solid line, and ends once every wheel is 0.8 cm back. A lap is successful under 60 s with no exit.
- **Rationale**: This is the owner's rule.
- **Alternatives considered**: Counting when the car's centre or any part of a wheel crosses the edge (stricter or looser than the rule).

## 4. Real time

- **Decision**: One simulated second takes one real second. Draw the next picture ahead on a second thread; skip late pictures and show the count.
- **Rationale**: A slow computer must not turn the drive into slow motion, which would flatter the controller.
- **Alternatives considered**: Slowing the simulation to the computer's speed.

## 5. Trust by replay

- **Decision**: Replay the recorded commands of a real drive from the same place and compare the positions after 3 s.
- **Rationale**: Uses only data we already have. It cannot prove a drive the car was not fitted on.
- **Alternatives considered**: New recordings on the real car (not wanted for now).
