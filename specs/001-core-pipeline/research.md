# Research & Technical Decisions: Core Pipeline

**Date**: 2026-12-13, updated 2026-12-24 | **Feature**: [spec.md](./spec.md)

## 1. Video files

- **Decision**: OpenCV with the `mp4v` codec, keeping the source's size and fractional frame rate (`25.04` for `data/videos/4.mp4`).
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
