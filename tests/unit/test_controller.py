"""Unit tests for DrivingController steering, speed, fail-safe, and closed-loop stability."""

from __future__ import annotations

import math

import numpy as np
import pytest

from autonomous_rc_car.core_pipeline.config import ControlConfig
from autonomous_rc_car.core_pipeline.contracts import LanePerceptionResult
from autonomous_rc_car.driving_controller.controller import DrivingController


def test_steering_polarity_neutral_and_curve_speed_reduction() -> None:
    # Straight centered -> wheel ~50%, high forward cruise speed
    ctrl = DrivingController()
    straight = ctrl.update(
        LanePerceptionResult(valid=True, confidence=0.95, offset_m=0.0, heading_rad=0.0, curvature=0.0),
        0.0,
    )
    assert straight.state == "DRIVING"
    assert abs(straight.wheel - 50.0) <= 2.0
    assert 25.0 <= straight.speed <= 100.0

    # Left offset/heading/curvature -> wheel < 50% (left)
    left_cmd = DrivingController().update(
        LanePerceptionResult(valid=True, confidence=0.95, offset_m=0.08, heading_rad=0.25, curvature=0.8),
        0.0,
    )
    assert 0.0 <= left_cmd.wheel < 48.0

    # Right offset/heading/curvature -> wheel > 50% (right), symmetric
    right_cmd = DrivingController().update(
        LanePerceptionResult(valid=True, confidence=0.95, offset_m=-0.08, heading_rad=-0.25, curvature=-0.8),
        0.0,
    )
    assert 52.0 < right_cmd.wheel <= 100.0
    assert abs((50.0 - left_cmd.wheel) - (right_cmd.wheel - 50.0)) < 1e-6

    # Sharp curve + off-center reduces speed by >= 20% vs straight cruise
    sharp_cmd = DrivingController().update(
        LanePerceptionResult(valid=True, confidence=0.95, offset_m=0.10, heading_rad=0.35, curvature=2.0),
        0.0,
    )
    assert 0.0 <= sharp_cmd.speed <= straight.speed * 0.80


def test_failsafe_caution_nonfinite_recovery_and_reset() -> None:
    ctrl = DrivingController(ControlConfig(min_confidence=0.30, caution_confidence=0.65))

    # First frame invalid -> immediate FAILSAFE_STOP
    c0 = ctrl.update(LanePerceptionResult(valid=False, confidence=0.0), 0.0)
    assert c0.state == "FAILSAFE_STOP"
    assert c0.wheel == 50.0
    assert c0.speed == 0.0

    # Recovery ramps smoothly from 0% rather than jumping straight to max_speed
    c1 = ctrl.update(LanePerceptionResult(valid=True, confidence=0.95), 0.04)
    assert c1.state == "DRIVING"
    assert 0.0 < c1.speed < 15.0

    # CAUTION slows down relative to full DRIVING
    c_caution = DrivingController().update(LanePerceptionResult(valid=True, confidence=0.45), 0.0)
    c_full = DrivingController().update(LanePerceptionResult(valid=True, confidence=0.95), 0.0)
    assert c_caution.state == "CAUTION"
    assert c_caution.speed < c_full.speed

    # Low confidence below min_confidence or NaN/inf -> immediate FAILSAFE_STOP
    c_low = ctrl.update(LanePerceptionResult(valid=True, confidence=0.20), 0.08)
    assert c_low.state == "FAILSAFE_STOP" and c_low.speed == 0.0 and c_low.wheel == 50.0

    c_nan = DrivingController().update(
        LanePerceptionResult(valid=True, confidence=0.95, offset_m=float("nan")), 0.0
    )
    assert c_nan.state == "FAILSAFE_STOP" and c_nan.speed == 0.0 and c_nan.wheel == 50.0

    c_inf = DrivingController().update(
        LanePerceptionResult(valid=True, confidence=0.95, curvature=float("inf")), 0.0
    )
    assert c_inf.state == "FAILSAFE_STOP" and c_inf.speed == 0.0 and c_inf.wheel == 50.0

    # reset() restores cold-start behavior
    ctrl.reset()
    c_reset = ctrl.update(LanePerceptionResult(valid=True, confidence=0.95), 0.0)
    assert c_reset.speed == c_full.speed


