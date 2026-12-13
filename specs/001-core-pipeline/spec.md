# Feature Specification: Core Pipeline, Contracts, Configuration & Run Recorder

**Feature Branch**: `001-core-pipeline`
**Created**: 2026-12-13
**Status**: Draft
**Input**: User description: "001-core-pipeline: Shared Contracts, Configuration & Run Recorder — common interfaces for frame input and Wheel/Speed command output, external configuration with validation, video file reader, source-agnostic pipeline loop, and per-run recording of original video, overlay video, and <time, frame, wheel, speed> CSV at the original video frame rate."

## Clarifications

### Session 2026-12-13

- Q: When a 60-second race time limit is enabled, which clock should the timer use? → A: Source / video time — stop when the frame's timestamp reaches the configured duration limit.
- Q: What should the default run duration limit be when the user doesn't specify one? → A: Unlimited by default for all runs unless a time limit is explicitly provided.
- Q: How should each recorded run folder and its files be named by default? → A: Save inside `runs/<timestamp>_<source>/` (configurable base directory) with `raw.mp4`, `overlay.mp4`, `log.csv`, and `meta.json`.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Process Recorded FPV Video Through a Source-Agnostic Pipeline (Priority: P1)

As a student or developer, I want to run a recorded FPV video through a complete driving pipeline using default neutral stages so that I can verify frames flow end-to-end from video input to overlay output and command generation before adding lane detection or control logic.

**Why this priority**: This is the foundational backbone of the project. Without a working end-to-end loop connecting frame acquisition, processing stages, and command output, neither Gate 2a (video overlay) nor Gate 2b (simulator) nor the real car can run.

**Independent Test**: Can be fully tested by launching the pipeline on a provided FPV video (such as `data/videos/4.mp4` or `data/videos/8.mp4`) with default neutral stages and verifying that every frame is read in sequence, processed without errors, and produces a valid neutral command (`wheel = 50%`, `speed = 0%`).

**Acceptance Scenarios**:

1. **Given** a valid recorded FPV video file and default configuration, **When** a user runs the pipeline on that video, **Then** every frame from index `0` to `N - 1` is read in order with monotonically increasing timestamps matching the video's native frame rate and completes with a summary of frames processed and average processing rate.
2. **Given** the pipeline is running with default pass-through stages (no perception or control algorithms attached yet), **When** each frame is processed, **Then** the pipeline produces a valid neutral command (`wheel = 50%`, `speed = 0%`) and passes the unmodified frame through to the overlay and recording stages.

---

### User Story 2 - Record Complete Per-Run Artifacts at Native Frame Rate (Priority: P1)

As a student preparing race and gate submissions, I want every enabled run to save the unmodified original video, the overlay video, a command CSV (`time,frame,wheel,speed`), and a run metadata summary in an isolated run folder so that I can inspect, replay, and submit complete race evidence.

