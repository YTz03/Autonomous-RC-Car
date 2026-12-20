# Feature Specification: Smartphone & Desktop Autonomous Control Web Application

**Feature Branch**: `006-web-app`
**Created**: 2026-12-20
**Status**: Draft
**Input**: User description: "006-web-app: Smartphone and desktop browser control interface for the autonomous RC car — live video overlay feed, telemetry dashboard, source selector (video, sim, car), pre-run parameter tuning, one-tap Start/Stop, always-visible Big Red E-STOP, smooth press-and-release manual driving + live steering trim, and recorded runs browser/downloader."

## Clarifications

### Session 2026-12-20

- Q: When adjusting `steer_trim` or driving parameters (like max speed) in the web app, how should those changes be saved? → A: Session-only by default + an explicit **Save to Config** button — keeps test tweaks temporary unless the operator explicitly chooses to persist validated values to `config/default.yaml`.
- Q: On a smartphone touchscreen in Manual Mode, which touch control layout should be used for driving and steering? → A: Split two-thumb pads — **Left / Right** steering buttons on the left side and **Forward / Reverse** buttons on the right side, holdable simultaneously via multi-touch like a game controller.
- Q: What should happen if the operator tries to switch between Autonomous Mode and Manual Mode while a run is active? → A: Lock mode switching while a session is active — the operator must tap **Stop** or **Big Red E-STOP** first before switching between Autonomous and Manual.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - One-Tap Autonomous Driving, Live Overlay & Always-Visible E-STOP (Priority: P1)

As a non-CS student running a race or classroom demo from my smartphone or laptop browser, I want to pick a source (`video`, `sim`, or `car`), tap **Start Autonomous**, watch the live annotated FPV video (with the yellow lane center line and `Wheel %`/`Speed %` readout) alongside live telemetry, and halt the car instantly at any moment with a prominent **Big Red E-STOP** button.

**Why this priority**: Assignment Requirement 2 and Constitution Principle V require a simple, smartphone-accessible web interface with one-tap Start and an always-visible emergency stop so any student can operate and safely halt the car without touching terminal commands.

**Independent Test**: Can be fully tested inside Docker by launching the web server, opening the app in a desktop/mobile browser (and in automated tests), starting a `sim` or `video` run, verifying live frames and telemetry update, and triggering E-STOP to confirm immediate halt and clean run finalization.

**Acceptance Scenarios**:

1. **Given** the web application is running inside Docker and open on a smartphone or laptop browser, **When** the operator selects a source (`video` with video choice, `sim` with track `oval`/`s_curve`/`hairpin`/`tight_circuit`, or `car` with optional `dry-run` and connection check) and taps **Start Autonomous**, **Then** the autonomous pipeline runs with zero human intervention while streaming live overlay frames and live telemetry (mode/state, FPS, `Wheel %`, `Speed %`, confidence, elapsed race timer, lap count, and lane exits) to the browser.
2. **Given** any run (autonomous or manual) is active, **When** the operator taps the always-visible **Big Red E-STOP** button (or presses `Space` in manual mode), **Then** the active session halts immediately within one control cycle, sends the hardware stop sequence when controlling the physical car, and transitions cleanly back to a safe stopped state.

---

### User Story 2 - Smooth Hold-and-Release Manual Driving & Live Steering Trim (Priority: P1)

As an operator calibrating the physical RC car or repositioning it on the track from my laptop or smartphone, I want a dedicated **Manual Mode** with true press-and-release keyboard (`W`/`S`/`A`/`D`) and smartphone touch controls — supporting simultaneous driving and steering, forward and reverse, instant zero-lag stopping on release, and live steering trim adjustment — while watching the live car video feed.

**Why this priority**: Terminal keyboard input lacks key-release events and single-key-repeat drops simultaneous steering; browser press/release input solves smooth manual driving and live straight-line trim calibration cleanly on top of the existing manual session layer.

**Independent Test**: Can be fully tested against a local mock actuator in automated tests by entering Manual Mode, sending simultaneous forward+steer press events followed by independent release events, verifying immediate zero-lag neutral stop on release, verifying live steering trim updates, and verifying automatic stop on disconnect/timeout.

**Acceptance Scenarios**:

