"""Road tracker for the real car: follows straights, 90 degree corners and bends.

The road is three parallel lines: solid left edge, dashed centre, solid right edge.  The
whole shape is fitted to the dark marks on the floor, so random dark speckles (terrazzo),
which also fill the gaps between the lines, score low and are not followed.  In a corner
the lines leave the view, so the road is then carried along with the car's own motion.

Straights and corners are fixed shapes, which makes them hard to confuse with anything else.
Where neither fits any more, such as in the S-bend, the road already being followed is
continued as a chain of short arcs.

The home-made mat and the course track differ in road width and corner radius.  Whichever of
the known floors shows a clear road first is used from then on.
"""

from __future__ import annotations

import dataclasses
import math

import cv2
import numpy as np

from autonomous_rc_car.core_pipeline.config import PerceptionConfig
from autonomous_rc_car.core_pipeline.contracts import Frame, LanePerceptionResult
from autonomous_rc_car.lane_perception import floor_plane as fp
from autonomous_rc_car.lane_perception.off_board import GONE, ON, BoardWatch
from autonomous_rc_car.lane_perception.floor_plane import CURVE, LEFT, RIGHT, STRAIGHT, Floor, Marks

_CORNER_COST = 0.12  # a corner must beat a straight by this much
_LEG_SCORE, _LEG_SEEN = 1.0, 24  # evidence for the road past the corner
_COMMIT_Z = 2.5  # closer than this the corner is certain
_FIND_FRAMES = 3
# How far and how long the road is remembered while its lines are out of view.
# A weak fit may correct the remembered road but does not extend how long it is trusted,
# because a speckled floor can also reach a score just below _SURE_SCORE.
_MEMORY_DIST, _MEMORY_S, _RETRY_FRAMES = 4.5, 4.0, 5
_CORNER_MEMORY_DIST = 7.0  # a sound car drives this far round a 90 degree corner, facing away from its lines
_WEAK_SHARE = 0.3
_SURE_SCORE = 2.05
_FIND_SCORE = 1.95  # after _doubt
_OTHER_FLOOR_S = 3.0  # lost for this long, the road may be one on another floor


def _grid(*axes) -> np.ndarray:
    return np.array(np.meshgrid(*axes, indexing="ij"), dtype=np.float32).reshape(len(axes), -1).T


_deg = np.radians
_COARSE = {
    STRAIGHT: _grid(np.arange(-2.7, 2.71, 0.15), [3.0], _deg(np.arange(-70, 71, 7.0))),
    LEFT: _grid(np.arange(-3, 3.01, 0.3), np.arange(-0.6, 6.3, 0.3), _deg(np.arange(-75, 76, 15.0))),
}
_COARSE[RIGHT] = _COARSE[LEFT]
# Other cars carry the camera at other tilts, which puts the horizon on another image row
# (a fraction of the height).  With these, the board road is found from about 0.46 to 0.56.
_TILTED = tuple(
    fp.Floor(h * fp.H, fp.COURSE.road_w, fp.COURSE.corner_r, bends=True, mostly_bends=True) for h in (0.47, 0.55)
)
_COARSE_TABLE = {f: {side: f.coarse_table(poses, side, 2) for side, poses in _COARSE.items()} for f in (*fp.FLOORS, *_TILTED, fp.GENERATED)}
_REFINE = (
    _grid(np.arange(-0.3, 0.31, 0.15), np.arange(-0.3, 0.31, 0.15), _deg([-10, -5, 0, 5, 10])),
    _grid([-0.08, 0, 0.08], [-0.08, 0, 0.08], _deg([-2.5, 0, 2.5])),
    _grid([-0.08, 0, 0.08], [-0.08, 0, 0.08], _deg([-2.5, 0, 2.5])),
)
_TRACK = _grid(np.arange(-0.24, 0.25, 0.12), np.arange(-0.36, 0.37, 0.12), _deg(np.arange(-6, 6.1, 3.0)))
_TRACK_FINE = _grid([-0.05, 0, 0.05], [-0.05, 0, 0.05], _deg([-1.5, 0, 1.5]))

