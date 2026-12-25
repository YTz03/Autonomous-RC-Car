# Feature Specification: FPV Car and Track Simulator (Gate 2b)

**Feature Branch**: `004-fpv-simulator`
**Created**: 2026-12-13
**Updated**: 2026-12-25
**Status**: Implemented. Open: replay target (SC-006), full lap on the pink board (SC-007), real-time check over a whole 60 s (SC-002), other seeds, comparison with a new real drive.
**Input**: User description: "004-fpv-simulator: Realistic low-mounted FPV car and track simulator closely matching physical video and mini RC car behavior, driven in closed loop by 002-lane-perception and 003-driving-controller across multiple changeable tracks with lap/lane-exit telemetry (Gate 2b)." Later: "we need an objective simulator that doesn't depend on the video but where we can test the controller and all the parts working like in real driving"

## Clarifications

### Session 2026-12-13

- Q: Should camera and lighting effects (blur, noise, brightness, camera shake) be on by default? → A: Yes, mild realism is on by default and can be switched off in the configuration.

### Session 2026-12-23 (the owner)

- Q: What is a successful lap? → A: A lap is successful when it takes under 60 s and no wheel goes completely past a solid line.
- Q: Which tracks? → A: The white and pink boards, both directions.
- Q: New recordings on the real car? → A: Not for now. Check against the recordings we have and mark what stays unproven.
- Q: Manual driving of the simulator? → A: Not needed; left out.

### Session 2026-12-24 (the owner)

- Only a regular car is simulated.

## Why

Testing on the real car is slow and hard to compare. The simulator lets us see the controller and every other part work as they would on the board, and it shows the drive both through the camera and from above, so it cannot be mistaken for a replayed recording.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Let the controller drive, with every part as on the real car (Priority: P1)

As a student showing Gate 2b, I want the same road detection (`002-lane-perception`) and controller (`003-driving-controller`) as on the real car to drive the simulated car on its own.

**Independent Test**: Run a simulator drive on each track and compare the parts and settings with a real-car run.

**Acceptance Scenarios**:

1. **Given** a simulator run, **When** it goes on, **Then** the road detection and controller are the real car's, fed only with the simulated camera picture.
2. **Given** recording is on, **When** the run ends, **Then** the camera video, the video with the drawn road and `Wheel`/`Speed` box, the video from above, the command log and the run information are saved.
3. **Given** no recordings and no earlier runs on the computer, **When** a simulator drive is started, **Then** it works.

---

### User Story 2 - A car that behaves like the real one (Priority: P1)

As a developer, I want the simulated car to take the same steering and throttle bytes as the real car, with its delay and turning limits, so that what works here has a fair chance on the board.

**Independent Test**: Send fixed commands and check left, right, straight, standing still, delay and the replay of a real drive.

**Acceptance Scenarios**:

1. **Given** `Speed` 0, **When** time passes, **Then** the car does not move.
2. **Given** the same start, **When** it is driven with `Wheel` below 50 or above 50, **Then** it turns left or right and ends in a different place with a different view.
3. **Given** a command, **When** it is sent, **Then** the car reacts only after the delay measured on the real car.

---

### User Story 3 - The view of the real camera on the real boards (Priority: P1)

As a student, I want the simulator to show what the car's low camera sees on our two boards in their room, so that road detection meets the same kind of picture.

**Independent Test**: Place the car at the start of each track and check that the detector finds the road.

**Acceptance Scenarios**:

1. **Given** any of the four tracks, **When** the car is at the start, **Then** the detector finds the road and places it close to its centre.
2. **Given** realism is on, **When** two different seeds are used, **Then** the car and camera differ a little, as two real runs would.

---

### User Story 4 - Choose the situation and know what is on screen (Priority: P2)

As a person watching, I want to choose the board and direction and always see that this is the simulator.

**Independent Test**: Start each track from the web app and the command line and look at the screen and saved files.

**Acceptance Scenarios**:

1. **Given** the start screen or the command line, **When** a track is chosen, **Then** white or pink, in either direction, starts without editing files.
2. **Given** a watched run, **When** it goes on, **Then** the camera view and a map from above with the car and its path are shown live, side by side.
3. **Given** any view or saved run, **When** it is shown, **Then** it says whether it comes from the simulator, the real car or a recording.

---

### User Story 5 - Trust the result (Priority: P2)

As a developer, I want laps, lap times and line exits counted by a fixed rule, runs that can be repeated, and a check against a real drive.

**Independent Test**: Put the car beside a line, repeat a seeded run, and replay the commands of a recorded drive.

**Acceptance Scenarios**:

1. **Given** a wheel only partly over a solid line, **When** the run is scored, **Then** no exit is counted; **Given** a whole wheel past it, **Then** one exit is counted.
2. **Given** the same start, seed and commands in a run that is not paced to the clock, **When** it is repeated, **Then** the drive is the same.
3. **Given** the commands of a real drive, **When** the simulator is given the same commands, **Then** its path stays close to the real one.

### Edge Cases

