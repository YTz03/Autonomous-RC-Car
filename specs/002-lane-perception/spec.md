# Feature Specification: Real-Time Lane & Center-Line Perception

**Feature Branch**: `002-lane-perception`
**Created**: 2026-12-13
**Status**: Draft

> The detector built for this spec (`LaneDetector`) was replaced by `RoadDetector`.
**Input**: User description: "002-lane-perception: Real-time lane and center-line detection from FPV frames (any source: recorded video, simulator, or live car), computing lateral offset, heading error, curvature, and confidence, and drawing the lane center line in yellow on the overlay video (Gate 2a part 1)."

## Clarifications

### Session 2026-12-13

- Q: Which track color styles should lane perception support? → A: Support both polarities (dark lines on a light/white mat like `4.mp4`/`8.mp4`, and light/red markings on a dark mat like the assignment PDF photo), auto-detected or selectable in configuration.
- Q: Which line should be treated as the target lane center line by default? → A: Center on the whole road by default (between the two outer solid lines / along the dashed center line), with single-lane left/right selectable in configuration.
- Q: How should the CLI behave once lane perception is wired in? → A: Enable lane perception and clean yellow center-line overlay by default in CLI runs, with an optional `--debug-overlay` flag (and config toggle) for extra boundary/confidence visuals.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Detect Lane Center Line on Any FPV Frame & Draw Yellow Overlay (Priority: P1)

As a student demonstrating Gate 2a, I want the system to analyze every frame from an FPV video source in real time, locate the lane's center line, and draw that center line in yellow onto the recorded overlay video so that I can visually verify the car's eyes track the road accurately.

**Why this priority**: Real-time computation and yellow marking of the lane center line on a provided FPV video is the core visual deliverable of Gate 2a and the prerequisite for steering control (`003`).

**Independent Test**: Can be fully tested by running the `001` pipeline with lane perception and overlay plugged in on `data/videos/4.mp4` and `data/videos/8.mp4` inside the container, and verifying that `overlay.mp4` displays a continuous yellow center line following the track while maintaining 1:1 frame-to-CSV parity.

**Acceptance Scenarios**:

1. **Given** a recorded FPV video (`data/videos/4.mp4` or `data/videos/8.mp4`) and default perception settings, **When** the pipeline processes the video end-to-end, **Then** the perception stage produces valid center-line coordinates on at least 90% of frames and the overlay stage renders the center line in bright yellow at the input video's original resolution.
2. **Given** any compliant frame source (recorded video, synthetic test frames, future simulator, or future live car), **When** frames are passed into the perception stage, **Then** detection operates identically without inspecting which source produced the frame or hard-coding a specific track layout.

---

### User Story 2 - Output Geometric Driving Cues & Confidence for Downstream Control (Priority: P1)

As a developer building the driving controller (`003`), I want each processed frame to emit lateral offset, heading error, path curvature, validity, and confidence (`0.0–1.0`) using a consistent sign convention so that steering and speed laws can drive smoothly without touching perception internals.

**Why this priority**: Geometric cues (`offset_m`, `heading_rad`, `curvature`, `confidence`) are the exact interface between perception (`002`) and control (`003`). Without accurate signs and magnitudes, autonomous steering cannot work.

**Independent Test**: Can be fully tested by feeding synthetic straight, off-center, and curved lane frames with known ground-truth geometry into perception and asserting exact sign direction and bounded magnitude accuracy.

**Acceptance Scenarios**:

1. **Given** a frame where the car is centered and aligned with a straight lane, **When** perception evaluates the frame, **Then** it reports `valid = true`, high confidence (`>= 0.7`), near-zero lateral offset, near-zero heading error, and near-zero curvature.
2. **Given** a frame where the lane center lies to the left (or right) of the car or curves left (or right), **When** perception evaluates the frame, **Then** `offset_m`, `heading_rad`, and `curvature` report consistent positive-left / negative-right signs matching the vehicle coordinate convention.

---

### User Story 3 - Handle Single-Boundary Visibility, Curves, Glare, Blur, and Temporary Lane Loss (Priority: P2)

