"""RoadDetector: follows the dashes on drawn roads and ignores floors without a road."""

from __future__ import annotations

import math

import cv2
import numpy as np
import pytest

from road_drawing import (
    BOARD,
    bent_road,
    blank,
    drive,
    metres,
    paint_strip,
    picture,
    show,
    speckled_floor,
    straight_road,
)

from autonomous_rc_car.core_pipeline.config import PerceptionConfig
from autonomous_rc_car.core_pipeline.contracts import Frame, LanePerceptionResult
from autonomous_rc_car.lane_perception import RoadDetector
from autonomous_rc_car.lane_perception import floor_plane as fp

FLOOR = fp.Floor()
CORNER = 1 / 2.0  # curvature of the drawn bends, in camera heights


def _off(result: LanePerceptionResult, road: np.ndarray, near: float = 1.8, far: float = 4.5) -> float:
    """Largest distance, in camera heights, between the reported path and the drawn middle."""
    path = result.path_m / metres(1.0)
    path = path[(path[:, 1] > near) & (path[:, 1] < far)]
    assert len(path) > 5
    return float(np.sqrt(((path[:, None] - road[None]) ** 2).sum(-1)).min(1).max())


@pytest.mark.parametrize("x", [-0.5, 0.0, 0.5])
def test_offset_on_a_straight_has_the_right_side_and_is_within_2_cm(x: float) -> None:
    result = drive(picture(straight_road(x)))
    assert result.valid and result.debug_info["state"] == "TRACKING"
    assert result.offset_m == pytest.approx(-metres(x), abs=0.02)  # road to the right -> negative
    assert abs(result.heading_rad) < 0.05
    assert abs(result.curvature) < 0.3
    assert result.next_corner == 0


def test_a_road_pointing_left_has_a_positive_heading() -> None:
    road = straight_road()
    road[:, 0] -= 0.15 * road[:, 1]
    result = drive(picture(road))
    assert result.heading_rad == pytest.approx(math.atan(0.15), abs=0.05)
    assert result.offset_m > 0


@pytest.mark.parametrize("side", [1, -1], ids=["left", "right"])
def test_a_90_degree_corner_is_followed(side: int) -> None:
    road = bent_road([(6.0, 0.0), (math.pi, side * CORNER), (4.0, 0.0)])
    result = drive(picture(road))
    assert result.valid
    assert _off(result, road, far=4.0) < 0.2
    assert result.curvature * side > 0.5  # 1/m, positive to the left
    assert result.next_corner == -side
    assert -side * result.path_m[-1, 0] > 0.1


def test_an_s_bend_is_followed() -> None:
    road = bent_road([(6.5, 0.0), (1.4, -0.35), (1.4, 0.35), (6.0, 0.0)])
    result = drive(picture(road))
    assert result.valid and _off(result, road, far=5.0) < 0.2


def test_the_middle_stays_on_round_dashes_inside_a_square_outer_corner() -> None:
    road = bent_road([(6.5, 0.0), (math.pi, CORNER), (4.0, 0.0)])
    out = np.linspace(-4.0, 4.5, 200)  # outer line: straight on, then square to the left
    square = np.vstack(
        [
            np.column_stack([np.full_like(out, 1.5), out]),
            np.column_stack([np.linspace(1.5, -5.0, 150), np.full(150, 4.5)]),
        ]
    )
    result = drive(picture(road, left=-1.5, right=square))
    assert result.valid and _off(result, road, far=3.8) < 0.2


def test_a_start_line_across_the_road_does_not_break_it() -> None:
    road = straight_road()
    img = picture(road)
    across = np.column_stack([np.linspace(-1.4, 1.4, 60), np.full(60, 3.4)])
    paint_strip(img, across, FLOOR, wide=0.25)
    result = drive(img)
    assert result.valid and _off(result, road, far=6.0) < 0.1
    assert result.path_m[-1, 1] > metres(6.0)


def test_letters_on_the_board_are_not_taken_for_dashes() -> None:
    road = straight_road()
    img = picture(road)
    cv2.putText(img, "START HERE", (360, 300), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (30, 30, 30), 2, cv2.LINE_AA)
    result = drive(img)
    assert result.valid and _off(result, road) < 0.1


