# Feature Specification: Core Pipeline, Contracts, Configuration & Run Recorder

**Feature Branch**: `001-core-pipeline`
**Created**: 2026-12-13
**Updated**: 2026-12-24
**Status**: Implemented. Still open: a check of the video speed with the real camera (FR-014).
**Input**: User description: "001-core-pipeline: Shared Contracts, Configuration & Run Recorder — common interfaces for frame input and Wheel/Speed command output, external configuration with validation, video file reader, source-agnostic pipeline loop, and per-run recording of original video, overlay video, and <time, frame, wheel, speed> CSV at the original video frame rate."

## Clarifications

### Session 2026-12-13

- Q: Which clock does a time limit use? → A: The time of the source: the run stops when a picture's time reaches the limit.
- Q: What is the default time limit? → A: None, unless one is given. (In the terminal the simulator has its own limit, `sim.max_duration_s`; in the web app no source has one unless it is entered.)
- Q: How are run folders named? → A: Under a base folder (default `runs/`), named after the source, holding `raw.mp4`, `overlay.mp4`, `log.csv` and `meta.json`. Web runs add the date and time to the name. A number is added so that no run overwrites another.

### Session 2026-12-24

- Q: Should older recordings of the real car, which play too fast, be repaired too? → A: No, leave them as they are; only new recordings are fixed.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - One pipeline for every source (Priority: P1)

As a developer, I want recorded video, the simulator and the real car to run through the same loop, so that what works on one works on the others.

**Why this priority**: Everything else plugs into this loop.

**Independent Test**: Run the loop with a video file and with a made-up source, using the neutral default stages.

**Acceptance Scenarios**:

1. **Given** a recorded video, **When** it is run, **Then** every picture is read in order with times that follow the video's frame rate, and a summary is returned.
2. **Given** no perception or control stage is plugged in, **When** pictures are processed, **Then** the command is neutral (Wheel 50 %, Speed 0 %) and the picture passes through unchanged.

### User Story 2 - A complete record of every run (Priority: P1)

As a student handing in a run, I want the original video, the overlay video, the command log and a summary saved together.

**Why this priority**: The assignment requires them.

**Independent Test**: Run a video with recording on and count pictures and log rows.

**Acceptance Scenarios**:

1. **Given** a video of N pictures, **When** the run ends, **Then** `raw.mp4` and `overlay.mp4` have N pictures at the video's size and rate, and `log.csv` has N rows with header `time,frame,wheel,speed`.
2. **Given** a paced simulator run that passed over late pictures, **When** it is recorded, **Then** each passed picture is filled with a repeat of the last one and the last command, so the video plays at real speed and rows still match pictures.
3. **Given** two runs started one after the other, **Then** they get different folders.
4. **Given** saving a picture fails during a run, **Then** the run ends with an error instead of silently losing the recording.
5. **Given** a run with the real car in which pictures arrive unevenly or are missed, **When** it is recorded, **Then** `raw.mp4` and `overlay.mp4` last as long as the drive really did, and each picture appears at the moment it was taken.
6. **Given** a saved `raw.mp4` of the real car, **When** it is analyzed as a recorded video, **Then** the car seems to drive as fast as it really did.

### User Story 3 - Settings in a file, checked at the start (Priority: P2)

As a student, I want to change settings without editing code, and be told clearly when one is wrong.

**Independent Test**: Load an override file, then invalid and unknown settings.

**Acceptance Scenarios**:

1. **Given** an override file, **When** it is loaded, **Then** its values replace the defaults and the other settings stay.
2. **Given** an unknown key, an invalid value or a missing file, **When** a run starts, **Then** it is rejected with a message naming the problem, and no run folder is created.

### User Story 4 - Safe bounds and a clean stop (Priority: P1)

As the person next to the car, I want commands to stay in range and the car to be told to stop however the run ends.

**Independent Test**: Give out-of-range and non-number commands, a time limit, a stop request and a failing stage.

**Acceptance Scenarios**:

