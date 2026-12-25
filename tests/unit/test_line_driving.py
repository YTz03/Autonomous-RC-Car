"""Unit and closed-loop tests of the planned line, its speed and what it learns about a car."""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pytest

from autonomous_rc_car.core_pipeline.config import CarConfig, ControlConfig
from autonomous_rc_car.core_pipeline.contracts import LanePerceptionResult
from autonomous_rc_car.driving_controller import DrivingController
from autonomous_rc_car.driving_controller.line_planner import LinePlanner, Plan
from autonomous_rc_car.driving_controller.speed_planner import SpeedControl, safe_speed
from autonomous_rc_car.driving_controller.vehicle import TurnLearner, predict, real_car

H = 0.30 / 2.258  # camera height of the real car in path metres
WIDTH = 3.0 * H  # the road of the course
DT = 0.04


def road(*pieces: tuple[float, float], step: float = 0.02) -> np.ndarray:
    """Road centre from (length, turn to the left in rad) pieces, starting behind the camera."""
    points, heading = [np.array([0.0, -2.0 * H])], 0.0
    for length, turn in pieces:
        n = max(1, round(length / step))
        for _ in range(n):
            heading += turn / n
            points.append(points[-1] + length / n * np.array([-math.sin(heading), math.cos(heading)]))
    return np.array(points)


def car(**changes):
    return replace(real_car(CarConfig(steer_trim=0, steer_half_range=127)), **changes)


def rear(vehicle, aside: float = 0.0) -> tuple[float, float, float]:
    return aside, -vehicle.axle_m, 0.0


# ---- the car ----------------------------------------------------------------------------


def test_model_of_a_sound_car_turns_the_same_both_ways() -> None:
    v = car()
    assert v.full_left == pytest.approx(v.full_right, rel=0.02)
    for curvature in (-0.9 * v.full_right, -0.5, 0.0, 0.5, 0.9 * v.full_left):
        assert v.curvature(v.wheel(curvature)) == pytest.approx(curvature, abs=0.02)
    assert v.wheel(v.full_left) == 0.0 and v.wheel(-v.full_right) == 100.0
    assert v.speed(v.throttle(0.4, 1.0), 1.0) == pytest.approx(0.4)


def test_inverted_steering_gives_the_same_model() -> None:
    a, b = (real_car(CarConfig(steer_trim=0, steer_half_range=100, steer_invert=i)) for i in (False, True))
    assert np.allclose(a.curvature_points, b.curvature_points)


def _learn(real_left: float, real_right: float, drift: float = 0.0, seconds: float = 6.0):
    v = car()
    learner, rng, speed = TurnLearner(v), np.random.default_rng(1), 0.3
    for i in range(int(seconds / DT)):
        asked = (v.full_left, 0.0, -v.full_right, 0.0)[int(i * DT) % 4]
        turn = max(-real_right, min(real_left, asked + drift))
        learner.update(asked + learner.vehicle.drift, turn * speed + rng.normal(0, 0.03), speed, DT)
    return learner.vehicle


def test_sound_car_keeps_its_full_steering() -> None:
    v = _learn(*(0.9 * car().full_left,) * 2)
    assert v.max_left == v.full_left and v.max_right == v.full_right


@pytest.mark.parametrize("weak", ["left", "right"])
def test_weak_side_is_learned_whichever_it_is(weak: str) -> None:
    full, stop = car().full_left, 0.4 * car().full_left
    v = _learn(stop, full) if weak == "left" else _learn(full, stop)
    bad, good = (v.max_left, v.max_right) if weak == "left" else (v.max_right, v.max_left)
    assert bad == pytest.approx(stop, rel=0.25)
    assert good == pytest.approx(full, rel=0.02)


@pytest.mark.parametrize("share", [0.0, 0.1])
def test_unseen_turning_is_not_taken_for_a_weak_side(share: float) -> None:
    v = car()
    learner = TurnLearner(v)
    for _ in range(50):
        learner.update(v.full_left, share * v.full_left * 0.3, 0.3, DT)
    assert learner.vehicle.max_left == v.full_left


