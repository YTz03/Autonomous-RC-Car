"""The road from one picture to the next: memory and its limits, and no jumps (FR-005, FR-017)."""

from __future__ import annotations

import numpy as np
import pytest

from road_drawing import beside, blank, metres, paint_strip, picture, speckled_floor, straight_road

from autonomous_rc_car.core_pipeline.contracts import Frame, LanePerceptionResult
from autonomous_rc_car.lane_perception import RoadDetector
from autonomous_rc_car.lane_perception import floor_plane as fp


class Camera:
    """Feeds a detector one picture after the other, 25 a second."""

    def __init__(self) -> None:
        self.detector, self.pictures = RoadDetector(), 0

    def see(self, image: np.ndarray, times: int = 1) -> list[LanePerceptionResult]:
        out = []
        for _ in range(times):
            out.append(self.detector.process(Frame(image, self.pictures, self.pictures / 25)))
            self.pictures += 1
        return out


ROAD = picture(straight_road())
def _edges_only() -> np.ndarray:
    """The solid lines alone, as when the dashes are out of view."""
    img = blank()
    for side in (-1.5, 1.5):
        paint_strip(img, straight_road(side), fp.Floor())
    return img


def test_a_blank_board_is_bridged_from_memory_and_then_lost() -> None:
    camera = Camera()
    camera.see(ROAD, 8)
    gone = camera.see(blank(), 30)
    remembered = [r for r in gone if r.valid]
    assert 10 <= len(remembered) <= 23  # at most 0.9 s
    assert all(r.debug_info["state"] == "MEMORY" and r.confidence == 0.5 for r in remembered)
    assert not gone[-1].valid and gone[-1].debug_info["state"] == "LOST"


def test_solid_lines_hold_the_road_far_longer_than_memory() -> None:
    camera = Camera()
    camera.see(ROAD, 8)
    held = camera.see(_edges_only(), 150)  # 6 s
    assert all(r.valid and r.debug_info["state"] == "EDGES" for r in held)
    assert 0.69 < held[0].confidence <= 0.70
    assert np.all(np.diff([r.confidence for r in held]) <= 0) and held[-1].confidence >= 0.65
    assert max(abs(r.offset_m) for r in held) < 0.02
    assert not camera.see(_edges_only(), 75)[-1].valid  # but not without end


def test_off_the_board_the_road_is_gone_within_a_second() -> None:
    camera = Camera()
    camera.see(ROAD, 8)
    off = camera.see(speckled_floor(4, board=110), 25)
    assert not off[-1].valid
    assert sum(r.valid for r in off) <= 22


def test_lines_in_view_win_over_memory() -> None:
    camera = Camera()
    camera.see(ROAD, 8)
    camera.see(blank(), 10)
    result = camera.see(picture(straight_road(0.25)), 2)[-1]
    assert result.debug_info["state"] == "TRACKING"
    assert result.offset_m == pytest.approx(-metres(0.25), abs=0.012)


def test_the_middle_does_not_change_to_the_other_side_of_an_edge_line() -> None:
    camera = Camera()
    camera.see(ROAD, 8)
    # only a row of dashes on the far side of the right edge line is left to see
    img = _edges_only()
    img = np.minimum(img, picture(straight_road(2.9), left=None, right=None))
    for result in camera.see(img, 40):
        assert not result.valid or abs(result.offset_m) < 0.05


def test_a_road_that_stays_elsewhere_is_taken_over_only_after_several_pictures() -> None:
    camera = Camera()
    camera.see(picture(straight_road(), left=None), 8)
    moved = straight_road(-1.0)
    after = camera.see(picture(moved, left=None, right=beside(moved, 1.5)), 40)
    assert abs(after[1].offset_m) < 0.03  # not at once
    assert after[-1].valid and after[-1].offset_m == pytest.approx(metres(1.0), abs=0.03)


def test_the_road_moves_smoothly_while_the_car_drifts_across_it() -> None:
    camera = Camera()
    camera.see(ROAD, 8)
    offsets = [camera.see(picture(straight_road(x)))[0].offset_m for x in np.arange(0.0, 0.5, 0.05)]
    assert np.all(np.diff(offsets) < 0.001)
    assert np.abs(np.diff(offsets)).max() < 0.02
    assert offsets[-1] == pytest.approx(-metres(0.45), abs=0.02)
