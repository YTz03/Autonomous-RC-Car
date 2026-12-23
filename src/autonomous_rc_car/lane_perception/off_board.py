"""Notices that the road being read is no longer on a board, over time and never from one picture.

A picture speaks against the board when the floor between the road's edges, near the car, is
both darker than the room above the horizon and grainy, like floor tiles; or, on a coloured
board, when its colour is gone.  The colour is learned while the road is read.
"""

from __future__ import annotations

from collections import deque

import cv2
import numpy as np

from autonomous_rc_car.lane_perception import floor_plane as fp

ON, DOUBT, GONE = "on", "doubt", "gone"
_DOUBT_S, _GONE_S = 1.0, 1.5  # the picture has to speak against the board for this long
_SHARE, _BACK = 0.8, 0.5  # share of bad pictures that starts a warning, and below which it ends
_COLOURED, _COLOUR_LEFT = 15.0, 0.4  # a coloured board, and the share of its colour that is still board
_ROUGH = 4.0
_SAMPLES = 40  # fewer floor points than this say nothing


def surface(image_bgr: np.ndarray, floor: fp.Floor, path: np.ndarray | None) -> tuple[float, float, float, float] | None:
    """(brightness, colour, graininess, brightness of the room) of the floor along ``path`` near the car."""
    small = cv2.resize(image_bgr, (fp.W, fp.H), interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(small, cv2.COLOR_BGR2LAB)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    z = np.repeat(np.linspace(1.7, 4.0, 24), 17)
    centre = 0.0
    if path is not None:
        order = np.argsort(path[:, 1])
        centre = np.interp(z, path[order, 1], path[order, 0])
    x = centre + np.tile(np.linspace(-0.35, 0.35, 17), 24) * floor.road_w
    u, v = floor.to_pixels(x, z)
    u, v = np.round(u).astype(int), np.round(v).astype(int)
    inside = (u >= 0) & (u < fp.W) & (v >= 0) & (v < fp.H)
    u, v = u[inside], v[inside]
    ellipse = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    lines = cv2.dilate((cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, ellipse) > 25).astype(np.uint8), np.ones((3, 3)))
    bare = lines[v, u] == 0  # the painted lines say nothing about the surface
    u, v = u[bare], v[bare]
    if len(u) < _SAMPLES:
        return None
    rough = np.abs(gray.astype(np.float32) - cv2.GaussianBlur(gray, (0, 0), 1.5).astype(np.float32))
    room = np.percentile(lab[: int(floor.horizon) - 4, :, 0], 75)
    return (
        float(np.median(lab[v, u, 0])),
        float(np.median(lab[v, u, 1])) - 128.0,
        float(np.percentile(rough[v, u], 90)),
        float(room),
    )


class BoardWatch:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.state = ON
        self._colour: float | None = None  # of the board, learned
        self._history: deque[tuple[float, bool]] = deque()
        self._since: float | None = None

    def _against(self, seen: tuple[float, float, float, float] | None) -> bool:
        if seen is None:
            return False
        brightness, colour, rough, room = seen
        if self._colour is not None and self._colour > _COLOURED:
            return colour < _COLOUR_LEFT * self._colour
        return brightness < room and rough >= _ROUGH

    def _share(self, now: float, span: float) -> float:
        """Share of bad pictures in the last ``span`` seconds; 0 until that much has been seen."""
        if self._since is None or now - self._since < span - 0.05:
            return 0.0
        recent = [bad for t, bad in self._history if now - t < span - 1e-6]
        return sum(recent) / len(recent) if recent else 0.0

    def update(self, image_bgr: np.ndarray, floor: fp.Floor, path: np.ndarray | None, now: float) -> str:
        seen = surface(image_bgr, floor, path)
        bad = self._against(seen)
        if seen is not None and path is not None and not bad and self.state == ON:
            self._colour = seen[1] if self._colour is None else self._colour + 0.05 * (seen[1] - self._colour)
        if self._since is None:
            self._since = now
        self._history.append((now, bad))
        while now - self._history[0][0] > _GONE_S:
            self._history.popleft()
        if self._share(now, _GONE_S) >= _SHARE:
            self.state = GONE
        elif self.state == ON and self._share(now, _DOUBT_S) >= _SHARE:
            self.state = DOUBT
        elif self.state != ON and self._share(now, _DOUBT_S) < _BACK:
            self.state = ON
        return self.state