def test_prediction_follows_commands_that_are_still_on_their_way() -> None:
    v = car()
    straight = predict(v, [(-1.0, 0.0)], 0.0, 0.4, 0.0)
    assert straight[1] == pytest.approx(0.4 * v.delay_s - v.axle_m) and straight[2] == 0.0
    left = predict(v, [(-1.0, 0.0), (-0.9 * v.delay_s, v.full_left)], 0.0, 0.4, 0.0)
    assert left[2] > 0.0 and left[0] < 0.0 and left[3] > 0.0


# ---- the line ---------------------------------------------------------------------------


def test_straight_road_is_driven_straight() -> None:
    v = car()
    plan = LinePlanner(v, ControlConfig()).plan(road((3.0, 0.0)), WIDTH, rear(v), 0.0)
    assert np.abs(plan.curvature[:4]).max() < 0.15 * v.full_left
    assert plan.margin.min() > 0.2 * WIDTH


@pytest.mark.parametrize("side", [-1, 1])
def test_moves_outside_before_a_tight_corner(side: int) -> None:
    v = car()
    path = road((6.0 * H, 0.0), (1.5 * math.pi / 2 * H, side * math.pi / 2), (4.0 * H, 0.0))
    plan = LinePlanner(v, ControlConfig()).plan(path, WIDTH, rear(v), 0.0)
    assert plan.corner == -side
    turned = np.cumsum(plan.curvature * plan.step_m)
    assert (side * turned).min() < -0.03  # first away from the corner
    assert side * turned[-1] > 0.9  # and then around it


def test_never_plans_to_turn_back() -> None:
    """Facing the outer line at the start of a right hand bend, the way back is not an option."""
    v = car()
    path = road((2.0 * H, 0.0), (4.0 * H, -math.pi / 2), (4.0 * H, 0.0))
    plan = LinePlanner(v, ControlConfig()).plan(path, WIDTH, (-0.2 * WIDTH, 0.5 * H, 0.9), 0.0)
    assert np.cumsum(plan.curvature * plan.step_m)[8] < 0.0


# ---- the speed --------------------------------------------------------------------------


def test_slows_down_before_the_corner_not_in_it() -> None:
    v = car()
    planner = LinePlanner(v, ControlConfig())

    def speed(before: float) -> float:
        path = road((before + 2.0 * H, 0.0), (2.0 * math.pi / 2 * H, math.pi / 2), (4.0 * H, 0.0))
        return safe_speed(planner.plan(path, WIDTH, rear(v), 0.0), v, WIDTH, ControlConfig())

    far, near = speed(9.0 * H), speed(0.0)
    assert near < 0.75 * far
    assert v.corner_mps <= near and far <= v.straight_mps * 1.001


def _drive_straight(real_factor: float, seen_share: float = 1.0) -> tuple[float, float]:
    """Highest and last speed of a car that is faster or slower than its model."""
    v = car()
    control, wanted, speed, top, sent = SpeedControl(v), 5.0 * H, 0.0, 0.0, [0.0] * 5
    for i in range(int(6.0 / DT)):
        control.measure(speed * seen_share, i * DT, DT)
        gas = control.throttle(wanted, 0.0)
        control.sent(i * DT, gas, 0.0)
        sent.append(gas)
        speed += (real_factor * v.speed(sent[-6], 0.0) - speed) * DT / (v.speed_lag_s + DT)
        top = max(top, speed)
    return top / wanted, speed / wanted


@pytest.mark.parametrize("factor", [0.65, 1.0, 1.5])
def test_speed_adapts_to_battery_and_floor(factor: float) -> None:
    top, last = _drive_straight(factor)
    assert top < 1.4
    assert last == pytest.approx(1.0, abs=0.25)


def test_blind_speed_measurement_does_not_make_the_car_race() -> None:
    """On plain paper the camera may see almost no motion."""
    top, _ = _drive_straight(1.5, seen_share=0.1)
    assert top < 1.8