# A road of arcs fits almost anything, so it must beat the fixed shapes clearly and is only
# tried when they fit poorly.
_CURVE_COST, _CURVE_BELOW = 0.25, 2.45
_BEND_FIND = 1.4
_BEND_COST = 0.05  # on a road that is mostly bends
_CURVE_MIN, _CURVE_SURE = 1.9, 2.3  # in simulation the road was off by more below these
_ARCS = _grid([-0.2, 0, 0.2], [0.0], _deg([-8, 0, 8]), *[[-0.8, -0.5, -0.25, 0, 0.25, 0.5, 0.8]] * 3)
_ARCS_FINE = (
    _grid([-0.08, 0, 0.08], [0.0], _deg([-4, 0, 4]), *[[-0.12, 0, 0.12]] * 3),
    _grid([-0.04, 0, 0.04], [0.0], _deg([-2, 0, 2]), *[[-0.06, 0, 0.06]] * 3),
)
_BEND_COARSE = np.repeat(  # the same bend all along
    _grid(np.arange(-1.5, 1.51, 0.25), [1.9], _deg(np.arange(-40, 41, 8.0)), np.arange(-0.4, 0.41, 0.1)), [1, 1, 1, 3], axis=1
)
_BEHIND = 6.0  # how much of the bending road is kept behind the car
_ARC_DARK, _ARC_GAP, _ARC_SEEN = 0.55, 0.2, 8  # what an arc needs to count as seen
_LINE_DARK, _MISSING_COST = np.array([0.4, 0.8, 0.8]), 0.6  # centre, left and right line
_EDGE_SURE = 1.6
# blending a new road with the last one: marks for full trust, least trust, and how far apart is another road
_FULL_SUPPORT, _MIN_SHARE, _BLEND_UPTO = 160.0, 0.4, 0.6
_CENTRE_SEEN = 10  # points of the centre line needed to start from that line alone
_NEAR_ROAD, _MAX_JUMP, _JUMP_GROWTH = 5, 0.6, 0.1  # the next 2.5 of the road cannot suddenly be this far away
# An unseen road is assumed to bend on as before for this many steps, but not sharper than this.
_GUESS, _GUESS_BEND = 20, 0.4


class _Fit:
    __slots__ = ("side", "pose", "score", "cov", "seen")

    def __init__(self, side: int, pose, score: float, cov, seen) -> None:
        self.side, self.pose, self.score, self.cov, self.seen = side, pose, score, cov, seen


def _best(floor: Floor, marks: Marks, poses: np.ndarray, side: int, prior=None, curves=None) -> _Fit:
    cov, seen = floor.fit(marks, poses, curves or floor.curves(side, poses))
    score = fp.evidence(cov)
    rank = score
    if prior is not None:
        off = np.abs(poses - prior)
        rank = score - 0.25 * (off[:, 0] + 0.6 * off[:, 1] * (side != STRAIGHT) + 1.5 * off[:, 2])
    i = int(np.argmax(rank))
    return _Fit(side, poses[i], float(score[i]), cov[i], seen[i])


def _around(pose: np.ndarray, steps: np.ndarray, side: int) -> np.ndarray:
    # a straight looks the same all along its own direction
    return pose + (steps[np.abs(steps[:, 1]) < 1e-6] if side == STRAIGHT else steps)


def _straight(x: float, z: float, h: float) -> np.ndarray:
    """Straight through (x, z), with its origin moved to z = 3."""
    return np.array([x + (3.0 - z) * math.tan(h), 3.0, h], np.float32)


