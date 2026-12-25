"""Links dashes to a row: the middle of the road.

In a row each dash points at the next one, the gaps change gradually, the bend is gentle, the
floor beside the row is blank and no solid line is crossed.  A row either starts near the car
or lies on the middle already known.  Lengths are in camera heights.
"""

from __future__ import annotations

import math
from typing import NamedTuple

import numpy as np

from autonomous_rc_car.lane_perception import floor_plane as fp
from autonomous_rc_car.lane_perception.paint import Dashes, Paint, SolidLine, blank_beside, squared_distances

_LINK_ANGLE = 0.80  # rad between a dash and the way to its neighbour
_SHORT_DASH, _SHORT_ANGLE = 1.6, 0.15  # a stubby dash has a poor direction, so it gets this much more
_ANGLE_SPLIT = 0.70  # rad by which the two ends of a link may differ
_LINK_MIN, _LINK_MAX = 0.22, 3.0  # distance between dash centres
_GAP_MIN, _GAP_MAX, _GAP_LENGTHS = 0.03, 1.7, 4.5  # blank gap, also as a multiple of the longer dash
_LONG_LINK, _LONG_COST = 0.6, 0.12  # links beyond this length cost a little
_STRAIGHT_ON = 0.64  # cosine of the largest turn from one link to the next
_GAP_RATIO = (0.42, 2.4)  # change of spacing from one link to the next
_RATIO_COST, _LENGTH_COST = 0.35, 0.12  # uneven spacing and uneven dash lengths
_FIRST_BACKWARDS = -0.3  # a row must not start by coming towards the car
_FROM_UNDER_CAR = 1.4  # a new road is expected to pass this close to the car
_UNDER_CAR_COST = 0.6
_LINK_DECAY = 0.85  # further links say less about the road at the car
_PRIOR_WEIGHT, _NEAR_COST = 0.45, 0.45  # reward for lying on the known middle, cost of starting far
_PRIOR_REACH = 0.35  # distance from the known middle at which the reward ends
_PRIOR_USE, _PRIOR_WIDER = 0.5, 0.2  # dashes further from the known middle are not linked; more far away
_STARTS, _MAX_START = 12, 4.6  # nearest dashes a row may start at, and how far a new road may begin
_BEAM, _MAX_LINKS = 5, 12  # rows kept while searching, and longest row
_CANDIDATES = 8  # best rows checked against the walls

_WALL_WIDE, _WALL_LONG = 1.2, 2.0  # a short wide mark is a patch, not a wall
_WALL_KNOWN = 0.45  # paint this close to the known middle is no wall (a start line)
_WALL_HIT, _WALL_BEFORE, _WALL_END = 0.07, -0.05, 0.1

_PEN_RATIO, _PEN_SLACK = 1.75, 0.02  # widest over narrowest dash painted with one pen
_END_SHARE, _END_SLENDER, _END_MIN = 0.38, 1.8, 0.4  # a long, slender dash also gives both its ends

_OTHERS_NEAR, _OTHERS_FAR, _OTHERS_Z = 0.25, 0.65, 4.0  # loose dashes beside a row
_ONE_COLOUR, _BOARD_COLOUR = 32, 45  # spread of the floor beside a row, and difference from the board
_LOOSE_PEN = 2.0
_PITCH_RATIO = (0.6, 1.65)  # change of dash spacing against the road known before
_SURE_DASHES, _BLANK_Z = 4, 4.2
_WIDE_OFFSETS, _WIDE_MOST = (-0.65, -0.5, -0.35, 0.35, 0.5, 0.65), 0.10
_OFFSETS, _MOST = (-0.5, -0.4, -0.3, 0.3, 0.4, 0.5), 0.07


class Row(NamedTuple):
    """Dashes linked one after the other, from near to far."""

    index: list[int]
    score: float


def walls(lines: list[SolidLine], middle: np.ndarray | None = None) -> np.ndarray:
    """Points of solid lines that the road cannot cross.

    Where the known middle itself crosses paint, as at a start line, that paint is no wall.
    """
    points = [line.points for line in lines if not (line.width > _WALL_WIDE and line.length < _WALL_LONG)]
    if not points:
        return np.empty((0, 2))
    points = np.concatenate(points)
    if middle is not None and len(middle):
        away = squared_distances(points, middle[::2]).min(1)
        points = points[away > _WALL_KNOWN**2]
    return points


def crosses(wall: np.ndarray, a: np.ndarray, b: np.ndarray) -> bool:
    """Whether the straight way from ``a`` to ``b`` runs through a wall."""
    near = wall[
        (wall[:, 0] > min(a[0], b[0]) - _WALL_HIT)
        & (wall[:, 0] < max(a[0], b[0]) + _WALL_HIT)
        & (wall[:, 1] > min(a[1], b[1]) - _WALL_HIT)
        & (wall[:, 1] < max(a[1], b[1]) + _WALL_HIT)
    ]
    if not len(near):
        return False
    way = b - a
    length = math.hypot(*way) + 1e-9
    to = near - a
    along = (to @ way) / length
    aside = np.abs(to[:, 0] * way[1] - to[:, 1] * way[0]) / length
    return bool(((aside < _WALL_HIT) & (along > _WALL_BEFORE) & (along < length - _WALL_END)).any())


