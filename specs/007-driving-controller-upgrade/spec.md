# Feature Specification: Driving Controller Upgrade (planned line, planned speed, any car)

**Feature Branch**: `007-driving-controller-upgrade`
**Created**: 2026-12-22
**Status**: Implemented, waiting for a drive on the real car
**Input**: User description: "upgrade the controller from fresh, if needed rebuild it … so it will do the best turn and will drive as fast as possible but hard keep in the track; if needed we prefer the safe in lines instead of speed … make the car turn the other way to get into better position for the turn, or slow down before the turn … make it robust." and "don't get fixed on our damaged car but keep it optimal for most same cars … when we will use a friend's car or have a new one the controller will be optimal for all."

Replaces the steering and speed law of `003-driving-controller`. The contracts of `003` (Wheel %, Speed %, fail-safe stop) stay as they are.

## Clarifications

### Session 2026-12-22

- Q: What wins when speed and staying inside the lines disagree? → A: Staying inside the lines.
- Q: Which car is it made for? → A: A healthy car of this model. A particular car's weak side or trim is learned while driving and never built in.
- Q: Which directions? → A: Both directions of the track.
- Q: May the car reverse? → A: No, the assignment does not allow it.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Stay inside the lines through tight turns (Priority: P1)

As a driver of the race car, I want the car to choose a line that keeps all four wheels between the solid lines, moving to the outside before a tight turn when that helps.

**Independent Test**: Drive a closed track in simulation in both directions and measure the distance of every wheel to the lines.

**Acceptance Scenarios**:

1. **Given** a straight followed by a tight corner, **When** the car approaches, **Then** it first moves away from the corner and then turns in.
2. **Given** a healthy car and a road with room to spare, **When** it drives laps in either direction, **Then** no wheel crosses a solid line.
3. **Given** the car faces sideways to the road, **When** it plans, **Then** it never plans to drive back the way it came.

### User Story 2 - Slow down before the turn, fast on the straight (Priority: P1)

**Independent Test**: Compare the planned speed far from and close to a corner, for cars that are faster and slower than the model.

**Acceptance Scenarios**:

1. **Given** a corner ahead, **When** the car gets near, **Then** it slows down before the corner, not in it.
2. **Given** a fresh or an empty battery, **When** the car drives, **Then** the throttle adapts so that the speed is as planned.
3. **Given** the camera measures far too little speed, **When** the car drives, **Then** it does not answer with much more throttle.

### User Story 3 - Work on any car of this model (Priority: P1)

**Independent Test**: Run the same settings with a healthy car, one with a weak left side and one with a weak right side.

**Acceptance Scenarios**:

1. **Given** a healthy car, **When** it drives, **Then** its full steering is used on both sides.
2. **Given** a car with one weak side, on either side, **When** it has driven that turn once, **Then** later turns are planned with what the car can really do.

### User Story 4 - Stay safe when the road is not seen well (Priority: P1)

**Acceptance Scenarios**:

1. **Given** the road is lost, confidence is too low or a value is not a number, **Then** the car stops at once with straight wheels.
2. **Given** the road is only remembered, **Then** the car crawls.

### Edge Cases

- The turn is tighter than the car can drive: it takes the line that crosses the lines least, at corner speed.
- The perception gives no road path, or fewer than 4 points of it: the car stops as when the road is lost.
- The first turn towards a weak side is planned for a healthy car, because nothing is known about the car yet.

## Requirements *(mandatory)*

- **FR-001**: The controller MUST choose steering by comparing possible paths over the road ahead by how far all four wheels stay inside the lines.
- **FR-002**: It MUST account for the delay from picture to steering, by planning from where the car will be.
- **FR-003**: It MUST limit speed by the tightness and the free room of the whole planned line, with the distance needed to slow down.
- **FR-004**: It MUST start every run from a healthy car and learn weak sides, drift and speed while driving.
- **FR-005**: It MUST treat left and right the same.
- **FR-006**: It MUST keep the fail-safe of `003` (FR-005 there) and never command reverse.
- **FR-007**: It MUST NOT contain any track.
- **FR-008**: One update MUST take less than one camera frame (40 ms).

## Success Criteria *(mandatory)*

Measured values are in [research.md](./research.md#6-results). SC-001 to SC-003 were measured on simulated tracks that are no longer in the project. The simulator now drives with this controller on the `white` and `pink` boards; `tests/integration/test_full_lap.py` checks a lap in each direction (`pink` is a known failure).

- **SC-001**: On the simulated copy of the course's track, with camera pictures and the real detection, healthy cars complete at least 90 % of their laps in both directions.
- **SC-002**: A healthy car drives a full lap of that track in less than 60 s.
- **SC-003**: On the generated tracks no lane exits, and laps at least as fast as with `003`.
- **SC-004**: All tests of the project pass.

## Assumptions

- The turning of a healthy car is taken from the good (right) side of the one car that was measured. `4.mp4` fits that, but no second car has been measured.
- Distances on the course's track were traced from `4.mp4` and may be off by 15 to 20 %.
