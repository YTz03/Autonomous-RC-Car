"""The remembered road: its middle, its edge lines and the paint around it, carried with the car.

While dashes are in view the middle is drawn through them.  Otherwise the remembered middle is
nudged until single dashes and solid lines in view match it again, and it is continued beside a
solid line at its known distance.  Lengths are in camera heights; points are (right, forward).
"""

from __future__ import annotations

import math

import numpy as np

from autonomous_rc_car.lane_perception.paint import Dashes, SolidLine, squared_distances

_SPACING = 0.1  # between the points of the middle line
_CAR_Z = -0.3  # the point of the line the car is at lies just behind the camera
_BEHIND, _AHEAD = 40, 24  # points of the old line kept before and after a new row
_STRAIGHT_BACK = 30  # points laid behind a row with nothing known before it
_BACK_MATCH, _AHEAD_MATCH = 0.6, 0.75  # cosine by which the old line must continue the row
_JOIN_SMOOTH, _OUT_SMOOTH, _TRACE_SMOOTH = 7, 9, 9

_EDGE_Z, _EDGE_POINTS = 5.0, 9  # edge lines are read this far ahead, from this many points
_SAME_EDGE, _SAME_SHARE = 0.3, 0.5  # an edge line found again: distance and share of its points
_BESIDE_Z = 4.5  # paint this near tells the distance to the middle
_EDGE_MIN, _EDGE_MAX = 0.55, 4.5  # distance of an edge line from the middle
_EDGE_COUNT, _EDGE_SHARE = 8, 0.6  # points on that side, and share of the points beside the middle
_EDGE_EXPECTED = 0.4  # without dashes, an edge line must be this close to its known distance
_HALF_WIDTH = 1.5  # assumed distance to an edge line before one is seen
_HALF_WIDTH_SEEN, _HALF_WIDTH_GAIN = (0.8, 2.2), 0.1

_TRACE_STEPS, _TRACE_MIN, _TRACE_LENGTH = 60, 5, 9
_TRACE_NEAR, _TRACE_NEAR_R, _TRACE_NEAR_BACK = 0.2, 0.25, -0.12  # next step along a painted line
_TRACE_FAR, _TRACE_FAR_R, _TRACE_FAR_BACK = 0.45, 0.3, -0.2  # and over a small break in it
_TRACE_STILL, _TRACE_TURN = 0.05, 0.3

_FORWARD_STEP = 0.05  # beside a tight bend, points that run backwards are dropped
_ON_MIDDLE = 0.7  # a line beside a solid line must start this close to the known middle
_DASH_MATCH, _DASH_ALIGNED, _DASH_Z = 0.6, 0.75, 4.0  # single dashes that give the exact place

_LAST_DASH_NEAR, _LAST_DASH_REACH = 0.35, 1.8  # a single dash that extends the known part
_KNOWN_AHEAD = 5  # with fewer known points ahead only the solid line is left
_TAIL_GAP, _TAIL_POINTS, _TAIL_ALIGNED, _TAIL_BLEND = 0.8, 6, 0.5, 12
_TAIL_EDGE, _TAIL_BEND = 1.2, 2.0  # how far the line goes on past a solid line, or past the last dash
_LINE_MIN, _BEND_WINDOW, _BEND_AGAINST, _BEND_MOST = 12, 18, 0.5, 0.8

_MAP_Z, _MAP_THIN, _MAP_MIN, _MAP_SIZE = 4.5, 3, 6, 500  # remembered points of solid lines
_MATCH_MAP, _MATCH_SAMPLES, _MATCH_POINTS = 20, 60, 8
_MATCH_DISTANCE, _MATCH_SHARE, _MATCH_NEIGHBOURS, _MATCH_FULL = 0.4, 0.4, 12, 40
_NUDGE_DASH, _NUDGE_ALIGNED = 0.55, 0.8
_NUDGE_PRIOR = (0.03, 0.06, 0.08)  # stiffness of the shift right, forward and the turn
_NUDGE_ROUNDS, _NUDGE_SCALE = 4, 0.1
_NUDGE_SHIFT, _NUDGE_TURN = 0.2, 0.08  # largest correction in one picture
_MAP_NEW, _MAP_REACH = 0.2**2, 1.0  # squared distances: new paint added to the map


