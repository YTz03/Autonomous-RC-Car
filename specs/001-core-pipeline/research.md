# Research & Technical Decisions: Core Pipeline

**Date**: 2026-12-13, updated 2026-12-24 | **Feature**: [spec.md](./spec.md)

## 1. Video files

- **Decision**: OpenCV with the `mp4v` codec, keeping the source's size and fractional frame rate (`25.04` for `tests/data/videos/4.mp4`).
- **Rationale**: checked in the project's ARM64 container (OpenCV 4.14.0): `mp4v` gives exact frame counts and rates; `avc1` does not work there.
- **Alternatives considered**: `ffmpeg` subprocesses (more to manage, little gain).

## 2. Data types and interfaces

- **Decision**: frozen `dataclasses` and `typing.Protocol`.
- **Alternatives considered**: Pydantic (a new dependency and work per picture).

## 3. Configuration

- **Decision**: `config/default.yaml`, an optional `--config` file merged over it, then command line options; everything is checked before outputs are opened. Unknown sections and keys are rejected, so a typo cannot be silently ignored. Only the `app:` section is passed through unchecked.
- **Alternatives considered**: command line options only (no external settings file).

## 4. Recording

- **Decision**: a writer thread with a queue of 60 pictures, so video encoding cannot delay steering. A full queue makes the loop wait; nothing is dropped. A write error is raised in the driving loop at the next picture.
- **Alternatives considered**: writing in the driving loop (encoding time adds to the steering delay).

## 5. Keeping real time

- **Decision**: in a paced run the loop tells a simulator how long the run has been going (`keep_up`); late pictures are skipped, as with a real camera, and the recorder repeats the last picture and command in their places.
- **Alternatives considered**: showing every picture late (the simulation runs slow, unlike the car).

## 6. Commands out of range

- **Decision**: limit Wheel and Speed to 0 to 100; a non-number becomes Wheel 50, Speed 0, state `SAFE_STOP`.
- **Alternatives considered**: raising an error in the middle of a drive (less safe).

## 7. Car videos at real speed (2026-12-24)

- **Decision**: a fixed rate of 25 pictures per second (`car.camera_fps`). Each picture gets a place from its time, never two in one place, at most one place early; the recorder repeats the previous picture in empty places.
- **Rationale**: worked out for the logged times of 29 real drives: no picture left out, about 8% repeats, every picture within 87 ms of its time, length within 105 ms. Tried with the real recorder on three drives of 12 to 33 s: both videos within 0.1 s of the drive, one log row per picture, no waiting in the driving loop.
- **Replay**: over four pieces of 300 pictures, the distance per second the detector measures from the new video is within 4% of the real drive; the old videos were 22% to 43% too fast. Single speed readings jump more, because repeated pictures show no movement.
- **Alternatives considered**:
  - Only writing 25 instead of 30: missing pictures would still shorten the video.
  - Placing pictures strictly by time: about 20% would be left out in most drives.
  - 30 places per second: also works, but with 24% repeats, and it is not the camera's rate.
  - Using the rate the stream reports: it cannot be trusted; recordings carried 30.
  - Videos with a time for each picture: OpenCV's writer cannot make them.
- **Known limit**: a picture's time is when the program took it from the camera source, not when the camera took it.
