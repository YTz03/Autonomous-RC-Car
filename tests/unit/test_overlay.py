"""Unit tests for LaneOverlayRenderer."""

from __future__ import annotations

import numpy as np

from autonomous_rc_car.contracts import DrivingCommand, Frame, LanePerceptionResult
from autonomous_rc_car.overlay import LaneOverlayRenderer


def test_overlay_draws_yellow_center_line_without_mutating_input() -> None:
    raw = np.zeros((120, 160, 3), dtype=np.uint8)
    raw_copy = raw.copy()
    frame = Frame(image=raw, frame_index=0, timestamp_s=0.0)
    pts = np.array([[80, 110], [80, 90], [85, 70]], dtype=np.int32)
    perc = LanePerceptionResult(
        valid=True,
        confidence=0.9,
        center_line_px=pts,
        debug_info={
            "left_line_px": np.array([[40, 110], [50, 70]], dtype=np.int32),
            "right_line_px": np.array([[120, 110], [110, 70]], dtype=np.int32),
            "roi_polygon_px": np.array([[0, 119], [0, 66], [159, 66], [159, 119]], dtype=np.int32),
            "polarity_used": "dark_on_light",
            "state": "TRACKING",
        },
    )
    cmd = DrivingCommand(wheel=50.0, speed=0.0, state="NEUTRAL")

    clean = LaneOverlayRenderer(debug_overlay=False).render(frame, perc, cmd)
    assert np.array_equal(raw, raw_copy)
    yellow_mask = (clean[:, :, 0] == 0) & (clean[:, :, 1] == 255) & (clean[:, :, 2] == 255)
    assert yellow_mask.sum() > 20

    # No debug lines in clean mode
    green_mask = (clean[:, :, 0] == 0) & (clean[:, :, 1] == 220) & (clean[:, :, 2] == 0)
    assert green_mask.sum() == 0

    dbg = LaneOverlayRenderer(debug_overlay=True).render(frame, perc, cmd)
    dbg_green = (dbg[:, :, 0] == 0) & (dbg[:, :, 1] == 220) & (dbg[:, :, 2] == 0)
    assert dbg_green.sum() > 10

    # Invalid perception draws no yellow center line
    lost_out = LaneOverlayRenderer(debug_overlay=False).render(
        frame, LanePerceptionResult(valid=False, confidence=0.0), cmd
    )
    assert np.array_equal(lost_out, raw_copy)
