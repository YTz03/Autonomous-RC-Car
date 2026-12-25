# Feature Specification: Driving Controller (planned line, planned speed, any car)

**Feature Branch**: `003-driving-controller`
**Created**: 2026-12-13
**Updated**: 2026-12-24
**Status**: Implemented; still open: drives on the real car, a second car, the lap on the `pink` board
**Input**: User description: "003-driving-controller: Real-time steering (Wheel: 0-100%, 50% straight) and forward speed (Speed: 0-100%, no reverse) control from lane perception cues, curve slowdown, lost-lane fail-safe stop, anti-chatter smoothing, and Gate 2a Wheel/Speed overlay rendering." Later: "upgrade the controller from fresh, if needed rebuild it … so it will do the best turn and will drive as fast as possible but hard keep in the track; if needed we prefer the safe in lines instead of speed … make the car turn the other way to get into better position for the turn, or slow down before the turn … make it robust." and "don't get fixed on our damaged car but keep it optimal for most same cars … when we will use a friend's car or have a new one the controller will be optimal for all."

## Clarifications

### Session 2026-12-13

- Q: Which way does Wheel % count? → A: `0 %` is full left, `50 %` straight, `100 %` full right.
- Q: What happens when the lane is uncertain or lost? → A: Slow down while confidence is low (`CAUTION`); stop at once when the road is invalid (`FAILSAFE_STOP`). The lane detection already waits a little before it reports the road as lost.
- Q: What does the overlay video show by default? → A: A small corner box with `Wheel: XX%` and `Speed: YY%`. More only with `--debug-overlay`.

### Session 2026-12-22

- Q: What wins when speed and staying inside the lines disagree? → A: Staying inside the lines.
- Q: Which car is it made for? → A: A regular car of this model. A particular car's weak side or drift is learned while driving and never built in.
- Q: Which directions? → A: Both directions of the track.
- Q: May the car reverse? → A: No, the assignment does not allow it.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Stay inside the lines through tight turns (Priority: P1)

As the driver, I want the car to choose a line that keeps all four wheels between the solid lines, moving to the outside before a tight turn when that helps.

**Why this priority**: Staying on the road matters more than lap time.

**Independent Test**: Drive a closed track in simulation in both directions and measure the distance of every wheel to the lines.

**Acceptance Scenarios**:

1. **Given** a straight followed by a tight corner, **When** the car approaches, **Then** it first moves away from the corner and then turns in.
2. **Given** a regular car and a road with room to spare, **When** it drives laps in either direction, **Then** no wheel crosses a solid line.
3. **Given** the car points across the road, **When** it plans, **Then** it never plans to drive back the way it came.

### User Story 2 - Slow down before the turn, fast on the straight (Priority: P1)

As the driver, I want the car to brake before a corner and speed up again on the straight, whatever the battery and floor do.

**Why this priority**: This is how the car gets good lap times without leaving the road.

**Independent Test**: Compare the planned speed far from and close to a corner, and drive cars that are faster and slower than the model.

**Acceptance Scenarios**:

1. **Given** a corner ahead, **When** the car gets near, **Then** it slows down before the corner, not in it.
2. **Given** a fresh or an empty battery, **When** the car drives, **Then** the throttle adapts so that the speed is close to the planned one.
3. **Given** the camera measures far too little speed, **When** the car drives, **Then** it does not answer with much more throttle.

### User Story 3 - Work on any car of this model (Priority: P1)

As a student who may use a friend's car or a new one, I want the same settings to work on it.

**Why this priority**: Nothing about one particular car may be built in.

**Independent Test**: Give the learning part a regular car, one with a weak left side and one with a weak right side.

**Acceptance Scenarios**:

1. **Given** a regular car, **When** it drives, **Then** its full steering stays available on both sides.
2. **Given** a car with one weak side, on either side, **When** it has driven turns to that side, **Then** later turns are planned with what the car can really do.

### User Story 4 - Stay safe when the road is not seen well (Priority: P1)

As the person next to the car, I want it to stop when it cannot see where to go.

**Why this priority**: Safe stopping is a project principle (Constitution IV).

**Independent Test**: Feed good pictures, then uncertain, invalid, path-less and non-number ones, then good ones again.

**Acceptance Scenarios**:

1. **Given** the road is invalid, has no usable path, confidence is too low or a value is not a number, **Then** the car stops at once with straight wheels (`FAILSAFE_STOP`, Wheel 50 %, Speed 0 %).
2. **Given** the road is uncertain, for example only remembered, **Then** the car crawls (`CAUTION`).
3. **Given** the road comes back, **Then** the car starts again smoothly from zero speed.

### User Story 5 - See Wheel and Speed on the video (Priority: P1)

