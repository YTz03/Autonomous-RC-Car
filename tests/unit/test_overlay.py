"""Unit tests for LaneOverlayRenderer."""

from __future__ import annotations

import numpy as np

from autonomous_rc_car.core_pipeline.contracts import DrivingCommand, Frame, LanePerceptionResult
from autonomous_rc_car.lane_perception.overlay import LaneOverlayRenderer


def test_overlay_draws_yellow_center_line_and_controls_without_mutating_input() -> None:
    raw = np.zeros((180, 320, 3), dtype=np.uint8)
    raw_copy = raw.copy()
    frame = Frame(image=raw, frame_index=0, timestamp_s=0.0)
    pts = np.array([[160, 170], [160, 140], [170, 110]], dtype=np.int32)
    perc = LanePerceptionResult(
        valid=True,
        confidence=0.9,
        center_line_px=pts,
        debug_info={
            "left_line_px": np.array([[90, 170], [110, 110]], dtype=np.int32),
            "right_line_px": np.array([[230, 170], [210, 110]], dtype=np.int32),
            "roi_polygon_px": np.array([[0, 179], [0, 99], [319, 99], [319, 179]], dtype=np.int32),
            "polarity_used": "dark_on_light",
            "state": "TRACKING",
        },
    )
    cmd = DrivingCommand(wheel=42.0, speed=58.0, state="DRIVING")

    clean = LaneOverlayRenderer(debug_overlay=False, show_controls=True).render(frame, perc, cmd)
    assert np.array_equal(raw, raw_copy)
    yellow_mask = (clean[:, :, 0] == 0) & (clean[:, :, 1] == 255) & (clean[:, :, 2] == 255)
    assert yellow_mask.sum() > 20

    # Gate 2a corner box renders white Wheel/Speed text in top-left corner
    top_left_white = (
        (clean[:80, :180, 0] > 200) & (clean[:80, :180, 1] > 200) & (clean[:80, :180, 2] > 200)
    )
    assert top_left_white.sum() > 20

    # Clean mode draws yellow center line and outer boundaries by default
    green_mask = (clean[:, :, 0] == 0) & (clean[:, :, 1] == 220) & (clean[:, :, 2] == 0)
    assert green_mask.sum() > 10

    # show_boundaries=False suppresses outer boundary lines in clean mode
    no_bounds = LaneOverlayRenderer(
        debug_overlay=False, show_controls=True, show_boundaries=False
    ).render(frame, perc, cmd)
    assert ((no_bounds[:, :, 0] == 0) & (no_bounds[:, :, 1] == 220) & (no_bounds[:, :, 2] == 0)).sum() == 0

    dbg = LaneOverlayRenderer(debug_overlay=True, show_controls=True).render(frame, perc, cmd)
    dbg_green = (dbg[:, :, 0] == 0) & (dbg[:, :, 1] == 220) & (dbg[:, :, 2] == 0)
    assert dbg_green.sum() > 10

    # Invalid perception draws no yellow center line (controls box still renders when show_controls=True)
    stop_cmd = DrivingCommand(wheel=50.0, speed=0.0, state="FAILSAFE_STOP")
    lost_ctrl = LaneOverlayRenderer(debug_overlay=False, show_controls=True).render(
        frame, LanePerceptionResult(valid=False, confidence=0.0), stop_cmd
    )
    lost_yellow = (lost_ctrl[:, :, 0] == 0) & (lost_ctrl[:, :, 1] == 255) & (lost_ctrl[:, :, 2] == 255)
    assert lost_yellow.sum() == 0

    lost_plain = LaneOverlayRenderer(debug_overlay=False, show_controls=False).render(
        frame, LanePerceptionResult(valid=False, confidence=0.0), stop_cmd
    )
    assert np.array_equal(lost_plain, raw_copy)