def _angle(p: np.ndarray, q: np.ndarray) -> np.ndarray:
    return np.arctan2(p[..., 0] * q[..., 1] - p[..., 1] * q[..., 0], (p * q).sum(-1))


def _undirected(angle: np.ndarray) -> np.ndarray:
    """An angle to a line, which has no front or back."""
    return (angle + np.pi / 2) % np.pi - np.pi / 2


class _Links:
    """Which dash may follow which, and how much each link is worth."""

    def __init__(self, dashes: Dashes) -> None:
        centre, direction = dashes.centre, dashes.direction
        step = centre[None] - centre[:, None]
        self.distance = np.hypot(step[..., 0], step[..., 1]) + 1e-9
        self.way = step / self.distance[..., None]  # unit vector from row dash to column dash
        leave = _undirected(_angle(np.broadcast_to(direction[:, None], self.way.shape), self.way))
        arrive = _undirected(_angle(self.way, np.broadcast_to(direction[None], self.way.shape)))
        length, width = dashes.length, dashes.width
        stubby = np.minimum(length[None], length[:, None]) < _SHORT_DASH * np.maximum(width[None], width[:, None])
        limit = _LINK_ANGLE + _SHORT_ANGLE * stubby
        gap = self.distance - 0.5 * (length[None] + length[:, None])
        self.allowed = (
            (self.distance > _LINK_MIN)
            & (self.distance < _LINK_MAX)
            & (np.abs(leave) < limit)
            & (np.abs(arrive) < limit)
            & (np.abs(leave - arrive) < _ANGLE_SPLIT)
            & (gap > _GAP_MIN)
            & (gap < _GAP_MAX)
            & (gap < _GAP_LENGTHS * np.maximum(length[None], length[:, None]))
        )
        self.cost = _LONG_COST * np.maximum(0, self.distance - _LONG_LINK)
        self.fit = 1 - np.abs(leave - arrive) / 0.9 - 0.35 * (np.abs(leave) + np.abs(arrive))


class _Search:
    """Beam search for the best row, from one starting dash at a time."""

    def __init__(self, floor: fp.Floor, paint: Paint, dashes: Dashes, known: np.ndarray | None) -> None:
        self.floor, self.mask, self.dashes = floor, paint.mask, dashes
        self.links = _Links(dashes)
        self.wall = walls(paint.lines, known)
        self.new_road = known is None
        self.reward = np.zeros(len(dashes.length))  # for lying on the known middle
        self.usable = np.ones(len(dashes.length), bool)
        if known is not None:
            self._use_known(known)
        self._free: dict[tuple[int, int], bool] = {}

    def _use_known(self, known: np.ndarray) -> None:
        centre = self.dashes.centre
        squared = squared_distances(centre, known)
        away = np.sqrt(squared.min(1))
        self.reward = np.clip(1 - away / _PRIOR_REACH, -0.5, 1)
        past = squared.argmin(1) >= len(known) - 3  # beyond the known end nothing speaks against a dash
        self.reward[(self.reward < 0) & past] = 0
        self.usable = past | (away < _PRIOR_USE + _PRIOR_WIDER * np.maximum(0, centre[:, 1] - 3))
        self.links.allowed &= self.usable[None] & self.usable[:, None]

    def free(self, i: int, j: int) -> bool:
        """Blank floor beside the link and no wall across it."""
        key = (min(i, j), max(i, j))
        if key not in self._free:
            centre = self.dashes.centre
            self._free[key] = blank_beside(
                self.mask, self.floor, centre[[i, j]], _OFFSETS, _MOST
            ) and not crosses(self.wall, centre[i], centre[j])
        return self._free[key]

    def _link_value(self, row: list[int], j: int) -> float | None:
        """How well dash ``j`` continues the row, or None if it cannot."""
        i = row[-1]
        way, distance = self.links.way, self.links.distance
        value = 1.0
        if len(row) > 1:
            k = row[-2]
            value = float(way[k, i] @ way[i, j])
            if value < _STRAIGHT_ON:
                return None
            ratio = distance[i, j] / distance[k, i]
            if not _GAP_RATIO[0] < ratio < _GAP_RATIO[1]:
                return None
            value -= _RATIO_COST * abs(math.log(ratio))
            length = self.dashes.length
            value -= _LENGTH_COST * abs(math.log((length[i] + 0.1) / (length[j] + 0.1)))
        elif way[i, j][1] < _FIRST_BACKWARDS:
            return None
        elif self.new_road:
            start = self.dashes.centre[i]
            past_car = abs(start[0] * way[i, j, 1] - start[1] * way[i, j, 0])
            value -= _UNDER_CAR_COST * max(0, past_car - _FROM_UNDER_CAR)
        return value

    def best_from(self, start: int, start_cost: float) -> Row:
        first = Row([start], _PRIOR_WEIGHT * self.reward[start] - _NEAR_COST * start_cost)
        beam, best = [first], first
        for depth in range(_MAX_LINKS):
            longer = []
            for row, score in beam:
                i = row[-1]
                for j in np.flatnonzero(self.links.allowed[i]):
                    if j in row:
                        continue
                    value = self._link_value(row, j)
                    if value is None:
                        continue
                    gain = -self.links.cost[i, j] + 0.45 * self.links.fit[i, j] + 0.8 * (value - 0.6) + 0.2
                    total = score + _LINK_DECAY**depth * gain + _PRIOR_WEIGHT * self.reward[j] * (not self.new_road)
                    longer.append(Row(row + [j], total))
            longer.sort(key=lambda r: -r.score)
            beam = []
            for candidate in longer:
                if self.free(*candidate.index[-2:]):
                    beam.append(candidate)
                if len(beam) == _BEAM:
                    break
            if not beam:
                break
            if beam[0].score > best.score:
                best = beam[0]
        return best