As a student submitting Gate 2a, I want the overlay video to show `Wheel: XX%` and `Speed: YY%` next to the yellow centre line, by default.

**Why this priority**: This is the completion gate of Assignment Milestone Gate 2a.

**Independent Test**: Run the program on `data/videos/4.mp4` and compare `overlay.mp4` with `log.csv`.

**Acceptance Scenarios**:

1. **Given** the recorded video and default settings, **When** the run ends, **Then** every picture of `overlay.mp4` shows the corner box, and `raw.mp4` is not drawn on.
2. **Given** a finished run, **When** `log.csv` is read, **Then** it holds the same Wheel and Speed the controller gave for each picture.

### User Story 6 - Settings outside the code (Priority: P2)

As a student, I want to limit top speed and change the safety thresholds in a configuration file, and be told at once when a value is wrong.

**Independent Test**: Load an override file, then invalid values.

**Acceptance Scenarios**:

1. **Given** an override of a `control:` setting, **When** a run starts, **Then** the controller uses it and `meta.json` records it.
2. **Given** an invalid or unknown setting, **When** the run starts, **Then** it is rejected with a clear message before any run folder is created.

### Edge Cases

- The turn is tighter than the car can drive: it takes the line that crosses the lines least, at corner speed.
- The perception gives no road path, or fewer than 4 points of it: the car stops as when the road is lost.
- The very first picture is invalid: the car stays stopped.
- Picture times that repeat, go backwards, jump far ahead or are not numbers: the controller keeps working and stays within 0 to 100.
- The first turns to a weak side are planned for a regular car, because nothing is known about the car yet.
- The car has not yet measured its speed: it estimates the speed from its own commands.
- The camera sees almost no motion (plain paper): this is not taken for a weak side or a slow car.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The controller MUST follow the shared control stage contract of `001-core-pipeline`, so it works the same on recorded video, the simulator and the real car.
- **FR-002**: It MUST give Wheel in 0 to 100 % (0 full left, 50 straight, 100 full right) and Speed in 0 to 100 %. It MUST never command reverse.
- **FR-003**: It MUST choose steering by comparing possible paths over the road ahead by how far all four wheels stay inside the lines.
- **FR-004**: It MUST allow for the delay from picture to steering, by planning from where the car will be.
- **FR-005**: It MUST limit speed by the tightness and the free room of the whole planned line, including the distance needed to slow down.
- **FR-006**: It MUST start every run from a regular car and learn weak sides, drift and speed while driving. Nothing learned is kept between runs.
- **FR-007**: It MUST treat left and right the same way and MUST NOT contain any track.
- **FR-008**: It MUST stop at once with straight wheels when the road is invalid, the path is missing or too short, a number is not finite or confidence is below the stop limit. It MUST crawl when confidence is below the caution limit.
- **FR-009**: It MUST limit how fast steering and throttle change.
- **FR-010**: It MUST offer a reset that forgets the last command and everything learned. A safe stop MUST NOT forget what was learned.
- **FR-011**: One update MUST take less than one camera frame (40 ms).
- **FR-012**: The overlay video MUST show Wheel and Speed in a corner box by default, without changing the original picture.
- **FR-013**: The driver's settings MUST come from external configuration and be checked before a run starts.

### Key Entities

- **Road ahead**: what the lane detection reports: the path of the road centre, the road width, confidence and, when known, speed and turning of the car.
- **Driving command**: Wheel %, Speed % and a state: `DRIVING`, `CAUTION` or `FAILSAFE_STOP`.
- **Car model**: what the planner knows about the car: how far it turns, its delays and its speed for each throttle.
- **Plan**: the chosen line ahead and how much room each part of it leaves.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A simulated regular car drives more than 1.5 laps of a closed test track in each direction with all wheels inside the lines.
- **SC-002**: A car with one side turning 20 % less still completes a lap of that track.
- **SC-003**: In the simulator, a lap with the real lane detection is completed on `white`, `white_reverse` and `pink_reverse` with at most one lane exit. On `pink` this is not yet met with the default seed: the car swings wide in the right-hand U-turn.
- **SC-004**: On bad input the output is always Wheel 50 %, Speed 0 %; no output is ever outside 0 to 100.
- **SC-005**: On `data/videos/4.mp4` steering is smooth, speed varies along the video, and lane detection, control, overlay and recording together run at 30 pictures per second or more in the project container.
- **SC-006**: One controller update takes less than 40 ms (measured: about 4 ms, see [research.md](./research.md#6-results)).

## Assumptions

- The turning of a regular car is taken from the good (right) side of the one car that was measured. No second car has been measured.
- `car.steer_trim` is set about right for the car in use: drift learning is limited.
- Turning commands into the car's network packets belongs to `005-car-bridge`; the simulator is `004-fpv-simulator`.
