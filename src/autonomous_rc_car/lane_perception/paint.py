"""The painted marks of one picture: dashes and solid lines, and the floor around them.

Marks are thin strips that are darker (or lighter) than the floor around them.  Each is placed
on the floor, so that its real length and width tell a dash from a solid line, whatever its
distance.  Lengths are in camera heights.
"""

from __future__ import annotations

import math
from typing import NamedTuple

import cv2
import numpy as np

from autonomous_rc_car.lane_perception import floor_plane as fp

_SCALE = 2  # marks are looked for at 640 x 360
_THIN = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (27, 27))  # anything wider than this is not paint
# a pixel must also reach this share of the strongest paint next to it, which keeps far dashes
# apart that would otherwise blur into one line
_RELATIVE_STRENGTH, _NEIGHBOURHOOD = 0.5, np.ones((9, 9), np.uint8)
_BELOW_HORIZON = 14  # rows just under the horizon are too far away to measure

_MIN_PIXELS = 10  # smaller specks are not marks
_MAX_SAMPLES = 400  # pixels of a mark that are placed on the floor
_MIN_SAMPLES = 6
_REACH_AHEAD, _REACH_ASIDE = 9.0, 7.0  # floor further away is not measured
_DASH_MIN, _DASH_MAX = 0.10, 1.95  # length of a dash; anything longer is a solid line
_DASH_WIDTH = 0.40  # a dash is narrower than this
_DASH_SLENDER = 1.15  # length over width, unless the picture cuts the dash off
_CURVED_LONG, _CURVED_WIDE = 1.0, 0.5  # a bent solid line is shorter but wide
_LINE_SPARSE = 9  # a line covers little of its box; a patch that fills it is not paint

_SIDE_GAP = 0.16  # how far beside a dash its floor is looked at, past its own half width
_SAME_FLOOR = 38  # largest colour difference between the two sides of a dash
_BOARD_FLOOR = 62  # and between one side and the board; picture corners are darker
_GROUND_X, _GROUND_Z = (-1.2, 1.2, 13), (1.5, 3.0, 8)  # floor in front of the car
_GROUND_MATCH, _GROUND_SHARE = 55, 0.35  # colour difference, and share that must look like the board
_BLANK_Z = (1.2, 6.0)  # range in which the floor beside dashes can be judged
_BLANK_MIN_PIXELS = 12


class Dashes(NamedTuple):
    """Painted dashes on the floor, one row each."""

    centre: np.ndarray  # (N, 2)
    direction: np.ndarray  # (N, 2) unit vectors, either way round
    length: np.ndarray  # (N,)
    width: np.ndarray  # (N,)

    def pick(self, index) -> Dashes:
        return Dashes(*(values[index] for values in self))


class SolidLine(NamedTuple):
    """A long painted mark, as the floor points of its pixels."""

    points: np.ndarray  # (N, 2)
    length: float
    width: float


class Paint(NamedTuple):
    """Everything painted that one picture shows."""

    mask: np.ndarray  # 1 where paint, at 640 x 360
    dashes: Dashes
    lines: list[SolidLine]


