"""Path following for the real car: the 90 degree corner, speed limits, state handling."""

from __future__ import annotations

import math

import numpy as np
import pytest

from autonomous_rc_car.core_pipeline.config import ControlConfig
from autonomous_rc_car.core_pipeline.contracts import LanePerceptionResult
from autonomous_rc_car.driving_controller import DrivingController
from autonomous_rc_car.driving_controller.path_planner import LEFT, RIGHT, bend
from autonomous_rc_car.lane_perception import floor_plane as fp

_UNIT = 0.133  # metres per camera height
_CFG = ControlConfig(min_speed=2.0, max_speed=25.0)


def _seen(side: int, pose, speed: float = 2.0, confidence: float = 0.9, next_corner: int = 0):
    path = fp.place(fp.MAT.road_line(side, 0.0, 9.0, 9.0), pose)
    near = int(np.argmin(np.hypot(path[:, 0], path[:, 1] + 1.0)))
    return LanePerceptionResult(
        valid=True,
        confidence=confidence,
        path_m=path[max(0, near - 4) :] * _UNIT,
        speed_mps=speed * _UNIT,
        next_corner=next_corner,
    )


def _drive_corner(side: int, max_left: float, max_right: float, expected: bool = True) -> tuple[float, float]:
    """Bicycle model through one corner, limits in 1 / camera height.

    Returns how far the car swung to the outside before the corner, and the furthest the
    middle of the car got from the road centre.
    """
    cfg = ControlConfig(
        min_speed=2.0, max_speed=25.0, max_left_curvature=max_left / _UNIT, max_right_curvature=max_right / _UNIT
    )
    line = fp.MAT.road_line(side, 0.0, 14.0, 9.0)
    ctl, dt, axle, speed, delay = DrivingController(cfg), 0.04, 0.95, 1.8, 0.35
    x, z, h, t, worst, swing, queue, wheel = 0.0, -11.0, 0.0, 0.0, 0.0, 0.0, [], 50.0  # h: turned left
    while t < 9.5:
        cam = np.array([x - axle * math.sin(h), z + axle * math.cos(h)])
        c, s = math.cos(h), math.sin(h)
        pose = (-cam[0] * c - cam[1] * s, cam[0] * s - cam[1] * c, h)
        known = side if pose[1] < 5.0 else fp.STRAIGHT
        if known == fp.STRAIGHT:
            pose = (pose[0] + (3.0 - pose[1]) * math.tan(h), 3.0, h)
        queue.append((t + delay, ctl.update(_seen(known, pose, speed, next_corner=side if expected else 0), t).wheel))
        while queue and queue[0][0] <= t:
            wheel = queue.pop(0)[1]
        # like the real car: even to the left, hardly anything and then sharply to the right
        turn = np.interp(wheel, [0, 50, 62, 76, 88, 100], [1.0, 0, -0.12, -0.35, -0.8, -1.0])
        h += turn * (max_left if turn > 0 else max_right) * speed * dt
        x -= math.sin(h) * speed * dt
        z += math.cos(h) * speed * dt
        t += dt
        mid = np.array([x - 0.5 * axle * math.sin(h), z + 0.5 * axle * math.cos(h)])
        worst = max(worst, float(np.hypot(*(line - mid).T).min()))
        if mid[1] < -4.0:
            swing = max(swing, -side * mid[0])
    return swing, worst


@pytest.mark.parametrize(
    "side, max_left, max_right",
    [(fp.RIGHT, 0.125, 0.26), (fp.RIGHT, 0.125, 0.23), (fp.LEFT, 0.19, 0.19), (fp.LEFT, 0.24, 0.24)],
)
def test_swings_out_and_stays_on_the_road(side: int, max_left: float, max_right: float) -> None:
    swing, worst = _drive_corner(side, max_left, max_right)
    assert 0.25 < swing < 0.75  # outside of the centre, with the outer wheels still inside the line
    assert worst < 0.5 * fp.MAT.road_w


def test_swinging_out_first_keeps_the_car_further_inside_the_road() -> None:
    _, with_swing = _drive_corner(fp.LEFT, 0.19, 0.19)
    swing, without = _drive_corner(fp.LEFT, 0.19, 0.19, expected=False)
    assert swing < 0.2
    assert with_swing < without - 0.1


def test_keeps_to_the_outside_of_the_expected_corner() -> None:
    centred = (0.0, 3.0, 0.0)
    assert DrivingController(_CFG).update(_seen(fp.STRAIGHT, centred, next_corner=LEFT), 0.0).wheel > 52.0
    assert DrivingController(_CFG).update(_seen(fp.STRAIGHT, centred, next_corner=RIGHT), 0.0).wheel < 48.0


def test_steers_towards_the_road() -> None:
    straight = DrivingController(_CFG).update(_seen(fp.STRAIGHT, (0.0, 3.0, 0.0)), 0.0)
    assert abs(straight.wheel - 50.0) < 3.0
    assert DrivingController(_CFG).update(_seen(fp.STRAIGHT, (-0.8, 3.0, 0.0)), 0.0).wheel < 45.0
    assert DrivingController(_CFG).update(_seen(fp.STRAIGHT, (0.8, 3.0, 0.0)), 0.0).wheel > 55.0


def _settled_speed(side: int, speed: float, confidence: float = 0.9) -> float:
    ctl = DrivingController(_CFG)
    return [ctl.update(_seen(side, (0.0, 4.0, 0.0), speed, confidence), i * 0.04).speed for i in range(30)][-1]


def test_slows_for_the_corner_and_respects_max_speed() -> None:
    assert _settled_speed(fp.STRAIGHT, 2.0) > _settled_speed(fp.LEFT, 2.0) > 10.0
    assert _settled_speed(fp.LEFT, 6.5) == 0.0  # far too fast for the corner: off the throttle
    assert _settled_speed(fp.STRAIGHT, 0.0) <= _CFG.max_speed
    assert _settled_speed(fp.STRAIGHT, 2.0, confidence=0.5) < _settled_speed(fp.STRAIGHT, 2.0)


def test_bend_names_the_side_of_a_corner() -> None:
    assert bend(_seen(fp.LEFT, (0.0, 4.0, 0.0)).path_m) == LEFT
    assert bend(_seen(fp.RIGHT, (0.0, 0.5, 0.2)).path_m) == RIGHT
    assert bend(_seen(fp.STRAIGHT, (0.2, 3.0, 0.3)).path_m) == 0


def test_bend_names_the_first_side_of_an_s_bend() -> None:
    s = np.arange(0.0, 10.0, 0.1)
    turn = np.cumsum(np.where(s < 2, 0.0, np.where(s < 5, 0.3, np.where(s < 8, -0.3, 0.0)))) * 0.1
    path = np.column_stack([np.cumsum(np.sin(turn)), np.cumsum(np.cos(turn))]) * 0.1 * _UNIT
    assert bend(path) == RIGHT
    assert bend(path * [-1, 1]) == LEFT


def test_lost_road_still_ends_in_a_stop() -> None:
    ctl = DrivingController(_CFG)
    ctl.update(_seen(fp.LEFT, (0.0, 1.0, 0.0)), 0.0)
    states = [ctl.update(LanePerceptionResult(valid=False), 0.04 * i).state for i in range(1, 40)]
    assert states[0] == "RECOVER" and states[-1] == "FAILSAFE_STOP"
