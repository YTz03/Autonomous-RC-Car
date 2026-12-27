# Feature Specification: Smartphone and Desktop Control Web App

**Feature Branch**: `006-web-app`
**Created**: 2026-12-20
**Updated**: 2026-12-24
**Status**: Implemented. Open: check on a real phone together with the real car is not recorded here; E-STOP time is only tested to 0.35 s; E-STOP works on the real car, also during a drive (owner's check, 2026-12-27).
**Input**: User description: "006-web-app: Smartphone and desktop browser control interface for the autonomous RC car — live video overlay feed, telemetry dashboard, source selector (video, sim, car), pre-run parameter tuning, one-tap Start/Stop, always-visible Big Red E-STOP, smooth press-and-release manual driving + live steering trim, and recorded runs browser/downloader."

## Clarifications

### Session 2026-12-20

- Q: How are changes to `steer_trim` or driving settings saved? → A: For the session only, plus an explicit **Save to Config** button that writes them to `config/default.yaml`.
- Q: Which touch layout for manual driving? → A: Two thumb pads, **Left / Right** on the left and **Forward / Reverse** on the right, holdable together.
- Q: Can the mode be switched during a run? → A: No. Tap **Stop** or **E-STOP** first.

### Session 2026-12-24 (the owner)

- Only a regular car is simulated, so the app has no car choice.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - One tap to drive, live view and E-STOP (Priority: P1)

As a student, I want to pick a source, tap **Start Autonomous**, watch the car drive, and stop it at any moment.

**Why this priority**: The assignment asks for a simple phone-friendly interface with a safe stop.

**Independent Test**: Start a simulator run, check the live picture, map and numbers, then press E-STOP.

**Acceptance Scenarios**:

1. **Given** the app is open, **When** the operator picks the simulator (with a track), a recording, or the real car (with dry run and connection check) and taps Start, **Then** it runs on its own and shows the picture with the detected road and `Wheel`/`Speed`, plus FPS, confidence, timer, laps and exits.
2. **Given** a simulator run, **When** it goes on, **Then** a map from above with the car and its path is shown beside the camera view, and stays after the run.
3. **Given** any run, **When** E-STOP or Stop is tapped, **Then** driving stops at once, the car gets the stop commands, and no driving command follows until the operator starts again.
4. **Given** any view, **When** it is on screen, **Then** a banner says simulator and track, replay of a recording, real car, or real car dry run.
5. **Given** a run with the real car, **When** it passes the start again, **Then** the lap number goes up, counted from the camera picture.

---

### User Story 2 - Manual driving with live steering trim (Priority: P1)

As an operator, I want to drive the real car by holding keys or touch pads and to adjust the steering trim while watching the camera.

**Independent Test**: With a stand-in for the car, hold forward and steer, release, change trim, and let the input time out.

**Acceptance Scenarios**:

1. **Given** manual mode, **When** forward and left or right are held together and steering is released, **Then** the car straightens and keeps driving; releasing forward stops it.
2. **Given** manual mode, **When** reverse is held, a changed max speed or trim is applied, **Then** the change works at once and stays for the session unless saved.
3. **Given** a held control, **When** the page loses focus or the connection drops, **Then** the car stops by itself.

---

### User Story 3 - Tuning and strict mode separation (Priority: P2)

As a student, I want to set the top speed before a run, and be sure nothing manual can reach an autonomous run.

**Independent Test**: Change the speed, save, reset; try manual input during an autonomous run.

**Acceptance Scenarios**:

1. **Given** no autonomous run, **When** the maximum speed is changed and applied, **Then** the next run uses it; `config/default.yaml` changes only on **Save to Config**.
2. **Given** an autonomous run, **When** manual input, trim or a config change is sent, **Then** it is rejected with a message.

---

### User Story 4 - Recorded runs (Priority: P2)

As a student, I want to see recorded runs and download their files.

**Independent Test**: Put sample run folders in `runs/`, list them, download files, try an unsafe path.

**Acceptance Scenarios**:

1. **Given** recorded runs, **When** the Runs tab is opened, **Then** they appear newest first with source, time, frames, duration, FPS, simulator laps and exits, and download links for the camera, overlay and map videos, command log and run information.
2. **Given** an unknown or unsafe file name, **When** it is requested, **Then** nothing outside the run folders is given out.

---

### User Story 5 - One command to start (Priority: P3)

As a student on race day, I want one command and then a phone or laptop on the same Wi-Fi.

**Independent Test**: Start the app and open it from the laptop; run the automated tests without a car.

**Acceptance Scenarios**:

1. **Given** the container, **When** the app is started, **Then** it is reachable on port 8000 from the laptop and from a phone on the same network.
2. **Given** a run is active, **When** the server is shut down, **Then** the car is stopped and the recording is closed properly.

### Edge Cases

- A second start while a run is active is rejected.
- The car or camera cannot be reached: a clear message; manual mode can also run without the camera.
- Closing the browser stops manual driving by itself, but an autonomous run goes on until Stop, E-STOP, its end or server shutdown.
- Replay of a recording: the shown steering and speed move nothing.
- A simulator run on a slow computer skips pictures; the FPS box shows how many.
- Out-of-range settings are rejected.
- Holding the pads on a phone must not select text, zoom or scroll.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The app MUST work in desktop and phone browsers on the same Wi-Fi, with no install and no internet.
- **FR-002**: The operator MUST be able to choose the simulator (track `white`, `white_reverse`, `pink` or `pink_reverse`), a recording, or the real car (with dry run and connection check), set an optional time limit, and start or stop a run. The limit MUST work the same for every source: empty means no limit, and a run then goes on until it is stopped or a recording ends.
- **FR-003**: During a run the app MUST show the live overlay picture and live telemetry without slowing the driving loop.
- **FR-004**: For the simulator the app MUST also show the live map from above.
- **FR-005**: The app MUST always say which source is on screen.
- **FR-006**: For the real car in autonomous mode the app MUST count laps from the camera picture and save the count with the run.
- **FR-007**: A big red **E-STOP** MUST be visible at all times and stop any run at once. After E-STOP or Stop, no driving command of that run may reach the car, and the operator MUST start autonomous or manual driving again to go on (see [005-car-bridge](../005-car-bridge/spec.md), FR-016).
- **FR-008**: Manual mode MUST support press-and-release keys (`W`, `A`, `S`, `D`, `Space` for E-STOP) and two thumb pads, driving and steering together, reverse, stop on release, and automatic stop when input stops coming.
- **FR-009**: Max speed and steering trim MUST be in the Tuning tab and take effect when applied, also while driving by hand. One max speed MUST limit both autonomous and manual driving.
- **FR-010**: Only one run may be active; modes MUST NOT be switched during a run.
- **FR-011**: During autonomous driving the app MUST reject manual input and settings changes.
- **FR-012**: The operator MUST be able to set the maximum speed, debug overlay and recording, apply them for the session, save them to `config/default.yaml`, or reset them; invalid values are rejected.
- **FR-013**: The app MUST list recorded runs and serve only their known files.
- **FR-014**: One command MUST start the app, and shutting it down MUST stop the car and close recordings.
- **FR-015**: The app's behaviour MUST be testable without the car.

### Key Entities

- **Session**: the one active mode (idle, autonomous, manual, E-stopped), its source and error.
- **Start request**: source, track or video, dry run, recording, debug overlay.
- **Telemetry snapshot**: what the browser shows.
- **Manual input**: wheel, speed, reverse.
- **Recorded run**: name, source, time, numbers and files.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A simulator run starts in at most two taps.
- **SC-002**: E-STOP stops an active run in under 0.2 s. *Tests check only under 0.35 s.*
- **SC-003**: A watched simulator drive runs at the real camera's rate (at least 24 pictures per second). *On the owner's Mac (Docker, recording on, 2026-12-24) a 51 s drive averaged 24.9, with no picture skipped when checked at 35 s.*
- **SC-004**: Manual driving stops on release, and within 0.5 s when input stops coming.
- **SC-005**: No manual command is accepted during an autonomous run, and no two runs start together.
- **SC-006**: Every file of a recorded run can be downloaded; unsafe paths and invalid settings are rejected.
- **SC-007**: The web tests pass without a car.

## Assumptions

- The app reuses the pipeline, road detection, controller, simulator and car bridge of `001` to `005`; it adds no driving logic.
- Port 8000 is published by `docker-compose.yml`.
- Manual driving is for the real car only.
