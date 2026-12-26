# Feature Specification: Real-Time Lane & Center-Line Perception

**Feature Branch**: `002-lane-perception`
**Created**: 2026-12-13
**Updated**: 2026-12-25
**Status**: Built, including following the dashes. Waiting for the owner's drive on the real car (T038). Still open: in simulation the car swings wide in the pink board's right-hand U-turn, and a last lap can miss the app's count.
**Input**: User description: "002-lane-perception: Real-time lane and center-line detection from FPV frames (any source: recorded video, simulator, or live car), computing lateral offset, heading error, curvature, and confidence, and drawing the lane center line in yellow on the overlay video (Gate 2a part 1)."

Related: [001-core-pipeline](../001-core-pipeline/spec.md), [003-driving-controller](../003-driving-controller/spec.md), [004-fpv-simulator](../004-fpv-simulator/spec.md), [005-car-bridge](../005-car-bridge/spec.md), [006-web-app](../006-web-app/spec.md)

## Clarifications

### Session 2026-12-13

- Q: How should the command line behave with lane perception? → A: Perception and the yellow center line are on by default. An optional `--debug-overlay` flag (and config setting) adds a diagnostic text line.

### Session 2026-12-24

- Q: On which tracks must following the dashes work? → A: It must work well on the white and the pink boards. Other colors are wanted too, if that is not too complicated.
- Q: What is the main job of the detector? → A: Find the dashed middle line.

- Q: What about the outer lines? → A: The detector also reports them whenever it can see them, but the dashed middle comes first. The car must stay between the outer lines.
- Q: Who decides how to take a corner? → A: Only the driving controller. The detector says where the middle and the outer lines are, and never moves the middle to suit a way of driving.
- Q: Does the optional board check stay? → A: No. It is replaced by a rule that is always on: painted lines only count when the floor beside them looks like the board (FR-012).

### Decision 2026-12-24 (the owner)

- The lap counter is a part of lane perception, not a component of its own.
- The dashed line is the middle of the road and leads the detection. Reason: in two real drives on 2026-12-24 the car left the board in its first bend, because the three lines were expected side by side. On that board the outer line makes an almost square corner while the dashes and the inner line are round. The drawn road then left the dashes, although they were clearly in view.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - See the road and draw it (Priority: P1)

As a student showing Gate 2a, I want every camera picture analyzed in real time and the road drawn onto the recorded video, so that I can check that the car's eyes follow the road.

**Why this priority**: It is the visible result of perception and the base for steering.

**Independent Test**: Run the pipeline on `tests/data/videos/4.mp4` and watch `overlay.mp4`.

**Acceptance Scenarios**:

1. **Given** the recorded video `tests/data/videos/4.mp4` and default settings, **When** the pipeline processes it, **Then** at least 90% of the driving pictures have a trusted road and the overlay shows a yellow center line with red edge lines at the original resolution.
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
4. **Given** a bend in which the outer line runs much farther from the dashes than on the straight, **When** the dashes are in view, **Then** the middle of the road stays on the dashes.
5. **Given** only the dashes and one solid line in view, **When** the picture is read, **Then** the dashes are taken as the middle and the solid line as the edge on its true side.

---

### User Story 3 - Keep the road through corners and short losses (Priority: P2)

As a driver of the car, I want the road to be remembered when its lines leave the view for a moment, so that a corner or a bad picture does not stop the car at once.

**Why this priority**: In corners the lines often leave the camera view.

**Independent Test**: Show a corner, then blank pictures.

**Acceptance Scenarios**:

1. **Given** a road that was being read, **When** a few blank pictures follow, **Then** the road is carried along with the car's own motion and reported with lower confidence.
2. **Given** blank pictures that go on, **When** the memory limit is reached, **Then** the road is reported as lost.
3. **Given** no road was known, **When** a road appears, **Then** it is trusted only after it is found in the same place in several pictures.
4. **Given** a road that is being followed, **When** the next pictures arrive, **Then** the middle does not jump to the other side of the dashes or of an edge line.
5. **Given** a remembered road, **When** the lines in view clearly show the road somewhere else, **Then** the lines in view win.