- **Car against a wall or furniture**: it stops there and does not pass through.
- **Car off the board**: the run goes on and ends at the time limit without crashing.
- **Computer too slow for real time**: late camera pictures are skipped, as with a real camera. The car keeps driving in real time and the screen shows how many were skipped. Skipped pictures repeat the last one in the saved videos.
- **First moments of a run**: until a command has had time to act, the car stands still.
- **Invalid setting or unknown track**: rejected with a clear message before a run is started.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Every camera picture MUST be made from the simulated car's current position and direction. No recorded drive may be played back.
- **FR-002**: The car MUST move only by the `Wheel` and `Speed` commands, turned into the same bytes the real car receives, with the delay and turning limits measured on the real car. It MUST NOT reverse in autonomous driving.
- **FR-003**: The road detection and controller MUST be the ones the real car runs, with the same settings, and MUST NOT be given the car's true position.
- **FR-004**: The simulated car MUST get no steering trim (`car.steer_trim` corrects the real car only).
- **FR-005**: The simulator MUST show the white and pink boards in their room, in both directions, as `white`, `white_reverse`, `pink` and `pink_reverse`.
- **FR-006**: Track, seed and realism MUST be settable without editing code; the track MUST be selectable from the web app and the command line.
- **FR-007**: Realism (small differences in the car and camera, noise and video-link damage) MUST be on by default and switchable off.
- **FR-008**: The camera view and a map from above MUST be shown live in the web app.
- **FR-009**: Laps, lap times, successful laps and line exits MUST be counted by the lap rule in Clarifications.
- **FR-010**: The same start, seed and commands MUST give the same drive in runs that are not paced to the clock.
- **FR-011**: While watched, one simulated second MUST take one real second; late pictures are skipped and counted, never stretched silently.
- **FR-012**: Every view and saved run MUST name its source. The raw camera video stays unmarked, because road detection reads that picture; its folder name and run information name the source.
- **FR-013**: A recorded simulator run MUST save the camera video, overlay video, video from above, command log and run information with the race results.
- **FR-014**: Invalid simulator settings MUST be rejected before a run folder is created.
- **FR-015** (later; tried on 2026-12-25 and left out for now, see [007 research, section 3](../007-training-benchmark/research.md)): A fast mode MUST let the car drive without making any picture, map or video and without waiting for the clock. The controller is then given the road ahead from the track itself instead of from the camera (an exception to FR-003), only as far as the camera would see it and with errors like those of the road detection. The car MUST move exactly as in normal mode. Fast mode MUST only be used for training, and MUST be named as such in its results.

### Key Entities

- **Simulator settings**: track, picture size, realism, camera tilt spread, seed, time limit, road width scale.
- **Track**: top view of the floor, walls and furniture, and the centre, outer and inner lines of the road.
- **Vehicle state**: position, direction, speed, turning and the commands still waiting to act.
- **Race telemetry**: laps, lap times, successful laps, exits, distance from the centre, distance driven and time.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In a watched run the map and camera view update together, and full left against full right from the same start ends in clearly different places. *Met.*
- **SC-002**: On the owner's Mac, with camera view and map on, 60 s of driving takes 59 to 61 s on the clock, at the real camera's rate (at least 24 pictures per second). *Partly shown*: on 2026-12-24 (web app in Docker, recording on) a 51 s drive ran at 24.9 pictures per second on average and no picture had been skipped when checked at 35 s. The clock time of a whole 60 s was not measured.
- **SC-003**: A simulator drive works with no files under `data/` or `runs/`. *Met* (checked with a short drive).
- **SC-004**: No setting of road detection or controller differs between a simulator run and a real-car run. *Met.*
- **SC-005**: The same start, seed and commands give an identical command log. *Met.*
- **SC-006**: Replaying real commands from the same start, the simulated car is within 5 cm (half the road width) after 3 s in at least 80 % of the 3 s pieces. *Not met*: 74 % of 70 pieces on recording 092756; the test fails below 70 %. The car was fitted on this same recording, so a new drive stays unproven.
- **SC-007**: With the default seed, the car drives a full lap on every track in under 60 s without an exit. *Partly met* (measured 2026-12-25, seeds 1, 2, 3, 7 and 42, at most 45 s):

| Track | Finished laps | Without leaving the road | Lap time |
|---|---|---|---|
| `white` | 5 | 5 | 25.4 to 28.4 s |
| `white_reverse` | 5 | 4 | 23.4 to 29.6 s |
| `pink` | 3 | 2 | 31.1 to 34.0 s |
| `pink_reverse` | 5 | 5 | 25.0 to 28.8 s |

On `pink` the simulated car swings wide in the right-hand U-turn and can leave the board, although the detector still has the road on the correct side there. This is a limit of how tightly the car turns. With the default seed the `pink` lap fails.

## Assumptions

- The room pictures are built from photos and stay as the scenery.
- The simulator looking and struggling like the real recordings is intended: same controller, and a car and camera fitted on recordings of 2026-12-23.
- Lengths are scaled with `sim.lane_width_m`, so they are in the same units as the detector reports.