As a race operator, I want lane perception to fall back cleanly when one lane edge leaves the frame on sharp bends, smooth out frame-to-frame jitter, ignore off-track room clutter, and signal lane loss after a brief hold window so that brief glare or sharp turns do not cause sudden loss or erratic steering.

**Why this priority**: Real FPV videos from the track mat include tight hairpins (where one line leaves the camera view), indoor floor reflections, motion blur, and background furniture.

**Independent Test**: Can be fully tested with synthetic frames that mask out one boundary, add glare/noise/clutter outside the road region, and feed consecutive blank/obstructed frames to verify bounded fallback error, smoothing, and clean transition to `valid = false`.

**Acceptance Scenarios**:

1. **Given** a frame where only the left (or only the right) lane boundary is visible, **When** perception evaluates the frame, **Then** it estimates the lane center line using the configured lane-width prior and reports `valid = true` with reduced confidence compared to a two-boundary detection.
2. **Given** a sequence of valid frames followed by consecutive blank or fully obstructed frames, **When** the obstruction exceeds the configured `hold_frames` limit, **Then** perception transitions cleanly to `valid = false` and `confidence = 0.0` (with decaying confidence during the hold window).
3. **Given** bright reflections or light-colored objects outside the road region (such as walls, desks, or papers next to the mat), **When** perception evaluates the frame, **Then** off-road clutter is excluded from lane fitting.
4. **Given** a frame where the car is significantly off-center while rounding a tight curve (even with only one outer line plus dashed center, or one outer line alone), **When** perception evaluates the frame, **Then** it preserves genuine road curvature and reconstructs a smooth, continuous curved center line hugging the true road center without flattening into a straight line or drifting sideways.
5. **Given** an adjacent parallel track loop or neighboring lane marking visible on the same mat near the ego lane, **When** perception evaluates the frame, **Then** it stays locked onto the ego lane using solid-vs-dashed structure, adaptive road width, and temporal continuity without snapping onto the neighboring loop.

---

### User Story 4 - Configure Perception Externally for Lighting & Track Changes (Priority: P2)

As a student preparing for a new track layout or room lighting, I want to adjust perception settings (such as road region, lane mode, lane-width prior, marking sensitivity, smoothing factor, and hold window) via external configuration and verify invalid settings fail fast before a run starts.

**Why this priority**: The assignment notes that the actual race track and lighting may change; keeping thresholds and lane-mode selection external satisfies KISS and avoids editing code on race day.

**Independent Test**: Can be fully tested by loading default and overridden perception configs (including valid and invalid values such as negative lane width or out-of-range smoothing factors) and verifying fail-fast validation errors.

**Acceptance Scenarios**:

1. **Given** an external configuration specifying `lane_mode` (full road vs. single lane), `lane_width_m`, and sensitivity thresholds, **When** configuration is loaded, **Then** perception uses those values without code modifications.
2. **Given** invalid perception settings (such as `lane_width_m <= 0`, `hold_frames < 0`, or invalid smoothing factor outside `[0, 1]`), **When** configuration is validated, **Then** the system rejects the configuration immediately with a clear, human-readable error naming the invalid setting.

---

### User Story 5 - Optional Diagnostic Visual Overlay (Priority: P3)

As a developer tuning thresholds inside the headless container, I want an optional diagnostic overlay toggle that draws detected boundary lines, road region, and detection confidence onto `overlay.mp4` so that I can visually inspect why a frame succeeded or failed without needing a desktop window.

**Why this priority**: Because all execution happens inside a headless container without desktop windows, baking an optional debug view into `overlay.mp4` makes tuning fast and observable.

**Independent Test**: Can be fully tested by running perception + overlay with the diagnostic flag enabled and disabled and confirming boundary/HUD indicators appear only when enabled while the yellow center line appears in both modes.

**Acceptance Scenarios**:

