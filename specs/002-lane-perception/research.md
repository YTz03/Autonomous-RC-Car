# Research & Technical Decisions: `002-lane-perception`

**Date**: 2026-12-13 | **Feature**: [spec.md](./spec.md)

## 1. Empirical Observations from Real FPV Videos (`4.mp4` & `8.mp4`)
- Both sample videos are `848x478` (~16:9), `~25 FPS`.
- Unlike the assignment PDF's dark-mat photo, `4.mp4` and `8.mp4` show a **white track mat with black solid outer lines and a black dashed center line**, bordered by a **dark classroom floor**.
- The road occupies roughly the lower 45% of the frame (`y = 0.55..1.0`); the upper 55% contains desks, chairs, and people's shoes.
- On tight bends (`8.mp4` and `4.mp4`), one outer line leaves the camera view while the dashed center line and the opposite boundary stay visible; neighboring track loops also appear near far edges.
- Empirical BEV measurement on `4.mp4` (`311` symmetric frames) and `8.mp4` (`371` symmetric frames) shows the actual road width in the `240x240` BEV canvas is **~102 px median** (vs. the naive `144 px` geometric guess), and `4.mp4` ends (`~frames 685..818`) with the car picked up / tilted off-track.

## 2. Color-Agnostic Local Stripe Segmentation
- **Decision**: Downscale each frame to `320x180` (`16:9` default, scales any input resolution), crop to the road ROI (`roi_top_ratio..1.0`), and detect thin markings using **local horizontal morphological stripe contrast** rather than hardcoded color ranges:
  - **Black-Hat** (`cv2.MORPH_BLACKHAT` with a wide horizontal kernel, e.g., `(21, 1)`) highlights dark lines on a lighter mat (`4.mp4`, `8.mp4`) while suppressing the large dark floor outside the mat.
  - **Top-Hat** (`cv2.MORPH_TOPHAT`) highlights bright lines on a darker mat (PDF mat).
  - **Lab `a*`/`b*` local chroma contrast** (`abs(channel - blur(channel, (25, 1)))`) highlights colored stripes (red/white curbs, yellow, blue, orange) on any neutral or colored background.
  - In `track_polarity = "auto"`, road-region median luminance (`L*`) uses temporal hysteresis (`_ema_med_L = 0.08 * med_L + 0.92 * _ema_med_L`, switching only at `< 95.0` or `> 125.0`) to prevent mid-run polarity flips, plus an ROI obstruction density guard (`> 0.30` active mask fraction -> empty mask) to reject picked-up/hand-covered frames cleanly.
- **Rationale**: Works on black-on-white, white/red-on-dark, and arbitrary high-contrast mat/line colors without code changes, while rejecting large dark floors, walls, and uneven room illumination.
- **Alternatives considered**: Fixed HSV white/red masks (fails completely on `4.mp4`/`8.mp4` where road is white and lines are black); CNN segmentation (violates KISS, requires labeled training data).

## 3. Perspective Normalization (Bird's-Eye View Homography)
- **Decision**: Warp the binary marking mask from a configurable normalized trapezoid (`roi_top_ratio`, `trapezoid_top_width`, `trapezoid_bottom_width`) onto a `240x240` BEV canvas via `cv2.getPerspectiveTransform` / `cv2.warpPerspective`. Rather than hardcoding a single pixel road width, `LaneDetector` adapts `px_per_m` online from **triplet-locked road width** (`_est_road_w_px` clamped to `[72, 175] px`, initialized from `115 px` default until a triplet or solid pair calibrates it).
- **Rationale**: Makes converging perspective lines parallel, puts curvature and lateral offset into consistent metric units (`m`, `1/m`), and warps only a single-channel `320x180` mask (< 1 ms on CPU).
- **Alternatives considered**: Raw image-space Hough lines (distorts curvature and lateral offset near the bottom vs. horizon).

## 4. Multi-Cue Line Extraction, Temporal Scoring & Curve-Preserving Fusion
- **Decision**: Trace up to 6 distinct candidates across 16 BEV horizontal bands using predictive tangent centering (`pred_x = cur_x + dx`, `half_margin = 16`, `step_dx` clamped to `[-24, +24] px`), nearest horizontal pixel-run selection (preventing band hopping onto parallel lines), overlap deduplication, and row-continuity + gap-count classification (`is_dashed` vs. `is_solid`).
  - Score unified hypotheses (`triplet`, `solid_pair`, `dashed_solid`, `single`) using width consistency and frame-to-frame temporal continuity (`prev_x_near`).
  - In `lane_mode = "road"` (default): fuse `(L + R) / 2` and `C` over their observed span, use measured perpendicular `dashed_solid` fusion when off-center on curves, and apply perpendicular normal-vector offsets (`_offset_curve_normal`) for single-boundary fallbacks and extensions.
  - Fit a weighted quadratic polynomial $u(s) = a s^2 + b s + c$ in normalized BEV coordinates ($s \in [0, 1]$, $u$ in BEV px left-positive) with light ridge regularization (`lam_a = 0.004 / 0.025`) so real curves stay curved without flattening, and render 24 continuous points from `s = 0.0` strictly up to the EMA-smoothed observed road span `_smooth_s_max` (zero off-road extrapolation hooks).
- **Rationale**: Handles tight off-center curves where one boundary leaves the frame (`SC-002`/`SC-003`), rejects adjacent parallel track loops, and remains invariant to track layout.

## 5. Geometric Outputs, Smoothing & Hold Fallback
- **Decision**: Convert normalized BEV polynomial `u(s)` at `s_near = 0.15` into metric `offset_m` (`+` = left of car), `heading_rad` (`+` = left), `curvature` ($d^2 y / d x^2 / (1 + (dy/dx)^2)^{3/2}$, `+` = left curve), and `confidence ∈ [0, 1]`.
- Smooth polynomial coefficients with confidence-weighted EMA (`smoothing_alpha`, damped `0.55 * alpha` on single-line detections) and widening jump recovery during `HOLDING`; on zero-detection frames, hold the last valid estimate up to `hold_frames` with `0.7^k` confidence decay before emitting `valid = False, confidence = 0.0`.

## 6. Diagnostic Overlay Decoupling
- **Decision**: Add optional `debug_info: dict[str, Any] | None = None` to `LanePerceptionResult` (backwards-compatible with `001`), and implement `LaneOverlayRenderer(debug_overlay=False)` drawing bright yellow `BGR (0, 255, 255)` center polyline by default, plus optional left/right boundaries, ROI outline, and confidence/validity text when `debug_overlay=True`.
