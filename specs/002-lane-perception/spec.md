# Feature Specification: Real-Time Lane & Center-Line Perception

**Feature Branch**: `002-lane-perception`
**Created**: 2026-12-13
**Updated**: 2026-12-24
**Status**: Implemented. Still open: the road can be lost in tight U-turns, the measured turning is too small, curvature is 0 in bends, and a last lap can miss the app's count.
**Input**: User description: "002-lane-perception: Real-time lane and center-line detection from FPV frames (any source: recorded video, simulator, or live car), computing lateral offset, heading error, curvature, and confidence, and drawing the lane center line in yellow on the overlay video (Gate 2a part 1)."

Related: [001-core-pipeline](../001-core-pipeline/spec.md), [003-driving-controller](../003-driving-controller/spec.md), [004-fpv-simulator](../004-fpv-simulator/spec.md), [005-car-bridge](../005-car-bridge/spec.md), [006-web-app](../006-web-app/spec.md)

## Clarifications

### Session 2026-12-13

- Q: How should the command line behave with lane perception? → A: Perception and the yellow center line are on by default. An optional `--debug-overlay` flag (and config setting) adds a diagnostic text line.

### Decision 2026-12-24 (the owner)

- The lap counter is a part of lane perception, not a component of its own.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - See the road and draw it (Priority: P1)

As a student showing Gate 2a, I want every camera picture analyzed in real time and the road drawn onto the recorded video, so that I can check that the car's eyes follow the road.

**Why this priority**: It is the visible result of perception and the base for steering.

**Independent Test**: Run the pipeline on `data/videos/4.mp4` and watch `overlay.mp4`.

**Acceptance Scenarios**:

1. **Given** the recorded video `data/videos/4.mp4` and default settings, **When** the pipeline processes it, **Then** at least 90% of the driving pictures have a trusted road and the overlay shows a yellow center line with red edge lines at the original resolution.
2. **Given** pictures from a video, the simulator or the real car, **When** they reach perception, **Then** they are all handled the same way.

---

### User Story 2 - Give the controller what it needs (Priority: P1)

As the developer of the controller, I want each picture to give the road ahead in meters, how sure the reading is, and how the car is moving, so that the controller can plan the steering and speed.

**Why this priority**: This is the whole interface between perception and [003-driving-controller](../003-driving-controller/spec.md).

**Independent Test**: Feed drawn pictures of roads with known positions and check signs and sizes.

**Acceptance Scenarios**:

1. **Given** a centered car on a straight road, **When** the picture is read, **Then** the offset and heading are close to zero.
2. **Given** a road to the left (or right) of the car, **When** the picture is read, **Then** the offset is positive (or negative).
3. **Given** a 90 degree corner, **When** the picture is read, **Then** the path bends to the correct side.

---

### User Story 3 - Keep the road through corners and short losses (Priority: P2)

As a driver of the car, I want the road to be remembered when its lines leave the view for a moment, so that a corner or a bad picture does not stop the car at once.

**Why this priority**: In corners the lines often leave the camera view.

**Independent Test**: Show a corner, then blank pictures.

**Acceptance Scenarios**:

1. **Given** a road that was being read, **When** a few blank pictures follow, **Then** the road is carried along with the car's own motion and reported with lower confidence.
2. **Given** blank pictures that go on, **When** the memory limit is reached, **Then** the road is reported as lost.
3. **Given** no road was known, **When** a road appears, **Then** it is trusted only after it is found in the same place in several pictures.

---

### User Story 4 - Do not follow things that are not the road (Priority: P2)

As a student testing in a classroom, I want speckled floor tiles not to be taken for a road, and optionally to stop trusting the road when the car has left the board.

**Why this priority**: A wrong road is worse than no road.

**Independent Test**: Show speckled floors, and a road painted on a tile-like floor with the board check on.

**Acceptance Scenarios**:

1. **Given** only speckled floor, **When** it is read, **Then** no road is reported.
2. **Given** the board check is on and the floor under the road no longer looks like a board, **When** this lasts about 1 second, **Then** confidence drops; after about 1.5 seconds the road is reported as invalid.
3. **Given** default settings, **When** the car runs, **Then** the board check is off.

---

### User Story 5 - Work with other cars and settings (Priority: P2)

As a student getting a different car, I want a board road to be found even if the camera is tilted a bit differently, and the settings kept in one file.

**Why this priority**: Cameras are not mounted the same on every car.

**Independent Test**: Draw the same road as seen with different camera tilts.

**Acceptance Scenarios**:

1. **Given** a camera tilted up or down within the tested range, **When** a board road is shown, **Then** it is found.
2. **Given** an invalid or unknown perception setting, **When** the configuration is loaded, **Then** the run is rejected with a clear error.

---

### User Story 6 - Count the real car's laps (Priority: P2)

As a race operator, I want laps counted from the camera picture, because the real car has no other lap sensor.

**Why this priority**: Laps are the score.

**Independent Test**: Feed made-up pictures with a start view and a start line.

**Acceptance Scenarios**:

