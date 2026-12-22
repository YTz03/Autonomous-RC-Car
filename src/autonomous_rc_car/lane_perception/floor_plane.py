"""Floor geometry of the real car camera: metric floor grid, road shapes, visual odometry.

Everything here is in units of camera height: x to the right, z forward, origin on the
floor below the camera.  A pose (x, z, h) places a road shape on that floor: its own
origin sits at (x, z) and its forward axis is turned h radians to the right.
"""

from __future__ import annotations

import math

import cv2
import numpy as np

W, H = 320, 180
# Fitted on recordings from the car, using the 90 degree corner of the mat.
FOCAL, CENTRE_U, K1 = 168.5, 162.0, -0.12

STRAIGHT, LEFT, RIGHT, CURVE = 0, -1, 1, 2

_DX = 0.05
_X_MIN, _Z_MIN, _NX, _NZ = -6.0, 1.8, 241, 105
_EMPTY = _NX * _NZ  # extra, always empty cell for samples out of view
_STEP = 0.125
_HIT, _ON_LINE = 40, 42  # map values: within reach of a mark, right on it
_BLACKHAT = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13))
_ENTRY = int(round(6.0 / _STEP))  # samples before the corner starts
BEND_PIECES, BEND_PIECE = 3, 11  # a bending road is this many arcs of this many steps


def place(points: np.ndarray, pose) -> np.ndarray:
    """Move shape points onto the floor seen from the camera."""
    x, z, h = (float(p) for p in pose)
    c, s = math.cos(h), math.sin(h)
    return np.column_stack(
        [x + points[:, 0] * c + points[:, 1] * s, z - points[:, 0] * s + points[:, 1] * c]
    )


