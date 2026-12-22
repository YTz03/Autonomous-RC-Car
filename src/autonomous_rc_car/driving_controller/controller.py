"""Real-time Stanley + curvature autonomous driving controller."""

from __future__ import annotations

import math

from autonomous_rc_car.core_pipeline.config import ControlConfig
from autonomous_rc_car.core_pipeline.contracts import DrivingCommand, LanePerceptionResult, clamp_command
from autonomous_rc_car.driving_controller.path_planner import PathPlanner, bend

_NOMINAL_DT_S = 1.0 / 30.0
_MAX_DT_S = 0.25
# When the lane is lost while driving, keep the last steering for this long and creep,
# so the car can see the lane again instead of stopping off the track at once.
_RECOVER_S = 1.0
_RECOVER_SPEED_FRAC = 0.5  # fraction of min_speed used while recovering
# Speeds to hold when the road path and the real speed are known (the real car).  The
# corner is only seen about five camera heights ahead, so straights are limited as well.
_CORNER_MPS, _STRAIGHT_MPS = 0.25, 0.31
_CORNER_THROTTLE, _STRAIGHT_THROTTLE = 17.0, 18.5  # speed % that roughly holds them
# The car answers the throttle about half a second late, so the speed is judged by where it is
# heading, and corrections stay small.  Otherwise the car keeps surging and stopping.
_THROTTLE_PER_MPS = 12.0
_THROTTLE_BOOST = 1.5
_SPEED_AHEAD_S = 0.4
_THROTTLE_LEARN = 8.0  # % per second for each m/s of lasting error: battery, floor, tight turn
_THROTTLE_LEARN_MAX = 3.0
_MUCH_TOO_FAST = 2.2  # times the wanted speed: let go of the throttle completely
_DRIVING_STATES = ("DRIVING", "CAUTION", "RECOVER")


class DrivingController:
    """Source-agnostic ControlStage computing Wheel % and Speed % from lane cues."""

    def __init__(self, cfg: ControlConfig | None = None) -> None:
        self.cfg = cfg or ControlConfig()
        self._state = "FAILSAFE_STOP"
        self._prev_wheel = 50.0
        self._prev_speed = 0.0
        self._last_timestamp_s: float | None = None
        self._initialized = False
        self._recover_elapsed_s = 0.0
        self._last_measured = 0.0
        self._speed_change = 0.0
        self._throttle_offset = 0.0
        self._planner = PathPlanner(self.cfg.max_left_curvature, self.cfg.max_right_curvature)

    def reset(self) -> None:
        """Clear smoothing memory, timestamp history, and fail-safe state."""
        self._state = "FAILSAFE_STOP"
        self._prev_wheel = 50.0
        self._prev_speed = 0.0
        self._last_timestamp_s = None
        self._initialized = False
        self._recover_elapsed_s = 0.0
        self._last_measured = 0.0
        self._speed_change = 0.0
        self._throttle_offset = 0.0
        self._planner.reset()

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

    def _hard_stop(self, timestamp_s: float) -> DrivingCommand:
        self._state = "FAILSAFE_STOP"
        self._prev_wheel = 50.0
        self._prev_speed = 0.0
        self._initialized = True
        self._recover_elapsed_s = 0.0
        if math.isfinite(timestamp_s):
            self._last_timestamp_s = timestamp_s
        return DrivingCommand(wheel=50.0, speed=0.0, state="FAILSAFE_STOP")

    def _lane_lost(self, timestamp_s: float) -> DrivingCommand:
        """Lane not usable: coast on the last steering while creeping, then stop."""
        if self._state not in _DRIVING_STATES or self._recover_elapsed_s >= _RECOVER_S:
            return self._hard_stop(timestamp_s)

        cfg = self.cfg
        dt = self._safe_dt(timestamp_s)
        self._recover_elapsed_s += dt
        speed_target = _RECOVER_SPEED_FRAC * cfg.min_speed
        max_dn = cfg.max_decel_rate_per_s * dt
        max_up = cfg.max_accel_rate_per_s * dt
        speed = max(self._prev_speed - max_dn, min(self._prev_speed + max_up, speed_target))
        cmd = clamp_command(DrivingCommand(wheel=self._prev_wheel, speed=speed, state="RECOVER"))
        self._planner.sent(cmd.wheel, self._last_timestamp_s or 0.0)
        self._prev_wheel = cmd.wheel
        self._prev_speed = cmd.speed
        self._state = cmd.state
        return cmd

    def _follow_path(self, perception: LanePerceptionResult, dt: float) -> DrivingCommand:
        """Steer along a known road path, slowly enough for its corner."""
        cfg = self.cfg
        now = self._last_timestamp_s or 0.0
        measured = perception.speed_mps
        target = self._planner.wheel(perception.path_m, measured or 0.0, now, perception.next_corner)
        max_dw = cfg.max_steer_rate_per_s * dt
        wheel = max(self._prev_wheel - max_dw, min(self._prev_wheel + max_dw, target))

        sure = perception.confidence >= cfg.caution_confidence
        if sure and not bend(perception.path_m):
            hold, throttle = _STRAIGHT_MPS, _STRAIGHT_THROTTLE
        else:
            hold, throttle = _CORNER_MPS, _CORNER_THROTTLE
        if measured is not None:
            self._speed_change += 0.3 * ((measured - self._last_measured) / dt - self._speed_change)
            self._last_measured = measured
            error = hold - (measured + _SPEED_AHEAD_S * self._speed_change)
            learned = self._throttle_offset + _THROTTLE_LEARN * error * dt
            self._throttle_offset = max(-_THROTTLE_LEARN_MAX, min(_THROTTLE_LEARN_MAX, learned))
            throttle += self._throttle_offset + min(_THROTTLE_BOOST, _THROTTLE_PER_MPS * error)
            throttle = 0.0 if measured > _MUCH_TOO_FAST * hold else max(0.0, throttle)
        speed_target = min(cfg.max_speed, throttle)
        max_up = cfg.max_accel_rate_per_s * dt
        max_dn = cfg.max_decel_rate_per_s * dt
        speed = max(self._prev_speed - max_dn, min(self._prev_speed + max_up, speed_target))

        cmd = clamp_command(DrivingCommand(wheel=wheel, speed=speed, state="DRIVING" if sure else "CAUTION"))
        self._planner.sent(cmd.wheel, now)
        self._initialized = True
        self._prev_wheel = cmd.wheel
        self._prev_speed = cmd.speed
        self._state = cmd.state
        return cmd

    def update(self, perception: LanePerceptionResult, timestamp_s: float) -> DrivingCommand:
        """Compute bounded Wheel [0..100] and Speed [0..100] for the current frame."""
        cfg = self.cfg
        inputs_finite = (
            math.isfinite(perception.offset_m)
            and math.isfinite(perception.heading_rad)
            and math.isfinite(perception.curvature)
            and math.isfinite(perception.confidence)
        )
        if not inputs_finite:
            return self._hard_stop(timestamp_s)

        if not perception.valid or perception.confidence < cfg.min_confidence:
            return self._lane_lost(timestamp_s)

        dt = self._safe_dt(timestamp_s)
        self._recover_elapsed_s = 0.0
        if perception.path_m is not None and len(perception.path_m) >= 2:
            return self._follow_path(perception, dt)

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