**Why this priority**: Recording the original video, overlay video, and `<time, frame, wheel, speed>` CSV at the original video frame rate is an explicit mandatory assignment deliverable (To-Do #9) and is required to verify Gate 2a and all future races.

**Independent Test**: Can be fully tested by running the pipeline on a sample video with recording enabled and verifying that a dedicated run directory is created containing a readable original video, a readable overlay video, a metadata summary, and a CSV whose row count, timestamps, and frame indices match the input video 1:1.

**Acceptance Scenarios**:

1. **Given** recording is enabled and a video of `N` frames at native rate `F` frames per second is processed, **When** the run finishes, **Then** the run directory contains the original video, the overlay video (both with `N` frames at rate `F` and original resolution), a metadata summary, and a CSV file with header `time,frame,wheel,speed` and exactly `N` data rows (`frame` from `0` to `N - 1`).
2. **Given** two runs are executed one right after another (even within the same second), **When** both runs save their artifacts, **Then** each run receives a distinct run directory and neither run overwrites the other's files.
3. **Given** a live or fast-paced source skips processing a frame to stay current, **When** recording is active, **Then** the original video still captures every source frame and the command CSV records a row for every captured frame so frame-rate parity is preserved.

---

### User Story 3 - Configure Runs Externally with Validation (Priority: P2)

As a non-CS student or developer, I want to adjust run settings (such as input video path, recording toggle, playback pacing, and time limits) in an external configuration file or simple overrides without editing code, and get clear error messages if a setting is invalid.

**Why this priority**: External configuration keeps the project simple (KISS) and prevents magic numbers in code, while upfront validation catches typos before a race or demo fails mid-run.

**Independent Test**: Can be fully tested by loading default settings, applying an override configuration, and passing invalid values (such as a negative frame rate, missing video path, or speed limit above 100%) to verify clear, human-readable validation errors before the pipeline starts.

**Acceptance Scenarios**:

1. **Given** a default configuration and a user override specifying a custom video path and time limit, **When** configuration is loaded, **Then** overridden values take effect while unspecified settings retain their defaults.
2. **Given** a configuration containing invalid values (such as a negative speed limit, a wheel trim outside valid bounds, or a non-existent override file), **When** the user starts a run, **Then** the system rejects the configuration immediately with a human-readable message naming the invalid setting and does not create partial run artifacts.

---

### User Story 4 - Plug In Interchangeable Frame Sources and Command Sinks (Priority: P2)

As a developer building perception, simulation, and car drivers in parallel, I want frame sources and command sinks to follow a single shared contract so that future perception and control modules work identically across recorded videos, the simulator, and the physical RC car.

**Why this priority**: Source-agnostic decoupling is a core architectural requirement of the assignment and constitution, allowing later features (`002`–`006`) to plug in without rewriting the pipeline loop.

**Independent Test**: Can be fully tested by running the pipeline with two different compliant frame sources (a video file source and a synthetic in-memory test source) and verifying identical pipeline behavior, command bounds, and output artifact structure without changing pipeline code.

**Acceptance Scenarios**:

1. **Given** any frame source conforming to the shared input contract and any command sink conforming to the shared output contract, **When** the pipeline executes, **Then** the pipeline operates identically without inspecting which concrete source or sink is attached.
2. **Given** a frame source that emits frames with varying resolutions or non-integer frame rates (such as 24.98 FPS or 25.04 FPS), **When** the pipeline runs and records, **Then** the pipeline preserves the source's resolution, frame indices, and native timestamps without assuming fixed dimensions or integer frame rates.

---

### User Story 5 - Enforce Safe Command Bounds, Time Limits, and Clean Shutdown (Priority: P3)

As a race operator, I want the pipeline to enforce valid `wheel` (`0–100%`) and `speed` (`0–100%`, no reverse) bounds, honor an optional run duration limit (such as 60 seconds), and always send a final neutral stop command and finalize recordings on stop or error.

**Why this priority**: Enforcing command invariants and guaranteed clean shutdown at the core pipeline level protects both data integrity and future physical car hardware.

**Independent Test**: Can be fully tested by injecting out-of-range commands from a test stage, triggering an early stop or simulated stage error mid-run, and verifying that recorded commands stay within `[0, 100]`, a final stop command (`wheel = 50%`, `speed = 0%`) is sent to the sink, and output files remain readable.

**Acceptance Scenarios**:

1. **Given** a control stage returns a command with `wheel` outside `[0, 100]` or `speed` negative or above `100`, **When** the pipeline forwards and logs the command, **Then** `wheel` is bounded to `[0, 100]` and `speed` is bounded to `[0, 100]` (never negative).
2. **Given** a run duration limit of `T` seconds is configured, **When** the source frame timestamp reaches `T` seconds, **Then** the pipeline stops cleanly, sends a final neutral stop command (`wheel = 50%`, `speed = 0%`) to the command sink, and closes all recordings cleanly.
3. **Given** an unexpected error occurs during frame processing or the user interrupts the run mid-way, **When** the pipeline exits, **Then** the command sink still receives a final neutral stop command, the frame source is closed, and all already-captured frames and CSV rows are flushed to readable files.

---

### Edge Cases

- **Missing, unreadable, or empty video file**: Reject before starting the run loop with a clear error naming the file path; do not create an empty run directory or leave dangling open files.
- **Non-integer or missing video frame rate**: Preserve fractional frame rates (e.g., `24.98`, `25.04`); if a source reports an invalid/zero frame rate, fall back to a configured default frame rate and record that fallback in the run summary.
- **Missing or malformed configuration**: Fail fast with a clear message identifying the file or field rather than silently falling back to unsafe values.
- **Perception stage returns no valid lane**: Pipeline still delivers a valid `DrivingCommand` from the control stage (or neutral stop if no control stage is attached) and continues recording without crashing.
- **Two runs started within the same second**: Ensure unique run directory names (e.g., suffix or counter) so runs never collide.
- **Recording disabled**: Pipeline runs normally and returns a `RunSummary` without creating video or CSV files on disk.
- **Real-time vs. fast pacing**: When real-time pacing is enabled on a recorded video, playback paces approximately to the video's native frame intervals; when disabled (for tests/benchmarks), it processes as fast as the hardware allows while still writing native frame timestamps to the CSV.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST define a canonical `Frame` data contract carrying image data, 0-based sequential `frame` index, and timestamp `time` in seconds relative to run start.
- **FR-002**: System MUST define a canonical `DrivingCommand` contract carrying `wheel` in `[0, 100]` (`50` = straight, `< 50` = left, `> 50` = right), `speed` in `[0, 100]` (`0` = stop, no reverse), and an execution state label.
- **FR-003**: System MUST define source-agnostic `FrameSource` (input) and `CommandSink` (output) contracts so recorded videos, simulators, and physical car drivers are interchangeable without modifying core pipeline logic.
- **FR-004**: System MUST define pluggable stage contracts for perception, control, and overlay rendering, and provide default neutral/pass-through stages so the pipeline runs standalone out of the box.
- **FR-005**: System MUST include a recorded-video `FrameSource` capable of reading standard video files frame by frame at native resolution and frame rate, supporting both real-time paced playback and unpaced fast playback.
- **FR-006**: System MUST load settings from an external default configuration, merge optional user overrides, and validate all values before starting a run, rejecting invalid settings with clear human-readable errors.
- **FR-007**: System MUST execute a sequential control loop: acquire frame -> run perception -> compute command -> enforce command bounds -> send command to sink -> render overlay -> record artifacts -> check stop/time-limit conditions.
- **FR-008**: System MUST bound every outgoing `DrivingCommand` so `wheel` is within `[0, 100]` and `speed` is within `[0, 100]` (never negative).
- **FR-009**: When recording is enabled, System MUST create a unique per-run output directory under the configured runs directory (default `runs/<timestamp>_<source>/`) containing:
  - `raw.mp4` — the unmodified original video at original resolution and frame rate,
  - `overlay.mp4` — the overlay video at original resolution and frame rate,
  - `log.csv` — a CSV log with exact header `time,frame,wheel,speed` containing one row per original frame at the original frame rate, and
  - `meta.json` — a run summary and configuration snapshot recording source, frame count, duration, average FPS, and active settings.
- **FR-010**: System MUST guarantee exact 1:1 parity between the number of frames written to the original video, the overlay video, and the number of data rows in `log.csv` (even if live processing drops/skips stale frames).
- **FR-011**: System MUST default to unlimited run duration unless a maximum duration is explicitly configured (measured against source/frame timestamp, e.g., 60 seconds for race mode) and MUST support an optional recording disable flag.
- **FR-012**: On normal completion, time-limit expiration, user stop, or unhandled error, System MUST send a final neutral stop command (`wheel = 50`, `speed = 0`) to the `CommandSink`, close the `FrameSource`, and finalize/flush all open recording files.
- **FR-013**: System MUST provide a single command-line entry point to run the pipeline on a recorded video using default or overridden configuration.

### Key Entities

- **Frame**: Single visual observation (`image`, `frame_index`, `timestamp_s`) produced by a `FrameSource`.
- **LanePerceptionResult**: Output of a perception stage for one frame (`valid` flag, optional center-line points and driving geometry) consumed by control and overlay stages.
- **DrivingCommand**: Canonical actuator command (`wheel`, `speed`, `state`) with `wheel ∈ [0, 100]` and `speed ∈ [0, 100]`.
- **FrameSource**: Contract for sequential frame providers (recorded video, simulator, live camera) exposing nominal frame rate, frame dimensions, and clean resource closing.
- **CommandSink**: Contract for command consumers (no-op sink, simulator, physical car) supporting command delivery and explicit stop.
- **PipelineConfiguration**: Validated hierarchical settings governing run inputs, pacing, time limits, and recording behavior.
- **RunRecording & RunSummary**: Per-run artifact bundle (`raw` video, `overlay` video, `log.csv`, metadata snapshot) and aggregate run metrics (`frames`, `duration_s`, `mean_fps`, `source`).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Processing any provided FPV video (`data/videos/4.mp4` and `data/videos/8.mp4`) end-to-end produces `raw` video, `overlay` video, and `log.csv` with **100% frame-to-row parity** (zero missing or extra frames/rows) and preserves the source's native FPS and frame dimensions.
- **SC-002**: Unpaced pipeline + recording overhead on a 640x480 or 848x478 video executes **faster than real-time** (average throughput >= 2x native video frame rate on the project container).
- **SC-003**: **100%** of commands forwarded to the `CommandSink` and written to `log.csv` satisfy `0 <= wheel <= 100` and `0 <= speed <= 100` (zero negative speeds), even when test stages emit out-of-range values.
- **SC-004**: **100%** of runs terminated early (by duration limit, stop signal, or injected stage error) deliver a final neutral stop command (`wheel = 50`, `speed = 0`) and leave readable, properly finalized video and CSV files.
- **SC-005**: Invalid configurations and missing/unreadable input videos are rejected in **under 1 second** with a clear error message and zero partial run directories left behind.
- **SC-006**: All automated tests covering contracts, configuration validation, pipeline lifecycle, bounds enforcement, and recording integrity pass inside the project container.

## Assumptions

- **Default pacing**: Unpaced (fast-as-possible) mode is the default for automated tests and offline processing; real-time pacing can be enabled via configuration or CLI flag for live demos.
- **Runtime clamping vs. config validation**: Invalid static configuration values are rejected upfront before starting; out-of-range runtime commands returned by a control stage are safely clamped to `[0, 100]` rather than crashing mid-run.
- **Default standalone stages**: When no perception or control feature is plugged in yet, default neutral stages pass frames through unchanged and emit `wheel = 50`, `speed = 0` so `001-core-pipeline` is independently runnable and testable.
- **Scope boundaries**: Actual lane-detection algorithms (`002`), steering/speed control laws (`003`), the FPV simulator (`004`), automated tuning/benchmarks (`005`), physical RC-car Wi-Fi camera/UDP integration (`006`), and the smartphone web UI (`007`) are explicitly out of scope of this feature and will plug into the contracts defined here.