def carried(points: np.ndarray, step: tuple[float, float, float]) -> np.ndarray:
    """Where floor points are seen from after the car moved by ``step`` (right, forward, left turn)."""
    x, z = points[:, 0] - step[0], points[:, 1] - step[1]
    c, s = math.cos(step[2]), math.sin(step[2])
    return np.column_stack([x * c + z * s, -x * s + z * c])


def smoothed(points: np.ndarray, width: int) -> np.ndarray:
    """Moving average over ``width`` points that keeps the ends where they are heading."""
    kernel = np.ones(width) / width
    return np.column_stack(
        [
            np.convolve(np.pad(points[:, i], width // 2, mode="reflect", reflect_type="odd"), kernel, "valid")
            for i in (0, 1)
        ]
    )


def _nearest(points: np.ndarray, point) -> int:
    return int(np.argmin(((points - point) ** 2).sum(1)))


def _unit_tangents(line: np.ndarray) -> np.ndarray:
    along = np.gradient(line, axis=0)
    along /= np.hypot(along[:, 0], along[:, 1])[:, None] + 1e-9
    return along


def _rightward(tangents: np.ndarray) -> np.ndarray:
    return np.column_stack([tangents[:, 1], -tangents[:, 0]])


def _cosine(u: np.ndarray, v: np.ndarray) -> float:
    return float(u @ v / (np.hypot(*u) * np.hypot(*v) + 1e-9))


def _trace(paint: np.ndarray, middle: np.ndarray) -> np.ndarray | None:
    """The points of a painted line as an ordered way in the direction of ``middle``."""
    squared = squared_distances(paint, middle)
    cost = squared + 0.05 * np.hypot(paint[:, 0], paint[:, 1])[:, None]  # start near the car
    i, j = np.unravel_index(cost.argmin(), squared.shape)
    heading = middle[min(j + 2, len(middle) - 1)] - middle[max(j - 2, 0)]
    heading = heading / (np.hypot(*heading) + 1e-9)
    back, ahead = (_follow(paint, paint[i], sign * heading) for sign in (-1, 1))
    way = np.array(back[::-1] + [paint[i]] + ahead)
    if len(way) < _TRACE_MIN:
        return None
    length = np.r_[0, np.cumsum(np.hypot(*np.diff(way, axis=0).T))]
    at = np.arange(0, length[-1], _SPACING)
    way = np.column_stack([np.interp(at, length, way[:, c]) for c in (0, 1)])
    return None if len(way) < _TRACE_LENGTH else smoothed(way, _TRACE_SMOOTH)


def _follow(paint: np.ndarray, start: np.ndarray, heading: np.ndarray) -> list[np.ndarray]:
    """Walk along painted points from ``start`` for as long as they go on."""
    here, way = start, []
    for _ in range(_TRACE_STEPS):
        for reach, radius, behind in (
            (_TRACE_NEAR, _TRACE_NEAR_R, _TRACE_NEAR_BACK),
            (_TRACE_FAR, _TRACE_FAR_R, _TRACE_FAR_BACK),
        ):
            off = paint - (here + reach * heading)
            close = ((off**2).sum(1) < radius**2) & ((off @ heading) > behind)
            if close.sum() >= 2:
                break
        else:
            break
        target = paint[close].mean(0)
        step = target - here
        length = np.hypot(*step)
        if length < _TRACE_STILL:
            break
        step /= length
        if step @ heading < _TRACE_TURN:
            break
        heading = 0.5 * heading + 0.5 * step
        heading /= np.hypot(*heading)
        here = target
        way.append(target)
    return way


class RoadMap:
    """The road as it is known.  ``line`` is None while no road is known."""

    def __init__(self) -> None:
        self.line: np.ndarray | None = None  # middle of the road, ordered from behind the car
        self.here = 0  # index of the line point at the car
        self.last: np.ndarray | None = None  # furthest point of the line that was seen
        self.paint: np.ndarray | None = None  # remembered points of solid lines
        self.edges: dict[int, np.ndarray | None] = {-1: None, 1: None}  # edge lines in view, left and right
        self.edge_distance: dict[int, float | None] = {-1: None, 1: None}  # measured beside dashes
        self.half_width = {-1: _HALF_WIDTH, 1: _HALF_WIDTH}
        self.width_seen = False

    def snapshot(self) -> tuple:
        return self.line, self.last, self.here, self.paint

    def restore(self, state: tuple) -> None:
        self.line, self.last, self.here, self.paint = state

    def carry(self, step: tuple[float, float, float]) -> None:
        """Move everything remembered along with the car and forget what is far behind."""
        if self.line is not None:
            self.last = carried(self.last[None], step)[0]
            self.paint = None if self.paint is None else carried(self.paint, step)
            self.line = carried(self.line, step)
            first = max(0, self.here - 5)
            window = self.line[first : self.here + 20]
            self.here = first + int(np.argmin(np.hypot(window[:, 0], window[:, 1] - _CAR_Z)))
            cut = max(0, self.here - 30)
            self.line = self.line[cut:]
            self.here -= cut
            if len(self.line) - self.here < 6:
                self.line = None
        for side in (-1, 1):
            if self.edges[side] is not None:
                self.edges[side] = carried(self.edges[side], step)

    def path(self) -> np.ndarray | None:
        """The smoothed middle from just behind the car on, or None if too little is left."""
        if self.line is None or len(self.line) <= self.here + 12:
            return None
        return smoothed(self.line[max(0, self.here - 3) :], _OUT_SMOOTH)

    # ---- dashes in view -----------------------------------------------------------------

    def join(self, row: np.ndarray, beside_edge: bool = False) -> None:
        """Draw the middle through ``row``, keeping the known line before and after it.

        ``beside_edge`` says that the row was derived from a solid line, not seen on dashes.
        """
        length = np.r_[0, np.cumsum(np.hypot(*np.diff(row, axis=0).T))]
        at = np.arange(0, length[-1] + 1e-6, _SPACING)
        new = np.column_stack([np.interp(at, length, row[:, 0]), np.interp(at, length, row[:, 1])])
        if len(new) > _JOIN_SMOOTH:
            new = smoothed(new, _JOIN_SMOOTH)
        back, ahead = self._around(new, beside_edge)
        self.line = np.vstack([back, new, ahead])
        most = min(len(back) + 3, len(self.line) - 1)
        self.here = int(np.argmin(np.hypot(self.line[: most + 1, 0], self.line[: most + 1, 1] - _CAR_Z)))
        self.last = self.line[-1]
        if beside_edge:
            self._extend(_TAIL_EDGE, straight=True)

    def _around(self, new: np.ndarray, beside_edge: bool) -> tuple[np.ndarray, np.ndarray]:
        """The parts of the old line that lead up to and away from a new stretch."""
        old = self.line
        back = ahead = np.empty((0, 2))
        straight_back = np.arange(_STRAIGHT_BACK, 0, -1)[:, None] * _SPACING
        if old is not None and len(old) > 3:
            i, j = _nearest(old, new[0]), _nearest(old, new[-1])
            back = old[max(0, i - _BEHIND) : i] + (new[0] - old[i])
            if j > i and not beside_edge:
                known = 0 if self.last is None else _nearest(old, self.last)
                ahead = old[j + 1 : j + 1 + _AHEAD] + (new[-1] - old[j])
                ahead = ahead[: max(0, known - j)]
        elif len(new) > 3:
            heading = new[0] - new[min(5, len(new) - 1)]
            heading /= np.hypot(*heading) + 1e-9
            back = new[0] + heading * straight_back
        if len(back) and len(new) > 3:
            back = back[(back - new[0]) @ (new[3] - new[0]) < 0]
        if len(ahead) and len(new) > 3:
            ahead = ahead[(ahead - new[-1]) @ (new[-1] - new[-4]) > 0]
        if len(ahead) > 4 and len(new) > 5 and _cosine(new[-1] - new[-5], ahead[4] - ahead[0]) < _AHEAD_MATCH:
            ahead = ahead[:0]
        if len(back) > 4 and len(new) > 5 and _cosine(new[4] - new[0], back[-1] - back[-5]) < _BACK_MATCH:
            heading = new[0] - new[4]
            back = new[0] + heading / np.hypot(*heading) * straight_back
        return back, ahead

    def learn_widths(self) -> None:
        """Take in the distances to the edge lines measured beside the dashes."""
        for side in (-1, 1):
            measured = self.edge_distance[side]
            if measured and _HALF_WIDTH_SEEN[0] < measured < _HALF_WIDTH_SEEN[1]:
                self.half_width[side] += _HALF_WIDTH_GAIN * (measured - self.half_width[side])
                self.width_seen = True

    def remember_paint(self, lines: list[SolidLine]) -> None:
        near = [line.points[line.points[:, 1] < _MAP_Z][::_MAP_THIN] for line in lines]
        near = [points for points in near if len(points) >= _MAP_MIN]
        self.paint = np.concatenate(near) if near else None

    # ---- edge lines ---------------------------------------------------------------------

    def find_edges(self, lines: list[SolidLine], dashes_seen: bool) -> None:
        """The solid line on each side: found beside the dashes, then followed by itself."""
        before = self.edges
        self.edges, self.edge_distance = {-1: None, 1: None}, {-1: None, 1: None}
        if self.line is None:
            return
        points = [line.points[line.points[:, 1] < _EDGE_Z] for line in lines]
        points = [p for p in points if len(p) >= _EDGE_POINTS]
        used = self._find_again(before, points)
        offsets = [self._offsets(p) for p in points]
        for side in (-1, 1):
            beside = []
            for i, (offset, along) in enumerate(offsets):
                on_side = along & (offset * side > _EDGE_MIN) & (offset * side < _EDGE_MAX)
                if on_side.sum() > _EDGE_COUNT and on_side.sum() > _EDGE_SHARE * along.sum():
                    beside.append((float(np.median(np.abs(offset[on_side]))), i))
            if not beside:
                continue
            distance, i = min(beside)
            if dashes_seen:  # dashes in view decide which line it is
                self.edge_distance[side], self.edges[side] = distance, points[i]
            elif self.edges[side] is None and i not in used and abs(distance - self.half_width[side]) < _EDGE_EXPECTED:
                self.edges[side] = points[i]
                used.add(i)

    def _find_again(self, before: dict, points: list[np.ndarray]) -> set[int]:
        """Keep the edge lines of the last picture that are still where they were."""
        used: set[int] = set()
        for side in (-1, 1):
            if before[side] is None:
                continue
            old = before[side][::3]
            shares = [(np.sqrt(squared_distances(p, old)).min(1) < _SAME_EDGE).mean() for p in points]
            if shares and max(shares) > _SAME_SHARE and int(np.argmax(shares)) not in used:
                i = int(np.argmax(shares))
                used.add(i)
                self.edges[side] = points[i]
        return used

    def _offsets(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Distance of each point to the right of the middle, and which ones lie near beside it."""
        along = _unit_tangents(self.line)
        j = squared_distances(points, self.line).argmin(1)
        beside = (j > 0) & (j < len(self.line) - 1)
        to = points - self.line[j]
        offset = to[:, 0] * along[j, 1] - to[:, 1] * along[j, 0]
        return offset, beside & (points[:, 1] < _BESIDE_Z)

    # ---- too few dashes -----------------------------------------------------------------

    def hold(self, dashes: Dashes, lines: list[SolidLine]) -> tuple[bool, bool]:
        """Keep the remembered curve.

        Returns whether anything in view holds it, and whether solid lines matched it.
        """
        held, matched = self._nudge(dashes, lines)
        for centre in dashes.centre:  # a dash further along the way extends the known part
            i = _nearest(self.line, centre)
            if (
                i > _nearest(self.line, self.last)
                and np.hypot(*(self.line[i] - centre)) < _LAST_DASH_NEAR
                and np.hypot(*(centre - self.last)) < _LAST_DASH_REACH
            ):
                self.last = self.line[i]
        if _nearest(self.line, self.last) - self.here < _KNOWN_AHEAD:  # the known part is behind us
            middle = self._beside_edge(dashes)
            if middle is not None:
                self.join(middle, beside_edge=True)
                held = True
        else:
            self.extend_past_dashes(dashes)
        return held, matched

    def extend_past_dashes(self, dashes: Dashes) -> None:
        """The way after the last known dash: beside the solid line, else on round the bend."""
        i = _nearest(self.line, self.last)
        self.line = self.line[: i + 1]
        middle = self._beside_edge(dashes)
        if middle is not None and i > 4:
            j = _nearest(middle, self.last)
            gap = self.last - middle[j]
            if np.hypot(*gap) < _TAIL_GAP and len(middle) - j > _TAIL_POINTS:
                there = middle[j + 5] - middle[j]
                here = self.line[i] - self.line[i - 4]
                if there @ here > _TAIL_ALIGNED * np.hypot(*there) * np.hypot(*here):
                    rest = middle[j + 1 :]
                    fade = np.clip(1 - np.arange(1, len(rest) + 1) / _TAIL_BLEND, 0, 1)[:, None]
                    self.line = np.vstack([self.line, rest + gap * fade])
                    self._extend(_TAIL_EDGE, straight=True)
                    return
        self._extend(_TAIL_BEND)

    def _extend(self, far: float, straight: bool = False) -> None:
        """Go on past the last dash until the line reaches ``far`` beyond it."""
        line, count = self.line, len(self.line)
        if count < _LINE_MIN:
            return
        have = (count - 1 - _nearest(line, self.last)) * _SPACING
        if have >= far:
            return
        heading = np.unwrap(np.arctan2(np.gradient(line[:, 0]), np.gradient(line[:, 1])))
        window = min(_BEND_WINDOW, count - 1)
        bend = float((heading[-3] - heading[-window]) / ((window - 3) * _SPACING))
        start = min(max(self.here, 0), count - 13)
        turned = heading[-3] - heading[start + 3]
        # past the paint go straight on, and never back out of a turn
        if straight or (abs(turned) > _BEND_AGAINST and bend * turned < 0):
            bend = 0.0
        bend = float(np.clip(bend, -_BEND_MOST, _BEND_MOST))
        first = heading[-3] + 0.2 * bend
        ahead = first + bend * _SPACING * np.arange(1, int((far - have) / _SPACING) + 1)
        steps = np.column_stack([np.sin(ahead), np.cos(ahead)]) * _SPACING
        self.line = np.vstack([line, line[-1] + np.cumsum(steps, axis=0)])

    def _beside_edge(self, dashes: Dashes) -> np.ndarray | None:
        """The middle along a solid line at its known distance, through any single dash."""
        best = None
        for side in (-1, 1):
            edge = self.edges[side]
            if edge is None or len(edge) < 12:
                continue
            way = _trace(edge, self.line)
            if way is None:
                continue
            along = _unit_tangents(way)
            middle = way - side * self.half_width[side] * _rightward(along)
            keep = [0]  # on the inside of a tight bend, drop what runs backwards
            for i in range(1, len(middle)):
                if (middle[i] - middle[keep[-1]]) @ along[i] > _FORWARD_STEP:
                    keep.append(i)
            middle = middle[keep]
            if len(middle) < 6:
                continue
            away = np.sqrt(squared_distances(middle, self.line)).min(1)[:10]
            if np.median(away) > _ON_MIDDLE:
                continue
            middle = self._onto_dashes(middle, dashes)
            if best is None or len(middle) > len(best):
                best = middle
        return best

    @staticmethod
    def _onto_dashes(middle: np.ndarray, dashes: Dashes) -> np.ndarray:
        """Shift a derived middle sideways onto the single dashes beside it."""
        if not len(dashes.length):
            return middle
        distance = np.sqrt(squared_distances(dashes.centre, middle))
        j = distance.argmin(1)
        along = _unit_tangents(middle)
        usable = (
            (distance.min(1) < _DASH_MATCH)
            & (j > 0)
            & (j < len(middle) - 1)
            & (np.abs((dashes.direction * along[j]).sum(1)) > _DASH_ALIGNED)
            & (dashes.centre[:, 1] < _DASH_Z)
        )
        if not usable.any():
            return middle
        to, at = dashes.centre[usable] - middle[j[usable]], along[j[usable]]
        offset = np.median(to[:, 0] * at[:, 1] - to[:, 1] * at[:, 0])
        return middle + offset * _rightward(along)

    def _nudge(self, dashes: Dashes, lines: list[SolidLine]) -> tuple[bool, bool]:
        """Shift and turn the little map, middle and solid lines together, until it matches the picture.

        The measured motion is not exact, above all its turning.
        """
        pairs, matched = self._match_lines(lines)
        pairs += self._match_dashes(dashes)
        if not pairs:
            return False, False
        points, targets, normals, weights = (np.concatenate(values) for values in zip(*pairs))
        shift, turn = self._solve(points, targets, normals, weights)

        def moved(q: np.ndarray) -> np.ndarray:
            return q + shift + turn * _rightward(q)

        self.line = moved(self.line)
        self.last = moved(self.last[None])[0]
        if self.paint is not None:
            self.paint = moved(self.paint)
        if matched:
            new = np.concatenate(matched)
            squared = squared_distances(new, self.paint).min(1)
            added = new[(squared > _MAP_NEW) & (squared < _MAP_REACH)]
            self.paint = np.vstack([self.paint, added])[-_MAP_SIZE:]
        return True, bool(matched)

    def _match_lines(self, lines: list[SolidLine]) -> tuple[list[tuple], list[np.ndarray]]:
        """Points of solid lines paired with the remembered paint and its direction."""
        pairs, matched = [], []
        if self.paint is None or len(self.paint) <= _MATCH_MAP:
            return pairs, matched
        for line in lines:
            points = line.points[line.points[:, 1] < _MAP_Z]
            points = points[:: max(1, len(points) // _MATCH_SAMPLES)]
            if len(points) < _MATCH_POINTS:
                continue
            squared = squared_distances(points, self.paint)
            j = squared.argmin(1)
            close = squared.min(1) < _MATCH_DISTANCE**2
            if close.mean() < _MATCH_SHARE or close.sum() < _MATCH_POINTS:
                continue
            matched.append(points)
            targets = self.paint[j[close]]
            order = np.argsort(squared_distances(targets, self.paint), 1)[:, :_MATCH_NEIGHBOURS]
            around = self.paint[order]
            around = around - around.mean(1, keepdims=True)
            _, vectors = np.linalg.eigh(np.einsum("nki,nkj->nij", around, around))
            weight = np.full(close.sum(), 1.0 / close.sum() * min(1, len(points) / _MATCH_FULL))
            pairs.append((points[close], targets, vectors[:, :, 0], weight))
        return pairs, matched

    def _match_dashes(self, dashes: Dashes) -> list[tuple]:
        """Single dashes paired with the remembered middle."""
        pairs = []
        along = _unit_tangents(self.line)
        for centre, direction in zip(dashes.centre, dashes.direction):
            squared = ((self.line - centre) ** 2).sum(1)
            i = int(squared.argmin())
            if (
                0 < i < len(self.line) - 1
                and squared[i] < _NUDGE_DASH**2
                and abs(direction @ along[i]) > _NUDGE_ALIGNED
                and centre[1] < _DASH_Z
            ):
                pairs.append((centre[None], self.line[i][None], _rightward(along[i][None]), np.array([1.0])))
        return pairs

    @staticmethod
    def _solve(
        points: np.ndarray, targets: np.ndarray, normals: np.ndarray, weights: np.ndarray
    ) -> tuple[np.ndarray, float]:
        """Robust small shift and turn that bring the targets onto the points, across their lines."""
        apart = ((points - targets) * normals).sum(1)
        jacobian = np.column_stack([normals, normals[:, 0] * targets[:, 1] - normals[:, 1] * targets[:, 0]])
        weight, x = weights.copy(), np.zeros(3)
        for _ in range(_NUDGE_ROUNDS):
            normal_matrix = (jacobian * weight[:, None]).T @ jacobian + np.diag(_NUDGE_PRIOR)
            x = np.linalg.solve(normal_matrix, jacobian.T @ (weight * apart))
            weight = weights / (1 + ((apart - jacobian @ x) / _NUDGE_SCALE) ** 2)
        shift = np.clip(x[:2], -_NUDGE_SHIFT, _NUDGE_SHIFT)
        return shift, float(np.clip(x[2], -_NUDGE_TURN, _NUDGE_TURN))
