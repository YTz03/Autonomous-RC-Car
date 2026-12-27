# Feature Specification: Real RC Car Wi-Fi Bridge, Safety Layer & Manual Mode

**Feature Branch**: `005-car-bridge`
**Created**: 2026-12-14
**Updated**: 2026-12-24
**Status**: Implemented. E-STOP and the full steering range work on the real car (owner's checks, 2026-12-26 and 2026-12-27). Still open: steering trim and manual feel (T015). The speed of recorded car videos is specified in [001-core-pipeline](../001-core-pipeline/spec.md) (FR-014).
**Input**: User description: "005-car-bridge: Connect the physical Wi-Fi FPV RC car to the existing autonomous pipeline via live RTSP video and 16-byte UDP control protocol (naomital/my-car-control), with immediate emergency stop, watchdog/stream-loss fail-safes, dry-run mode, external calibration, and interactive manual driving mode from Mac (reusable by the future web app)."

Related: [001-core-pipeline](../001-core-pipeline/spec.md), [002-lane-perception](../002-lane-perception/spec.md), [003-driving-controller](../003-driving-controller/spec.md), [004-fpv-simulator](../004-fpv-simulator/spec.md), [006-web-app](../006-web-app/spec.md)

## Clarifications

### Session 2026-12-14

- Q: How should manual keyboard driving from the Mac terminal behave when keys are released or stop repeating? → A: Pulse/auto-stop feel — `W`/`S`/`A`/`D` drive while pressed/repeating and automatically return to neutral stop (`Wheel = 50%`, `Speed = 0%`) after a short idle timeout (`manual_idle_timeout_s = 0.45 s`), with `Space` for instant E-STOP and `+`/`-` to adjust the manual speed cap.
- Q: What should the car bridge send over UDP during `--dry-run` mode? → A: Complete radio silence — transmit zero UDP packets to the car while reading the live RTSP camera, running lane detection and the driving controller, and recording `raw.mp4`, `overlay.mp4`, `log.csv`, and `meta.json`.
- Q: Should the live RTSP camera stream be required or optional when driving in terminal manual mode (`--manual`)? → A: Optional camera — connect to the car's RTSP camera when available (supporting video/overlay recording), with graceful fallback or `--no-camera` so steering and throttle can still be bench-tested without video.

### Session 2026-12-16 (Physical Bring-Up & Container Networking Learnings)

- Q: How is our physical RC car unit connected and calibrated? → A: The car's USB port is charging-only; all video (`rtsp://172.16.11.1/live/ch00_1`, TCP port `554`) and control (`172.16.11.1:23458` UDP) run over the car's Wi-Fi AP. Empirically, this physical unit pulls right at raw `0x80` (`128`), so `config/default.yaml` sets calibrated `car.steer_trim: -21` (neutral center byte `107`, `steer_invert: false`), while the code-level configuration default remains `steer_trim = 0` for neutral unit tests.
- Q: Why did initial autonomous tests fail to move the car until neutral packets were sent first? → A: The car's MCU/ESC requires a brief neutral-stop arming warmup (`5` neutral-stop packets on startup when `dry_run` is false) before accepting forward throttle commands.
- Q: What container networking issue occurred on macOS Docker Desktop, and how was it resolved? → A: Empirically verified on macOS (`111` → `0`, `RTSP/1.0 200 OK`, persisting across Wi-Fi switches): container TCP `172.16.11.1:554` was only refused because macOS **Local Network privacy** blocked Docker Desktop's host-side TCP dial. Once Docker is granted Local Network permission (`System Settings → Privacy & Security → Local Network → Docker ON`, plus Docker Desktop restart), direct container→car RTSP works reliably with **zero** host-side relay/bridge scripts. Therefore, `005` uses pure direct Docker connectivity, adds a fail-fast reachability pre-check (`<= 2 s`) that distinguishes connection refused (printing the exact Local Network permission fix) from timeout/unreachable (printing car Wi-Fi check), and provides a built-in `--check` diagnostic command alongside a simple 1-command workflow (zero host Python scripts or packages).
- Q: How must live camera capture handle RTSP startup, transport selection, and shutdown? → A: Live RTSP acquisition must use a low-delay receiver with a standard fallback, allow a longer initial cold-start window (`>= 5 s`) for stream negotiation and first keyframe delivery while keeping the fast `stream_timeout_s` (`1.5 s`) mid-drive stall timeout, and shut down safely without concurrent read/release deadlocks in the video decoder.
- Q: Should manual mode support reverse driving (`S` key), simultaneous steering, and live trim calibration? → A: Yes — manual mode (`S`) supports symmetric reverse throttle bytes below `throttle_stop` for backing out of walls/obstacles while autonomous mode remains strictly forward-only. Pressing `A`/`D` refreshes active throttle for single-key-repeat terminals, `C` re-centers steering while moving, `[`/`]` tune `steer_trim` live visually left/right, `steer_invert` remains an external YAML setting, and `manual_idle_timeout_s = 0.45 s` clears macOS's `0.375 s` `InitialKeyRepeat` while keeping terminal taps responsive (whereas [006-web-app](../006-web-app/spec.md), using the same manual session, stops at once on browser `keyup`).

### Session 2026-12-24

- Q: How can the car drive again after E-STOP in manual mode? → A: In both manual and autonomous mode, E-STOP stops the car and ends the run. To drive again, manual or autonomous driving must be started again.

### Decision 2026-12-24 (the owner)

- `car.steer_trim` stays at `-21` for now. It corrects the car in use; a new car needs its own value. The controller learns only a small drift by itself, up to 12% of full steering.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Live Autonomous Driving via Existing Pipeline (Priority: P1)

As a student running the physical RC car on a classroom track, I want the car bridge to plug directly into the existing pipeline (`--source car`) in a **seamless 1-command flow** from macOS Docker Desktop so that the same lane perception ([002](../002-lane-perception/spec.md)) and driving controller ([003](../003-driving-controller/spec.md)) drive my physical RC car autonomously in real time while recording `raw.mp4`, `overlay.mp4`, `log.csv`, and `meta.json`.

**Why this priority**: Connecting the real car's camera and controls to the same program that drives the simulator is the main step from simulation (Gate 2b) to the physical car.

**Independent Test**: Can be fully tested inside the container using a local mock video stream and local control receiver (and on the physical car once connected to its Wi-Fi via a single command) by verifying live frames flow through perception and control to outgoing car packets with 1:1 recorded artifacts.

**Acceptance Scenarios**:

1. **Given** the RC car Wi-Fi (`172.16.11.1`) is connected and the user launches autonomous car driving via a single command, **When** an autonomous run starts, **Then** the actuator sends a 5-packet neutral-stop arming warmup, the containerized pipeline connects directly to the live RTSP camera feed (`172.16.11.1:554`), and the same lane perception and driving controller as in the simulator transmit steering (`Wheel %`) and forward throttle (`Speed %`) commands in real time with zero human intervention.
2. **Given** recording is enabled during a physical or mocked `--source car` run, **When** the run ends, **Then** `raw.mp4`, `overlay.mp4` (showing the road lines, the `Wheel`/`Speed` box and the label `REAL CAR`), `log.csv`, and `meta.json` are saved with 100% 1:1 frame parity and clean shutdown of all background tasks and connections.

---

### User Story 2 - Emergency Stop, Watchdog & Dry-Run Safety (Priority: P1)

As a student testing hardware indoors, I want deterministic safety guarantees — instant emergency stop (`stop()`, `Ctrl+C`, lane loss, or stream loss), an automatic command watchdog, repeated wireless stop bursts, and a camera-only `--dry-run` mode — so that wireless packet loss or software stalls never leave the RC car moving uncontrollably.

**Why this priority**: Constitution Principle IV mandates that every hardware control path provides immediate emergency stop and fail-safe stopping before any speed tuning.

**Independent Test**: Can be fully tested against a local mock receiver by triggering `stop()`, `Ctrl+C`, watchdog timeout, stream loss, and `--dry-run`, verifying repeated neutral-stop packets are emitted immediately and zero forward throttle is ever sent in dry-run mode.

**Acceptance Scenarios**:

1. **Given** the car is driving forward, **When** `stop()`, `Ctrl+C` or camera stream loss occurs — or when no fresh driving command arrives within `watchdog_timeout_s` — **Then** the actuator immediately transmits repeated neutral-stop bursts (`Wheel = 50%`, `Speed = 0%`, default `10` packets) to halt the car reliably even if individual wireless packets drop. When the road is lost, the controller commands `Speed = 0%`, which is sent like any other command.
2. **Given** the user launches `--source car --dry-run`, **When** the pipeline runs, **Then** live camera frames are captured, lane perception and overlays run and record normally, and complete UDP radio silence is enforced (zero UDP packets transmitted to the car, including zero arming packets).
3. **Given** an autonomous run or manual driving on the car, **When** E-STOP or Stop is pressed at any moment, also while a camera picture is still being worked on or a driving key is still held down, **Then** the stop is sent at once and no driving command follows it.
4. **Given** the car was stopped this way, **When** the operator starts autonomous or manual driving again, **Then** the car can drive again.

---

### User Story 3 - Interactive Manual Driving Mode & Shared Web-Ready Control (Priority: P1)

As a student setting up and calibrating the physical car (or driving it back to the start line and recording new track footage), I want an interactive manual driving mode usable from my Mac terminal inside the container — with instant E-STOP and quit-and-stop controls — built on a clean shared control layer that the web app (`006-web-app`) also uses for smooth `keydown`/`keyup` manual driving.

**Why this priority**: Manual control is needed during physical bring-up to verify steering trim, deadband, and safe max speed before autonomous runs, and is also a required capability alongside autonomous mode in the final web app.

**Independent Test**: Can be fully tested inside the container using a local mock receiver by starting manual mode, sending steering/throttle inputs (or simulated key presses), triggering E-STOP and idle auto-neutral, and confirming valid calibrated packets and stop bursts without affecting autonomous mode isolation.

**Acceptance Scenarios**:

1. **Given** the user starts manual driving mode from the CLI (`--manual`), **When** pulse/auto-stop keys (`W` forward, `S` reverse, `A`/`D` steer, `C` center, `+`/`-` speed cap, `[`/`]` live trim visually left/right) are pressed or held, **Then** the car drives forward or backward and steers simultaneously (refreshing active throttle while `A`/`D` repeats in single-key-repeat terminals), supports live steering center calibration (printing tuned `steer_trim` YAML on exit), automatically returns to neutral stop (`Wheel = 50%`, `Speed = 0%`) after `manual_idle_timeout_s` (`0.45 s`) without key input, and stops immediately and ends on `Space` (E-STOP) or `Q` (quit).
2. **Given** manual mode is started with or without a live RTSP camera stream, **When** the camera stream is available (and `--no-camera` is not set) with recording enabled, **Then** `raw.mp4`, `overlay.mp4`, `log.csv`, and `meta.json` are saved cleanly — whereas if the camera is unavailable or `--no-camera` is passed, manual steering/throttle still works gracefully for bench testing; and when an autonomous run is active in the app, manual inputs are refused.
3. **Given** the web app, which has true `keydown`/`keyup` events, drives the same manual session, **When** a key is released, **Then** neutral stop is transmitted immediately without waiting for `manual_idle_timeout_s`.

---

### User Story 4 - Low-Latency Latest-Frame Camera Feed, Container Connectivity & Clean Shutdown (Priority: P2)

As a student running real-time vision over Wi-Fi from Docker Desktop on macOS, I want the camera source to connect reliably from inside the container even after switching Wi-Fi networks, discard stale buffered frames for minimal latency, detect frozen streams after `stream_timeout_s`, and close capture handles without thread deadlocks.

**Why this priority**: Real-time control over wireless video fails if container networking refuses TCP `554`, if buffered old frames add hidden delay, if H.264 cold-start times out too early, or if closing the video capture handle deadlocks on exit.

**Independent Test**: Can be fully tested with mock frame producers (variable rates, simulated stalls, stream URL overrides/routing) and real H.264 video capture close tests inside Docker to verify newest-frame delivery, clean timeout termination within `stream_timeout_s`, and sub-second deadlock-free shutdown.

**Acceptance Scenarios**:

1. **Given** incoming camera frames arrive faster than or asynchronously from the processing loop, **When** the pipeline requests the next frame, **Then** stale buffered frames are discarded and the newest frame is returned with an accurate monotonic timestamp.
2. **Given** the container runs on macOS Docker Desktop (with Local Network permission enabled) or Linux, **When** the user runs `--check` or starts a live car run, **Then** `--check` verifies direct container TCP `554` + RTSP `DESCRIBE` (`RTSP/1.0 200 OK`) and live runs open the stream directly in 1 command without any host-side relay script; if container TCP `554` is refused (`ECONNREFUSED`) or timed out, it fails fast (`<= 2 s`) with the exact Local Network or Wi-Fi fix.
3. **Given** an RTSP camera, **When** the stream is opened, **Then** each picture is handed over as soon as its last packet arrives; if that receiver cannot be used, the standard video reader takes over.
4. **Given** the user runs `--check-streams`, **When** the measurement ends, **Then** the picture size and rate of each video stream the car offers are printed.
5. **Given** the live camera stream disconnects or stops delivering frames for longer than `stream_timeout_s` (after initial live RTSP cold-start allowance `>= 5.0 s`), **When** the pipeline reads the next frame or shuts down, **Then** reading returns end-of-stream cleanly and shutdown completes promptly (`< 3.0 s`) without decoder thread deadlocks.

---

### User Story 5 - External Hardware Calibration, Protocol Fidelity & Offline Verification (Priority: P2)

As a student calibrating our team's specific RC car unit, I want all hardware addresses, byte-level packet layout, steering direction/trim, throttle deadband/max cap, heartbeat rate, and timeouts defined in external YAML configuration (`car:` section), validated upfront, and matching the starter hardware protocol (`naomital/my-car-control`) byte-for-byte.

**Why this priority**: A physical RC car can have a steering offset (`steer_trim: -21` on the car now in use; a new car needs its own), reversed or normal servo direction, and a motor deadband; externalizing calibration avoids code edits and allows safe speed limits during bring-up.

**Independent Test**: Can be fully tested in automated offline tests inside Docker by checking exact 16-byte XOR-checksummed packet output across steering/throttle/calibration combinations, upfront rejection of invalid `car:` YAML settings, and local loopback socket + stream verification.

**Acceptance Scenarios**:

1. **Given** `Wheel %` (`0%..100%`) and `Speed %` (`0%..100%`) commands and unit calibration (`steer_invert`, `steer_trim`, `steer_center`, `steer_half_range`, `throttle_stop`, `throttle_deadband`, `throttle_max`), **When** a command packet is built, **Then** it matches the 16-byte starter protocol (`ca 47 d5 ... 99`) with byte 9 steering, byte 10 throttle (forward `>= throttle_deadband`, manual reverse `< throttle_stop`), and byte 14 XOR checksum (`packet[9] ^ packet[10] ^ packet[11]`), transmitted at `send_hz` (default `20 Hz`) to the configured UDP endpoint.
2. **Given** invalid `car:` YAML values (such as unknown keys, invalid port, non-positive `send_hz` or timeouts, out-of-range byte limits, or `throttle_max < throttle_deadband`), **When** configuration is loaded, **Then** the system rejects the run upfront before attempting any network connection or creating a run directory.
3. **Given** a physical unit whose wheels tilt off-center at `Wheel = 50%`, **When** the user checks direction (`A`/`D`, setting `steer_invert` in YAML if reversed), adjusts `[` / `]` (`steer_trim`, calibrated to `-21` on our unit), and performs a 2-meter straight floor roll test (`W` only), **Then** `Wheel = 50%` tracks straight and symmetric left/right turns work cleanly.

---

### Edge Cases

- **Car Wi-Fi disconnected at startup:** An unreachable camera stream fails fast (`<= 2 s` via the TCP pre-check before slow decoder timeouts) with a clear Wi-Fi/phone-app message.
- **Docker Desktop lacks macOS Local Network permission:** Container TCP to `172.16.11.1:554` is refused (`ECONNREFUSED`); both the fast TCP pre-check and `--check` diagnostic mode MUST detect this immediately and instruct the user to enable Docker under macOS `System Settings → Privacy & Security → Local Network` and restart Docker Desktop.
- **Car MCU/ESC cold-start arming:** Sending throttle immediately on first socket open can be ignored by the car MCU until a brief neutral burst (`5` neutral-stop packets) arms it.
- **Wi-Fi drops mid-drive:** Camera stream loss triggers safe shutdown within `stream_timeout_s`; watchdog cuts throttle within `watchdog_timeout_s`; repeated neutral-stop bursts attempt to reach the car once connectivity flickers back.
- **Wireless packet drops during stop:** Sending a configurable stop burst (`stop_burst_count = 10` at `stop_burst_interval_s = 0.05 s`) ensures transient UDP loss does not leave throttle active.
- **Stop pressed while a picture is being worked on:** The driving command calculated from that picture is thrown away; it never reaches the car.
- **Driving key still held after E-STOP in manual mode:** The key has no effect, because manual driving has ended. The recording is finished and readable.
- **Video decoder close deadlock:** Closing a live capture handle concurrently from the main thread while a background reader thread is blocked inside decoding/reading can deadlock shutdown; capture release ownership must be thread-safe.
- **Full steering range with trim:** With trim `-21` and half range `127`, full left is limited to byte `0` while full right reaches `234`.
- **Unit-specific steering direction & straight trim:** Flipping `steer_invert` in YAML reverses left/right byte direction around `steer_center` without changing any perception or controller code; `steer_trim` (`-21` on the car now in use) shifts neutral straight bias while staying strictly clamped within valid byte bounds `[0..255]`.
- **Motor deadband vs. zero speed:** `Speed = 0%` ALWAYS emits exact `throttle_stop` (`0x80` / `128`), never `throttle_deadband`, while any `Speed > 0%` maps smoothly across `[throttle_deadband .. throttle_max]` for responsive low-speed motion without exceeding the configured safety cap.
- **macOS Terminal lacks `keyup` & repeats only one held key:** Pressing `A`/`D` while moving refreshes active throttle so driving + steering work simultaneously; `manual_idle_timeout_s = 0.45 s` avoids stutters past macOS's `0.375 s` `InitialKeyRepeat` (at the cost of `~0.45 s` coasting on terminal taps, avoided in the web app by browser `keyup`).
- **`Ctrl+C` during manual or autonomous mode:** Sends the full neutral-stop burst and closes MP4/CSV files; manual mode also restores the terminal and prints any live-tuned `steer_trim` value.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The car bridge MUST implement `FrameSource` (live camera reader) and `CommandSink` (physical car command sender) contracts from `001-core-pipeline` so the same `002-lane-perception` and `003-driving-controller` drive the physical car via `--source car`.
- **FR-002**: Live camera acquisition MUST perform a fast TCP reachability pre-check (`<= 2.0 s` before slow video decoder timeouts) distinguishing connection refused (macOS Local Network permission hint) from timeout/unreachable (car Wi-Fi check), receive RTSP streams with low delay (falling back to the standard video reader over TCP, then UDP), retain only the most recent frame in a background reader, attach monotonic timestamps, allow live RTSP cold-start time (`>= 5.0 s`) for the first frame, and return end-of-stream cleanly if no subsequent frame arrives within `stream_timeout_s`.
- **FR-003**: Command transmission MUST format 16-byte control packets matching the `naomital/my-car-control` hardware protocol (base `ca 47 d5 00 00 00 00 00 66 80 80 80 00 00 80 99`, byte 9 steering, byte 10 throttle, byte 14 XOR checksum `packet[9] ^ packet[10] ^ packet[11]`) and transmit them via UDP to the configured car endpoint (default `172.16.11.1:23458`) at a configurable steady heartbeat rate (default `20 Hz`).
- **FR-004**: Steering and throttle mapping MUST convert `Wheel %` (`0%` = full left, `50%` = straight, `100%` = full right) and `Speed %` (`0%` = stop; strictly forward-only in autonomous mode, with symmetric manual-only reverse `< throttle_stop` when explicitly commanded in manual reverse) using configurable calibration (`steer_invert`, `steer_trim`, `steer_center`, `steer_half_range`, `throttle_stop`, `throttle_deadband`, `throttle_max`), guaranteeing `Speed = 0%` maps strictly to `throttle_stop` and all bytes stay clamped within configured safe bounds.
- **FR-005**: The car bridge MUST enforce multi-layer safety: a `5`-packet neutral-stop arming warmup on actuator startup when `dry_run` is false, an automatic background watchdog that reverts commands to neutral stop if no update arrives within `watchdog_timeout_s`, and immediate transmission of a repeated neutral-stop packet burst (`stop_burst_count`, default `10`, spaced by `stop_burst_interval_s`) on `stop()`, `close()`, `Ctrl+C`, or stream loss.
- **FR-006**: The system MUST provide a `--dry-run` mode for `--source car` that enforces complete UDP radio silence (zero UDP packets transmitted to the car, including zero arming packets) while reading the live camera, running perception/controller/overlay, and writing 1:1 recordings normally.
- **FR-007**: The system MUST provide an interactive pulse/auto-stop manual driving mode accessible from the Mac terminal inside the container (`W` forward, `S` reverse, `A`/`D` drive+steer simultaneously by refreshing active throttle under single-key-repeat terminals, `C` re-center steering, `+`/`-` adjust manual speed cap, `[`/`]` live trim visually left/right, `Space` instant E-STOP that also ends manual mode, `Q` quit; both with full stop burst and tuned `steer_trim` YAML output), with `manual_idle_timeout_s = 0.45 s` and optional RTSP camera capture (graceful fallback when unavailable or `--no-camera` for bench control-only testing), built over a reusable manual-control session interface (`set_command()`, live trim updates, and `estop()`) so the web app can drive manually with instant `keyup` stopping without duplicating protocol or safety logic.
- **FR-008**: Manual controls MUST NEVER be accepted during an active autonomous run in the app, keeping autonomous driving free of human input (Constitution Principle III).
- **FR-009**: All physical car connection, protocol, calibration, and safety parameters MUST live under a validated `car:` section in external YAML configuration (`config/default.yaml`, with `steer_trim: -21` and `manual_idle_timeout_s: 0.45` calibrated for our physical unit), rejecting invalid or out-of-range settings upfront before opening sockets or creating run directories.
- **FR-010**: The CLI (`python -m autonomous_rc_car`) MUST support `--source car`, `--dry-run`, `--manual`, `--no-camera`, `--stream-url`, `--check`, and `--check-streams` cleanly alongside existing `video` and `sim` modes, and record `raw.mp4`, `overlay.mp4`, `log.csv`, and `meta.json` at 1:1 parity when recording is enabled with an active camera stream.
- **FR-011**: Clean shutdown (`close()`) MUST join background camera/heartbeat threads safely without concurrent video decoder release deadlocks, restore terminal state if manual mode was active, send the final stop burst, and release all network and capture handles cleanly.
- **FR-012**: The containerized pipeline MUST connect directly to the car's RTSP stream (`172.16.11.1:554`) with zero host-side bridge/relay scripts and zero host packages installed, provide a `--check` network diagnostic mode testing container TCP `554` + RTSP `DESCRIBE` with actionable Local Network / Wi-Fi remediation, and expose a simple 1-command workflow (`docker compose exec` or thin launcher shortcut).
- **FR-013**: All protocol encoding, calibration math, camera freshness/timeout/routing/deadlock-free shutdown, watchdog timeout behavior, stop bursts, dry-run locking, manual session safety, and CLI/config validation MUST be verifiable offline in automated tests inside Docker without physical RC car hardware connected.
- **FR-014**: Manual mode MUST run the same lane detection as autonomous driving on the camera picture, only to draw it on the video; it never steers. The command line does this when recording; the web app does it for the live view.
- **FR-015**: `--check-streams` MUST print the picture size and new pictures per second of the configured stream and of the usual neighboring stream names.
- **FR-016**: E-STOP MUST stop the car and end the run, in autonomous and in manual mode alike. Once a run on the car has ended for any reason (E-STOP, Stop, quit, `Ctrl+C`, time limit, stream loss or error), the car MUST receive only neutral-stop commands until autonomous or manual driving is started again. Commands calculated before the stop but not yet sent MUST be discarded.

### Key Entities

- **CarConfiguration**: Validated external settings under `car:` governing stream URL, UDP host/port, heartbeat frequency, watchdog & stream timeouts, stop-burst count/interval, 16-byte packet template & byte offsets, steering calibration (`invert`, `trim`, `center`, `half_range`, byte bounds), throttle calibration (`stop`, `deadband`, `max`), and manual defaults (`manual_speed_pct`, `manual_idle_timeout_s`).
- **ControlPacket**: Validated 16-byte hardware command frame encoding calibrated steering and throttle bytes plus its XOR checksum.
- **Camera source**: Delivers the freshest camera picture, detects stream loss and shuts down cleanly.
- **Car sender**: Sends commands with a steady heartbeat, startup arming, watchdog, dry-run silence, live trim changes and repeated neutral-stop bursts.
- **Manual session**: Turns keys or app inputs into safe commands, used by the terminal and the web app.
- **Direct connection and launcher**: Docker connects straight to the car (`172.16.11.1:554`), with a `--check` command and the short `./drive.sh` launcher.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Generated 16-byte control packets match the `naomital/my-car-control` byte layout, steering/throttle calibration (`steer_trim = -21` yielding neutral byte `107`), manual reverse mirroring, clamping, and XOR checksum rules with **100% accuracy** across neutral, full-left, full-right, inverted, trimmed, deadband, capped-max, and manual-reverse test cases.
- **SC-002**: On `stop()`, `close()`, or watchdog expiration (`watchdog_timeout_s`), the actuator reverts to neutral stop (`Wheel = 50%`, `Speed = 0%`) and transmits **100% of the configured `stop_burst_count`** neutral-stop packets within the expected burst window (and transmits 5 neutral arming packets on live startup).
- **SC-003**: Under `--dry-run`, **0** UDP control packets are transmitted to the car while live camera frames, perception overlays, and `log.csv` still run and record at full 1:1 parity.
- **SC-004**: The live camera reader discards stale queued frames, fails fast (`<= 2.0 s`) with actionable errors on unreachable/refused RTSP hosts, terminates within `stream_timeout_s` (+ bounded grace) on stream stalls, and closes real video capture instances cleanly in `< 3.0 s` with zero thread deadlocks.
- **SC-005**: Interactive manual mode reliably drives forward (`W`), reverses (`S`), steers left/right simultaneously while moving (`A`/`D`), re-centers (`C`), adjusts speed cap (`+`/`-`) and live steering trim (`[`/`]`), auto-returns to neutral stop after `manual_idle_timeout_s` (`0.45 s`), triggers immediate E-STOP (`Space`) that ends manual mode, and works both with a live camera (recording) and without a camera (`--no-camera` / unavailable stream fallback).
- **SC-006**: End-to-end `--source car` autonomous pipeline execution against a local loopback stream + UDP receiver achieves **>= 30 FPS** processing inside Docker (on recorded `4.mp4` pictures) with 100% 1:1 `raw.mp4`/`overlay.mp4`/`log.csv` parity.
- **SC-007**: `--check` accurately diagnoses direct container TCP `554` + RTSP `DESCRIBE` status, and the 1-command workflow executes `sim`, `car --dry-run`, and `car` flows cleanly inside Docker with zero host Python scripts or packages.
- **SC-008**: Invalid `car:` YAML configurations fail fast upfront, and the `005-car-bridge` tests pass together with the rest of the test suite inside Docker.
- **SC-009**: In at least 50 stops at different moments of an autonomous run, and in manual mode with a driving key still held, checked with a stand-in for the car, **0** driving commands are sent after the first stop command, and the first stop command is still sent in under 0.2 s.

## Assumptions

- **Starter hardware protocol:** Uses the verified `naomital/my-car-control` Wi-Fi FPV RC car protocol (`rtsp://172.16.11.1/live/ch00_1` and UDP `172.16.11.1:23458`, 16-byte XOR-checksum packet); the car's USB port is power/charging-only.
- **macOS Local Network permission:** On macOS 15+, Docker Desktop requires Local Network permission (`System Settings → Privacy & Security → Local Network → Docker ON`) to dial LAN TCP endpoints like `172.16.11.1:554` directly.
- **Per-car calibration:** The fallback in the code is `steer_trim = 0`; `config/default.yaml` carries `-21` for the car now in use (`steer_invert: false`). A new car needs its own value. [003-driving-controller](../003-driving-controller/spec.md) learns a small drift by itself, up to 12% of full steering.
- **Full steering range:** `config/default.yaml` uses `steer_half_range: 127` (the fallback in the code is `64`). It works on the real car (owner's check, 2026-12-26).
- **Low-delay receiver:** Tested with a stand-in camera on the computer itself. How much delay it saves on the real car is not recorded here.
- **Watchdog:** A watchdog stop only means that commands were late. The same run may go on when fresh commands arrive, as today; FR-016 does not apply to it.
- **Out of scope:** The smartphone and desktop screen belongs to [006-web-app](../006-web-app/spec.md), and lap counting to [002-lane-perception](../002-lane-perception/spec.md).
