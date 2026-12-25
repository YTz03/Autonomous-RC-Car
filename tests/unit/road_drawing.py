"""Roads drawn on the floor as the car camera sees them, for the perception tests.

Lengths are in camera heights: x to the right, z forward.
"""

from __future__ import annotations

import math

import cv2
import numpy as np

from autonomous_rc_car.core_pipeline.contracts import Frame, LanePerceptionResult
from autonomous_rc_car.lane_perception import RoadDetector
from autonomous_rc_car.lane_perception import floor_plane as fp

BOARD, PAINT = 200, 30
DASH, GAP = 0.5, 0.45  # length of a dash and of the gap after it
LINE_WIDE = 0.11
_SUPER = 2  # drawn at 640 x 360


def straight_road(x: float = 0.0, start: float = -4.0, end: float = 14.0) -> np.ndarray:
    z = np.arange(start, end, 0.05)
    return np.column_stack([np.full_like(z, x), z])


def bent_road(turns: list[tuple[float, float]], x: float = 0.0, start: float = -4.0) -> np.ndarray:
    """A middle line made of pieces (length, curvature); positive curvature bends left."""
    points, heading, here = [np.array([x, start])], 0.0, np.array([x, start])
    for length, curvature in turns:
        for _ in range(int(round(length / 0.05))):
            heading += 0.05 * curvature
            here = here + 0.05 * np.array([-math.sin(heading), math.cos(heading)])
            points.append(here)
    return np.array(points)


def beside(road: np.ndarray, offset: float) -> np.ndarray:
    """The line ``offset`` to the right of a road."""
    along = np.gradient(road, axis=0)
    along /= np.linalg.norm(along, axis=1, keepdims=True)
    return road + offset * np.column_stack([along[:, 1], -along[:, 0]])


def paint_strip(img: np.ndarray, line: np.ndarray, floor: fp.Floor, wide: float = LINE_WIDE, colour: int = PAINT) -> None:
    """A painted strip along a floor line."""
    across = beside(line, wide / 2) - line
    for i in range(len(line) - 1):
        quad = np.array(
            [line[i] - across[i], line[i] + across[i], line[i + 1] + across[i + 1], line[i + 1] - across[i + 1]]
        )
        if quad[:, 1].min() < 1.2 or (np.abs(quad[:, 0]) > 1.6 * quad[:, 1]).any():
            continue
        u, v = floor.to_pixels(quad[:, 0], quad[:, 1])
        cv2.fillConvexPoly(img, np.int32(np.round(np.column_stack([u, v]) * _SUPER * 16)), (colour,) * 3, cv2.LINE_AA, 4)


def paint_dashes(
    img: np.ndarray, middle: np.ndarray, floor: fp.Floor, phase: float = 0.0, colour: int = PAINT
) -> None:
    along = np.r_[0.0, np.cumsum(np.hypot(*np.diff(middle, axis=0).T))]
    for start in np.arange(-phase, along[-1], DASH + GAP):
        dash = middle[(along >= start) & (along <= start + DASH)]
        if len(dash) > 1:
            paint_strip(img, dash, floor, colour=colour)


def blank(colour: int = BOARD) -> np.ndarray:
    return np.full((fp.H * _SUPER, fp.W * _SUPER, 3), colour, np.uint8)


def picture(
    middle: np.ndarray | None,
    left: float | np.ndarray | None = -1.5,
    right: float | np.ndarray | None = 1.5,
    floor: fp.Floor | None = None,
    phase: float = 0.0,
    board: int = BOARD,
    paint: int = PAINT,
) -> np.ndarray:
    """A road: dashes on ``middle`` and a solid line on each side.

    An edge is given as its distance to the side of the middle, as its own line, or not at all.
    """
    floor = floor or fp.Floor()
    img = blank(board)
    if middle is None:
        return img
    for edge in (left, right):
        if edge is not None:
            paint_strip(img, edge if isinstance(edge, np.ndarray) else beside(middle, edge), floor, colour=paint)
    paint_dashes(img, middle, floor, phase, paint)
    return img


def speckled_floor(seed: int, board: int = 180, speck: int = 40) -> np.ndarray:
    rng = np.random.default_rng(seed)
    img = blank(board)
    for _ in range(350):
        centre = (int(rng.integers(0, 640)), int(rng.integers(190, 360)))
        axes = (int(rng.integers(2, 14)), int(rng.integers(2, 8)))
        cv2.ellipse(img, centre, axes, float(rng.integers(0, 180)), 0, 360, (speck,) * 3, -1)
    return img


def show(det: RoadDetector, image: np.ndarray, frames: int = 1, start: int = 0) -> list[LanePerceptionResult]:
    """Show one picture several times in a row, 25 pictures a second."""
    return [det.process(Frame(image, i, i / 25)) for i in range(start, start + frames)]


def drive(image: np.ndarray, frames: int = 5) -> LanePerceptionResult:
    return show(RoadDetector(), image, frames)[-1]


def metres(value: float) -> float:
    """Camera heights as metres with the default lane width."""
    return value * 0.30 / 2.258