1. **Given** the operator switches to Manual Mode (when no autonomous run is active), **When** the operator holds forward (`W`) and left/right (`A`/`D`) together — or holds the smartphone split two-thumb pads (**Left / Right** on the left side and **Forward / Reverse** on the right side simultaneously via multi-touch) — and then releases steering while still holding forward, **Then** the car drives and steers simultaneously, straightens immediately upon releasing steering without pausing forward motion, and stops immediately upon releasing throttle (with zero timeout coasting lag).
2. **Given** Manual Mode is active, **When** the operator holds reverse (`S` or **Reverse** pad), adjusts the manual speed cap, or adjusts the live steering trim slider (`steer_trim`), **Then** reverse engages smoothly (manual-only), speed respects the configured cap, steering center shifts live, and the operator can optionally click **Save to Config** to persist the updated trim to `config/default.yaml` (otherwise it stays session-only).
3. **Given** the operator is holding a manual control and the browser tab closes, loses window focus, or drops Wi-Fi, **When** no fresh input/heartbeat arrives within the safety timeout, **Then** the server automatically returns the car to neutral stop.

---

### User Story 3 - Pre-Run Parameter Controls & Strict Mode Isolation (Priority: P2)

As a student tuning behavior before a run, I want clear pre-run sliders/toggles for key driving and recording settings (such as max speed, steering gain, look-ahead/smoothing, debug overlay, and recording on/off) with validation and a reset-to-defaults option, while ensuring autonomous races strictly reject manual control inputs.

**Why this priority**: Externalized runtime tuning makes testing and demos fast without editing YAML files manually, while strict mode isolation is mandatory for Constitution Principle III (no human in the loop during autonomous races).

**Independent Test**: Can be fully tested by adjusting pre-run parameters, verifying invalid bounds are rejected cleanly, starting an autonomous run, and verifying any manual control messages sent during the active autonomous run are strictly ignored/rejected.

**Acceptance Scenarios**:

1. **Given** the session is idle, **When** the operator changes pre-run parameters within valid bounds and starts a run, **Then** the run uses those session-only validated settings (and records them in run metadata) without altering `config/default.yaml` unless the operator explicitly clicks **Save to Config**; if invalid values are submitted, they are rejected with a clear message before starting or saving.
2. **Given** an autonomous run is active, **When** a manual drive/trim input or mode-switch attempt arrives, **Then** mode switching is locked (operator must tap **Stop** or **E-STOP** first) and manual inputs are strictly rejected/ignored, preserving zero-human-in-the-loop race compliance.

---

### User Story 4 - Recorded Runs Browser & Artifact Downloads (Priority: P2)

As a student or TA reviewing race deliverables, I want a **Runs** panel in the web app listing recorded runs with their summary metrics and letting me preview or download `raw.mp4`, `overlay.mp4`, `log.csv`, and `meta.json` directly from the browser.

**Why this priority**: Assignment deliverables require `raw.mp4`, `overlay.mp4`, and `log.csv` at 1:1 parity for every race; browsing and downloading them from the UI removes manual Docker file hunting.

**Independent Test**: Can be fully tested by creating sample run folders under `runs/`, querying the runs list, downloading each artifact, and verifying path-traversal requests are rejected.

**Acceptance Scenarios**:

1. **Given** one or more completed runs exist in `runs/`, **When** the operator opens the Runs panel, **Then** runs appear sorted newest-first with source, timestamp, frame count, duration, mean FPS, and simulator lap/exit summary (when applicable), plus working download/preview actions for available deliverables.
2. **Given** a malformed or out-of-bounds run or filename is requested, **When** the server handles the request, **Then** it rejects the request safely without exposing files outside `runs/`.

---

### User Story 5 - Single-Command Launch, LAN Access & Offline Verification (Priority: P3)

As a student setting up on race day, I want to start the web server with one command inside Docker, open it from both my laptop and smartphone on the same Wi-Fi network, and have all web behaviors verified offline in automated tests inside Docker.

**Why this priority**: One-command launch and mobile LAN reachability are essential for race-day usability, and automated tests keep the codebase reliable per Constitution Principle VII.