def squared_distances(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Squared distance of every point of ``a`` to every point of ``b``, shape (len(a), len(b)).

    Written per coordinate, which is several times faster than summing over the last axis.
    """
    dx, dz = a[:, 0, None] - b[None, :, 0], a[:, 1, None] - b[None, :, 1]
    return dx * dx + dz * dz


def find_paint(image: np.ndarray, floor: fp.Floor, threshold: float, light: bool = False) -> Paint:
    """Dark marks on a lighter floor, or with ``light`` the other way round."""
    mask = _mask(image, floor, threshold, light)
    dashes, lines = _sort_marks(mask, floor)
    return Paint(mask, dashes, lines)


def _mask(image: np.ndarray, floor: fp.Floor, threshold: float, light: bool) -> np.ndarray:
    size = (fp.W * _SCALE, fp.H * _SCALE)
    gray = cv2.cvtColor(cv2.resize(image, size, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    strength = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT if light else cv2.MORPH_BLACKHAT, _THIN)
    strong = (strength > threshold) & (strength > _RELATIVE_STRENGTH * cv2.dilate(strength, _NEIGHBOURHOOD))
    mask = strong.astype(np.uint8)
    mask[: int(floor.horizon * _SCALE) + _BELOW_HORIZON] = 0
    return mask


def _sort_marks(mask: np.ndarray, floor: fp.Floor) -> tuple[Dashes, list[SolidLine]]:
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    dashes, lines = [], []
    for i in range(1, count):
        x, y, w, h, area = stats[i]
        if area < _MIN_PIXELS:
            continue
        ys, xs = np.nonzero(labels[y : y + h, x : x + w] == i)
        step = max(1, len(xs) // _MAX_SAMPLES)
        pixels = np.column_stack([xs[::step] + x, ys[::step] + y]).astype(float)
        points = floor.to_floor(pixels, _SCALE)
        points = points[(points[:, 1] < _REACH_AHEAD) & (np.abs(points[:, 0]) < _REACH_ASIDE)]
        if len(points) < _MIN_SAMPLES:
            continue
        centre, direction, length, width = _shape(points)
        cut_off = y + h >= fp.H * _SCALE - 2 or x <= 1 or x + w >= fp.W * _SCALE - 1
        if length > _DASH_MAX or (length > _CURVED_LONG and width > _CURVED_WIDE):
            if w * w + h * h > _LINE_SPARSE * area:
                lines.append(SolidLine(points, length, width))
        elif _DASH_MIN < length < _DASH_MAX and width < _DASH_WIDTH and (length > _DASH_SLENDER * width or cut_off):
            dashes.append((*centre, *direction, length, width))
    table = np.array(dashes, float).reshape(-1, 6)
    return Dashes(table[:, :2], table[:, 2:4], table[:, 4], table[:, 5]), lines


def _shape(points: np.ndarray) -> tuple[np.ndarray, np.ndarray, float, float]:
    """Centre, main direction, length along it and width across it of a patch of floor points."""
    centre = points.mean(0)
    spread = points - centre
    values, vectors = np.linalg.eigh(spread.T @ spread / len(points))
    direction = vectors[:, 1]
    length = float(np.ptp(spread @ direction))
    return centre, direction, length, float(4 * math.sqrt(max(values[0], 0)))


def _colours_at(picture: np.ndarray, floor: fp.Floor, x: np.ndarray, z: np.ndarray) -> np.ndarray:
    """Colours of a picture of any size at floor points, clipped to the picture."""
    h, w = picture.shape[:2]
    u, v = floor.to_pixels(x, z)
    u = (u * w / fp.W).round().astype(int).clip(0, w - 1)
    v = (v * h / fp.H).round().astype(int).clip(0, h - 1)
    return picture[v, u]


def on_board(
    image: np.ndarray, floor: fp.Floor, dashes: Dashes, board: np.ndarray | None
) -> tuple[Dashes, np.ndarray]:
    """The dashes with the same floor on both sides, and that floor's colour.

    Once the board's colour is known, at least one side must also have it.  This refuses the
    edge of the board and floor seams, whatever colour the board is.
    """
    if not len(dashes.length):
        return dashes, np.empty((0, 3))
    smooth = cv2.blur(image, (5, 5)).astype(float)
    across = np.column_stack([dashes.direction[:, 1], -dashes.direction[:, 0]])
    sides = []
    for sign in (-1, 1):
        offset = (0.5 * dashes.width + _SIDE_GAP)[:, None] * sign
        points = dashes.centre + offset * across
        sides.append(_colours_at(smooth, floor, points[:, 0], np.maximum(points[:, 1], 1.0)))
    one, other = sides
    keep = np.abs(one - other).max(1) < _SAME_FLOOR
    if board is not None:
        keep &= np.minimum(np.abs(one - board).max(1), np.abs(other - board).max(1)) < _BOARD_FLOOR
    return dashes.pick(keep), ((one + other) / 2)[keep]


def board_ahead(image: np.ndarray, floor: fp.Floor, board: np.ndarray | None) -> bool:
    """Whether the floor in front of the car is still the board (true while its colour is unknown)."""
    if board is None:
        return True
    h, w = image.shape[:2]
    x, z = np.meshgrid(np.linspace(*_GROUND_X), np.linspace(*_GROUND_Z))
    u, v = floor.to_pixels(x.ravel(), z.ravel())
    u = (u * w / fp.W).astype(int).clip(0, w - 1)
    v = (v * h / fp.H).astype(int).clip(0, h - 1)
    return bool((np.abs(image[v, u].astype(float) - board).max(1) < _GROUND_MATCH).mean() > _GROUND_SHARE)


def blank_beside(
    mask: np.ndarray, floor: fp.Floor, path: np.ndarray, offsets: tuple[float, ...], most: float
) -> bool:
    """Whether the floor beside a row of dashes is free of paint, as beside a middle line.

    ``offsets`` are the distances to both sides at which it is looked at, and ``most`` the
    share of paint allowed there.  Too little floor in view counts as blank.
    """
    along = np.gradient(path, axis=0)
    along /= np.hypot(along[:, 0], along[:, 1])[:, None] + 1e-9
    across = np.column_stack([along[:, 1], -along[:, 0]])
    at = np.linspace(0, len(path) - 1, 6 * len(path))
    points, normals = (
        np.column_stack([np.interp(at, range(len(path)), values[:, i]) for i in (0, 1)])
        for values in (path, across)
    )
    points = np.vstack([points + offset * normals for offset in offsets])
    points = points[(points[:, 1] > _BLANK_Z[0]) & (points[:, 1] < _BLANK_Z[1])]
    u, v = floor.to_pixels(points[:, 0], points[:, 1])
    u = (u * _SCALE).round().astype(int)
    v = (v * _SCALE).round().astype(int)
    inside = (u >= 0) & (u < mask.shape[1]) & (v >= 0) & (v < mask.shape[0])
    return bool(inside.sum() < _BLANK_MIN_PIXELS or mask[v[inside], u[inside]].mean() < most)
