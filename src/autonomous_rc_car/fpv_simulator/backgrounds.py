"""Real-world backdrops for the FPV simulator, cut from the real car footage.

Two plates ship with the package under ``assets/``:

* ``classroom_backdrop.jpg`` - a frame from the real car camera showing the
  classroom wall, pillars, chairs, ceiling lights and a cardboard box. It is
  used for everything above the horizon in the rendered FPV view.
* ``wood_floor.jpg`` - a patch of the real dark wood floor around the mat. It is
  tiled across the floor canvas so the area outside the lane shows real
  texture, which is what lane perception has to ignore on the real car.

The mat itself stays a clean generated surface so its lane geometry is exact.
"""

from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

ASSET_DIR = Path(__file__).resolve().parent / "assets"
WALL_PLATE = "classroom_backdrop.jpg"
FLOOR_TILE = "wood_floor.jpg"


@lru_cache(maxsize=4)
def _load(name: str) -> np.ndarray:
    path = ASSET_DIR / name
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if img is None:
        raise FileNotFoundError(f"Missing simulator background asset: {path}")
    return img


def wall_backdrop(width: int, height: int) -> np.ndarray:
    """Return the classroom photo resized to the camera frame size (BGR uint8)."""
    plate = _load(WALL_PLATE)
    return cv2.resize(plate, (int(width), int(height)), interpolation=cv2.INTER_AREA)


def floor_texture(shape_hw: tuple[int, int], px_per_m: float, tile_m: float = 0.9) -> np.ndarray:
    """Return a floor canvas of ``shape_hw`` tiled with the real wood patch.

    The tile is mirrored in 2x2 blocks so neighbouring copies meet without a
    hard seam. ``tile_m`` sets how many metres of floor one patch covers.
    """
    h, w = int(shape_hw[0]), int(shape_hw[1])
    side = max(8, int(round(tile_m * px_per_m)))
    patch = cv2.resize(_load(FLOOR_TILE), (side, side), interpolation=cv2.INTER_AREA)
    top = np.concatenate([patch, patch[:, ::-1]], axis=1)
    bottom = np.concatenate([patch[::-1, :], patch[::-1, ::-1]], axis=1)
    block = np.concatenate([top, bottom], axis=0)
    reps_y = int(math.ceil(h / block.shape[0]))
    reps_x = int(math.ceil(w / block.shape[1]))
    tiled = np.tile(block, (reps_y, reps_x, 1))
    return np.ascontiguousarray(tiled[:h, :w])
