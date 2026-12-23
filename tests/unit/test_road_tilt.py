"""A car with its camera mounted at another tilt."""

from __future__ import annotations

import cv2
import numpy as np
import pytest

from autonomous_rc_car.core_pipeline.config import PerceptionConfig
from autonomous_rc_car.core_pipeline.contracts import Frame
from autonomous_rc_car.lane_perception import floor_plane as fp
from autonomous_rc_car.lane_perception.road_detector import RoadDetector


def _picture(floor: fp.Floor) -> np.ndarray:
    """A straight board road ahead of a camera that sees the floor as ``floor`` says."""
    img = np.full((fp.H * 4, fp.W * 4, 3), 200, np.uint8)
    for side, dashed in ((-0.5, False), (0.0, True), (0.5, False)):
        for near in np.arange(1.6, 9.0, 0.1):
            if dashed and near % 0.8 > 0.4:
                continue
            x = np.full(4, side * floor.road_w) + np.array([-0.06, 0.06, 0.06, -0.06])
            z = np.array([near, near, near + 0.11, near + 0.11])
            u, v = floor.to_pixels(x, z)
            cv2.fillPoly(img, [np.int32(np.column_stack([u, v]) * 4)], (30, 30, 30))
    return img


def _drive(det: RoadDetector, image: np.ndarray, frames: int = 30) -> list[bool]:
    return [det.process(Frame(image, i, i / 30)).valid for i in range(frames)]


@pytest.mark.parametrize("horizon", [0.468, 0.488, 0.524, 0.538, 0.555])
def test_board_road_is_found_at_other_camera_tilts(horizon: float) -> None:
    seen = fp.Floor(horizon * fp.H, fp.COURSE.road_w, 2.5, bends=True)
    det = RoadDetector()
    valid = _drive(det, _picture(seen))
    assert valid[-1]
    assert abs(det.floor.horizon / fp.H - horizon) <= 0.04


def test_setting_limits_the_search_to_the_usual_tilts() -> None:
    assert len(RoadDetector(PerceptionConfig(adapt_tilt=False))._floors) == len(fp.FLOORS)
    assert len(RoadDetector()._floors) == len(fp.FLOORS) + 2
    assert len(RoadDetector(floors=(fp.GENERATED,))._floors) == 1  # other roads are left alone