def link(floor: fp.Floor, paint: Paint, dashes: Dashes, known: np.ndarray | None) -> Row | None:
    """The best row of at least two dashes, held to the ``known`` middle if there is one."""
    if len(dashes.length) < 2:
        return None
    search = _Search(floor, paint, dashes, known)
    start_cost = np.hypot(dashes.centre[:, 0], dashes.centre[:, 1])
    rows = []
    for start in np.argsort(start_cost)[:_STARTS]:
        if search.new_road and start_cost[start] > _MAX_START:
            break
        if not search.usable[start]:
            continue
        row = search.best_from(start, start_cost[start])
        if len(row.index) > 1:
            rows.append(row)
    rows.sort(key=lambda r: -r.score)
    for row in rows[:_CANDIDATES]:
        if known is not None and len(known):
            # the way from the known middle to the row must be open
            i = int(np.argmin(np.hypot(known[:, 0], known[:, 1] - 1.5)))
            here = known[i] if abs(known[i][0]) < 1.5 else np.array([0, 1.5])
            if crosses(search.wall, here, dashes.centre[row.index[0]]):
                continue
        return row
    return None


def start_distance(row: Row, dashes: Dashes) -> float:
    """The part of a row's score that only says how near it starts, to take out again."""
    return _NEAR_COST * np.hypot(*dashes.centre[row.index[0]])


def one_pen(width: np.ndarray) -> bool:
    return bool(width.max() < _PEN_RATIO * width.min() + _PEN_SLACK)


def path_through(dashes: Dashes) -> np.ndarray:
    """The way along a row of dashes, using both ends of the long ones."""
    centre, out = dashes.centre, []
    last = len(centre) - 1
    for i, (point, axis, length, width) in enumerate(zip(*dashes)):
        ahead = centre[min(i + 1, last)] - centre[max(i - 1, 0)]
        half = _END_SHARE * length * axis * (1 if axis @ ahead > 0 else -1)
        long = length > _END_SLENDER * width and length > _END_MIN
        out += [point - half, point, point + half] if long else [point]
    return np.array(out)


def plausible_road(
    floor: fp.Floor,
    paint: Paint,
    dashes: Dashes,
    colours: np.ndarray,
    row: Row,
    board: np.ndarray | None,
    pitch: float | None,
    row_pitch: float,
) -> bool:
    """Whether a row may start a road: a road found again must look like the one before.

    It needs few loose dashes beside it, one floor colour and one pen, a spacing like the
    last one and blank floor well to both sides.
    """
    chosen = dashes.pick(row.index)
    if _loose_dashes(paint.lines, dashes, chosen.centre) > len(row.index):
        return False
    if board is not None:
        beside = colours[row.index]
        if (
            np.ptp(beside, 0).max() > _ONE_COLOUR
            or np.abs(np.median(beside, 0) - board).max() > _BOARD_COLOUR
            or chosen.width.max() > _LOOSE_PEN * chosen.width.min() + _PEN_SLACK
        ):
            return False
    count = len(row.index)
    if count < _SURE_DASHES and not (one_pen(chosen.width) and (count == 3 or board is None)):
        return False
    if pitch is not None and not _PITCH_RATIO[0] < row_pitch / pitch < _PITCH_RATIO[1]:
        return False
    near = chosen.centre[: max(2, int((chosen.centre[:, 1] < _BLANK_Z).sum()))]
    return blank_beside(paint.mask, floor, near, _WIDE_OFFSETS, _WIDE_MOST)


def _loose_dashes(lines: list[SolidLine], dashes: Dashes, centres: np.ndarray) -> int:
    """Dashes close beside a row, with no solid line between, as among speckles or letters."""
    at = np.arange(0, len(centres) - 1 + 1e-6, 0.25)
    way = np.column_stack([np.interp(at, range(len(centres)), centres[:, i]) for i in (0, 1)])
    other = dashes.centre
    squared = squared_distances(other, way)
    away = np.sqrt(squared.min(1))
    wall = walls(lines)
    beside = np.flatnonzero((away < _OTHERS_FAR) & (away > _OTHERS_NEAR) & (other[:, 1] < _OTHERS_Z))
    return sum(not crosses(wall, way[squared[i].argmin()], other[i]) for i in beside)
