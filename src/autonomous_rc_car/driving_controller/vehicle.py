"""How a car answers its commands: turning, speed and delay.

The planner works with this model, so it knows what the car can do before it asks for it.
Lengths are in the metres of the road path (``perception.lane_width_m`` wide), curvature is
1 / turning radius and positive to the left.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

import numpy as np

from autonomous_rc_car.core_pipeline.config import CarConfig, PipelineConfig, SimConfig

_H = 0.30 / 2.258  # camera height of the real car in path metres
_PER_BYTE = 0.0026 / _H  # curvature per steering byte away from straight on
_WHEELS = np.linspace(0.0, 100.0, 51)


@dataclass(frozen=True)
class VehicleModel:
    """Everything the planner knows about one car."""

    # wheel command (0 full left .. 100 full right) and the curvature a sound car settles at
    wheel_points: tuple[float, ...]
    curvature_points: tuple[float, ...]  # falling: left is positive
    axle_m: float  # rear axle behind the camera
    wheelbase_m: float
    half_width_m: float
    delay_s: float  # from a picture until the command made from it starts to act
    steer_lag_s: float
    speed_lag_s: float
    speed_at_full: float  # m/s at 100 % on a straight
    speed_power: float  # speed grows with throttle to this power
    turn_slowdown: float  # share of the speed lost in a turn of ``slow_curvature`` or tighter
    slow_curvature: float
    step_m: float  # spacing of the planned points
    corner_mps: float  # speed in a turn that needs all the steering
    straight_mps: float  # highest speed ever asked for
    crawl_mps: float  # speed while the road is remembered instead of seen
    min_throttle: float  # % below which the car does not move
    # what this car turned out to do, see TurnLearner
    left_stop: float = math.inf  # tightest turns, when the steering stops before the last command
    right_stop: float = math.inf
    drift: float = 0.0  # curvature with the wheel at 50 %

    @property
    def full_left(self) -> float:
        """Tightest left turn of a sound car."""
        return self.curvature_points[0]

    @property
    def full_right(self) -> float:
        return -self.curvature_points[-1]

    @property
    def max_left(self) -> float:
        return min(self.full_left, self.left_stop)

    @property
    def max_right(self) -> float:
        return min(self.full_right, self.right_stop)

    def curvature(self, wheel: float) -> float:
        free = float(np.interp(wheel, self.wheel_points, self.curvature_points)) + self.drift
        return max(-self.max_right, min(self.max_left, free))

    def wheel(self, curvature: float) -> float:
        """Command for a curvature; the tightest turns use the full command."""
        if curvature >= 0.97 * self.max_left:
            return 0.0
        if curvature <= -0.97 * self.max_right:
            return 100.0
        return float(np.interp(self.drift - curvature, [-c for c in self.curvature_points], self.wheel_points))

    def _slowdown(self, curvature: float) -> float:
        return 1.0 - self.turn_slowdown * min(1.0, abs(curvature) / self.slow_curvature)

    def speed(self, throttle: float, curvature: float) -> float:
        """Speed the car settles at."""
        return self.speed_at_full * (max(0.0, throttle) / 100.0) ** self.speed_power * self._slowdown(curvature)

    def throttle(self, speed: float, curvature: float) -> float:
        """Throttle % that holds a speed."""
        share = max(0.0, speed) / (self.speed_at_full * self._slowdown(curvature))
        return 100.0 * share ** (1.0 / self.speed_power)


def real_car(car: CarConfig | None = None) -> VehicleModel:
    """A sound Wi-Fi car of the course, 2.5 cm wide.

    Measured on 19 recordings of one car whose right side works as it should; the left side of
    a sound car is taken to be the same.  What a particular car does differently is learned
    while driving.
    """
    car = car or CarConfig()
    straight, right = car.steer_center + car.steer_trim, -1 if car.steer_invert else 1
    byte = np.clip(
        straight + right * (_WHEELS - 50.0) / 50.0 * car.steer_half_range, car.steer_min_byte, car.steer_max_byte
    )
    return VehicleModel(
        wheel_points=tuple(_WHEELS), curvature_points=tuple(right * (straight - byte) * _PER_BYTE),
        axle_m=0.95 * _H, wheelbase_m=0.95 * _H, half_width_m=0.435 * _H,
        delay_s=0.20, steer_lag_s=0.18, speed_lag_s=0.22,
        speed_at_full=33.7 * _H, speed_power=1.34, turn_slowdown=0.56, slow_curvature=0.135 / _H,
        step_m=0.5 * _H, corner_mps=2.1 * _H, straight_mps=6.0 * _H, crawl_mps=1.2 * _H, min_throttle=7.0,
    )


def simulated_car(sim: SimConfig) -> VehicleModel:
    """The car of the generated simulator tracks."""
    steer = (50.0 - _WHEELS) / 50.0 * sim.max_steer_rad
    return VehicleModel(
        wheel_points=tuple(_WHEELS), curvature_points=tuple(np.tan(steer) / sim.wheelbase_m),
        axle_m=0.0, wheelbase_m=sim.wheelbase_m, half_width_m=0.325 * sim.wheelbase_m,
        delay_s=sim.latency_s + 0.5 / sim.fps, steer_lag_s=sim.steer_lag_s, speed_lag_s=sim.speed_lag_s,
        speed_at_full=sim.max_speed_mps, speed_power=1.0, turn_slowdown=0.0, slow_curvature=1.0,
        step_m=0.05, corner_mps=0.5 * sim.max_speed_mps, straight_mps=0.95 * sim.max_speed_mps,
        crawl_mps=0.25 * sim.max_speed_mps, min_throttle=5.0,
    )


def vehicle_for(source: str, cfg: PipelineConfig) -> VehicleModel:
    """The car model that belongs to a source."""
    return simulated_car(cfg.sim) if source == "sim" else real_car(cfg.car)


class TurnLearner:
    """Compares the turns the car makes with the turns it was asked for.

    Every car starts out as a sound one.  When a side turns less than it should, that side gets
    a stop; when the car turns more than its stop, the stop moves back out.  A small steady turn
    with the wheel straight is learned as drift.  So nothing about one particular car is fixed.
    """

    _SLOWEST = 0.10  # m/s; slower than this the measured curvature is mostly noise
    _STOP_S, _DRIFT_S = 0.35, 1.5  # how long learning takes
    _STEADY_S = 0.30  # a turn must be asked for this long, so a slow reaction is not taken for a weak side
    _WEAK = 0.75  # turning less than this share of the asked curvature is a stop, not noise
    _BLIND = 0.25  # and less than this share is a measuring error

    def __init__(self, vehicle: VehicleModel) -> None:
        self.vehicle = vehicle
        self._asked: list[float] = []

    def update(self, asked: float, turn_rate: float | None, speed: float | None, dt: float) -> VehicleModel:
        """``asked`` is the curvature a sound car with the same drift would be driving now."""
        car = self.vehicle
        self._asked = [*self._asked, asked][-max(1, round(self._STEADY_S / dt)) :]
        if turn_rate is None or speed is None or speed < self._SLOWEST:
            return car
        real = turn_rate / speed
        if abs(real) > 1.6 * max(car.full_left, car.full_right):
            return car  # measuring error
        left = asked > 0
        side, full = ("left_stop", car.full_left) if left else ("right_stop", car.full_right)
        turned = real if left else -real
        steady = max(0.0, min(self._asked) if left else -max(self._asked))
        if steady > 0.3 * full:
            stop = min(full, getattr(car, side))
            if turned < self._BLIND * min(steady, stop):
                return car  # no car is that weak: the camera sees no motion on plain paper
            at_stop = steady >= 0.97 * stop
            if turned < self._WEAK * min(steady, stop) or (at_stop and stop < full):
                stop += (max(0.2 * full, turned) - stop) * dt / (self._STOP_S + dt)
                self.vehicle = replace(car, **{side: stop if stop < 0.97 * full else math.inf})
        elif max(map(abs, self._asked)) < 0.12 * full:
            most = 0.12 * min(car.full_left, car.full_right)
            drift = car.drift + (real - asked) * dt / (self._DRIFT_S + dt)
            self.vehicle = replace(car, drift=max(-most, min(most, drift)))
        return self.vehicle


def predict(vehicle: VehicleModel, commands, now: float, speed: float, curvature: float) -> tuple[float, float, float, float]:
    """Rear axle pose (right, forward, left turn) and curvature once a command given now acts.

    ``commands`` are (time, curvature) pairs already sent, oldest first; ``curvature`` is the
    turn the car is in at the time of the picture.
    """
    x, z, h = 0.0, -vehicle.axle_m, 0.0
    n = max(1, int(math.ceil(vehicle.delay_s / 0.01)))
    dt = vehicle.delay_s / n
    for i in range(n):
        acts = now - vehicle.delay_s + (i + 0.5) * dt  # commands older than this are at work
        wanted = curvature
        for sent, value in commands:
            if sent > acts:
                break
            wanted = value
        curvature += (wanted - curvature) * dt / (vehicle.steer_lag_s + dt)
        h += curvature * speed * dt
        x -= math.sin(h) * speed * dt
        z += math.cos(h) * speed * dt
    return x, z, h, curvature