1. **Given** the car has left the start and later crosses the start line or sees the start view again, **When** the crossing is confirmed, **Then** exactly one lap is added.
2. **Given** the car is still at the start, or comes back much too early, **When** the start is seen, **Then** no lap is added.

---

### User Story 7 - Diagnostic overlay (Priority: P3)

As a developer, I want an optional text line on the video with the state, confidence, offset and curvature, so that I can see why a picture succeeded or failed.

**Why this priority**: Helps tuning; not needed for driving.

**Independent Test**: Render with the option on and off.

**Acceptance Scenarios**:

1. **Given** the option is on, **When** a picture is drawn, **Then** the text line is added.
2. **Given** the option is off (default), **When** a picture is drawn, **Then** the text line is not there.

---

### Edge Cases

- **Road lost**: nothing is drawn for the road, and the controller gets an invalid result.
- **Corner lines out of view**: the road is carried along with the car's motion.
- **Bends that are not a straight or a 90 degree corner** (such as an S-bend): the known road is continued as a chain of short arcs.
- **Two kinds of road** (home-made mat and course track): the one that shows a clear road first is used; after being lost for 3 seconds the others are tried again.
- **Left and right corners that look alike**: the reading where the car points along the road, on the side of the last corner, is preferred.
- **Different video resolutions**: drawing is always at the original resolution.
- **Tight U-turns** (known problem): when little more than the outer line is in view, the road can be lost. In simulation (measured 2026-12-24) this happened on the pink board with the default seed after about 10 s, and with other simulated cars also on other boards.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Perception MUST plug into the pipeline of [001-core-pipeline](../001-core-pipeline/spec.md) and work the same for videos, the simulator and the real car.
- **FR-002**: Perception MUST find the road as three parallel dark lines on a lighter floor (solid edge, dashed center, solid edge) by fitting the whole road shape at once.
- **FR-003**: Each picture MUST give: whether the road is valid, a confidence from 0 to 1, the center line in pixels, offset, heading, curvature, the road ahead in meters and the road width. It SHOULD also give the car's speed, turning and the side of the next corner when known. Positive offset, heading, curvature and turning mean left.
- **FR-004**: Perception MUST handle straights, 90 degree corners and other bends.
- **FR-005**: Perception MUST remember the road for a limited distance and time when its lines are out of view, then report it lost. A new road MUST be seen in several pictures before it is trusted.
- **FR-006**: The reported center line MUST be steadied from one picture to the next, without dragging it toward an old road that is clearly somewhere else.
- **FR-007**: The overlay MUST draw the center line in yellow and both edge lines in red on a copy of the picture, and label the picture with its source (simulator, real car or recording).
- **FR-008**: The overlay MUST offer an optional diagnostic text line (off by default, set by configuration or `--debug-overlay`).
- **FR-009**: All perception settings MUST come from the configuration file and be checked before a run starts.
- **FR-010**: The command line MUST run perception and the overlay by default.
- **FR-011**: Perception with drawing and recording MUST run at 30 frames per second or more on the test video.
- **FR-012**: An optional check, off by default, MUST lower confidence and then drop the road when the floor no longer looks like a board.
- **FR-013**: By default, a board road MUST also be looked for as a camera with a somewhat different tilt sees it.
- **FR-014**: Real-car laps MUST be counted from the camera picture, using a start line or finish strip when the track has one, and the view from the start otherwise. One crossing counts once.

### Key Entities

- **Perception result**: what one picture says about the road (see FR-003).
- **Road shape**: straight, left or right 90 degree corner, or a bend, placed on the floor in front of the car.
- **Perception settings**: road width in meters, line sensitivity, diagnostic text, board check, camera tilt search.
- **Lap record**: number of laps, the picture number of each lap and what confirmed it.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On the driving part of `4.mp4` (first 675 of 818 pictures), at least 90% of pictures are valid with confidence 0.4 or more.
- **SC-002**: On the same part, the center line is steady: median step at most 8 pixels and mean change of step at most 10 pixels.
- **SC-003**: On drawn roads, offset and curvature have the correct sign, and a centered straight road reads an offset under 2 cm.
- **SC-004**: Ten different speckled floors give no road.
- **SC-005**: The whole pipeline on `4.mp4` runs at 30 frames per second or more. Perception alone takes about 12 ms per picture (measured on the owner's Mac in Docker with `4.mp4`).
- **SC-006**: A board road is found at camera tilts that put the horizon at 0.468 to 0.555 of the picture height.

## Assumptions

- **Scope**: Steering and speed, and the `Wheel`/`Speed` box, belong to [003-driving-controller](../003-driving-controller/spec.md).
- **Camera**: The floor model is fitted to the real car's camera.
- **Track**: The road widths and corner sizes of the home-made mat and the course track are built in, and only dark lines on a lighter floor are supported. A race track that differs is not proven; this departs from the project rule against built-in track geometry.
- **Lap counting**: It has only been tested on made-up pictures; there is no automated test on a real lap. Laps are counted only in runs from the web app.
