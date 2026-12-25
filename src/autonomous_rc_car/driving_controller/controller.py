"""Autonomous driving controller: plans a line and a speed through the road ahead.

The perception gives the road ahead as a path; the car plans its line and speed along it
(``line_planner`` and ``speed_planner``) with a model of itself.  Without a usable road
the car stops with its wheels straight.
"""

from __future__ import annotations

import math

import numpy as np

from autonomous_rc_car.core_pipeline.config import ControlConfig
from autonomous_rc_car.core_pipeline.contracts import DrivingCommand, LanePerceptionResult, clamp_command
from autonomous_rc_car.driving_controller.line_planner import LinePlanner
from autonomous_rc_car.driving_controller.speed_planner import SpeedControl, safe_speed
from autonomous_rc_car.driving_controller.vehicle import TurnLearner, VehicleModel, predict, with_speeds

_NOMINAL_DT_S = 1.0 / 30.0
_MAX_DT_S = 0.25
_ROAD_WIDTH_M = 0.30  # when the perception does not tell


class DrivingController:
    """Source-agnostic ControlStage computing Wheel % and Speed % from the road ahead."""

    def __init__(self, cfg: ControlConfig | None, vehicle: VehicleModel) -> None:
        self.cfg = cfg or ControlConfig()
        self.line_driver = LineDriver(self.cfg, vehicle)
        self._state = "FAILSAFE_STOP"
        self._prev_wheel = 50.0
        self._prev_speed = 0.0
        self._last_timestamp_s: float | None = None

    def reset(self) -> None:
        """Forget the last command, the timestamp history and what was learned about the car."""
        self.line_driver.reset()
        self._state = "FAILSAFE_STOP"
        self._prev_wheel = 50.0
        self._prev_speed = 0.0
        self._last_timestamp_s = None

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
        """Compute bounded Wheel [0..100] and Speed [0..100] for the current frame.

        ``FAILSAFE_STOP`` when the road is invalid, has no path of at least 4 points, a number
        is not finite or confidence is below ``min_confidence``.
        """
        cfg = self.cfg
        ts_finite = math.isfinite(timestamp_s)
        inputs_finite = (
            math.isfinite(perception.offset_m)
            and math.isfinite(perception.heading_rad)
            and math.isfinite(perception.curvature)
            and math.isfinite(perception.confidence)
            and all(v is None or np.isfinite(v).all() for v in (perception.path_m, perception.speed_mps, perception.turn_rate_rad_s))
        )

        if (
            not perception.valid
            or perception.path_m is None
            or len(perception.path_m) < 4
            or not inputs_finite
            or perception.confidence < cfg.min_confidence
        ):
            self._state = "FAILSAFE_STOP"
            self._prev_wheel = 50.0
            self._prev_speed = 0.0
            if ts_finite:
                self._last_timestamp_s = timestamp_s
            self.line_driver.stopped(self._last_timestamp_s or 0.0)
            return DrivingCommand(wheel=50.0, speed=0.0, state="FAILSAFE_STOP")

        dt = self._safe_dt(timestamp_s)
        cmd = self.line_driver.drive(perception, self._last_timestamp_s or 0.0, dt, self._prev_wheel, self._prev_speed)
        self._prev_wheel, self._prev_speed, self._state = cmd.wheel, cmd.speed, cmd.state
        return cmd


class LineDriver:
    """Drives along the planned line, and learns on the way how this car turns and accelerates."""

    def __init__(self, cfg: ControlConfig, vehicle: VehicleModel) -> None:
        self.cfg = cfg
        self._sound = with_speeds(vehicle, cfg)
        self.reset()

    def reset(self) -> None:
        self.vehicle = self._sound
        self._learner = TurnLearner(self._sound)
        self._planner = LinePlanner(self._sound, self.cfg)
        self._speed = SpeedControl(self._sound)
        self._sent: list[tuple[float, float, float]] = []  # time, curvature, the same for a sound car
        self._curvature = self._asked = 0.0  # at the time of the picture
        self.plan = None

    def stopped(self, now: float) -> None:
        """The car was told to stop with its wheels straight."""
        self._remember(now, 50.0, 0.0)

    def _remember(self, now: float, wheel: float, throttle: float) -> None:
        car = self.vehicle
        sound = float(np.interp(wheel, car.wheel_points, car.curvature_points)) + car.drift
        self._sent.append((now, car.curvature(wheel), sound))
        while len(self._sent) > 1 and self._sent[1][0] <= now - car.delay_s - _MAX_DT_S:
            self._sent.pop(0)
        self._speed.sent(now, throttle, car.curvature(wheel))

    def _follow_steering(self, now: float, dt: float) -> None:
        """Bring the turn the car is in up to the time of this picture."""
        car = self.vehicle
        wanted = asked = 0.0
        for sent, curvature, sound in self._sent:
            if sent > now - car.delay_s:
                break
            wanted, asked = curvature, sound
        share = 1.0 - math.exp(-dt / max(car.steer_lag_s, 1e-3))
        self._curvature += share * (wanted - self._curvature)
        self._asked += share * (asked - self._asked)

    def drive(
        self, seen: LanePerceptionResult, now: float, dt: float, last_wheel: float, last_speed: float
    ) -> DrivingCommand:
        cfg = self.cfg
        self._follow_steering(now, dt)
        speed = self._speed.measure(seen.speed_mps, now, dt)
        # turn rate and speed come from the same camera motion, so where one is far too low both are
        believed = seen.speed_mps is not None and seen.speed_mps > 0.7 * speed
        turn_rate = seen.turn_rate_rad_s if believed else None
        car = self.vehicle = self._learner.update(self._asked, turn_rate, seen.speed_mps, dt)
        self._planner.vehicle = self._speed.vehicle = car

        width = seen.road_width_m or _ROAD_WIDTH_M
        commands = [(sent, curvature) for sent, curvature, _ in self._sent]
        x, z, h, curvature = predict(car, commands, now, speed, self._curvature)
        self.plan = plan = self._planner.plan(seen.path_m, width, (x, z, h), curvature, seen.next_corner)

        # the wheels need a moment to turn, so aim at where the plan is going by then
        reach = max(1, int(round(speed * car.steer_lag_s / car.step_m)) + 1)
        target = float(plan.curvature[:reach].mean())
        most = cfg.max_steer_rate_per_s * dt
        wheel = max(last_wheel - most, min(last_wheel + most, car.wheel(target)))

        sure = seen.confidence >= cfg.caution_confidence
        wanted = safe_speed(plan, car, width, cfg)
        if not sure:
            wanted = min(wanted, car.crawl_mps)
        gas = min(cfg.max_speed, self._speed.throttle(wanted, target))
        gas = max(last_speed - cfg.max_decel_rate_per_s * dt, min(last_speed + cfg.max_accel_rate_per_s * dt, gas))
        cmd = clamp_command(DrivingCommand(wheel=wheel, speed=gas, state="DRIVING" if sure else "CAUTION"))
        self._remember(now, cmd.wheel, cmd.speed)
        return cmd