1. **Given** diagnostic overlay mode is enabled, **When** frames are rendered to `overlay.mp4`, **Then** the frame displays the yellow center line plus detected left/right boundaries, road region outline, and numeric confidence/validity status.
2. **Given** diagnostic overlay mode is disabled (default), **When** frames are rendered, **Then** the frame cleanly displays the yellow center line without extra debug clutter.

---

### Edge Cases

- **Blank or fully obstructed frame**: On the first frame with no prior history, immediately returns `valid = false`, `confidence = 0.0`, and draws no yellow center line; after valid frames, holds cleanly up to `hold_frames` before clearing.
- **Sharp hairpin where one boundary disappears**: Uses the remaining visible boundary plus `lane_width_m` prior to reconstruct the center line.
- **Indoor glare and perpendicular start/finish markings**: Rejects horizontal/cross-track blobs and adapts to moderate room brightness changes so detection remains stable.
- **Different input video resolutions**: Scales processing consistently regardless of whether the source delivers `640x480`, `848x478`, or another resolution, and always renders the yellow center line back onto the original resolution frame.
- **Off-track white objects**: Restricted road region and geometric plausibility checks prevent room furniture or floor tiles from pulling the center line off the track.
- **Adjacent parallel track loops on the same mat**: Solid-vs-dashed structure, triplet-locked adaptive road width, and frame-to-frame temporal continuity prevent pairing an outer edge with a neighboring loop.
- **Off-center steep curves**: Predictive curve tracing and perpendicular normal-vector offsets keep the center line curved and aligned with the road center even when the car is far off-center.
- **Mid-run shadows and picked-up/flipped camera segments (`4.mp4` ~frames 685–818)**: Temporal polarity hysteresis prevents mid-run polarity flips in `auto` mode, and an ROI obstruction density guard suppresses blob-filled non-track frames.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Perception MUST implement the `PerceptionStage` contract from `001-core-pipeline` so it works identically across recorded videos, future simulators, and future live cameras without source-specific branching or hard-coded track geometry.
- **FR-002**: Perception MUST detect lane markings across both track polarities — dark solid/dashed markings on a light/white track mat (`4.mp4`, `8.mp4`) and light/colored markings (including red/white curbs) on a dark track mat — supporting both automatic polarity detection (with temporal luminance hysteresis and an ROI obstruction-density guard to prevent mid-run flips) and explicit `track_polarity` selection (`auto`, `dark_on_light`, `light_on_dark`) to compute a lane center line in vehicle-relative coordinates.
- **FR-003**: For each frame, perception MUST return a `LanePerceptionResult` populated with `valid`, `confidence` in `[0.0, 1.0]`, `center_line_px` (pixel coordinates in original frame dimensions when valid), `offset_m`, `heading_rad`, and `curvature`, adhering to positive-left / negative-right sign conventions.
- **FR-004**: When only one outer lane boundary is detected (alone or with the dashed center line), perception MUST reconstruct the curved lane center using perpendicular normal-vector offsets (`_offset_curve_normal`) and measured `dashed_solid` separation (rather than naive horizontal shifts), reporting reduced confidence when only a single boundary is visible.
- **FR-005**: Perception MUST maintain temporal lane-identity continuity across frames, adaptively lock road width from observed triplets to reject adjacent parallel track loops, smooth polynomial estimates across consecutive valid frames, and hold the last valid estimate for at most `hold_frames` frames with decaying confidence before reporting `valid = false` and `confidence = 0.0`.
- **FR-006**: Perception MUST center on the whole road by default (between the two outer boundaries / along the dashed center line) and support configurable `lane_mode` (`road`, `right_lane`, `left_lane`) for single-lane centering.
- **FR-007**: Overlay rendering MUST implement the `OverlayStage` contract from `001-core-pipeline` and draw a smooth, continuous curved bright-yellow polyline starting at the bottom of the frame and clamped strictly to the observed visible road span (zero off-road extrapolation hooks) onto a copy of the original-resolution frame whenever `valid` is true.
- **FR-008**: Overlay rendering MUST support an optional diagnostic mode (off by default, toggleable via configuration or CLI `--debug-overlay`) that additionally renders detected lane boundaries, road region, and detection confidence/status text.
- **FR-009**: All perception parameters (processing size, road region, `track_polarity`, marking sensitivity, `lane_mode`, `lane_width_m`, smoothing, `hold_frames`, diagnostic toggle) MUST be loaded from external configuration and validated upfront before starting a run.
- **FR-010**: The CLI entry point MUST enable lane perception and clean yellow center-line overlay by default when running on a video source (preserving neutral `wheel = 50%`, `speed = 0%` until `003-driving-controller` is added), and MUST expose `--debug-overlay` for diagnostic visuals.
- **FR-011**: Processing throughput for perception + yellow center-line overlay MUST run in real time on a standard laptop CPU inside the project container (`>= 30 FPS` at standard FPV resolutions).