# ---- the settings -----------------------------------------------------------------------


def _offset_margins(**settings) -> list[np.ndarray]:
    """Margins (share of the road width) of plans that start beside the middle of the road."""
    v = car()
    bend = (1.5 * math.pi / 2 * H, math.pi / 2)
    paths = [road((3.0, 0.0))]
    paths += [road((4.0 * H, 0.0), (bend[0], side * bend[1]), (4.0 * H, 0.0)) for side in (-1, 1)]
    return [
        LinePlanner(v, ControlConfig(**settings)).plan(path, WIDTH, rear(v, aside * WIDTH), 0.0).margin / WIDTH
        for path in paths
        for aside in (-0.25, -0.15, 0.15, 0.25)
    ]


def test_larger_line_distance_keeps_the_wheels_further_inside() -> None:
    near, far = (np.mean(_offset_margins(line_distance=d)[:4]) for d in (0.15, 0.42))
    assert far > near + 0.03
    # and it moves less far to the outside before a corner
    path, v = road((3.0, 0.0)), car()
    near, far = (LinePlanner(v, ControlConfig(line_distance=d))._outside(path, 20, WIDTH, 1)[0] for d in (0.15, 0.42))
    assert abs(far) < abs(near)


def test_larger_line_weight_comes_less_close_to_the_lines() -> None:
    def shortfall(weight: float) -> float:
        margins = _offset_margins(line_weight=weight)
        return sum(float((np.maximum(0.0, ControlConfig.line_distance - m) ** 2).mean()) for m in margins)

    assert shortfall(40.0) < 0.95 * shortfall(4.0)


@pytest.mark.parametrize(
    ("name", "low", "high", "faster"),
    [
        ("corner_ease", 0.8, 2.2, True),
        ("full_speed_room", 0.06, 0.30, False),
        ("brake_distance", 1.0, 3.0, False),
    ],
)
def test_setting_changes_the_safe_speed(name: str, low: float, high: float, faster: bool) -> None:
    v = car()
    # half over full steering on the way, wheels close to a line, and a corner further ahead
    curvature = np.r_[np.full(5, 0.6 * v.full_left), np.full(5, v.full_left)]
    margin = np.full(10, 0.1 * WIDTH)
    if name == "brake_distance":
        curvature, margin = np.r_[np.zeros(5), np.full(5, v.full_left)], np.full(10, WIDTH)
    elif name == "corner_ease":
        margin = np.full(10, WIDTH)
    plan = Plan(curvature, margin, v.step_m, 1)
    at_low, at_high = (safe_speed(plan, v, WIDTH, ControlConfig(**{name: value})) for value in (low, high))
    assert at_high > at_low if faster else at_high < at_low


@pytest.mark.parametrize(
    ("name", "low", "high", "turn"),
    [("straight_speed", 4.0, 16.0, 0.0), ("corner_speed", 1.4, 3.4, math.pi)],
)
def test_set_speed_is_driven(name: str, low: float, high: float, turn: float) -> None:
    seen = LanePerceptionResult(
        valid=True, confidence=0.95, path_m=road((2.0 * H, 0.0), (8.0 * H, turn), (4.0 * H, 0.0)),
        road_width_m=WIDTH, speed_mps=0.0, turn_rate_rad_s=0.0,
    )

    def throttle(value: float) -> float:
        ctl = DrivingController(ControlConfig(max_speed=100.0, **{name: value}), car())
        for i in range(30):
            cmd = ctl.update(seen, i * DT)
        return cmd.speed

    assert throttle(high) > throttle(low) + 3.0


# ---- the whole controller ---------------------------------------------------------------


def _view(centre: np.ndarray, x: float, z: float, heading: float) -> np.ndarray:
    near = int(np.argmin(np.hypot(centre[:, 0] - x, centre[:, 1] - z)))
    piece = np.take(centre, np.arange(near - 20, near + 50), axis=0, mode="wrap") - (x, z)
    s, c = math.sin(heading), math.cos(heading)
    return np.column_stack([piece[:, 0] * c + piece[:, 1] * s, piece[:, 1] * c - piece[:, 0] * s])


