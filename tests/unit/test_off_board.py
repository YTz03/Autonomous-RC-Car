"""The road is doubted, then dropped, when the floor under it stops looking like a board."""

from __future__ import annotations

import cv2
import numpy as np

from autonomous_rc_car.core_pipeline.config import PerceptionConfig, load_config
from autonomous_rc_car.core_pipeline.contracts import Frame
from autonomous_rc_car.lane_perception import RoadDetector
from autonomous_rc_car.lane_perception import floor_plane as fp
from autonomous_rc_car.lane_perception.off_board import DOUBT, GONE, ON, BoardWatch

FLOOR = fp.COURSE


def _picture(floor_grey: int, grain: float, colour: tuple[int, int, int] | None = None) -> np.ndarray:
    """A bright room above the horizon, and below it a floor of the given look."""
    rng = np.random.default_rng(1)
    img = np.full((180, 320, 3), 190, np.uint8)
    below = np.full((180 - 94, 320, 3), colour or (floor_grey,) * 3, np.float32)
    below += rng.normal(0, grain, below.shape[:2])[..., None]
    img[94:] = np.clip(below, 0, 255).astype(np.uint8)
    return img


BOARD = _picture(215, 0.0)
TILES = _picture(120, 7.0)
PINK = _picture(0, 0.0, colour=(180, 150, 240))


def _run(watch: BoardWatch, img: np.ndarray, seconds: float, start: float = 0.0) -> list[str]:
    path = np.column_stack([np.zeros(10), np.linspace(0, 6, 10)])
    return [watch.update(img, FLOOR, path, start + i / 30) for i in range(int(seconds * 30))]


def test_a_board_is_never_doubted() -> None:
    assert set(_run(BoardWatch(), BOARD, 4.0)) == {ON}


def test_tiles_are_doubted_after_a_second_and_dropped_after_one_and_a_half() -> None:
    watch = BoardWatch()
    _run(watch, BOARD, 1.0)
    states = _run(watch, TILES, 2.0, start=1.0)
    assert states[15] == ON
    assert states[30] == DOUBT
    assert states[-1] == GONE


def test_a_single_bad_picture_changes_nothing() -> None:
    watch = BoardWatch()
    _run(watch, BOARD, 2.0)
    assert _run(watch, TILES, 0.1, start=2.0)[-1] == ON


def test_one_good_picture_does_not_bring_the_road_back_but_several_do() -> None:
    watch = BoardWatch()
    _run(watch, TILES, 2.0)
    assert _run(watch, BOARD, 1 / 30, start=2.0) == [GONE]
    assert _run(watch, BOARD, 1.5, start=2.0 + 1 / 30)[-1] == ON


def test_a_coloured_board_is_noticed_by_its_colour() -> None:
    watch = BoardWatch()
    _run(watch, PINK, 1.0)
    assert _run(watch, _picture(215, 0.0), 2.0, start=1.0)[-1] == GONE


def _with_road(ground: np.ndarray) -> np.ndarray:
    """A straight road painted on the floor of a picture."""
    img = ground.copy()
    for side in (-0.5, 0.0, 0.5):
        for i, near in enumerate(np.arange(1.8, 9.0, 0.2)):
            if side == 0.0 and i % 4 > 1:
                continue  # dashed
            u, v = fp.MAT.to_pixels(np.full(2, side * fp.MAT.road_w), np.array([near, near + 0.2]))
            ends = np.round(np.column_stack([u, v])).astype(int)
            cv2.line(img, ends[0].tolist(), ends[1].tolist(), (30, 30, 30), max(1, int(12 / near)))
    return img


def test_the_detector_drops_a_road_that_is_not_on_a_board() -> None:
    def valid(img: np.ndarray, check: bool) -> bool:
        detector = RoadDetector(PerceptionConfig(off_board_check=check))
        return [detector.process(Frame(img, i, i / 30)).valid for i in range(90)][-1]

    board, tiles = _with_road(BOARD), _with_road(TILES)
    assert valid(board, check=True)
    assert valid(tiles, check=False)  # the road itself can be read
    assert not valid(tiles, check=True)


def test_the_check_is_off_unless_set() -> None:
    detector = RoadDetector()
    assert detector.cfg.off_board_check is False
    assert load_config("config/default.yaml").perception.off_board_check is False
    for i in range(60):
        result = detector.process(Frame(TILES, i, i / 30))
    assert not (result.debug_info or {}).get("off_board")
