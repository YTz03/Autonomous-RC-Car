# Research & Technical Decisions: `003-driving-controller`

**Date**: 2026-12-13 | **Feature**: [spec.md](./spec.md)

## 1. Empirical `002` Perception Distributions (`4.mp4` & `8.mp4`)
Measured across the on-track driving segments of both provided FPV videos inside `autonomous-rc-car`:
- **`data/videos/4.mp4`** (`frames 0..674`, `0` invalid):
  - `offset_m`: `p5 = -0.178`, `p50 = -0.016`, `p95 = +0.112`, `max|.| = 0.370` m
  - `heading_rad`: `p5 = -0.411`, `p50 = -0.005`, `p95 = +0.603`, `max|.| = 0.769` rad
  - `curvature`: `p5 = -0.782`, `p50 = +0.146`, `p95 = +1.373`, `max|.| = 2.634` 1/m
  - `confidence`: `min = 0.48`, `p10 = 0.69`, `p50 = 0.98`, `p90 = 1.00`
- **`data/videos/8.mp4`** (`frames 0..1454`, `0` invalid):
  - `offset_m`: `p5 = -0.183`, `p50 = -0.032`, `p95 = +0.116`, `max|.| = 0.263` m
  - `heading_rad`: `p5 = -0.475`, `p50 = +0.229`, `p95 = +0.662`, `max|.| = 0.878` rad
  - `curvature`: `p5 = -1.317`, `p50 = +0.243`, `p95 = +1.780`, `max|.| = 2.846` 1/m
  - `confidence`: `min = 0.05`, `p10 = 0.69`, `p50 = 0.81`, `p90 = 0.99`

## 2. Steering Law: Stanley + Curvature Feedforward
- **Decision**: Compute desired steering angle in radians:
  $$\delta = \arctan(k_{\text{offset}} \cdot \text{offset\_m}) + k_{\text{heading}} \cdot \text{heading\_rad} + k_{\text{curvature}} \cdot \text{curvature}$$
  and map to `[0.0, 100.0]` (`0%` = full left, `50%` = straight, `100%` = full right):
  $$\text{wheel}_{\text{raw}} = 50.0 - 50.0 \cdot \text{clip}\left(\frac{\delta}{\text{max\_steer\_rad}}, -1.0, 1.0\right)$$
- **Rationale**: `arctan(k_offset * offset_m)` smoothly saturates large lateral offsets without harsh clipping or integral windup, `k_heading * heading_rad` aligns the car parallel to the road, and `k_curvature * curvature` anticipates turns before lateral drift builds up.
- **Alternatives considered**: Raw PID (integral windup during sharp bends or `FAILSAFE_STOP` recovery); lookup tables (brittle across track geometries); learned neural policies (violates KISS and lacks deterministic bounds).

## 3. Speed Modulation Law
- **Decision**: Compute base target forward speed via smooth hyperbolic reduction:
  $$\text{speed}_{\text{raw}} = \text{min\_speed} + \frac{\text{max\_speed} - \text{min\_speed}}{1.0 + k_{sc} |\text{curvature}| + k_{so} |\text{offset\_m}| + k_{ss} \frac{|\text{wheel}_{\text{target}} - 50.0|}{50.0}}$$
  When `min_confidence <= confidence < caution_confidence`, enter `CAUTION` and linearly scale speed down toward `0.5 * speed_raw` while capping below mid-range cruise speed.
- **Rationale**: Monotonically slows down for sharp turns, large off-center recoveries, and uncertain detections without ever commanding reverse (`speed >= 0`).

## 4. Anti-Chatter Smoothing, Rate Limiting & `dt`-Safe Fail-Safe
- **Decision**:
  - **Safe `dt`**: Use nominal `1/30 s` on the first frame or when `dt <= 0` / non-finite; clamp `dt <= 0.25 s` so stream stalls never cause runaway ramps.
  - **Steering smoothing**: EMA (`steer_smoothing = 0.45`) followed by rate limiting (`max_steer_rate_per_s = 220.0 %/s`) to suppress high-frequency perception chatter while preserving crisp cornering.
  - **Asymmetric speed ramps**: `max_accel_rate_per_s = 120.0 %/s` (smooth throttle recovery from stops) and `max_decel_rate_per_s = 250.0 %/s` (fast braking into corners).
  - **Immediate Fail-Safe (`FAILSAFE_STOP`)**: Whenever `valid = False`, `confidence < min_confidence`, or any perception/timestamp input is non-finite, immediately emit `DrivingCommand(wheel=50.0, speed=0.0, state="FAILSAFE_STOP")` and reset `_prev_wheel = 50.0`, `_prev_speed = 0.0` so recovery ramps cleanly from zero.

## 5. Gate 2a Overlay Corner Box
- **Decision**: Extend `LaneOverlayRenderer` (`show_controls=True` by default) to draw a compact semi-transparent dark top-left card displaying crisp `Wheel: XX%` and `Speed: YY%` text alongside `002`'s yellow center line. When `debug_overlay=True`, position the diagnostic HUD cleanly below the controls card and include `cmd.state` (`DRIVING` / `CAUTION` / `FAILSAFE_STOP`).

## 6. Closed-Loop Kinematic Verification
- **Decision**: Include a 2D kinematic bicycle simulation test in `tests/unit/test_controller.py` verifying straight off-center convergence (`offset -> 0`) and circular curve tracking without oscillation or lane exit, proving closed-loop stability ahead of `004-fpv-simulator`.