---

### User Story 4 - Do not follow things that are not the road (Priority: P2)

As a student testing in a classroom, I want speckled floor tiles not to be taken for a road, and the road no longer to be trusted when the car has left the board.

**Why this priority**: A wrong road is worse than no road.

**Independent Test**: Show speckled floors, and marks on the edge of the board and on the floor beside it.

**Acceptance Scenarios**:

1. **Given** only speckled floor, **When** it is read, **Then** no road is reported.
2. **Given** the car has left the board, **When** marks, seams or the edge of the board are in view, **Then** they are not taken for the road, and within 1 second the road is lost or below the stopping level.
3. **Given** a white, pink or other colored board, **When** the car starts on it, **Then** its color is learned from the picture, without a setting.
4. **Given** blank paper, bare floor or a wall in view, **When** no painted line supports the road, **Then** no road is reported as seen there, and confidence drops so that the car slows down and then stops.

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
- **Lines that do not run side by side** (such as a square outer corner around round dashes): the dashes give the middle; each edge line may be at its own distance.
- **Dashes out of view**: the middle is taken from the solid lines in view and the last known distance to them, then from memory.
- **Bends of any shape** (such as an S-bend): the middle follows the dashes; past the last dash in view it goes on with the same curve.
- **Another road beside the first** (the far side of the track): it is not taken, because a solid line lies between them.
- **The car leaves the board**: the edge of the board and floor seams are not taken for lines, and the road is not remembered for more than 1 second.
- **Different video resolutions**: drawing is always at the original resolution.
- **Tight U-turns** (known limit): in simulation the car swings wide in the right-hand U-turn of the pink board and can leave the board there. The road is then let go and the car stops ([research.md](./research.md), section 15).

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Perception MUST plug into the pipeline of [001-core-pipeline](../001-core-pipeline/spec.md) and work the same for videos, the simulator and the real car.
- **FR-002**: Perception MUST find the road from its painted lines: first of all the dashed middle line, and then the solid edge line on each side. The lines need not run side by side, and the road width need not be known in advance.
- **FR-003**: Each picture MUST give: whether the road is valid, a confidence from 0 to 1, the center line in pixels, offset, heading, curvature, the road ahead in meters and the road width. It SHOULD also give the car's speed, turning and the side of the next corner when known. Positive offset, heading, curvature and turning mean left.
- **FR-004**: Perception MUST handle straights, 90 degree corners and other bends.
- **FR-005**: Perception MUST remember the road for a limited distance and time when its lines are out of view, then report it lost. This MUST be at most 1 second once the floor in front of the car no longer looks like the board. A new road MUST be seen in several pictures before it is trusted.
- **FR-006**: The reported center line MUST be steadied from one picture to the next, without dragging it toward an old road that is clearly somewhere else.
- **FR-007**: The overlay MUST draw the center line in yellow and the edge lines in red on a copy of the picture, draw a remembered center line dashed (still yellow), and label the picture with its source (simulator, real car or recording).
- **FR-008**: The overlay MUST offer an optional diagnostic text line (off by default, set by configuration or `--debug-overlay`).
- **FR-009**: All perception settings MUST come from the configuration file and be checked before a run starts. Limits that nobody should need to change for another track or car are not settings; they are named values at the top of the file that uses them.
- **FR-010**: The command line MUST run perception and the overlay by default.
- **FR-011**: Perception with drawing and recording MUST run at 30 frames per second or more on the test video.
- **FR-012**: Marks MUST only count as dashes when the floor looks the same on both sides of them and like the board the car is on. This MUST always be on, and the board's color MUST be learned from the picture, not built in.
- **FR-013**: By default, a board road MUST also be found when the camera has a somewhat different tilt.
- **FR-014**: Real-car laps MUST be counted from the camera picture, using a start line or finish strip when the track has one, and the view from the start otherwise. One crossing counts once.
- **FR-015**: While dashes are in view, the middle of the road MUST follow them. The edge lines MUST only support or replace the dashes, never pull the middle away from them. The edge lines in view MUST be reported too, so that the controller can keep the car between them. The road width MUST be a narrow, safe one until an edge line has been seen, and the last known one while none is in view.
- **FR-016**: Perception MUST tell a dashed line from a solid one, and MUST NOT take dashes for an edge line or an edge line for the dashes.
- **FR-017**: From one picture to the next, the road MUST NOT move farther than the car's own motion explains, and MUST NOT change to the other side of a line. A new place MUST be found like a new road (FR-005).
- **FR-018**: Confidence MUST show how much of the reported road has painted lines under it. A road without paint under it, or against the lines in view, MUST fall below the level at which the controller stops, unless it is remembered as in FR-005.
- **FR-019**: This MUST work on the white and the pink boards (dark lines on a lighter board). It SHOULD also work on other colors, including light dashes on a dark floor, as long as the dashes stand out from the floor. This is left out if it makes the white or pink boards worse or needs a second detector.

