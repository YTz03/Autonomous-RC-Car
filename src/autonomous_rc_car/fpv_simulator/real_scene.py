"""The real test room and the teacher's track, seen through the car's own camera.

The floor map, the room backdrop, the lens and the glare of the car's lamp all come from
recordings of the car.  The teacher's track and its classroom are traced from
``data/videos/4.mp4``, which was filmed with the same camera.  Lengths are in camera heights (the camera sits 1.0 above the floor):
x to the right and z ahead of the place where the live runs start, heading in radians to the
left.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

ASSET_DIR = Path(__file__).resolve().parent / "assets"

# Camera, fitted on about 30 000 floor points in four recordings; pixels of a 320 x 180 image.
FOCAL, CENTRE_U, CENTRE_V, K1, K2 = 165.2, 161.4, 90.0, -0.125, 0.0022
PITCH = math.radians(1.46)  # looks slightly up

# Floor map and room backdrop.
FLOOR_PX = 128.0
FLOOR_X0, FLOOR_X1, FLOOR_Z0, FLOOR_Z1 = -16.0, 8.0, -9.0, 24.0
ROOM_CENTRE_Z, ROOM_T0, ROOM_T1 = 5.0, -0.30, 0.95
WALL_RIGHT, WALL_FRONT, WALL_BACK, WALL_LEFT = (4.8, -0.0217), 40.0, -14.0, -28.0

# On 2026-12-22 only the far half of the track lay on the floor: its lines run off the paper here.
HALF_MAT_END_Z = -1.4
_MAT_X0, _MAT_X1, _MAT_Z0 = -9.8, 2.2, -4.2  # a little more than the paper of the near half

_FAR = 1e6


@dataclass(frozen=True)
class Place:
    """One room: its floor map, its backdrop and where its walls are, in camera heights."""

    floor: str
    room: str
    floor_px: float
    x0: float
    x1: float
    z0: float
    z1: float
    room_centre: tuple[float, float]
    wall_right: tuple[float, float]  # x = a + b * z
    wall_front: float
    wall_back: float
    wall_left: float


HOME = Place(
    "real_floor.jpg", "real_room.jpg", FLOOR_PX, FLOOR_X0, FLOOR_X1, FLOOR_Z0, FLOOR_Z1,
    (0.0, ROOM_CENTRE_Z), WALL_RIGHT, WALL_FRONT, WALL_BACK, WALL_LEFT,
)
# The lines are traced from the video; paper shade, floor grain and wall distances are drawn to look alike.
CLASSROOM = Place(
    "teacher_floor.jpg", "teacher_room.jpg", 96.0, -25.0, 10.0, -14.0, 29.0,
    (-6.0, 7.0), (16.0, 0.0), 36.0, -24.0, -34.0,
)


def _ahead(num, den):
    with np.errstate(divide="ignore", invalid="ignore"):
        t = num / den
    return np.where(t > 0, t, _FAR)


def wall_distance(x: float, z: float, dx: np.ndarray, dz: np.ndarray, place: Place = HOME) -> np.ndarray:
    """Distance along (dx, dz) from (x, z) to the walls of the room."""
    a, b = place.wall_right
    return np.minimum(
        np.minimum(_ahead(place.wall_front - z, dz), _ahead(place.wall_back - z, dz)),
        np.minimum(_ahead(place.wall_left - x, dx), _ahead(a + b * z - x, dx - b * dz)),
    )


def _read(name: str) -> np.ndarray:
    img = cv2.imread(str(ASSET_DIR / name), cv2.IMREAD_COLOR)
    if img is None:
        raise FileNotFoundError(f"Missing simulator asset: {ASSET_DIR / name}")
    return img


def _fold(v: np.ndarray, low: float, high: float, strip: float) -> np.ndarray:
    """Bring floor beyond the map back into the outer strip of it, where there is only floor."""
    over, under = v > high, v < low
    if over.any():
        v = np.where(over, high - strip + np.abs((v - high) % (2 * strip) - strip), v)
    if under.any():
        v = np.where(under, low + strip - np.abs((low - v) % (2 * strip) - strip), v)
    return v


class RealScene:
    """Renders what the car's camera sees from a pose in the room."""

    def __init__(self, width: int, height: int, half_mat: bool = False, place: Place = HOME) -> None:
        self.place = place
        self.width, self.height = int(width), int(height)
        self._floor = [_read(place.floor)]
        if half_mat:
            self._remove_near_half(self._floor[0])
        for _ in range(2):
            self._floor.append(cv2.pyrDown(self._floor[-1]))
        room = _read(place.room)
        self._room_shape = room.shape[:2]
        self._room = np.concatenate([room[:, -8:], room, room[:, :8]], axis=1)  # wraps around
        # what the camera itself adds: brightness over the picture, and glare of the car's lamp
        self._gain = self._layer("real_gain.png", 128.0)
        self._lamp = self._layer("real_lamp.png", 1.0)

        # sight line of every pixel, with the lens distortion undone; one extra row below
        scale = self.width / 320.0
        u = ((np.arange(self.width) + 0.5) / scale - 0.5 - CENTRE_U) / FOCAL
        v = ((np.arange(self.height) + 0.5) / scale - 0.5 - CENTRE_V) / FOCAL
        ud, vd = np.meshgrid(u, v)
        a, b, q = ud, vd, (FOCAL / 160.0) ** 2
        for _ in range(15):
            r = (a * a + b * b) * q
            g = 1.0 + K1 * r + K2 * r * r
            a, b = ud / g, vd / g
        self._a, self._b = a.astype(np.float32), b.astype(np.float32)
        self._row = 1.0 / (scale * FOCAL)  # one pixel row, as a sight line slope

    @staticmethod
    def _remove_near_half(floor: np.ndarray) -> None:
        """Cover the near half of the mat with the bare floor that lies next to it."""
        top, bottom = (round((FLOOR_Z1 - z) * FLOOR_PX) for z in (HALF_MAT_END_Z, _MAT_Z0))
        left, right = (round((x - FLOOR_X0) * FLOOR_PX) for x in (_MAT_X0, _MAT_X1))
        rows = bottom - top
        fade = np.minimum(np.arange(right - left), np.arange(right - left)[::-1]) / (0.2 * FLOOR_PX)
        fade = np.minimum(1.0, fade)[None, :, None]
        old, bare = floor[top:bottom, left:right], floor[bottom : bottom + rows, left:right]
        floor[top:bottom, left:right] = (old * (1.0 - fade) + bare * fade).astype(np.uint8)

    @property
    def floor_map(self) -> np.ndarray:
        return self._floor[0]

    def _layer(self, name: str, unit: float) -> np.ndarray:
        img = _read(name).astype(np.float32) / unit
        return cv2.resize(img, (self.width, self.height), interpolation=cv2.INTER_CUBIC)

    def render(
        self,
        x: float,
        z: float,
        heading: float,
        pitch: float = 0.0,
        roll: float = 0.0,
        motion: tuple[float, float] = (0.0, 0.0),
        lamp: float = 1.0,
        samples: int = 4,
    ) -> np.ndarray:
        """Camera picture; ``motion`` is (distance, left turn) while the shutter is open."""
        theta = PITCH + pitch
        cr, sr, cp, sp = math.cos(roll), math.sin(roll), math.cos(theta), math.sin(theta)
        a, b = self._a, self._b
        right, y = cr * a + sr * b, cr * b - sr * a
        down, ahead = cp * y - sp, sp * y + cp
        out, on_floor, first = self._walls(x, z, heading, right, down, ahead)
        smear = int(abs(motion[1]) * FOCAL * self.width / 320.0)
        if smear > 1:
            out = cv2.blur(out, (smear, 1))

        total = None
        right, y = right[first:], y[first:]
        for n in range(samples):
            part = (n + 0.5) / samples - 0.5
            # sub-rows as well: the far floor is squeezed into very few rows
            row = (((n * 2 + 1) % samples + 0.5) / samples - 0.5) * self._row
            img = self._ground(
                x - math.sin(heading) * motion[0] * part,
                z + math.cos(heading) * motion[0] * part,
                heading + motion[1] * part,
                right, cp * (y + row) - sp, sp * (y + row) + cp,
            )
            total = img.astype(np.uint16) if total is None else cv2.add(total, img, dtype=cv2.CV_16U)
        ground = cv2.convertScaleAbs(total, alpha=1.0 / samples)
        mask = on_floor[first:].astype(np.uint8)
        cv2.copyTo(ground, mask, out[first:])
        img = out.astype(np.float32)
        # lamp light lands on whatever is in front: strong on paper, weak on dark spots
        lit = cv2.multiply(img, self._gain)
        if lamp > 0.0:
            lit = lit + self._lamp * (lamp * lit[..., 1:2] / 150.0)
        return lit

    def _walls(self, x, z, h, right, down, ahead):
        """The room, which pixels show floor instead, and the first row with floor in it."""
        c, s = math.cos(h), math.sin(h)
        dx, dz = c * right - s * ahead, s * right + c * ahead
        t_wall = wall_distance(x, z, dx, dz, self.place).astype(np.float32)
        on_floor = down * t_wall > 1.0
        mid_x, mid_z = self.place.room_centre
        hx, hz = (x + dx * t_wall - mid_x).astype(np.float32), (z + dz * t_wall - mid_z).astype(np.float32)
        reach, az = cv2.cartToPolar(hz, -hx)  # 0 straight ahead, growing to the left
        rows, cols = self._room_shape
        mu = (np.mod(az / (2 * math.pi) + 0.5, 1.0) * cols - 0.5 + 8).astype(np.float32)
        mv = ((ROOM_T1 + down * t_wall / reach) / (ROOM_T1 - ROOM_T0) * rows - 0.5).astype(np.float32)
        out = cv2.remap(self._room, mu, mv, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        return out, on_floor, int(np.argmax(on_floor.any(axis=1)))

    def _ground(self, x, z, h, right, down, ahead) -> np.ndarray:
        c, s = math.cos(h), math.sin(h)
        t = 1.0 / np.maximum(down, 1e-2)
        p = self.place
        wx = _fold(x + (c * right - s * ahead) * t, p.x0, p.x1, 5.0)
        wz = _fold(z + (s * right + c * ahead) * t, p.z0, p.z1, 4.0)
        fx = ((wx - p.x0) * p.floor_px).astype(np.float32)
        fy = ((p.z1 - wz) * p.floor_px).astype(np.float32)
        # texture level by the width of a pixel on the floor
        level = np.digitize(t[:, t.shape[1] // 2] * p.floor_px * self._row, (1.6, 3.6))
        ground = np.empty((*t.shape, 3), np.uint8)
        for n in range(3):
            rows = np.flatnonzero(level == n)
            if len(rows):
                a, e, k = rows[0], rows[-1] + 1, 0.5**n
                ground[a:e] = cv2.remap(self._floor[n], fx[a:e] * k - 0.5, fy[a:e] * k - 0.5,
                                        cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        return ground