**Independent Test**: Can be fully tested inside Docker via automated server/session tests covering startup, E-STOP, mode isolation, manual press/release, telemetry, and run downloads without physical car hardware.

**Acceptance Scenarios**:

1. **Given** the container is running with port `8000` published, **When** the user launches the web app via the CLI/launcher, **Then** it binds on all interfaces (`0.0.0.0:8000`) so both laptop (`localhost:8000`) and smartphone (`http://<laptop-ip>:8000`) load the responsive UI cleanly.
2. **Given** the web server shuts down (`Ctrl+C` or process exit) while a run or manual session is active, **When** shutdown executes, **Then** it stops active pipelines/actuators cleanly (transmitting neutral stop bursts if controlling the car) and closes run recordings without corruption.

---

### Edge Cases

- **E-STOP tapped during any state:** Whether autonomous, manual, or idle, tapping E-STOP halts active driving immediately and cancels pending motion.
- **Browser disconnect, tab close, or window blur during manual hold:** Missing heartbeat or focus loss triggers automatic neutral stop within `<= 0.5 s` so a dropped phone Wi-Fi signal never leaves the car moving.
- **Concurrent run start / multi-client interference:** Starting a second run while one is already active is rejected cleanly with status feedback rather than opening conflicting hardware sockets or camera streams.
- **Physical car unreachable or camera unavailable:** Checking or starting `car` mode when the car is off or phone app holds the camera surfaces an actionable diagnostic message without crashing the web app; manual bench mode still supports camera-off fallback if chosen.
- **Mobile touch ergonomics:** Touch drive/steering pads and the Big Red E-STOP button prevent accidental browser text selection, double-tap zoom, or page scrolling while held on a phone screen.
- **Invalid config or unsafe file paths:** Out-of-range parameter submissions or `..` path-traversal filenames are rejected cleanly.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST provide a responsive web application usable from both desktop browsers and smartphone browsers on the same Wi-Fi network without requiring any native mobile app install.
- **FR-002**: The interface MUST allow the operator to select the driving source (`video` with available video file selection, `sim` with track selection `oval`/`s_curve`/`hairpin`/`tight_circuit`, or `car` with `--dry-run` option and pre-flight connection check) and start or stop an autonomous run in at most two taps.
- **FR-003**: During an active autonomous or manual-with-camera session, the web UI MUST stream the live annotated overlay feed (marking the lane center line in yellow and showing `Wheel %`/`Speed %`) and live telemetry (current mode/state, FPS, `Wheel %`, `Speed %`, perception confidence, elapsed timer, and simulator lap count/exits when applicable) without stalling the real-time driving loop.
- **FR-004**: The web UI MUST display a prominent, always-visible **Big Red E-STOP** control across both desktop and mobile viewports that immediately halts any active autonomous or manual session within one control cycle and triggers hardware stop safety when connected to the car.
- **FR-005**: The web app MUST provide a **Manual Mode** (mutually exclusive with Autonomous Mode) supporting independent press-and-release keyboard controls (`W` forward, `S` reverse, `A`/`D` steer, `Space` E-STOP) and split two-thumb multi-touch smartphone pads (**Left / Right** steering on the left side, **Forward / Reverse** throttle on the right side) that allow simultaneous driving and steering, forward and manual-only reverse, instant zero-lag stopping upon key/touch release, and automatic neutral stop within `<= 0.5 s` if browser focus or network connection drops.
- **FR-006**: Manual Mode MUST support live speed-cap adjustment and live steering trim (`steer_trim`) adjustment while driving or stationary, keeping changes session-only by default while offering an explicit **Save to Config** action to persist validated values to `config/default.yaml`.
- **FR-007**: Autonomous Mode MUST strictly reject or ignore any manual driving or trim inputs while an autonomous run is active, preserving zero-human-in-the-loop race compliance (Constitution Principle III).
- **FR-008**: The system MUST enforce a single active session (only one active autonomous or manual session at a time), lock mode switching while a session is active (requiring the operator to tap **Stop** or **E-STOP** before switching modes), and expose clear status and error messages in the UI.
- **FR-009**: When idle, the UI MUST allow adjusting and validating key pre-run parameters (such as max speed, steering gain, debug overlay, and recording on/off) as session-only settings by default, with an explicit **Save to Config** action (to persist validated values to `config/default.yaml`) and a **Reset to Defaults** action, rejecting invalid values before starting or saving.
- **FR-010**: The web app MUST list completed recorded runs from `runs/` (newest first with metadata summaries) and let the operator view or download `raw.mp4`, `overlay.mp4`, `log.csv`, and `meta.json` while rejecting unsafe or out-of-bounds paths.
- **FR-011**: The web app MUST be launchable via a single command inside the `autonomous-rc-car` Docker container (binding to `0.0.0.0:8000`) and integrate cleanly with existing `001`–`005` components (`Pipeline`, `LaneDetector`, `DrivingController`, `FpvSimulator`, `CarCameraSource`, `RCCarActuator`, `ManualDriveSession`, `check_car_connection`) without duplicating control or safety logic.
- **FR-012**: Clean server shutdown (`Ctrl+C` or process exit) MUST stop any active pipeline or manual session, trigger neutral stop bursts if controlling the physical car, and finalize open run recordings without file corruption.
- **FR-013**: All web control lifecycle, E-STOP behavior, mode isolation, manual press/release & disconnect auto-stop, parameter validation, and run artifact listing/downloading MUST be verifiable offline in automated tests inside Docker without physical hardware connected.