### Key Entities

- **LanePerceptionResult**: Per-frame output (`valid`, `confidence`, `center_line_px`, `offset_m`, `heading_rad`, `curvature`) consumed by control and overlay stages.
- **LaneCenterPath**: Internal geometric representation of the detected lane center and boundaries used for smoothing, hold fallback, and back-projection onto the original image.
- **PerceptionConfiguration**: Validated external settings controlling region of interest, `track_polarity`, marking sensitivity, geometry scaling, `lane_mode`, `lane_width_m`, smoothing, `hold_frames`, and `debug_overlay`.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On the on-track driving segments of both provided real FPV videos (`data/videos/4.mp4` frames `0..674` before pickup, and `data/videos/8.mp4` all `1455` frames), perception achieves **>= 90%** valid detection rate (`valid = true` with `confidence >= 0.4`), **0** mid-run polarity flips, anti-jitter smoothness (`median_d1 <= 8.0 px` and `mean_d2 <= 10.0 px`), genuine curve fidelity (`max |curvature| >= 0.5`), and **100%** 1:1 frame-to-CSV parity in `001`'s recorder.
- **SC-002**: On synthetic ground-truth frames across both track polarities (dark-on-light and light-on-dark: centered straight, left/right offset, left/right curves, and combined off-center + tight curve), perception reports **100%** correct signs for `offset_m`, `heading_rad`, and `curvature`, preserves genuine curvature magnitude (`>= 0.25` on `curve_k = 0.7`), and achieves mean centered lateral error **<= 10%** of lane width.
- **SC-003**: On synthetic single-boundary frames (one edge masked, including off-center + curved) and neighboring-loop distractor frames, perception reconstructs the center line within **<= 15%** of lane width (single-boundary) and **<= 10%** (with distractor loop ignored).
- **SC-004**: On consecutive blank/obstructed frames, perception transitions to `valid = false` and `confidence = 0.0` strictly within `hold_frames + 1` frames.
- **SC-005**: End-to-end perception + yellow center-line overlay + recording runs at **>= 30 FPS** inside the project container on `848x478` FPV videos (`4.mp4` and `8.mp4`).
- **SC-006**: All automated unit and integration tests for `002-lane-perception` pass alongside all existing `001-core-pipeline` tests inside the project container with zero regressions.

## Assumptions

- **Scope boundary (`002` vs. `003`)**: `002-lane-perception` owns lane detection, geometric outputs, and drawing the yellow center line; computing actual steering (`Wheel %`) and throttle (`Speed %`) plus rendering `Wheel`/`Speed` text belongs to `003-driving-controller`. When run via CLI after `002`, the pipeline uses neutral control (`wheel = 50%`, `speed = 0%`) until `003` is plugged in.
- **Default lane mode & polarity**: Defaults to whole-road centering (`road` mode) and automatic track polarity detection (`auto`) so it works seamlessly on both `4.mp4`/`8.mp4` (black-on-white) and dark-mat competition tracks while allowing explicit overrides in configuration.
- **Algorithm selection deferred**: Specific image-processing techniques (color spaces, perspective transforms, line-fitting methods) are chosen during `/speckit-plan` after inspecting sample frames from `4.mp4` and `8.mp4`.
