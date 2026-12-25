"""A car with its camera mounted at another tilt: one camera model has to do (SC-006)."""

from __future__ import annotations

import pytest

from road_drawing import drive, picture, straight_road

from autonomous_rc_car.lane_perception import floor_plane as fp


@pytest.mark.parametrize("horizon", [0.468, 0.488, 0.51, 0.538, 0.555])
def test_the_road_is_found_at_other_camera_tilts(horizon: float) -> None:
    seen_by = fp.Floor(horizon * fp.H)
    result = drive(picture(straight_road(x=0.25), floor=seen_by))
    assert result.valid and result.debug_info["state"] == "TRACKING"
    # the offset is read off a floor assumed at another tilt, so only the side and rough size hold
    assert -0.06 < result.offset_m < -0.015
