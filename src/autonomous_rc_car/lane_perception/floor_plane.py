"""Floor geometry of the real car camera and visual odometry on that floor.

Floor coordinates are in units of camera height: x to the right, z forward, origin on the
floor below the camera.
"""

from __future__ import annotations

import math

import cv2
import numpy as np

W, H = 320, 180  # the picture size the camera model is written for
# Fitted on recordings from the car, using the 90 degree corner of a mat.
FOCAL, CENTRE_U, K1 = 168.5, 162.0, -0.12
# Share of the picture height where the horizon lies, set by the tilt of the camera.  Linking
# dashes needs no exact value: it works from 0.468 to 0.555.
HORIZON = 0.51


class Floor:
    """The floor as one camera sees it."""

    def __init__(self, horizon: float = HORIZON * H) -> None:
        self.horizon = horizon  # image row in the W x H picture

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


class FloorOdometry:
    """Camera motion between frames from the texture of the floor."""

    _SCALE = 2  # works at 640 x 360

    def __init__(self, floor: Floor) -> None:
        self.floor = floor
        self._prev: np.ndarray | None = None
        height = H * self._SCALE
        # corners are looked for on the near floor; a few more rows keep its rim free of border effects
        self._top = int(0.65 * height) - 8
        self._mask = np.zeros((height - self._top, W * self._SCALE), np.uint8)
        self._mask[8 : int(0.98 * height) - self._top] = 255

    def update(self, image: np.ndarray) -> tuple[float, float, float] | None:
        """Return (right, forward, left turn) since the last frame, or None if unknown."""
        size = (W * self._SCALE, H * self._SCALE)
        small = image if image.shape[1::-1] == size else cv2.resize(image, size, interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        prev, self._prev = self._prev, gray
        if prev is None:
            return None
        start = cv2.goodFeaturesToTrack(prev[self._top :], 150, 0.01, 8, mask=self._mask)
        if start is None or len(start) < 12:
            return None
        start[:, :, 1] += self._top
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