def _lap(direction: int, left: float = 1.0, right: float = 1.0, seconds: float = 40.0) -> tuple[float, float]:
    """Drive a closed track; returns laps done and the smallest distance of a wheel to a line."""
    v = car()
    bend = 2.8 * H
    corner, long, short = (bend * math.pi / 2, math.pi / 2), (12.0 * H, 0.0), (5.0 * H, 0.0)
    centre = road(long, corner, short, corner, long, corner, short, corner)[:-1]
    centre = centre if direction > 0 else np.column_stack([-centre[:, 0], centre[:, 1]])
    ctl, sent = DrivingController(ControlConfig(max_speed=70.0), v), []
    x, z, h = 0.0, -v.axle_m, 0.0
    speed = curvature = done = 0.0
    margin, last = math.inf, None
    for i in range(int(seconds / DT)):
        cam_x, cam_z = x - math.sin(h) * v.axle_m, z + math.cos(h) * v.axle_m
        seen = LanePerceptionResult(
            valid=True, confidence=0.95, path_m=_view(centre, cam_x, cam_z, h), road_width_m=WIDTH,
            speed_mps=speed, turn_rate_rad_s=speed * curvature,
        )
        sent.append(ctl.update(seen, i * DT))
        cmd = sent[max(0, i - 5)] if i >= 5 else None
        for _ in range(4):
            dt = DT / 4
            if cmd is not None:
                wanted = max(-right * v.full_right, min(left * v.full_left, v.curvature(cmd.wheel)))
                curvature += (wanted - curvature) * dt / (v.steer_lag_s + dt)
                speed += (v.speed(cmd.speed, curvature) - speed) * dt / (v.speed_lag_s + dt)
            h += speed * curvature * dt
            x, z = x - math.sin(h) * speed * dt, z + math.cos(h) * speed * dt
        for ahead in (0.0, v.wheelbase_m):
            for beside in (-v.half_width_m, v.half_width_m):
                wx = x - ahead * math.sin(h) + beside * math.cos(h)
                wz = z + ahead * math.cos(h) + beside * math.sin(h)
                margin = min(margin, 0.5 * WIDTH - float(np.hypot(centre[:, 0] - wx, centre[:, 1] - wz).min()))
        at = int(np.argmin(np.hypot(centre[:, 0] - x, centre[:, 1] - z)))
        if last is not None:
            done += ((at - last + len(centre) // 2) % len(centre) - len(centre) // 2) / len(centre)
        last = at
    return done, margin


@pytest.mark.parametrize("direction", [1, -1])
def test_sound_car_laps_inside_the_lines_both_ways(direction: int) -> None:
    laps, margin = _lap(direction)
    assert laps > 1.5
    assert margin > 0.0


def test_car_with_a_weaker_side_still_laps() -> None:
    laps, _ = _lap(1, left=0.8, right=1.0)
    assert laps > 1.0


def test_stops_when_the_road_is_lost_and_crawls_when_unsure() -> None:
    ctl = DrivingController(ControlConfig(), car())
    path = road((4.0, 0.0))
    good = LanePerceptionResult(valid=True, confidence=0.95, path_m=path, road_width_m=WIDTH, speed_mps=0.0, turn_rate_rad_s=0.0)
    for i in range(20):
        sure = ctl.update(good, i * DT)
    assert sure.state == "DRIVING" and sure.speed > 10.0
    for i in range(20, 40):
        unsure = ctl.update(replace(good, confidence=0.5), i * DT)
    assert unsure.state == "CAUTION" and 0.0 < unsure.speed < 0.7 * sure.speed
    for bad in (LanePerceptionResult(valid=False), replace(good, path_m=path * np.nan), replace(good, speed_mps=math.nan)):
        stop = ctl.update(bad, 2.0)
        assert (stop.wheel, stop.speed, stop.state) == (50.0, 0.0, "FAILSAFE_STOP")
