# Feature Specification: A Simulator That Visibly Simulates

**Feature Branch**: `008-closed-loop-simulator`
**Created**: 2026-12-23
**Status**: Approved 2026-12-23; speed on the Mac (SC-002) still unmeasured, replay target (SC-006) not reached
**Input**: "we need an objective simulator that doesn't depend on the video but where we can test the controller and all the parts working like in real driving"

Replaces the track and viewing parts of `004-fpv-simulator`.

## Clarifications

### Session 2026-12-23 (Jonathan)

- What is a successful lap? A lap is successful when it takes under 60 s and no wheel goes completely past a solid line.
- Which tracks? White and pink, both directions.
- New recordings on the real car? Not for now. Check against the recordings we have and mark what stays unproven.
- Manual driving of the simulator? Not needed; left out.
- 2026-12-24: only the regular car is simulated.

## Why

Testing on the real car is slow and hard to compare. Jonathan needs to see the controller and every other part work as they would on the board. What exists makes each picture from the car's position, but it shows only the car's view, so Jonathan could not tell it apart from a replayed recording.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Let the controller drive, with every part as on the real car (Priority: P1)

**Independent Test**: Run a lap on each board and direction and compare the parts and settings with a real-car run.

1. **Given** a run, **When** it goes on, **Then** the road detection and controller are the real car's, fed only with the simulated camera picture.
2. **Given** a run, **When** Jonathan watches, **Then** the camera view (detected road, Wheel, Speed) and a map from above with the car and its path are shown live, side by side.
3. **Given** the same start, **When** different commands are given, **Then** the car ends in a different place with a different view.

### User Story 2 - Choose the situation and know what is on screen (Priority: P2)

1. **Given** the start screen, **When** Jonathan chooses, **Then** the choice covers board (white, pink) and direction.
2. **Given** any view or saved video, **When** it is shown, **Then** it says whether it is the simulator, the real car or a recording.

### User Story 3 - Trust the result (Priority: P2)

1. **Given** the commands of a real recorded drive, **When** the simulator is given the same commands, **Then** its path stays close to the real one.

### Edge Cases

- Car against a wall or furniture, or far from the board.
- Computer too slow to keep real time: the screen says so; driving time is never stretched or skipped silently.

## Requirements *(mandatory)*

- **FR-001**: Every camera picture MUST be made from the simulated car's current position and direction. No recorded drive may be played back.
- **FR-002**: The car MUST move only by Wheel and Speed commands, with the delay and turning limits measured on the real car.
- **FR-003**: The controller and road detection MUST be the ones the real car runs, with the same settings, and MUST NOT be given the car's true position.
- **FR-004**: The camera view and a map from above MUST be shown live.
- **FR-005**: Boards white and pink, in both directions, MUST be selectable without editing files.
- **FR-006**: Laps, lap time and line exits MUST be counted by the lap rule in Clarifications.
- **FR-007**: The same start, seed and commands MUST give the same drive (in runs that are not paced to the clock).
- **FR-008**: Every view and file MUST name its source.
- **FR-009**: While watched, one simulated second MUST take one real second (no slow motion).

## Success Criteria *(mandatory)*

- **SC-001**: In a watched run the map and camera view update together, and full left against full right from the same start ends in clearly different places.
- **SC-002**: In real time on Jonathan's Mac, with the camera view and map on: 60 s of driving takes 59 to 61 s on the clock, at the real camera's rate (about 25 pictures per second, at least 24).
- **SC-003**: A 60 s drive works with every file under `data/` and `runs/` absent.
- **SC-004**: No setting of road detection or controller differs between a simulator run and a real-car run.
- **SC-005**: The same start, seed and commands give an identical command log and lap count.
- **SC-006**: Replaying real commands from the same start, the simulated car is within 5 cm (half the road width) after 3 s in at least 80 % of the 3 s pieces. *(Proposed target; today's value has not been measured.)* Checked on the existing recording of a regular car, which the simulated car was also fitted on, so behaviour on a new drive stays unproven.

## Assumptions

- The room pictures built from photos stay as the scenery.
- The simulator looking and struggling like the real recording is intended: same controller, and a car fitted on that recording.
- The two boards and the regular car already in the simulator are the starting point.
