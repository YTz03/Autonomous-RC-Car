"""The real tracks in their room, seen through the car's own camera.

A track is a folder under ``assets``: a top view of the floor, the walls and furniture as
upright textured rectangles, what the camera does to brightness and colour, and the three
lines of the road.  Floor map and camera were fitted together on recordings of 2026-12-23.
Lengths are in centimetres: x and z on the floor as in the photo of the track (z up the
photo), heading in radians to the left of z.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

ASSET_DIR = Path(__file__).resolve().parent / "assets"

# The two cars carry differently mounted cameras.  Lens numbers are in pixels of a 320 x 180 image.
@dataclass(frozen=True)
class Camera:
    focal: float
    centre_u: float
    centre_v: float
    k1: float
    k2: float
    pitch: float  # radians
    roll: float
    height: float  # cm above the floor


CAMERAS = {
    "regular": Camera(159.1, 162.0, 90.0, -0.139, 0.0022, math.radians(-0.8), math.radians(-1.8), 3.68),
    "jonathan": Camera(142.2, 158.4, 90.0, -0.135, 0.0022, math.radians(2.79), math.radians(-0.75), 3.22),
}
SHARPEN = 0.6

_FAR = 1e7


@dataclass(frozen=True)
class Surface:
    """An upright rectangle standing on the floor."""

    ends: tuple[float, float, float, float]  # x1, z1, x2, z2
    height: float
    solid: bool  # a car cannot drive through it
    image: np.ndarray


def _read(path: Path) -> np.ndarray:
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if img is None:
        raise FileNotFoundError(f"Missing simulator asset: {path}")
    return img


class RoomScene:
    """Renders what the car's camera sees from a pose on the floor."""

    def __init__(self, track: str, width: int, height: int, camera: str = "regular") -> None:
        self.camera = CAMERAS[camera]
        folder = ASSET_DIR / track
        meta = json.loads((folder / "scene.json").read_text(encoding="utf-8"))
        self.width, self.height = int(width), int(height)
        floor = meta["floor"]
        self.x0, self.x1, self.z0, self.z1 = floor["extent_cm"]
        self.floor_px = float(floor["px_per_cm"])
        self._floor = [_read(folder / floor["image"])]
        for _ in range(3):
            self._floor.append(cv2.pyrDown(self._floor[-1]))
        self.surfaces = [
            Surface(tuple(s["ends"]), float(s["height"]), bool(s["solid"]), _read(folder / s["image"]))
            for s in meta["surfaces"]
        ]
        self.gain = self._gain_map(np.asarray(meta["gain"], np.float32))
        # sight lines at full size for the floor, at half size for the room
        self._full = self._sight(self.width, self.height)
        self._half = self._sight(self.width // 2, self.height // 2)
        self._row = 320.0 / (self.width * self.camera.focal)  # one pixel row, as a sight line slope

    # -- camera -----------------------------------------------------------------------------

    def _sight(self, w: int, h: int) -> tuple[np.ndarray, np.ndarray]:
        """(right, below) slope of every pixel with lens distortion and roll undone."""
        cam = self.camera
        u = ((np.arange(w) + 0.5) * 320.0 / w - 0.5 - cam.centre_u) / cam.focal
        v = ((np.arange(h) + 0.5) * 180.0 / h - 0.5 - cam.centre_v) / cam.focal
        ud, vd = np.meshgrid(u, v)
        # radial distortion inverted by table; past the edge of the fit the curve is kept rising,
        # or the corners of the picture would have no sight line at all
        r = np.linspace(0.0, 3.0, 3001)
        r2 = (r * (cam.focal / 160.0)) ** 2
        slope = 1.0 + 3.0 * cam.k1 * r2 + 5.0 * cam.k2 * r2 * r2
        seen = np.concatenate([[0.0], np.cumsum(np.maximum(slope, 0.4)[1:] * np.diff(r))])
        radius = np.hypot(ud, vd)
        scale = np.interp(radius, seen, r) / np.maximum(radius, 1e-9)
        return (ud * scale).astype(np.float32), (vd * scale).astype(np.float32)

    def _gain_map(self, coeffs: np.ndarray) -> np.ndarray:
        """Brightness over the picture for each colour: a smooth function of the image position."""
        u = (np.arange(self.width, dtype=np.float32) + 0.5) / self.width * 2.0 - 1.0
        v = ((np.arange(self.height, dtype=np.float32) + 0.5) / self.height * 2.0 - 1.0) * 0.5625
        u, v = np.meshgrid(u, v)
        r2 = u * u + v * v
        terms = np.stack([np.ones_like(u), r2, r2 * r2, u, v], axis=-1)
        return np.clip(terms @ coeffs.T, 0.35, 1.6).astype(np.float32)

    # -- picture ----------------------------------------------------------------------------

    def render(
        self,
        x: float,
        z: float,
        heading: float,
        pitch: float = 0.0,
        roll: float = 0.0,
        motion: tuple[float, float] = (0.0, 0.0),
        samples: int = 3,
    ) -> np.ndarray:
        """Camera picture as float BGR; ``motion`` is (cm, left turn) while the shutter is open."""
        theta = self.camera.pitch + pitch
        cp, sp = math.cos(theta), math.sin(theta)
        cr, sr = math.cos(self.camera.roll + roll), math.sin(self.camera.roll + roll)

        def rays(sight):
            a, b = sight
            right, y = cr * a + sr * b, cr * b - sr * a
            return right, cp * y - sp, sp * y + cp

        # the room, at half size
        right, down, ahead = rays(self._half)
        room, reach = self._walls(x, z, heading, right, down, ahead)
        smear = int(abs(motion[1]) * self.camera.focal * self.width / 640.0)
        if smear > 1:
            room = cv2.blur(room, (smear, 1))
        size = (self.width, self.height)
        room = cv2.resize(room, size, interpolation=cv2.INTER_LINEAR)
        reach = cv2.resize(reach, size, interpolation=cv2.INTER_LINEAR)

        # the floor wherever it is nearer than the room
        right, down, ahead = rays(self._full)
        on_floor = down * reach > self.camera.height
        rows = on_floor.any(axis=1)
        if rows.any():
            first = int(np.argmax(rows))
            a, b = self._full
            a, b = a[first:], b[first:]
            total = None
            for n in range(samples):
                part = (n + 0.5) / samples - 0.5
                # sub-rows as well: the far floor is squeezed into very few rows
                sub = (((n * 2 + 1) % samples + 0.5) / samples - 0.5) * self._row
                y = cr * b - sr * a + sub
                img = self._ground(
                    x - math.sin(heading) * motion[0] * part,
                    z + math.cos(heading) * motion[0] * part,
                    heading + motion[1] * part,
                    cr * a + sr * b, cp * y - sp, sp * y + cp,
                )
                total = img.astype(np.uint16) if total is None else cv2.add(total, img, dtype=cv2.CV_16U)
            ground = cv2.convertScaleAbs(total, alpha=1.0 / samples)
            cv2.copyTo(ground, on_floor[first:].astype(np.uint8), room[first:])
        img = room.astype(np.float32) * self.gain
        # the camera sharpens its picture, which leaves bright rims along the black lines
        soft = cv2.GaussianBlur(img, (0, 0), 1.3 * self.width / 640.0)
        return cv2.addWeighted(img, 1.0 + SHARPEN, soft, -SHARPEN, 0.0)

    def _walls(self, x, z, h, right, down, ahead):
        """What stands around the floor, and for each pixel how far along its ray that is."""
        c, s = math.cos(h), math.sin(h)
        dx, dz = c * right - s * ahead, s * right + c * ahead
        reach = np.full(right.shape, _FAR, np.float32)
        out = np.full((*right.shape, 3), 110, np.uint8)
        for surface in self.surfaces:
            x1, z1, x2, z2 = surface.ends
            ex, ez = x2 - x1, z2 - z1
            den = dx * ez - dz * ex
            den = np.where(np.abs(den) < 1e-6, 1e-6, den)
            t = ((x1 - x) * ez - (z1 - z) * ex) / den
            u = ((x1 - x) * dz - (z1 - z) * dx) / den
            height = self.camera.height - down * t
            hit = (t > 0) & (t < reach) & (u >= 0) & (u <= 1) & (height <= surface.height)
            columns = np.flatnonzero(hit.any(axis=0))
            if not len(columns):
                continue
            a, b = columns[0], columns[-1] + 1
            rows, cols = surface.image.shape[:2]
            picture = cv2.remap(
                surface.image,
                (u[:, a:b] * cols - 0.5).astype(np.float32),
                ((1.0 - np.maximum(height[:, a:b], 0.0) / surface.height) * rows - 0.5).astype(np.float32),
                cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE,
            )
            part = hit[:, a:b]
            out[:, a:b][part] = picture[part]
            reach[:, a:b][part] = t[:, a:b][part]
        return out, reach

    def _ground(self, x, z, h, right, down, ahead) -> np.ndarray:
        c, s = math.cos(h), math.sin(h)
        t = self.camera.height / np.maximum(down, 2e-3)
        fx = ((x + (c * right - s * ahead) * t - self.x0) * self.floor_px).astype(np.float32)
        fy = ((self.z1 - (z + (s * right + c * ahead) * t)) * self.floor_px).astype(np.float32)
        # texture level by the width of a pixel on the floor
        level = np.digitize(t[:, t.shape[1] // 2] * self.floor_px * self._row, (1.6, 3.6, 7.5))
        ground = np.empty((*t.shape, 3), np.uint8)
        for n in range(len(self._floor)):
            rows = np.flatnonzero(level == n)
            if len(rows):
                a, e, k = rows[0], rows[-1] + 1, 0.5**n
                ground[a:e] = cv2.remap(self._floor[n], fx[a:e] * k - 0.5, fy[a:e] * k - 0.5,
                                        cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        return ground
