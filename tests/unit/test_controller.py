"""Unit tests for DrivingController fail-safe, caution, odd input and reset."""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pytest

from autonomous_rc_car.core_pipeline.config import CarConfig, ControlConfig
from autonomous_rc_car.core_pipeline.contracts import DrivingCommand, LanePerceptionResult
from autonomous_rc_car.driving_controller import DrivingController, real_car

DT = 1.0 / 30.0


def controller(**settings) -> DrivingController:
    return DrivingController(ControlConfig(**settings), real_car(CarConfig()))


def straight(aside: float = 0.0, heading: float = 0.0) -> np.ndarray:
    """Road centre ahead: ``aside`` to the right of the car, turned ``heading`` to the left."""
    along = np.linspace(-0.2, 2.0, 111)
    return np.column_stack([aside - math.sin(heading) * along, math.cos(heading) * along])


def seen(confidence: float = 0.95, **values) -> LanePerceptionResult:
    values.setdefault("path_m", straight())
    return LanePerceptionResult(valid=True, confidence=confidence, **values)


def assert_stopped(cmd: DrivingCommand) -> None:
    assert (cmd.wheel, cmd.speed, cmd.state) == (50.0, 0.0, "FAILSAFE_STOP")


def drive(ctrl: DrivingController, perception: LanePerceptionResult, first: int, frames: int) -> DrivingCommand:
    for i in range(first, first + frames):
        cmd = ctrl.update(perception, i * DT)
    return cmd


def test_failsafe_caution_nonfinite_recovery_and_reset() -> None:
    ctrl = controller(min_confidence=0.30, caution_confidence=0.65)

    # First frame invalid -> immediate FAILSAFE_STOP
    assert_stopped(ctrl.update(LanePerceptionResult(valid=False, confidence=0.0), 0.0))

    # Recovery ramps smoothly from 0% rather than jumping straight to max_speed
    c1 = ctrl.update(seen(), 0.04)
    assert c1.state == "DRIVING"
    assert 0.0 < c1.speed < 15.0

    # CAUTION slows down relative to full DRIVING
    c_caution = drive(controller(), seen(0.45), 0, 30)
    c_full = drive(controller(), seen(), 0, 30)
    assert c_caution.state == "CAUTION"
    assert c_full.state == "DRIVING"
    assert c_caution.speed < c_full.speed

    # Low confidence below min_confidence or NaN/inf -> immediate FAILSAFE_STOP
    assert_stopped(ctrl.update(seen(0.20), 0.08))
    assert_stopped(controller().update(seen(offset_m=float("nan")), 0.0))
    assert_stopped(controller().update(seen(curvature=float("inf")), 0.0))

    # reset() restores cold-start behavior
    drive(ctrl, seen(path_m=straight(aside=0.05)), 3, 30)
    ctrl.reset()
    fresh = controller(min_confidence=0.30, caution_confidence=0.65)
    for i in range(10):
        assert ctrl.update(seen(), i * DT) == fresh.update(seen(), i * DT)


@pytest.mark.parametrize("path", [None, straight()[:0], straight()[-3:]], ids=["none", "empty", "3 points"])
def test_stops_without_a_usable_path_and_recovers_from_zero(path: np.ndarray | None) -> None:
    assert_stopped(controller().update(seen(path_m=path), 0.0))

    ctrl = controller()
    moving = drive(ctrl, seen(), 0, 30)
    assert moving.speed > 10.0
    assert_stopped(ctrl.update(replace(seen(), path_m=path), 30 * DT))
    again = ctrl.update(seen(), 31 * DT)
    assert again.state == "DRIVING" and 0.0 < again.speed < 15.0


def test_anti_chatter_and_dt_safety() -> None:
    # Alternating high-frequency perception noise stays smooth
    ctrl = controller()
    wheels = []
    for k in range(30):
        sign = 1.0 if k % 2 == 0 else -1.0
        noisy = seen(0.9, path_m=straight(aside=-0.05 * sign, heading=0.15 * sign))
        wheels.append(ctrl.update(noisy, k * DT).wheel)
    assert float(np.abs(np.diff(wheels)).max()) <= 10.0

    # Zero, negative, huge and non-finite time steps never explode or go out of bounds
    ctrl_dt = controller()
    left, right = (seen(0.9, path_m=straight(aside=aside)) for aside in (-0.05, 0.05))
    for perception, timestamp in (
        (left, 1.0), (right, 1.0), (left, 0.5), (right, 10.0), (left, math.nan), (right, math.inf), (left, 10.1),
    ):
        cmd = ctrl_dt.update(perception, timestamp)
        assert cmd.state == "DRIVING"
        assert 0.0 <= cmd.wheel <= 100.0
        assert 0.0 <= cmd.speed <= 100.0