### Key Entities

- **Perception result**: what one picture says about the road (see FR-003).
- **Dash and solid line**: the two kinds of painted marks, placed on the floor in front of the car.
- **Middle of the road**: the line through the linked dashes, seen or remembered.
- **Perception settings**: road width in meters, line sensitivity, diagnostic text.
- **Lap record**: number of laps, the picture number of each lap and what confirmed it.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On the driving part of `4.mp4` (first 675 of 818 pictures), at least 90% of pictures are valid with confidence 0.4 or more.
- **SC-002**: On the same part, the center line is steady: median step at most 8 pixels and mean change of step at most 10 pixels.
- **SC-003**: On drawn roads, offset and curvature have the correct sign, and a centered straight road reads an offset under 2 cm.
- **SC-004**: Ten different speckled floors give no road.
- **SC-005**: The whole pipeline on `4.mp4` runs at 30 frames per second or more. Perception alone takes about 12 ms per picture (measured on the owner's Mac in Docker with `4.mp4`).
- **SC-006**: A board road is found at camera tilts that put the horizon at 0.468 to 0.555 of the picture height.
- **SC-007**: In hand-marked pictures of the two real drives of 2026-12-24 and of older recordings of the white and pink boards, the reported middle is on the dashes in at least 95% of the pictures with three or more dashes in view. "On the dashes" means within a quarter of the distance from the dashes to the nearer edge line.
- **SC-008**: In these recordings, including one of the white class board with its start line and one of the pink board, the middle never changes to the other side of the dashes or of an edge line.
- **SC-009**: Once the car has left the board in the first real drive of 2026-12-24 (the recording of the second one ends before that), the road is reported as lost, or below the stopping level, within 1 second.
- **SC-010**: The simulated laps that succeed today still succeed, and SC-001 to SC-006 still hold.
- **SC-011**: SC-007 is met on the white boards and on the pink boards separately. The result on the dark printed mat (recorded on 2026-12-23) is measured and reported, but is not a condition.

## Assumptions

- **Scope**: Steering and speed, and the `Wheel`/`Speed` box, belong to [003-driving-controller](../003-driving-controller/spec.md).
- **Camera**: The floor model is fitted to the real car's camera.
- **Proof on the car**: Recordings prove the lines, not the driving. The detector that follows the dashes has not been driven on the real car yet; new drives are needed to prove that it stays on the road.
- **Track**: No road width or corner radius is built in; only broad limits for the size and spacing of dashes are. A track without dashes is not supported. A race track that differs from the boards is not proven.
- **Lap counting**: It has only been tested on made-up pictures; there is no automated test on a real lap. Laps are counted only in runs from the web app.
