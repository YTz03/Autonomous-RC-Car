"""Real-time Stanley + curvature autonomous driving controller."""

from __future__ import annotations

import math

from autonomous_rc_car.core_pipeline.config import ControlConfig
from autonomous_rc_car.core_pipeline.contracts import DrivingCommand, LanePerceptionResult, clamp_command

_NOMINAL_DT_S = 1.0 / 30.0
_MAX_DT_S = 0.25


class DrivingController:
    """Source-agnostic ControlStage computing Wheel % and Speed % from lane cues."""

    def __init__(self, cfg: ControlConfig | None = None) -> None:
        self.cfg = cfg or ControlConfig()
        self._state = "FAILSAFE_STOP"
        self._prev_wheel = 50.0
        self._prev_speed = 0.0
        self._last_timestamp_s: float | None = None
        self._initialized = False

    def reset(self) -> None:
        """Clear smoothing memory, timestamp history, and fail-safe state."""
        self._state = "FAILSAFE_STOP"
        self._prev_wheel = 50.0
        self._prev_speed = 0.0
        self._last_timestamp_s = None
        self._initialized = False

    def _safe_dt(self, timestamp_s: float) -> float:
        ts_finite = math.isfinite(timestamp_s)
        if self._last_timestamp_s is None or not ts_finite:
            dt = _NOMINAL_DT_S
        else:
            raw_dt = timestamp_s - self._last_timestamp_s
            if not math.isfinite(raw_dt) or raw_dt <= 0.0:
                dt = _NOMINAL_DT_S
            else:
                dt = min(raw_dt, _MAX_DT_S)
        if ts_finite:
            self._last_timestamp_s = timestamp_s
        return dt

    def update(self, perception: LanePerceptionResult, timestamp_s: float) -> DrivingCommand:
        """Compute bounded Wheel [0..100] and Speed [0..100] for the current frame."""
        cfg = self.cfg
        ts_finite = math.isfinite(timestamp_s)
        inputs_finite = (
            math.isfinite(perception.offset_m)
            and math.isfinite(perception.heading_rad)
            and math.isfinite(perception.curvature)
            and math.isfinite(perception.confidence)
        )

        if (
            not perception.valid
            or not inputs_finite
            or perception.confidence < cfg.min_confidence
        ):
            self._state = "FAILSAFE_STOP"
            self._prev_wheel = 50.0
            self._prev_speed = 0.0
            self._initialized = True
            if ts_finite:
                self._last_timestamp_s = timestamp_s
            return DrivingCommand(wheel=50.0, speed=0.0, state="FAILSAFE_STOP")

        dt = self._safe_dt(timestamp_s)

        # Stanley lateral + heading law with curvature feedforward (+ = left turn -> wheel < 50%)
        delta_rad = (
            math.atan(cfg.k_offset * perception.offset_m)
            + cfg.k_heading * perception.heading_rad
            + cfg.k_curvature * perception.curvature
        )
        norm_steer = max(-1.0, min(1.0, delta_rad / cfg.max_steer_rad))
        wheel_target = 50.0 - 50.0 * norm_steer

        # Hyperbolic curve / offset / steering speed reduction
        penalty = (
            cfg.k_speed_curvature * abs(perception.curvature)
            + cfg.k_speed_offset * abs(perception.offset_m)
            + cfg.k_speed_steer * abs(wheel_target - 50.0) / 50.0
        )
        speed_target = cfg.min_speed + (cfg.max_speed - cfg.min_speed) / (1.0 + penalty)

        if perception.confidence < cfg.caution_confidence:
            state = "CAUTION"
            ratio = (perception.confidence - cfg.min_confidence) / (
                cfg.caution_confidence - cfg.min_confidence
            )
            scale = 0.5 + 0.5 * max(0.0, min(1.0, ratio))
            mid_speed = cfg.min_speed + 0.5 * (cfg.max_speed - cfg.min_speed)
            speed_target = min(speed_target * scale, mid_speed)
        else:
            state = "DRIVING"

        if not self._initialized:
            wheel = wheel_target
            speed = speed_target
            self._initialized = True
        else:
            alpha = cfg.steer_smoothing
            wheel_ema = alpha * wheel_target + (1.0 - alpha) * self._prev_wheel
            max_dw = cfg.max_steer_rate_per_s * dt
            wheel = max(self._prev_wheel - max_dw, min(self._prev_wheel + max_dw, wheel_ema))

            max_up = cfg.max_accel_rate_per_s * dt
            max_dn = cfg.max_decel_rate_per_s * dt
            speed = max(self._prev_speed - max_dn, min(self._prev_speed + max_up, speed_target))

        cmd = clamp_command(DrivingCommand(wheel=wheel, speed=speed, state=state))
        self._prev_wheel = cmd.wheel
        self._prev_speed = cmd.speed
        self._state = cmd.state
        return cmd