def bends(poses: np.ndarray, step: int = 1) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Centre line x, z and direction for roads made of arcs, one row per pose.

    A pose is (x, z, h, k1, k2, k3): where the road starts, its direction to the right in
    radians, and the curvature of each arc, positive to the right.
    """
    turn = np.repeat(poses[:, 3:], BEND_PIECE, axis=1) * _STEP
    h = poses[:, 2:3] + np.cumsum(turn, axis=1) - 0.5 * turn
    x = poses[:, 0:1] + np.cumsum(np.sin(h), axis=1) * _STEP
    z = poses[:, 1:2] + np.cumsum(np.cos(h), axis=1) * _STEP
    return x[:, ::step], z[:, ::step], (h + 0.5 * turn)[:, ::step]


def beside(line: np.ndarray, offset: float) -> np.ndarray:
    """The line ``offset`` to the right of a polyline, without the loops it makes in tight bends."""
    along = np.gradient(line, axis=0)
    along /= np.maximum(np.linalg.norm(along, axis=1, keepdims=True), 1e-6)
    out = line + offset * np.column_stack([along[:, 1], -along[:, 0]])
    forward = (np.gradient(out, axis=0) * along).sum(axis=1) > 0
    return out[forward]


def coverage(floor: np.ndarray, table, step: int = 1) -> tuple[np.ndarray, np.ndarray]:
    """Share of each curve that lies on dark floor; low when little of it is in view."""
    cells, n = table
    hits = floor.take(cells).sum(axis=2, dtype=np.float32) * (step / _HIT)
    return hits / np.maximum(n, 1.0) * np.minimum(1.0, n / 14.0), n


def evidence(cov: np.ndarray) -> np.ndarray:
    """Three lines present and nothing between them; the centre line is dashed, not solid."""
    lines, between = cov[:, :3].sum(axis=1), cov[:, 3:].sum(axis=1)
    return lines - 1.5 * between - 0.5 * np.maximum(0.0, cov[:, 0] - 0.8)


class Floor:
    """The floor as one camera sees it, with the size of the road painted on it."""

    def __init__(self, horizon: float, road_w: float, corner_r: float, bends: bool) -> None:
        self.horizon = horizon  # image row, set by the tilt of the camera
        self.road_w = road_w  # solid edge to solid edge
        self.corner_r = corner_r  # radius of the centre line in the 90 degree corner
        self.bends = bends  # the road also has bends other than that corner
        x, z = np.meshgrid(_X_MIN + _DX * np.arange(_NX), _Z_MIN + _DX * np.arange(_NZ))
        self._map_u, self._map_v = (m.astype(np.float32) for m in self.to_pixels(x, z))
        u, v = self._map_u, self._map_v
        self._visible = np.append(((u > 2) & (u < W - 3) & (v > 0) & (v < H - 2)).ravel(), False)
        self._shapes = {
            STRAIGHT: self._pack(STRAIGHT, 3.0, 5.0),
            LEFT: self._pack(LEFT, 6.0, 6.0),
            RIGHT: self._pack(RIGHT, 6.0, 6.0),
        }

    def to_pixels(self, x: np.ndarray, z: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Floor point to pixel in the W x H image, including the lens distortion."""
        u, v = FOCAL * x / z, FOCAL / z + self.horizon - H / 2
        g = 1.0 + K1 * (u * u + v * v) / (W / 2) ** 2
        return CENTRE_U + u * g, H / 2 + v * g

    def to_floor(self, px: np.ndarray, scale: float) -> np.ndarray:
        """Pixels (N, 2) in an image ``scale`` times larger than W x H to floor points."""
        ud, vd = px[:, 0] / scale - CENTRE_U, px[:, 1] / scale - H / 2
        u, v = ud, vd
        for _ in range(6):
            g = 1.0 + K1 * (u * u + v * v) / (W / 2) ** 2
            u, v = ud / g, vd / g
        z = FOCAL / np.maximum(v + H / 2 - self.horizon, 1e-3)
        return np.column_stack([u * z / FOCAL, z])

    def road_line(self, side: int, offset: float, before: float = 6.0, after: float = 6.0) -> np.ndarray:
        """Points (N, 2) of the line ``offset`` to the right of the road centre, in the shape's frame.

        A corner starts at the origin; a straight is the z axis.
        """
        entry = np.arange(-before, 0.0, _STEP)
        if side == STRAIGHT:
            z = np.arange(-before, after, _STEP)
            return np.column_stack([np.full_like(z, offset), z])
        radius = max(self.corner_r - side * offset, 0.03)
        angle = np.linspace(0.0, math.pi / 2, max(2, int(radius * math.pi / 2 / _STEP)))
        leave = np.arange(_STEP, after, _STEP)
        return np.vstack(
            [
                np.column_stack([np.full_like(entry, offset), entry]),
                np.column_stack([side * (self.corner_r - radius * np.cos(angle)), radius * np.sin(angle)]),
                np.column_stack([side * (self.corner_r + leave), np.full_like(leave, radius)]),
            ]
        )

    def _pack(self, side: int, before: float, after: float) -> np.ndarray:
        # the three lines (centre, left, right), then the two blank corridors between them
        lines = [self.road_line(side, o * self.road_w, before, after) for o in (0.0, -0.5, 0.5, -0.25, 0.25)]
        out = np.full((5, max(map(len, lines)), 2), 1e3, np.float32)
        for i, line in enumerate(lines):
            out[i, : len(line)] = line
        return out

    def _cells(self, x: np.ndarray, z: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Grid cell of each floor point, _EMPTY when out of view, and whether it is in view."""
        i = np.rint((x - _X_MIN) / _DX).astype(np.int32)
        j = np.rint((z - _Z_MIN) / _DX).astype(np.int32)
        cells = j * _NX + i
        cells[(i < 0) | (i >= _NX) | (j < 0) | (j >= _NZ)] = _EMPTY
        seen = self._visible[cells]
        cells[~seen] = _EMPTY
        return cells, seen

    def in_view(self, points: np.ndarray) -> np.ndarray:
        return self._cells(points[:, 0], points[:, 1])[1]

    def sample_table(
        self, poses: np.ndarray, side: int, step: int = 1, second_leg: bool = False
    ) -> tuple[np.ndarray, np.ndarray]:
        """Grid cells covered by the five curves of each pose, and how many are in view.

        ``second_leg`` keeps only what comes after the start of the corner.
        """
        pts = self._shapes[side][:, _ENTRY if second_leg else 0 :: step]
        c, s = np.cos(poses[:, 2])[:, None, None], np.sin(poses[:, 2])[:, None, None]
        x = poses[:, 0][:, None, None] + pts[None, :, :, 0] * c + pts[None, :, :, 1] * s
        z = poses[:, 1][:, None, None] - pts[None, :, :, 0] * s + pts[None, :, :, 1] * c
        cells, seen = self._cells(x, z)
        return cells, seen.sum(axis=2) * float(step)

    def bend_table(self, poses: np.ndarray, step: int = 1) -> tuple[np.ndarray, np.ndarray]:
        """Like ``sample_table`` for roads made of arcs."""
        x, z, h = bends(poses.astype(np.float32), step)
        offsets = (np.array([0.0, -0.5, 0.5, -0.25, 0.25], np.float32) * self.road_w)[None, :, None]
        cells, seen = self._cells(x[:, None] + offsets * np.cos(h)[:, None], z[:, None] - offsets * np.sin(h)[:, None])
        return cells, seen.sum(axis=2) * float(step)

    def bend_marks(self, floor: np.ndarray, pose: np.ndarray) -> list[tuple[float, float, int]]:
        """For each arc: dark share of its three lines, of the gaps between them, and points in view."""
        cells = self.bend_table(pose[None])[0][0].reshape(5, BEND_PIECES, BEND_PIECE)
        seen, dark = cells != _EMPTY, floor.take(cells) / float(_HIT)
        n, gap = seen[:3].sum(axis=(0, 2)), seen[3:].sum(axis=(0, 2))
        lines = np.minimum(dark[:3], 1.0).sum(axis=(0, 2)) / np.maximum(n, 1)
        between = np.minimum(dark[3:], 1.0).sum(axis=(0, 2)) / np.maximum(gap, 1)
        return [(float(a), float(b), int(c)) for a, b, c in zip(lines, between, n)]

    def marks_beside(self, floor: np.ndarray, pose: np.ndarray) -> tuple[float, float] | None:
        """Share of marks just left and just right of a straight road, or None if out of view."""
        share = []
        for side in (LEFT, RIGHT):
            lines = [self.road_line(STRAIGHT, side * o * self.road_w, 1.0, 3.0) for o in np.arange(0.66, 1.2, 0.045)]
            pts = place(np.vstack(lines), pose)
            i = np.rint((pts[:, 0] - _X_MIN) / _DX).astype(int)
            j = np.rint((pts[:, 1] - _Z_MIN) / _DX).astype(int)
            inside = (i >= 0) & (i < _NX) & (j >= 0) & (j < _NZ)
            cells = j[inside] * _NX + i[inside]
            cells = cells[self._visible[cells]]
            if len(cells) < 80:
                return None
            share.append(float((floor[cells] == _ON_LINE).mean()))
        return share[0], share[1]

    def line_shift(self, floor: np.ndarray, line) -> float | None:
        """How far to the side of its place in the model one line really is painted.

        ``line`` gives the points of the line for a shift to the right.
        """
        shifts = np.arange(-0.2, 0.21, 0.05)
        best = np.zeros(len(shifts))
        for n, shift in enumerate(shifts):
            pts = line(float(shift))
            i = np.rint((pts[:, 0] - _X_MIN) / _DX).astype(int)
            j = np.rint((pts[:, 1] - _Z_MIN) / _DX).astype(int)
            inside = (i >= 0) & (i < _NX) & (j >= 0) & (j < _NZ)
            marks = floor[j[inside] * _NX + i[inside]].astype(int)
            best[n] = np.maximum(marks - (_HIT - 4), 0).sum()  # peaks right on the mark
        if best.max() < 40:
            return None
        return float((best**4 @ shifts) / (best**4).sum())

    def dark_floor(self, gray: np.ndarray, threshold: float) -> tuple[np.ndarray, np.ndarray]:
        """Dark thin marks on the floor grid: a tight map for fitting, a wide one for searching.

        Marks are widened to tolerate small model errors.  Cells right on a mark count slightly
        more, so that the best fit is centred on the line instead of anywhere within its width.
        """
        dark = (cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, _BLACKHAT) > threshold).astype(np.uint8) * 255
        floor = (cv2.remap(dark, self._map_u, self._map_v, cv2.INTER_LINEAR, borderValue=0) > 100).astype(np.uint8)
        near, close, wide = (cv2.dilate(floor, np.ones((k, k), np.uint8)) for k in (3, 5, 9))
        tight = close * np.uint8(_HIT - 2) + near * np.uint8(2) + floor * np.uint8(_ON_LINE - _HIT)
        empty = np.uint8(0)
        return np.append(tight.ravel(), empty), np.append((wide * np.uint8(_HIT)).ravel(), empty)


# The home-made mat, and the course track, whose road is wider and bends less sharply.  The car
# in the course video carries the same camera tilted further up.
MAT = Floor(0.524 * H, 2.258, 1.269, bends=False)
COURSE = Floor(0.524 * H, 3.0, 2.5, bends=True)
COURSE_VIDEO = Floor(0.495 * H, 3.0, 2.5, bends=True)
FLOORS = (MAT, COURSE, COURSE_VIDEO)


class FloorOdometry:
    """Camera motion between frames from the texture of the floor."""

    _SCALE = 2  # works at 640 x 360

    def __init__(self, floor: Floor) -> None:
        self.floor = floor
        self._prev: np.ndarray | None = None
        size = (H * self._SCALE, W * self._SCALE)
        self._mask = np.zeros(size, np.uint8)
        self._mask[int(0.65 * size[0]) : int(0.98 * size[0])] = 255

    def update(self, image: np.ndarray) -> tuple[float, float, float] | None:
        """Return (right, forward, left turn) since the last frame, or None if unknown."""
        size = (W * self._SCALE, H * self._SCALE)
        small = image if image.shape[1::-1] == size else cv2.resize(image, size, interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        prev, self._prev = self._prev, gray
        if prev is None:
            return None
        start = cv2.goodFeaturesToTrack(prev, 150, 0.01, 8, mask=self._mask)
        if start is None or len(start) < 12:
            return None
        lk = {"winSize": (25, 25), "maxLevel": 4}
        end, ok, _ = cv2.calcOpticalFlowPyrLK(prev, gray, start, None, **lk)
        back, _, _ = cv2.calcOpticalFlowPyrLK(gray, prev, end, None, **lk)
        good = (ok.ravel() == 1) & (np.abs(back - start).max(axis=(1, 2)) < 0.7)
        if good.sum() < 12:
            return None
        a = self.floor.to_floor(start[good].reshape(-1, 2), self._SCALE).astype(np.float32)
        b = self.floor.to_floor(end[good].reshape(-1, 2), self._SCALE).astype(np.float32)
        m, inliers = cv2.estimateAffinePartial2D(b, a, ransacReprojThreshold=0.04)
        if m is None or inliers.sum() < 10 or not 0.9 < math.hypot(m[0, 0], m[1, 0]) < 1.1:
            return None
        return float(m[0, 2]), float(m[1, 2]), math.atan2(m[1, 0], m[0, 0])