def test_a_second_road_beside_the_first_is_left_alone() -> None:
    road = straight_road(0.2)
    img = picture(road)
    for offset, side in ((3.0, None), (4.5, 1.5)):
        other = picture(straight_road(0.2 + offset), left=None, right=side)
        img = np.minimum(img, other)
    det = RoadDetector()
    for result in show(det, img, 12)[2:]:
        assert result.valid and _off(result, road) < 0.1


def test_road_width_is_twice_the_distance_to_the_nearer_edge_once_one_was_seen() -> None:
    only_dashes = drive(picture(straight_road(), left=None, right=None), 8)
    assert only_dashes.valid and only_dashes.road_width_m == pytest.approx(PerceptionConfig().lane_width_m)
    uneven = drive(picture(straight_road(), left=-1.1, right=1.9), 40)
    assert uneven.road_width_m == pytest.approx(2 * metres(1.1), rel=0.12)
    assert abs(uneven.offset_m) < 0.02  # the edges never pull the middle away from the dashes


def test_edge_lines_are_reported_only_when_in_view_and_in_order() -> None:
    both = drive(picture(straight_road())).debug_info
    for key, side in (("left_line_px", -1), ("right_line_px", 1)):
        line = both[key]
        assert len(line) >= 2 and np.sign(line[0, 0] - 320) == side
        assert np.all(np.diff(line[:, 1]) <= 0)  # from near to far
    one = drive(picture(straight_road(), left=None), 8).debug_info
    assert one["left_line_px"] is None and one["right_line_px"] is not None


def test_pixels_match_the_size_of_the_incoming_picture() -> None:
    img = picture(straight_road())
    small = drive(img).center_line_px
    large = drive(cv2.resize(img, (1280, 720), interpolation=cv2.INTER_CUBIC)).center_line_px
    assert large[0, 0] == pytest.approx(2 * small[0, 0], abs=6)
    assert large[:, 1].max() > 360


def test_a_new_road_is_trusted_only_after_three_pictures() -> None:
    results = show(RoadDetector(), picture(straight_road()), 4)
    assert [r.valid for r in results] == [False, False, True, True]


def test_more_linked_dashes_give_more_confidence() -> None:
    road = straight_road()
    many = drive(picture(road))
    few = drive(picture(straight_road(end=4.4)), 6)
    assert few.valid and 2 <= few.debug_info["dashes"] < many.debug_info["dashes"]
    assert 0.70 <= few.confidence < many.confidence <= 0.98


@pytest.mark.parametrize("seed", range(10))
def test_a_speckled_floor_is_never_a_road(seed: int) -> None:
    for board, speck in ((180, 40), (70, 200)):  # dark specks and light ones
        assert not any(r.valid for r in show(RoadDetector(), speckled_floor(seed, board, speck), 8))


def test_light_dashes_on_a_dark_floor_are_found_and_followed() -> None:
    det = RoadDetector()
    img = picture(straight_road(0.3), board=60, paint=215)
    result = show(det, img, 5)[-1]
    assert result.valid and result.offset_m == pytest.approx(-metres(0.3), abs=0.02)
    # a new drive on a light floor goes back to dark paint
    det.reset()
    assert show(det, picture(straight_road()), 5)[-1].valid


def test_floor_odometry_measures_forward_motion() -> None:
    rng = np.random.default_rng(1)
    points = np.column_stack([rng.uniform(-4, 4, 400), rng.uniform(1.5, 9, 400)])

    def view(forward: float) -> np.ndarray:
        img = np.full((360, 640, 3), 180, np.uint8)
        z = points[:, 1] - forward
        for u, v, d in zip(*FLOOR.to_pixels(points[:, 0], z), z):
            if d > 1.2:
                cv2.circle(img, (int(32 * u), int(32 * v)), int(16 * 14 / d), (50, 50, 50), -1, cv2.LINE_AA, 4)
        return img

    odometry = fp.FloorOdometry(FLOOR)
    assert odometry.update(view(0.0)) is None
    side, forward, turn = odometry.update(view(0.1))
    assert abs(forward - 0.1) < 0.02 and abs(side) < 0.02 and abs(turn) < 0.02


def test_reset_forgets_the_road() -> None:
    det = RoadDetector()
    show(det, picture(straight_road()), 5)
    det.reset()
    assert not det.process(Frame(blank(BOARD), 0, 0.0)).valid


def test_a_road_is_not_started_by_dashes_without_a_solid_line_beside_three_of_them() -> None:
    short = straight_road(end=4.6)
    assert not drive(picture(short, left=None, right=None), 8).valid
    assert drive(picture(short, right=None), 8).valid
