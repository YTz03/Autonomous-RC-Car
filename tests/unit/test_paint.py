"""Paint of one picture: dashes and solid lines told apart, and only on the board's floor."""

from __future__ import annotations

import numpy as np
import pytest

from road_drawing import BOARD, beside, blank, paint_dashes, paint_strip, picture, speckled_floor, straight_road

from autonomous_rc_car.lane_perception import floor_plane as fp
from autonomous_rc_car.lane_perception.paint import board_ahead, find_paint, on_board

FLOOR = fp.Floor()
# board, paint, floor beside the board
BOARDS = [
    pytest.param(215, 30, 110, id="white"),
    pytest.param(165, 20, 80, id="pink"),
    pytest.param(60, 230, 170, id="dark"),
]


def _found(img: np.ndarray, light: bool = False):
    return find_paint(img, FLOOR, 25.0, light)


def test_dashes_and_solid_lines_are_told_apart() -> None:
    paint = _found(picture(straight_road()))
    assert len(paint.lines) == 2
    assert sorted(np.sign(line.points[:, 0].mean()) for line in paint.lines) == [-1, 1]
    assert len(paint.dashes.length) >= 4
    assert np.abs(paint.dashes.centre[:, 0]).max() < 0.1
    near = paint.dashes.pick(paint.dashes.centre[:, 1] < 4.0)
    assert np.abs(np.abs(near.direction[:, 1]) - 1).max() < 0.05  # pointing ahead
    assert near.length.max() < 0.7


def test_far_dashes_stay_apart() -> None:
    paint = _found(picture(straight_road(), left=None, right=None))
    ahead = np.sort(paint.dashes.centre[:, 1])
    assert (ahead > 4.5).sum() >= 2
    assert np.diff(ahead).min() > 0.6  # one dash and gap apart, none merged


def test_a_square_mark_is_a_dash_only_where_the_picture_cuts_it_off() -> None:
    def square(near: float) -> int:
        img = blank()
        paint_strip(img, straight_road(start=near, end=near + 0.16), FLOOR, wide=0.12)
        return len(_found(img).dashes.length)

    assert square(3.0) == 0  # as wide as long: not a dash
    assert square(1.84) == 1  # cut off by the bottom of the picture, so its length is unknown


def test_a_thin_solid_line_stays_in_one_piece() -> None:
    img = blank()
    paint_strip(img, straight_road(x=1.0), FLOOR, wide=0.06)
    paint = _found(img)
    assert len(paint.lines) == 1 and paint.lines[0].length > 3.0
    assert not len(paint.dashes.length)


def test_light_paint_is_found_on_a_dark_floor() -> None:
    img = picture(straight_road(), board=60, paint=210)
    assert len(_found(img, light=True).dashes.length) >= 4
    assert not len(_found(img, light=False).lines)


@pytest.mark.parametrize(("board", "paint", "outside"), BOARDS)
def test_the_edge_of_the_board_and_floor_seams_are_refused(board: int, paint: int, outside: int) -> None:
    middle = straight_road()
    img = picture(middle, left=None, right=None, board=board, paint=paint)
    # the board ends right of the road; marks on its edge and on the floor beside it
    u, v = FLOOR.to_pixels(np.full(200, 1.4), np.linspace(1.3, 12, 200))
    for x, y in zip(u, v):
        img[int(2 * y) :, int(2 * x) :] = outside
    seam = 255 if paint > board else 5
    paint_dashes(img, beside(middle, 1.4), FLOOR, colour=seam)
    paint_dashes(img, beside(middle, 2.4), FLOOR, phase=0.3, colour=seam)

    found = _found(img, light=paint > board).dashes
    assert (found.centre[:, 0] > 1.0).sum() >= 3  # they are found as marks
    kept, colours = on_board(img, FLOOR, found, np.full(3, float(board)))
    assert len(kept.length) >= 4 and np.abs(kept.centre[:, 0]).max() < 0.2
    assert np.abs(colours - board).max() < 20


def test_floor_that_is_not_the_board_is_noticed() -> None:
    board = np.full(3, float(BOARD))
    assert board_ahead(blank(), FLOOR, board)
    assert not board_ahead(speckled_floor(1, board=110), FLOOR, board)
    assert board_ahead(speckled_floor(1, board=110), FLOOR, None)  # its colour is not known yet