### Key Entities

- **WebSessionState**: Tracks the single active runtime mode (`IDLE`, `AUTONOMOUS`, `MANUAL`, `ESTOP`), active source, error banner, and live calibration/telemetry state.
- **RunLaunchRequest**: Validated operator configuration for starting an autonomous run (source, video/track choice, dry-run, recording, and bounded parameter overrides).
- **TelemetrySnapshot**: Real-time read-only status payload delivered to connected browsers (mode, frame count, FPS, `Wheel %`, `Speed %`, confidence, elapsed time, lap count, lane exits, and trim).
- **ManualInputEvent**: Independent press/release or continuous steer/throttle/reverse/trim input sent by a browser client during Manual Mode, backed by server-side disconnect watchdog.
- **RecordedRunSummary**: Read-only descriptor of a completed folder in `runs/` with timestamp, source, metrics, and downloadable deliverable names.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A non-CS student can open the web app on a laptop or smartphone, select a source, and start an autonomous run in **2 taps/clicks or fewer** without using a terminal.
- **SC-002**: Activating the **Big Red E-STOP** halts an active autonomous or manual session within **< 0.2 s** (one control cycle) and triggers hardware neutral-stop bursts when connected to the physical car.
- **SC-003**: Live overlay video and telemetry stream smoothly to connected browsers while the underlying driving pipeline maintains real-time throughput (**>= 25 FPS** in sim/video, **>= 30 FPS** offline loopback).
- **SC-004**: Manual browser driving stops steering/throttle immediately upon key or touch release (zero artificial coasting lag), supports simultaneous driving + steering, and auto-stops within **<= 0.5 s** on simulated client disconnect/timeout.
- **SC-005**: **0** manual drive/trim commands are accepted during an active autonomous run, and **0** concurrent conflicting runs can start simultaneously.
- **SC-006**: Operators can browse completed runs and download `raw.mp4`, `overlay.mp4`, `log.csv`, and `meta.json` cleanly from the UI, while **100%** of invalid paths or invalid parameters are rejected safely.
- **SC-007**: All new `006-web-app` automated tests pass alongside all existing `001`–`005` and training tests inside Docker with zero regressions.

## Assumptions

- **Existing core & hardware layers:** Reuses unchanged `core_pipeline`, `lane_perception`, `driving_controller`, `fpv_simulator`, and `car_bridge` (`ManualDriveSession`, `RCCarActuator`, `CarCameraSource`, `check_car_connection`).
- **Docker port publishing:** `docker-compose.yml` already publishes port `8000:8000` for LAN smartphone and local browser access.
- **Implementation choices deferred:** Exact web server framework, live video streaming transport, browser real-time input transport, and frontend asset structure belong to `/speckit-plan`.
- **Out-of-scope for `006`:** Automated multi-track evolutionary hyperparameter tuning UI integration and final race-day multi-lap benchmark validation belong to `training` / `race_validation`.
