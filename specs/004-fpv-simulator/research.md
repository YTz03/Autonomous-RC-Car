# Research & Technical Decisions: `004-fpv-simulator`

**Date**: 2026-12-13 | **Feature**: [spec.md](./spec.md)

## 1. Rendering Architecture: Flat-World Ground-Plane Homography
- **Decision**: Pre-render each closed-loop track (or loaded custom top-down mat photo) onto a metric top-down 2D `map_canvas`. On each step, compute the exact 3×3 pinhole ground-plane homography mapping image pixels `(u, v)` to world ground coordinates `(x, y)` from the car pose `(x, y, yaw)` and camera extrinsics/intrinsics (`cam_height_m=0.095`, `cam_pitch_deg=3.0`, `cam_hfov_deg=78.0` (calibrated to match `4.mp4`'s horizon at ~44% height)), warp via `cv2.warpPerspective`, composite a classroom horizon/wall gradient above the horizon line `v_horizon`, and apply mild seeded realism (subtle Gaussian blur, sensor noise, brightness shift, tiny pitch/yaw jitter) when `realism=True`.
- **Rationale**: Zero GPU, zero new dependencies, `> 150 FPS` headless on CPU, matches `4.mp4`/`8.mp4` flat-mat perspective geometry directly, and seamlessly supports real top-down mat photos (`custom_mat_path`).
- **Alternatives considered**: DonkeyCar/Unity, Webots, Gazebo, PyBullet (heavy/GPU-dependent, harder to match our exact classroom mat, and slower for headless `005` batch tuning — see `docs/SIM_REVIEW.md`).

## 2. Vehicle Dynamics & Latency Queue
- **Decision**: Integrate a kinematic bicycle model with 4 substeps per frame (`dt = 1 / fps`), first-order steering lag (`steer_lag_s=0.06`), first-order speed lag (`speed_lag_s=0.12`), and a FIFO command latency queue (`latency_s=0.04`). Map `Wheel %` (`0%` = `+max_steer_rad` left, `50%` = `0`, `100%` = `-max_steer_rad` right) and `Speed %` (`[0..100] -> [0..max_speed_mps]`, no reverse).
- **Rationale**: Captures the real mini RC car's Ackermann turning radius, servo/motor lag, and Wi-Fi command delay so controllers tuned in simulation transfer reliably to the physical car (`006`).

## 3. Built-In Closed-Loop Tracks (`oval`, `s_curve`, `hairpin`) & Custom Mat Loader
- **Decision**: Generate 3 smooth closed-loop tracks parameterized in meters:
  - `oval` (`~7.2 m` perimeter, `R = 0.60 m` ends)
  - `s_curve` (`~9.0 m` perimeter, smooth periodic kidney/S-bend, `R_min >= 0.45 m`)
  - `hairpin` (`~10.0 m` perimeter, straight + sweeping turn + tight bend, `R_min >= 0.42 m`)
  All are comfortably navigable by a `0.16 m` wheelbase mini RC car (`R_turn_min ≈ 0.21 m`) with `lane_width_m = 0.30 m`. Optional `custom_mat_path` loads any top-down PNG/JPG scaled to `custom_mat_width_m`.

## 4. Ground-Truth Lap, Lateral Error & Lane-Exit Telemetry
- **Decision**: Represent each track centerline as a dense 600-point closed polyline with cumulative arc length `s_arc`. Increment `laps_completed` on forward wrap-around past `0` only after crossing `> 50%` of the lap (preventing start-line jitter double counts). Count `lane_exits` once per off-track excursion (`|offset_m| > 0.5 * lane_width_m` with small reentry hysteresis) alongside `off_track_frames`, `mean_abs_offset_m`, `max_abs_offset_m`, and `passed_min_goal` (`laps_completed >= 1 and lap_times_s[0] < 60.0 and lane_exits == 0`).

## 5. Seamless `001` Pipeline Integration
- **Decision**: `FpvSimulator` implements both `FrameSource` (`read()` renders current pose up to `max_duration_s`) and `CommandSink` (`send(cmd)` enqueues command, steps physics by `1/fps`, updates telemetry; `stop()` zeros throttle; `close()` marks closed). This lets `Pipeline` run the exact unchanged `002` + `003` stack without source-specific branching.