1. **Given** a command outside 0 to 100, **Then** it is limited to 0 to 100; a non-number becomes a neutral stop.
2. **Given** a time limit, a stop request, the end of the video or an error, **When** the run ends, **Then** a neutral stop is sent, the source is closed and the recording is finished and readable.

### Edge Cases

- Missing, unreadable or empty video: rejected before a run folder is created.
- A source without a valid frame rate: the configured default rate is used and noted in the summary.
- Recording off: the run works the same and writes no files.
- Writing video is slower than driving for a moment: pictures wait in a limited queue; if it is full, the loop waits.
- An error in an extra per-picture callback (for example the web view) does not stop the drive.
- The real camera delivers pictures unevenly, and pictures the program had no time for are missed: the last picture and command are repeated in their place, so the video keeps real time.
- Two camera pictures arrive almost together: both are kept. They may be shown slightly before or after their real time (SC-006).
- The camera names no picture rate, or a wrong one: the video still plays at real speed.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST define one shared picture, one shared perception result and one shared driving command (Wheel 0 to 100 %, 50 straight; Speed 0 to 100 %, no reverse; a state).
- **FR-002**: Sources, command receivers and the perception, control and overlay stages MUST be replaceable without changing the loop.
- **FR-003**: The system MUST provide neutral default stages so the loop runs on its own.
- **FR-004**: A recorded-video source MUST keep the video's size and frame rate, unpaced or in real time.
- **FR-005**: The loop MUST, for every picture: read, perceive, decide, limit, send, draw, record.
- **FR-006**: Settings MUST come from a default file plus optional overrides, and MUST all be checked before the run. Unknown keys MUST be rejected.
- **FR-007**: A recorded run MUST contain `raw.mp4` (nothing drawn on it), `overlay.mp4`, `log.csv` and `meta.json` (summary and settings); simulator runs MUST also contain `topdown.mp4`, a view from above.
- **FR-008**: `raw.mp4`, `overlay.mp4` and `log.csv` MUST have the same number of pictures and rows.
- **FR-009**: Saving the videos MUST run beside the driving loop so that it does not slow steering, and a saving error MUST be reported.
- **FR-010**: A paced simulator run MUST stay with the clock: pictures already too late are skipped, and the recording fills their places.
- **FR-011**: Runs have no time limit unless one is configured; recording can be switched off.
- **FR-012**: Every ending of a run MUST send a neutral stop, close the source and finish the recording.
- **FR-013**: One command-line entry point MUST run the program.
- **FR-014**: Recordings of the real car, autonomous and manual, MUST play at real speed: at the camera's real picture rate, with repeats in place of missing pictures. Every picture the program worked on MUST be kept. Repeats MUST also have a row in `log.csv`, so FR-008 still holds.

### Key Entities

- **Picture (Frame)**: image, number and time.
- **Perception result**: whether a road was found, confidence, and the road geometry.
- **Driving command**: Wheel, Speed, state.
- **Source / command receiver**: where pictures come from and where commands go (video, simulator, car).
- **Run record and summary**: the files of a run and its totals.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A run of `tests/data/videos/4.mp4` gives 818 pictures in both videos and 818 log rows, at the video's size and rate.
- **SC-002**: With the neutral stages, unpaced processing and recording of that video runs at least twice as fast as its frame rate.
- **SC-003**: Every command sent and logged is within 0 to 100.
- **SC-004**: Every run ended early (time limit, stop request, error) sends a neutral stop and leaves readable files.
- **SC-005**: Invalid settings and unreadable videos leave no run folder.
- **SC-006**: For car recordings of 10 s or more, with uneven and missing pictures, the length of both videos differs from the length of the drive by at most 0.2 s, and each camera picture first appears at most 0.1 s before or after its real time in the drive. No picture is left out.

## Assumptions

- The car's camera delivers about 25 pictures per second. This was measured from recordings of 2026-12-23; the camera itself may report another number.
- The times in the `log.csv` of older recordings are right, although their videos play too fast.
- Offline video runs are unpaced unless `--realtime` is given.
- Lane detection is `002-lane-perception`, driving is `003-driving-controller`, the simulator is `004-fpv-simulator`, the car is `005-car-bridge` and the web app is `006-web-app`.
