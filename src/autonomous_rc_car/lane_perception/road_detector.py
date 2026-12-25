"""Road detector for the real car: finds the dashed middle line and keeps hold of the road.

The dashes are found by their shape and linked into a row, which is the middle of the road, so
no road width, corner radius or board colour is built in.  A solid line beside the row is an
edge of the road.  Where too few dashes are in view, the remembered road is carried along with
the car's own motion and held in place by the solid lines and single dashes.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import NamedTuple

import numpy as np

from autonomous_rc_car.core_pipeline.config import PerceptionConfig
from autonomous_rc_car.core_pipeline.contracts import Frame, LanePerceptionResult
from autonomous_rc_car.lane_perception import dash_chain as dc
from autonomous_rc_car.lane_perception import floor_plane as fp
from autonomous_rc_car.lane_perception.paint import Dashes, Paint, board_ahead, find_paint, on_board, squared_distances
from autonomous_rc_car.lane_perception.road_map import RoadMap

# Camera motion.  Implausible readings are replaced by the last speed, slowly forgotten.
_FIRST_DT, _MIN_DT, _MAX_DT = 0.04, 0.01, 0.25
_MAX_STEP_TURN, _STEP_AHEAD = 0.35, (-0.3, 1.2)
_MOTION_GAIN, _MOTION_DECAY = 0.35, 0.9

# Starting a road.  Two dashes are enough to go on, but not to begin with.
_NEW_DASHES, _KNOWN_DASHES = 3, 2
_STRONG_PAIR, _PAIR_PICTURES = 0.65, 3  # a strong pair seen this often may also begin a road
_SCORE_PER_DASH, _SCORE_BASE, _SCORE_DASHES = 0.22, 0.1, 5  # least score of a new row
_MIXED_PEN_DASHES = 4  # shorter rows must be painted with one pen
_EDGE_DASHES, _EDGE_BESIDE = 4, (0.8, 3.0)  # shorter new rows need a solid line beside them

# Leaving the known road for another one.
_ELSEWHERE, _ELSEWHERE_PER_S = 0.4, 1.25  # distance, growing while nothing holds the known road
_SWITCH_PICTURES, _SWITCH_PICTURES_HELD, _SWITCH_DASHES = 4, 12, 3

# How long a road is kept, in seconds.
_LOST_S = 0.9  # nothing in view holds it
_OFF_BOARD_S = 0.8  # the floor in front no longer looks like the board
_NO_DASHES_S = 8.0  # held by solid lines only
_CLOCK_SLACK = 1e-6  # sums of picture intervals are not exact

_LEARN_GAIN = 0.05  # of dash spacing and board colour
_NEW_ROAD_PICTURES = 3  # a new road is only reported after this many pictures

# The result.
_REFERENCE_ROAD_W = 2.258  # camera heights that are lane_width_m metres: the scale of all metres
_LOOK_AHEAD = 3.5  # camera heights at which offset, heading and curvature are read
_CURVE_POINTS = 10  # points on each side of the look-ahead point for the curvature
_CORNER_TURN, _CHORD_POINTS = 0.6, 5  # total turn (rad) that names the next corner
_TRACKING_CONFIDENCE = (0.70, 0.07, 0.98)  # with two dashes, per further dash, most
_EDGES_CONFIDENCE, _EDGES_FLOOR = 0.70, 0.65  # never below the controller's caution level
_EDGES_FALL_PER_S = (_EDGES_CONFIDENCE - _EDGES_FLOOR) / _NO_DASHES_S
_MEMORY_CONFIDENCE = 0.5
_VIEW_Z, _VIEW_SIDE = (1.2, 9.0), 1.4  # floor that is drawn


class _Sight(NamedTuple):
    """What one picture showed, and the row of dashes it was taken for."""

    paint: Paint
    dashes: Dashes  # those on the board's floor
    row: np.ndarray | None  # path through the linked dashes, if the road was seen
    count: int  # dashes linked


class RoadDetector:
    """PerceptionStage that follows the dashed middle of the road."""

    def __init__(self, cfg: PerceptionConfig | None = None) -> None:
        self.cfg = cfg or PerceptionConfig()
        self._floor = fp.Floor()
        self.reset()

    def reset(self) -> None:
        self._odometry = fp.FloorOdometry(self._floor)
        self._map = RoadMap()
        self._time: float | None = None
        self._speed = self._turn = 0.0  # camera heights / s, rad / s to the left
        self._board: np.ndarray | None = None  # colour of the floor beside the dashes
        self._pitch: float | None = None  # distance between dashes
        self._light = False  # paint lighter than the floor
        self._pairs = {False: 0, True: 0}  # pictures in a row with a strong pair, by polarity
        self._elsewhere = 0  # pictures whose row was away from the known road
        self._held = False  # solid lines or single dashes held the road
        self._lost_s = self._off_board_s = self._no_dashes_s = 0.0
        self._pictures_unseen = 0
        self._age = 0  # pictures the road has been known

    def process(self, frame: Frame) -> LanePerceptionResult:
        now = frame.timestamp_s
        dt = _FIRST_DT if self._time is None else max(_MIN_DT, min(now - self._time, _MAX_DT))
        self._time = now
        self._map.carry(self._move(frame.image, dt))
        board_in_view = board_ahead(frame.image, self._floor, self._board)
        sight = self._look(frame.image)
        self._keep(sight, dt, board_in_view)
        return self._result(sight, frame.image.shape)

    # ---- motion -------------------------------------------------------------------------

    def _move(self, image: np.ndarray, dt: float) -> tuple[float, float, float]:
        """Motion since the last picture (right, forward, left turn), also updating the speed."""
        step = self._odometry.update(image)
        if step is None or abs(step[2]) > _MAX_STEP_TURN or not _STEP_AHEAD[0] < step[1] < _STEP_AHEAD[1]:
            self._speed *= _MOTION_DECAY
            self._turn *= _MOTION_DECAY
            return 0.0, self._speed * dt, self._turn * dt
        self._speed += _MOTION_GAIN * (max(0.0, step[1]) / dt - self._speed)
        self._turn += _MOTION_GAIN * (step[2] / dt - self._turn)
        return step

    # ---- finding ------------------------------------------------------------------------

    def _look(self, image: np.ndarray) -> _Sight:
        """Read the picture; without a known road, try dark paint and then light paint."""
        if self._map.line is not None:
            return self._read(image, self._light)
        sight = self._read(image, light=False)
        if self._map.line is not None:
            self._light = False
            return sight
        # a failed try with light paint must leave no trace
        before = self._pitch, self._board, self._map.snapshot()
        light = self._read(image, light=True)
        if self._map.line is not None:
            self._light = True
            return light
        self._pitch, self._board = before[:2]
        self._map.restore(before[2])
        return sight

    def _read(self, image: np.ndarray, light: bool) -> _Sight:
        """Find the paint of one polarity and, if its dashes make the road, join them to the map."""
        paint = find_paint(image, self._floor, self.cfg.contrast_threshold, light)
        dashes, colours = on_board(image, self._floor, paint.dashes, self._board)
        known = self._map.line
        row = dc.link(self._floor, paint, dashes, known)
        if known is not None and row is None:
            row = dc.link(self._floor, paint, dashes, None)
        row = self._strong_enough(row, dashes, light)
        unseen = _Sight(paint, dashes, None, 0)
        if row is None:
            return unseen
        chosen = dashes.pick(row.index)
        path = dc.path_through(chosen)
        pitch = float(np.median(np.hypot(*np.diff(chosen.centre, axis=0).T)))

        def plausible() -> bool:
            return dc.plausible_road(
                self._floor, paint, dashes, colours, row, self._board, self._pitch, pitch
            )

        replaced = None
        if self._map.line is not None:
            if not self._is_elsewhere(path):
                self._elsewhere = 0
            elif self._may_switch(paint, row, path, plausible):
                replaced = self._map.snapshot()
                self._map.line = None
            else:
                return unseen
        new = self._map.line is None
        if new and not plausible():
            return unseen

        colour = np.median(colours[row.index], 0)
        self._board = colour if self._board is None else self._board + _LEARN_GAIN * (colour - self._board)
        self._pitch = pitch if self._pitch is None else self._pitch + _LEARN_GAIN * (pitch - self._pitch)
        self._map.join(path)
        self._lost_s = 0.0
        if new:
            self._map.find_edges(paint.lines, dashes_seen=True)
            beside = self._map.edge_distance.values()
            if len(row.index) < _EDGE_DASHES and not any(
                d and _EDGE_BESIDE[0] < d < _EDGE_BESIDE[1] for d in beside
            ):
                # a road has a solid line beside it
                self._map.line = None
                if replaced:
                    self._map.restore(replaced)
                return unseen
        return _Sight(paint, dashes, path, len(row.index))

    def _strong_enough(self, row: dc.Row | None, dashes: Dashes, light: bool) -> dc.Row | None:
        """The row if it has the dashes, the score and the single pen a road needs."""
        new = self._map.line is None
        need = _KNOWN_DASHES if not new or self._pairs[light] >= _PAIR_PICTURES else _NEW_DASHES
        score = 0.0 if row is None else row.score + dc.start_distance(row, dashes)
        strong_pair = new and row is not None and len(row.index) == 2 and score > _STRONG_PAIR
        self._pairs[light] = self._pairs[light] + 1 if strong_pair else 0
        if not new:
            self._pairs[not light] = 0
        if row is None:
            return None
        count = len(row.index)
        if new and score < _SCORE_PER_DASH * min(count, _SCORE_DASHES) + _SCORE_BASE:
            return None
        if count < _MIXED_PEN_DASHES and not dc.one_pen(dashes.width[row.index]):
            return None
        return row if count >= need else None

    def _is_elsewhere(self, path: np.ndarray) -> bool:
        away = np.sqrt(squared_distances(path, self._map.line)).min(1)
        near_half = np.sort(away)[: max(2, len(away) // 2)]
        return bool(near_half.mean() > _ELSEWHERE + _ELSEWHERE_PER_S * self._lost_s)

    def _may_switch(self, paint: Paint, row: dc.Row, path: np.ndarray, plausible: Callable[[], bool]) -> bool:
        """Whether a row away from the known road has been there long enough to take its place."""
        self._elsewhere += 1
        line = self._map.line
        here = int(np.argmin(np.hypot(line[:, 0], line[:, 1] - 1.5)))
        patience = _SWITCH_PICTURES_HELD if self._held else _SWITCH_PICTURES
        return (
            self._elsewhere >= patience
            and plausible()
            and len(row.index) >= _SWITCH_DASHES
            and not dc.crosses(dc.walls(paint.lines), line[here], path[0])
        )

    # ---- keeping ------------------------------------------------------------------------

    def _keep(self, sight: _Sight, dt: float, board_in_view: bool) -> None:
        """Drop the road when it has been unsupported too long, else bring it up to date."""
        road = self._map
        if sight.row is None:
            self._pictures_unseen += 1
            self._lost_s += dt
            self._no_dashes_s += dt
            self._off_board_s = 0.0 if board_in_view else self._off_board_s + dt
            if (
                self._lost_s > _LOST_S + _CLOCK_SLACK
                or self._off_board_s > _OFF_BOARD_S + _CLOCK_SLACK
                or self._no_dashes_s > _NO_DASHES_S + _CLOCK_SLACK
            ):
                road.line = None
        else:
            self._pictures_unseen = 0
            self._off_board_s = self._no_dashes_s = 0.0

        road.find_edges(sight.paint.lines, sight.row is not None)
        self._held = False
        if road.line is not None:
            if sight.row is not None:
                road.learn_widths()
                road.remember_paint(sight.paint.lines)
                road.extend_past_dashes(sight.dashes)
            elif self._off_board_s == 0.0:
                self._held, matched = road.hold(sight.dashes, sight.paint.lines)
                if matched:
                    self._lost_s = 0.0
        self._age = 0 if road.line is None else self._age + 1

    # ---- output -------------------------------------------------------------------------

    def _result(self, sight: _Sight, shape: tuple[int, ...]) -> LanePerceptionResult:
        path = self._map.path()
        if path is None or len(path) < 6 or self._age < _NEW_ROAD_PICTURES:
            return LanePerceptionResult(valid=False, debug_info={"state": "LOST"})
        if sight.row is not None:
            state = "TRACKING"
            two, more, most = _TRACKING_CONFIDENCE
            confidence = min(most, two + more * (sight.count - 2))
        elif self._held:
            state = "EDGES"
            confidence = max(_EDGES_FLOOR, _EDGES_CONFIDENCE - _EDGES_FALL_PER_S * self._no_dashes_s)
        else:
            state, confidence = "MEMORY", _MEMORY_CONFIDENCE

        metres = self.cfg.lane_width_m / _REFERENCE_ROAD_W  # one camera height
        ahead = int(np.argmin(np.abs(np.hypot(path[:, 0], path[:, 1]) - _LOOK_AHEAD)))
        ahead = min(max(ahead, 1), len(path) - 2)
        tangent = path[ahead + 1] - path[ahead - 1]
        half = self._map.half_width
        return LanePerceptionResult(
            valid=True,
            confidence=round(confidence, 4),
            center_line_px=self._pixels(path, shape),
            offset_m=-float(path[ahead, 0]) * metres,  # + = road centre is to the left
            heading_rad=-math.atan2(tangent[0], tangent[1]),
            curvature=_curvature(path, ahead) / metres,
            path_m=path * metres,
            road_width_m=2 * min(half.values()) * metres if self._map.width_seen else self.cfg.lane_width_m,
            speed_mps=self._speed * metres,
            turn_rate_rad_s=self._turn,
            next_corner=_next_corner(path),
            debug_info={
                "state": state,
                "dashes": sight.count,
                "held_frames": self._pictures_unseen,
                "left_line_px": self._edge_pixels(-1, shape),
                "right_line_px": self._edge_pixels(1, shape),
            },
        )

    def _edge_pixels(self, side: int, shape: tuple[int, ...]) -> np.ndarray | None:
        """An edge line in view, as points in order along the road."""
        points = self._map.edges[side]
        if points is None:
            return None
        along = squared_distances(points, self._map.line).argmin(1)
        ordered = np.array([points[along == i].mean(0) for i in np.unique(along)])
        return self._pixels(ordered, shape)

    def _pixels(self, points: np.ndarray, shape: tuple[int, ...]) -> np.ndarray | None:
        """Pixels of the longest stretch of a floor line that is in view."""
        front = (
            (points[:, 1] > _VIEW_Z[0])
            & (points[:, 1] < _VIEW_Z[1])
            & (np.abs(points[:, 0]) < _VIEW_SIDE * points[:, 1])
        )
        ends = np.flatnonzero(np.diff(np.r_[False, front, False].astype(np.int8)))
        if len(ends) == 0:
            return None
        a, b = max(ends.reshape(-1, 2), key=lambda run: run[1] - run[0])
        if b - a < 2:
            return None
        u, v = self._floor.to_pixels(points[a:b, 0], points[a:b, 1])
        return np.round(np.column_stack([u * shape[1] / fp.W, v * shape[0] / fp.H])).astype(np.int32)


def _left_heading(steps: np.ndarray) -> np.ndarray:
    """Direction of steps (right, forward) as an angle to the left of straight ahead."""
    return np.arctan2(-steps[..., 0], steps[..., 1])


def _curvature(path: np.ndarray, at: int) -> float:
    """Turning per camera height of the path around one of its points, + = left."""
    before, after = path[at] - path[max(at - _CURVE_POINTS, 0)], path[min(at + _CURVE_POINTS, len(path) - 1)] - path[at]
    length = 0.5 * (np.hypot(*before) + np.hypot(*after))
    turn = (_left_heading(after) - _left_heading(before) + math.pi) % (2 * math.pi) - math.pi
    return float(turn / length) if length > 1e-6 else 0.0


def _next_corner(path: np.ndarray) -> int:
    """-1 or 1 when the road ahead clearly bends left or right, else 0."""
    here = int(np.argmin(np.hypot(path[:, 0], path[:, 1])))
    chords = np.diff(path[here::_CHORD_POINTS], axis=0)
    if len(chords) < 2:
        return 0
    heading = np.unwrap(_left_heading(chords))
    turn = heading[-1] - heading[0]
    return 0 if abs(turn) <= _CORNER_TURN else (-1 if turn > 0 else 1)
