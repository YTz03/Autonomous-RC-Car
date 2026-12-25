"""Chooses the speed along the planned line, and the throttle that gives it."""

from __future__ import annotations

import math
from collections import deque

import numpy as np

from autonomous_rc_car.core_pipeline.config import ControlConfig
from autonomous_rc_car.driving_controller.line_planner import Plan
from autonomous_rc_car.driving_controller.vehicle import VehicleModel

# Too fast is worse than too slow, and on plain paper the camera often measures far too little
# speed.  So a car starts out as a fast one, is quickly believed to be faster still, only slowly
# to be weaker, and a speed that is far too low is not believed at all.
_START, _FASTEST, _WEAKEST = 0.25, 0.8, -0.6  # log of real speed / model speed, for battery and floor
_FASTER_PER_S, _WEAKER_PER_S = 2.5, 0.4
_TOO_LOW = 0.5  # share of the expected speed
_PUSH, _PUSH_MAX, _EASE_MAX = 0.9, 0.2, 0.6  # throttle change while the speed is still wrong
_BELIEVE, _DOUBT = 0.25, 0.02  # weight of one measurement, and of one that is far too low


def safe_speed(plan: Plan, vehicle: VehicleModel, width: float, cfg: ControlConfig) -> float:
    """Fastest speed now that still allows slowing down in time for everything on the plan.

    Tight steering and wheels close to a line both ask for corner speed.
    """
    limit = np.where(plan.curvature > 0, vehicle.max_left, vehicle.max_right)
    steering = np.abs(plan.curvature) / limit
    room = np.clip(plan.margin / (cfg.full_speed_room * width), 0.0, 1.0)
    ease = np.minimum(np.clip(cfg.corner_ease * (1.0 - steering), 0.0, 1.0), room)
    wanted = vehicle.corner_mps + ease * (vehicle.straight_mps - vehicle.corner_mps)
    # letting go of the throttle takes off this much speed per metre
    per_metre = 1.0 / (cfg.brake_distance * vehicle.speed_lag_s)
    ahead = plan.step_m * np.arange(len(wanted))
    return float((wanted + per_metre * ahead).min())


class SpeedControl:
    """Throttle from the car's model, corrected by the speed that is really measured."""

    def __init__(self, vehicle: VehicleModel) -> None:
        self.vehicle = vehicle
        self.reset()

    def reset(self) -> None:
        self._sent: deque[tuple[float, float, float]] = deque()  # time, throttle, curvature
        self._expected = 0.0
        self._factor = _START

    def measure(self, measured: float | None, now: float, dt: float) -> float:
        """Take in the measured speed; returns the best guess of the speed."""
        car = self.vehicle
        throttle = curvature = 0.0
        for sent, gas, bend in self._sent:
            if sent > now - car.delay_s:
                break
            throttle, curvature = gas, bend
        settles = car.speed(throttle, curvature) * math.exp(self._factor)
        self._expected += (settles - self._expected) * dt / (car.speed_lag_s + dt)
        if measured is None:
            return self._expected
        if measured < _TOO_LOW * self._expected:
            self._expected += _DOUBT * (measured - self._expected)
            return self._expected
        moving = 0.3 * car.corner_mps
        if self._expected > moving and measured > moving:
            error = min(0.7, math.log(measured / self._expected))
            self._factor += (_FASTER_PER_S if error > 0 else _WEAKER_PER_S) * dt * error
            self._factor = max(_WEAKEST, min(_FASTEST, self._factor))
        self._expected += _BELIEVE * (measured - self._expected)
        return self._expected

    def throttle(self, wanted: float, curvature: float) -> float:
        """Throttle % to reach and hold a speed in a turn."""
        car = self.vehicle
        push = max(-_EASE_MAX, min(_PUSH_MAX, _PUSH * (wanted - self._expected) / max(wanted, 1e-6)))
        gas = car.throttle(wanted * (1.0 + push) / math.exp(self._factor), curvature)
        return max(car.min_throttle, gas)

    def sent(self, now: float, throttle: float, curvature: float) -> None:
        self._sent.append((now, throttle, curvature))
        while len(self._sent) > 1 and self._sent[1][0] <= now - self.vehicle.delay_s:
            self._sent.popleft()