def test_anti_chatter_dt_safety_and_closed_loop_bicycle() -> None:
    # Alternating high-frequency perception noise stays smooth
    ctrl = DrivingController()
    wheels = []
    for k in range(30):
        sign = 1.0 if k % 2 == 0 else -1.0
        cmd = ctrl.update(
            LanePerceptionResult(
                valid=True,
                confidence=0.9,
                offset_m=0.05 * sign,
                heading_rad=0.15 * sign,
                curvature=0.0,
            ),
            k * (1.0 / 30.0),
        )
        wheels.append(cmd.wheel)
    d_wheel = np.abs(np.diff(wheels))
    assert float(d_wheel.max()) <= 10.0

    # Zero, negative, and huge dt never explode or produce out-of-bounds values
    ctrl_dt = DrivingController()
    c_a = ctrl_dt.update(LanePerceptionResult(valid=True, confidence=0.9, offset_m=0.05), 1.0)
    c_dup = ctrl_dt.update(LanePerceptionResult(valid=True, confidence=0.9, offset_m=-0.05), 1.0)
    c_neg = ctrl_dt.update(LanePerceptionResult(valid=True, confidence=0.9, offset_m=0.05), 0.5)
    c_gap = ctrl_dt.update(LanePerceptionResult(valid=True, confidence=0.9, offset_m=-0.05), 10.0)
    for c in (c_a, c_dup, c_neg, c_gap):
        assert 0.0 <= c.wheel <= 100.0
        assert 0.0 <= c.speed <= 100.0

    # Closed-loop 2D kinematic bicycle verification (straight off-center + circular curve)
    cfg = ControlConfig()
    wheelbase_m = 0.16
    v_mps = 0.45
    dt = 0.04

    for kappa, y0 in ((0.0, 0.08), (1.0, 0.04)):
        sim_ctrl = DrivingController(cfg)
        y_car = y0  # + = car left of lane center -> perception offset_m = -y_car
        psi_car = 0.0  # + = car pointed left of tangent -> perception heading_rad = -psi_car
        max_abs_y = abs(y_car)
        for step in range(120):
            perc = LanePerceptionResult(
                valid=True,
                confidence=0.95,
                offset_m=-y_car,
                heading_rad=-psi_car,
                curvature=kappa,
            )
            cmd = sim_ctrl.update(perc, step * dt)
            steer_rad = ((50.0 - cmd.wheel) / 50.0) * cfg.max_steer_rad
            y_car += v_mps * math.sin(psi_car) * dt
            psi_car += ((v_mps / wheelbase_m) * math.tan(steer_rad) - v_mps * kappa) * dt
            max_abs_y = max(max_abs_y, abs(y_car))
        assert max_abs_y < 0.15
        if kappa == 0.0:
            assert abs(y_car) < 0.01
        else:
            assert abs(y_car) < 0.04

    # Sight-distance braking slows down when forward visible ratio < 0.62, preserves full speed >= 0.62
    c_far = DrivingController().update(
        LanePerceptionResult(
            valid=True,
            confidence=0.95,
            debug_info={"visible_fwd_ratio": 0.85},
        ),
        0.0,
    )
    c_short = DrivingController().update(
        LanePerceptionResult(
            valid=True,
            confidence=0.95,
            debug_info={"visible_fwd_ratio": 0.30},
        ),
        0.0,
    )
    assert c_far.speed == pytest.approx(ControlConfig().max_speed)
    assert c_short.speed < c_far.speed * 0.60

    # HOLDING steers straight on stale geometry and caps speed at min_speed
    c_normal = DrivingController().update(
        LanePerceptionResult(
            valid=True,
            confidence=0.55,
            offset_m=0.02,
            heading_rad=0.45,
            curvature=0.25,
            debug_info={"state": "TRACKING", "visible_fwd_ratio": 0.40},
        ),
        0.0,
    )
    c_hold = DrivingController().update(
        LanePerceptionResult(
            valid=True,
            confidence=0.55,
            offset_m=0.02,
            heading_rad=0.45,
            curvature=0.25,
            debug_info={"state": "HOLDING", "visible_fwd_ratio": 0.40},
        ),
        0.0,
    )
    assert c_normal.wheel < 50.0
    assert c_hold.wheel == pytest.approx(50.0)
    assert c_hold.speed <= ControlConfig().min_speed + 1e-6