class RoadDetector:
    """PerceptionStage that fits the whole road shape on the floor plane."""

    def __init__(self, cfg: PerceptionConfig | None = None, floors: tuple[Floor, ...] = fp.FLOORS) -> None:
        self.cfg = cfg or PerceptionConfig()
        # with the default floors a board road is also looked for with other camera tilts
        tilted = _TILTED if self.cfg.adapt_tilt and fp.COURSE in floors else ()
        self._floors = (*floors, *tilted)  # the kinds of road and camera to look for
        self.reset()

    def reset(self) -> None:
        self._shown: np.ndarray | None = None  # the centre line reported last
        self._board = BoardWatch()
        self._step = (0.0, 0.0, 0.0)
        self.floor = self._floors[-1]  # so the first one is tried first
        self._floor_found = False  # keep to this floor
        self._lost_s = 0.0
        self._odometry = fp.FloorOdometry(self.floor)
        self._side = self._last_corner = STRAIGHT
        self._pose: np.ndarray | None = None  # of a bending road: where the car is along it
        self._line: np.ndarray | None = None  # centre of a bending road, seen from the camera
        self._time: float | None = None
        self._speed = self._turn = 0.0  # camera heights / s, rad / s to the left
        self._blind_dist = self._blind_s = 0.0
        self._blind_frames = 0
        self._candidate: _Fit | None = None
        self._candidate_frames = 0
        self._inside = 0.0  # which side of the road is the mat's: below 0 left, above 0 right
        self._shift = {-0.5: 0.0, 0.0: 0.0, 0.5: 0.0}  # painted lines against the model

    # ---- motion -------------------------------------------------------------------------

    def _move(self, image: np.ndarray, dt: float) -> tuple[float, float, float]:
        """Motion since the last frame, also updating the speed estimate."""
        step = self._odometry.update(image)
        if step is None or abs(step[2]) > 0.35 or not -0.3 < step[1] < 1.2:
            self._speed *= 0.9
            self._turn *= 0.9
            self._step = 0.0, self._speed * dt, self._turn * dt
            return self._step
        self._step = step
        self._speed += 0.35 * (max(0.0, step[1]) / dt - self._speed)
        self._turn += 0.35 * (step[2] / dt - self._turn)
        return step

    @staticmethod
    def _carry(pose: np.ndarray, step: tuple[float, float, float]) -> np.ndarray:
        """Where a road pose is seen from after the car has moved by ``step``."""
        x, z, turn = pose[0] - step[0], pose[1] - step[1], step[2]
        c, s = math.cos(turn), math.sin(turn)
        return np.array([x * c + z * s, -x * s + z * c, pose[2] + turn], np.float32)

    # ---- fitting ------------------------------------------------------------------------

    @staticmethod
    def _accept_track(f: _Fit) -> bool:
        return (
            f.score >= 1.1
            and f.cov[0] >= 0.25
            and f.cov[3] + f.cov[4] < 0.3
            and f.seen[0] >= 8
            and f.seen[:3].sum() >= 30
            and max(f.cov[1], f.cov[2]) >= 0.45
        )

    @staticmethod
    def _accept_find(f: _Fit) -> bool:
        """A first lock needs two solid edges, with dashes between them.

        A road with both edges clearly seen may lock at a slightly lower score, and stray
        marks beside the road no longer block it, so neighbouring lanes do not count against it.
        """
        both = min(f.cov[1], f.cov[2]) >= 0.45 and min(f.seen[1], f.seen[2]) >= 30
        return (
            (f.score >= 2.15 or (f.score >= 2.05 and both))
            and (f.cov[0] >= 0.3 or (both and f.cov[0] >= 0.2))
            and (f.cov[3] + f.cov[4] < 0.2 or both)
            and f.seen[0] >= 12
            and f.seen[:3].sum() >= 60
            and min(f.cov[1], f.cov[2]) >= 0.45
            and max(f.cov[1], f.cov[2]) >= 0.68
        )

    @staticmethod
    def _accept_edge(f: _Fit) -> bool:
        """One solid edge, clearly seen where the known road has it, with the rest out of view."""
        edge = 1 if f.seen[1] >= f.seen[2] else 2
        centre_missing = f.seen[0] >= 8 and f.cov[0] < 0.2
        return f.seen[edge] >= 10 and f.cov[edge] >= 0.55 and f.cov[3] + f.cov[4] < 0.2 and not centre_missing

    def _local(self, marks: Marks, pose: np.ndarray, side: int) -> _Fit:
        poses = _around(pose, _TRACK, side)
        curves = self.floor.curves(side, poses, 2 * _TRACK_FINE.max(axis=0))
        fit = _best(self.floor, marks, poses, side, pose, curves)
        for _ in range(2):
            fit = _best(self.floor, marks, _around(fit.pose, _TRACK_FINE, side), side, pose, curves)
        return fit

    def _second_leg(self, marks: Marks, fit: _Fit) -> bool:
        """The road past the corner is really there, not just the end of what can be seen."""
        cov, seen = self.floor.fit(marks, fit.pose[None], self.floor.curves(fit.side, fit.pose[None], second_leg=True))
        return float(fp.evidence(cov)[0]) >= _LEG_SCORE and float(seen[0, :3].sum()) >= _LEG_SEEN

    def _track(self, maps, pose: np.ndarray) -> _Fit:
        tight, wide = maps
        x, z, h = (float(p) for p in pose)
        if self._side != STRAIGHT and z < _COMMIT_Z:
            return self._local(tight, pose, self._side)
        # still on a straight: a corner may be coming up anywhere along it
        fit = self._local(tight, _straight(x, z, h), STRAIGHT)
        best, best_score = fit, fit.score if fit.seen[0] > 0 else -9.0
        ahead = np.arange(-1.0, 4.5, 0.25, dtype=np.float32)
        x, z, h = (float(p) for p in fit.pose)
        starts = np.column_stack([x + ahead * math.sin(h), z + ahead * math.cos(h), np.full_like(ahead, h)])
        corners = [self._local(tight, _best(self.floor, wide, starts, side).pose, side) for side in (LEFT, RIGHT)]
        if self._side != STRAIGHT:
            corners.append(self._local(tight, pose, self._side))
        for corner in corners:
            cost = 0.0 if corner.side == self._side else _CORNER_COST
            if corner.side != self._side and corner.score < _SURE_SCORE:
                continue  # where the paper ends, the bare floor can look a little like a corner
            if corner.score - cost > best_score and self._second_leg(tight, corner):
                best, best_score = corner, corner.score - cost
        return best

    def _road_so_far(self, before: float = 9.0, after: float = 9.0) -> np.ndarray:
        """Centre line of the road as it is known now, seen from the camera."""
        if self._side == CURVE:
            return self._line
        return fp.place(self.floor.road_line(self._side, 0.0, before, after), self._pose)

    @staticmethod
    def _missing(cov: np.ndarray, seen: np.ndarray) -> np.ndarray:
        """A line that should be in view but is not there speaks against a road."""
        expected = np.minimum(1.0, seen[:, :3] / 14.0) * np.maximum(0.0, 1.0 - cov[:, :3] / _LINE_DARK)
        return _MISSING_COST * expected.sum(axis=1)

    def _continue_road(self, marks: Marks, from_edge: bool = False) -> tuple[_Fit, np.ndarray] | None:
        """Follow the known road on from where its centre, or any of its lines, enters the view.

        The road is a chain of arcs from there.
        """
        line = self._road_so_far()
        near = int(np.argmin(np.hypot(line[:, 0], line[:, 1])))
        seen = np.flatnonzero(self.floor.in_view(line[near:]))
        if from_edge or len(seen) < _CENTRE_SEEN:  # in a long turn little more than the outer edge may be left
            along = np.gradient(line, axis=0)[near:]
            along /= np.maximum(np.linalg.norm(along, axis=1, keepdims=True), 1e-6)
            across = 0.5 * self.floor.road_w * np.column_stack([along[:, 1], -along[:, 0]])
            seen = np.flatnonzero(self.floor.in_view(line[near:] + across) | self.floor.in_view(line[near:] - across))
        if len(seen) == 0 or near + seen[0] + 1 >= len(line):
            return None
        i = near + int(seen[0])
        a, b = line[max(0, i - 2)], line[min(len(line) - 1, i + 2)]
        start = np.array([line[i, 0], line[i, 1], math.atan2(b[0] - a[0], b[1] - a[1]), 0, 0, 0], np.float32)
        known = line[i + 1 : i + 1 + fp.BEND_PIECES * fp.BEND_PIECE].astype(np.float32)

        def best(steps: np.ndarray, base: np.ndarray, step: int) -> _Fit:
            poses = np.repeat(base[None], len(steps), axis=0)
            # sideways steps are across the road
            poses[:, 0] += steps[:, 0] * math.cos(base[2])
            poses[:, 1] -= steps[:, 0] * math.sin(base[2])
            poses[:, 2:] += steps[:, 2:]
            cov, n = self.floor.bend_fit(marks, poses, step)
            score = fp.evidence(cov)
            # stay close to the road known so far, and do not wind without a reason
            x, z, _ = fp.bends(poses, 4)
            m = min(x.shape[1], (len(known) + 3) // 4)
            away = np.hypot(x[:, :m] - known[: 4 * m : 4, 0], z[:, :m] - known[: 4 * m : 4, 1]) if m else np.zeros((len(x), 1))
            k = poses[:, 3:]
            rank = score - 0.3 * np.minimum(away.mean(axis=1), 1.0) - 0.12 * np.abs(np.diff(k, axis=1)).sum(axis=1)
            jump = _MAX_JUMP + _JUMP_GROWTH * self._blind_frames
            rank -= self._missing(cov, n)
            rank -= 5.0 * (away[:, :_NEAR_ROAD].max(axis=1) > jump)
            j = int(np.argmax(rank))
            return _Fit(CURVE, poses[j], float(score[j]), cov[j], n[j])

        fit = best(_ARCS, start, 2)
        for steps in _ARCS_FINE:
            fit = best(steps, fit.pose, 1)
        behind = line[:i] + (fit.pose[:2] - line[i])
        behind = behind[max(0, near - int(_BEHIND / 0.125)) :]
        return fit, np.vstack([behind, fit.pose[None, :2], self._bend_ahead(marks, fit)])

    def _bend_ahead(self, marks: Marks, fit: _Fit) -> np.ndarray:
        """Centre line of a bending road from the start of its fit on."""
        # keep the arcs that are really painted there, and let the road bend on a little
        pieces = 0
        for dark, gap, n in self.floor.bend_marks(marks, fit.pose):
            if n < _ARC_SEEN or dark < _ARC_DARK or gap > _ARC_GAP:
                break
            pieces += 1
        pieces = max(1, pieces)
        x, z, h = (v[0, : pieces * fp.BEND_PIECE] for v in fp.bends(fit.pose[None]))
        bend_on = float(np.clip(fit.pose[3 : 3 + pieces].mean(), -_GUESS_BEND, _GUESS_BEND))
        turn = h[-1] + 0.125 * bend_on * np.arange(1, _GUESS + 1)
        return np.vstack(
            [
                np.column_stack([x, z]),
                np.column_stack([x[-1] + 0.125 * np.cumsum(np.sin(turn)), z[-1] + 0.125 * np.cumsum(np.cos(turn))]),
            ]
        )

    def _agrees(self, fit: _Fit) -> bool:
        """A straight or corner after a bend must continue the known road, not a road next to it."""
        if self._side != CURVE:
            return True
        near = int(np.argmin(np.hypot(self._line[:, 0], self._line[:, 1])))
        known = self._line[near:][self.floor.in_view(self._line[near:])][:16:3]
        if len(known) == 0:
            return False
        road = fp.place(self.floor.road_line(fit.side, 0.0), fit.pose)
        away = np.hypot(known[:, None, 0] - road[None, :, 0], known[:, None, 1] - road[None, :, 1]).min(axis=1)
        return float(away.mean()) < 0.35

    def _follow(self, maps) -> _Fit:
        """Best reading of the road being followed; keeps the line of a bending road."""
        if not self.floor.bends:
            return self._track(maps, self._pose)
        fixed = None
        if self._side == CURVE:
            line = self._line
            near = int(np.argmin(np.hypot(line[:, 0], line[:, 1])))
            i = min(len(line) - 3, near + 16)
            along = line[i + 2] - line[i]
            h = math.atan2(along[0], along[1])
            if abs(h) < 1.3:
                self._side = STRAIGHT
                fixed = self._track(maps, _straight(line[i, 0], line[i, 1], h))
                self._side = CURVE
        else:
            fixed = self._track(maps, self._pose)
        if fixed is not None and not (self._accept_track(fixed) and self._agrees(fixed)):
            fixed = None
        if fixed is not None and fixed.score >= _CURVE_BELOW and not self.floor.mostly_bends:
            return fixed
        bending = self._continue_road(maps[0])
        if bending is None or bending[0].score < _CURVE_MIN or not self._accept_track(bending[0]):
            if fixed is not None:
                return fixed
            if bending is None or not self._accept_edge(bending[0]):
                bending = self._continue_road(maps[0], from_edge=True)
            # leaving a straight or corner for a bend needs more than an edge that fits roughly
            surely = self._side == CURVE or (bending is not None and bending[0].score >= _EDGE_SURE)
            if bending is not None and surely and self._accept_edge(bending[0]):
                self._next_line = bending[1]
                return bending[0]
            return _Fit(CURVE, self._pose, 0.0, np.zeros(5), np.zeros(5))
        fit, line = bending
        cost = _BEND_COST if self.floor.mostly_bends else _CURVE_COST
        if fixed is not None and fixed.score >= fit.score - cost:
            return fixed
        self._next_line = line
        return fit

    def _leave_corner(self) -> None:
        """Once the car points along the second leg, that leg is simply a straight."""
        x, z, h = (float(p) for p in self._pose)
        side, out = self._side, self._pose[2] + self._side * math.pi / 2
        along = side * (-x * math.cos(h) + z * math.sin(h))  # progress past the corner start
        if side in (STRAIGHT, CURVE) or abs(out) > math.radians(45) or along < self.floor.corner_r - 0.3:
            return
        start = fp.place(np.array([[side * self.floor.corner_r, self.floor.corner_r]]), self._pose)[0]
        self._side, self._pose = STRAIGHT, _straight(start[0], start[1], float(out))

    def _doubt(self, fit: _Fit) -> float:
        """A left corner looks the same as a right corner driven the other way round.

        Prefer the reading in which the car points along the road, and the side of the last corner.
        """
        if fit.side == STRAIGHT:
            return 0.0
        other_way = self._last_corner == -fit.side
        return _CORNER_COST + 0.4 * abs(float(fit.pose[2])) + (0.5 if other_way else 0.0)

    def _find_bend(self, marks: Marks) -> _Fit:
        """Best bending road found without knowing where the road was."""
        poses, step = _BEND_COARSE, 2
        for steps in (None, *_ARCS_FINE):
            if steps is not None:
                poses, step = fit.pose + steps, 1
            cov, n = self.floor.bend_fit(marks, poses, step)
            score = fp.evidence(cov)
            i = int(np.argmax(score - self._missing(cov, n)))
            fit = _Fit(CURVE, poses[i], float(score[i]), cov[i], n[i])
        back = 0.125 * np.arange(int(_BEHIND / 0.125), 0, -1)
        h = fit.pose[2] - fit.pose[3] * back / 2
        behind = fit.pose[:2] - back[:, None] * np.column_stack([np.sin(h), np.cos(h)])
        self._next_line = np.vstack([behind, fit.pose[None, :2], self._bend_ahead(marks, fit)])
        return fit

    def _search(self, maps) -> _Fit | None:
        """Look for the road from scratch; it must be found in the same place repeatedly."""
        tight, wide = maps
        best, best_score = None, -9.0
        for side, poses in _COARSE.items():
            score = fp.evidence(self.floor.coarse_fit(wide, _COARSE_TABLE[self.floor][side]))
            for i in np.argpartition(-score, 4)[:4]:
                fit = _Fit(side, poses[i], 0.0, None, None)
                curves = self.floor.curves(side, fit.pose[None], sum(steps.max(axis=0) for steps in _REFINE))
                for steps in _REFINE:
                    fit = _best(self.floor, tight, _around(fit.pose, steps, side), side, None, curves)
                value = fit.score - self._doubt(fit)
                if value > best_score:
                    best, best_score = fit, value
        found = self._accept_find(best) and best_score >= _FIND_SCORE
        # a single bend fits many things, so it only counts where this kind of road is expected
        if self.floor.mostly_bends and not found and (self._floor_found or len(self._floors) == 1):
            best = self._find_bend(tight)  # one edge may be out of view
            found = self._accept_track(best) and best.score >= _BEND_FIND
        if not found:
            self._candidate_frames = 0
            return None
        last, self._candidate = self._candidate, best
        same = last is not None and last.side == best.side and np.abs(last.pose[:3] - best.pose[:3]).max() < 0.4
        self._candidate_frames = self._candidate_frames + 1 if same else 1
        return best if self._candidate_frames >= _FIND_FRAMES else None

    def _try_next_floor(self, dt: float) -> None:
        """While the road is lost, look for each kind of road in turn."""
        self._lost_s += dt
        if self._lost_s > _OTHER_FLOOR_S:
            self._floor_found = False
        if not self._floor_found and self._candidate_frames == 0:
            self.floor = self._floors[(self._floors.index(self.floor) + 1) % len(self._floors)]
            self._odometry.floor = self.floor
            self._candidate = None

    def _update(self, frame: Frame) -> str:
        now = frame.timestamp_s
        dt = 0.04 if self._time is None else min(max(now - self._time, 0.01), 0.25)
        self._time = now
        if self._pose is None:
            self._try_next_floor(dt)
        step = self._move(frame.image, dt)
        small = cv2.resize(frame.image, (fp.W, fp.H), interpolation=cv2.INTER_AREA)
        maps = self.floor.dark_floor(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), self.cfg.contrast_threshold)
        if self._candidate is not None:
            self._candidate.pose = self._carry(self._candidate.pose, step)

        if self._pose is not None:
            self._pose = self._carry(self._pose, step)
            self._leave_corner()
            if self._side == STRAIGHT and abs(self._pose[2]) < 1.3:
                self._pose = _straight(*(float(p) for p in self._pose))
            if self._side == CURVE:
                self._line = np.array([self._carry(np.array([*p, 0.0]), step)[:2] for p in self._line])
            fit = self._follow(maps)
            tracked = self._accept_track(fit)
            if not tracked and fit.side == CURVE and self._accept_edge(fit):
                self._use(fit)
                self._blind_frames = 0
                return "TRACKING"
            if tracked and fit.score >= (_CURVE_SURE if fit.side == CURVE else _SURE_SCORE):
                return self._lock(fit, maps[0])
            # on the course's road weak fits are common in tight turns and still near the truth
            share = _WEAK_SHARE if tracked and self.floor.bends else 1.0
            self._blind_dist += share * max(0.0, step[1])
            self._blind_s += share * dt
            self._blind_frames += 1
            far = _CORNER_MEMORY_DIST if self._side in (LEFT, RIGHT) else _MEMORY_DIST
            if self._blind_dist > far or self._blind_s > _MEMORY_S:
                self._pose = None
            elif tracked:
                self._use(fit)
                return "TRACKING"
            elif self._blind_frames <= _RETRY_FRAMES:
                return "MEMORY"
        fit = self._search(maps)
        if fit is not None:
            return self._lock(fit, maps[0])
        return "LOST" if self._pose is None else "MEMORY"

    def _use(self, fit: _Fit) -> None:
        self._side, self._pose, self._fit = fit.side, fit.pose[:3], fit
        if fit.side == CURVE:
            self._line = self._next_line

    def _lock(self, fit: _Fit, marks: Marks) -> str:
        self._use(fit)
        self._floor_found, self._lost_s = True, 0.0
        if fit.side in (LEFT, RIGHT):
            self._last_corner = fit.side
        self._blind_dist = self._blind_s = 0.0
        self._blind_frames = self._candidate_frames = 0
        beside = self.floor.marks_beside(marks, fit.pose) if fit.side == STRAIGHT else None
        if beside is not None and max(beside) > 0.03:
            # The road runs along the rim of the mat: blank paper on the inside, speckled
            # floor on the outside.  It can only turn towards the paper.
            self._inside += 0.2 * ((beside[0] - beside[1]) / max(beside) - self._inside)
        for line in self._shift if fit.side != CURVE else ():
            shift = self.floor.line_shift(marks, fit.side, line * self.floor.road_w, fit.pose)
            if shift is not None:
                self._shift[line] += 0.3 * (shift - self._shift[line])
        return "TRACKING"

    # ---- output -------------------------------------------------------------------------

    def process(self, frame: Frame) -> LanePerceptionResult:
        result = self._read(frame)
        if not self.cfg.off_board_check:
            return result
        path = None
        if result.valid:
            path = result.path_m / (self.cfg.lane_width_m / self._floors[0].road_w)
        board = self._board.update(frame.image, self.floor, path, frame.timestamp_s)
        if board == ON or not result.valid:
            return result
        if board == GONE:
            return LanePerceptionResult(valid=False, debug_info={"state": "OFF_BOARD", "off_board": True})
        return dataclasses.replace(
            result, confidence=min(result.confidence, 0.3), debug_info={**result.debug_info, "off_board": True}
        )

    def _read(self, frame: Frame) -> LanePerceptionResult:
        state = self._update(frame)
        if state == "LOST":
            self._shown = None
            return LanePerceptionResult(valid=False, debug_info={"state": "LOST"})
        if state == "TRACKING":
            confidence = float(np.clip(0.70 + 0.25 * (self._fit.score - 1.1), 0.70, 0.98))
            lines = int((self._fit.cov[:3] > 0.35).sum())
        else:
            confidence, lines = 0.5, 0

        metres = self.cfg.lane_width_m / self._floors[0].road_w  # one camera height in config metres
        path = self._painted(self._shift[0.0], 9.0, 9.0)
        # from beside the car to the end of the known road
        near = int(np.argmin(np.hypot(path[:, 0], path[:, 1] + 1.0)))
        path = path[max(0, near - 4) :]
        support = float((self._fit.cov[:3] * np.minimum(self._fit.seen[:3], 40)).sum()) if state == "TRACKING" else 0.0
        path = self._blend(path, support)
        ahead = int(np.argmin(np.abs(np.hypot(path[:, 0], path[:, 1]) - self.floor.look_ahead)))
        tangent = path[min(ahead + 1, len(path) - 1)] - path[ahead - 1]
        return LanePerceptionResult(
            valid=True,
            confidence=round(confidence, 4),
            center_line_px=self._pixels(path, frame.image.shape),
            offset_m=-float(path[ahead, 0]) * metres,  # + = road centre is to the left
            heading_rad=-math.atan2(tangent[0], tangent[1]),
            curvature=(0.0 if self._side == CURVE else -self._side) / (self.floor.corner_r * metres),
            path_m=path * metres,
            road_width_m=self.floor.road_w * metres,
            speed_mps=self._speed * metres,
            turn_rate_rad_s=self._turn,
            next_corner=0 if abs(self._inside) < 0.3 else (LEFT if self._inside < 0 else RIGHT),
            debug_info={
                "state": state,
                "shape": {STRAIGHT: "straight", LEFT: "left corner", RIGHT: "right corner", CURVE: "bend"}[self._side],
                "n_boundaries": lines,
                "held_frames": self._blind_frames,
                "left_line_px": self._draw(-0.5, frame.image.shape),
                "right_line_px": self._draw(0.5, frame.image.shape),
            },
        )

    def _blend(self, path: np.ndarray, support: float) -> np.ndarray:
        """Move a new centre line sideways towards the last one, carried along with the car.

        The fewer marks support the new line, the more the last one counts.  A line that is
        clearly somewhere else is taken as it is.
        """
        shown, self._shown = self._shown, path
        if shown is None:
            return path
        step = self._step
        c, s = math.cos(step[2]), math.sin(step[2])
        x, z = shown[:, 0] - step[0], shown[:, 1] - step[1]
        old = np.column_stack([x * c + z * s, -x * s + z * c])
        diff = path[:, None, :] - old[None, :, :]
        j = np.argmin((diff * diff).sum(axis=2), axis=1)
        along = np.gradient(old, axis=0)[j]
        along /= np.maximum(np.linalg.norm(along, axis=1, keepdims=True), 1e-6)
        normal = np.column_stack([along[:, 1], -along[:, 0]])
        apart = ((path - old[j]) * normal).sum(axis=1)
        inside = (j > 0) & (j < len(old) - 1)  # past its ends the last line says nothing
        if not inside.any() or np.abs(apart[inside]).mean() > _BLEND_UPTO:
            return path
        new_share = float(np.clip(support / _FULL_SUPPORT, _MIN_SHARE, 1.0))
        out = path - np.where(inside, (1.0 - new_share) * apart, 0.0)[:, None] * normal
        self._shown = out
        return out

    def _painted(self, offset: float, before: float = 6.0, after: float = 6.0) -> np.ndarray:
        """Points of the line ``offset`` to the right of the road centre, seen from the camera."""
        if self._side == CURVE:
            return fp.beside(self._line, offset)
        return fp.place(self.floor.road_line(self._side, offset, before, after), self._pose)

    def _draw(self, line: float, shape: tuple[int, ...]) -> np.ndarray | None:
        """Pixels of one road line: its longest stretch that is in view."""
        return self._pixels(self._painted(line * self.floor.road_w + self._shift[line]), shape)

    def _pixels(self, pts: np.ndarray, shape: tuple[int, ...]) -> np.ndarray | None:
        front = (pts[:, 1] > 1.2) & (np.abs(pts[:, 0]) < 1.4 * pts[:, 1]) & (pts[:, 1] < 9.0)
        edges = np.flatnonzero(np.diff(np.r_[False, front, False].astype(np.int8)))
        if len(edges) == 0:
            return None
        a, b = max(edges.reshape(-1, 2), key=lambda r: r[1] - r[0])
        if b - a < 2:
            return None
        u, v = self.floor.to_pixels(pts[a:b, 0], pts[a:b, 1])
        return np.round(np.column_stack([u * shape[1] / fp.W, v * shape[0] / fp.H])).astype(np.int32)
