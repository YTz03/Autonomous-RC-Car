"""Steadying of the reported road from one picture to the next."""

from __future__ import annotations

import numpy as np

from autonomous_rc_car.core_pipeline.contracts import Frame
from autonomous_rc_car.lane_perception import RoadDetector


def _straight_path(x: float) -> np.ndarray:
    z = np.arange(-1.0, 7.0, 0.125)
    return np.column_stack([np.full_like(z, x), z])


def test_a_weakly_supported_road_moves_only_part_of_the_way() -> None:
    det = RoadDetector()
    det._blend(_straight_path(0.0), 120.0)
    out = det._blend(_straight_path(0.2), 0.0)
    assert np.allclose(out[10:-10, 0], 0.08, atol=0.01)  # 40% of the new road, 60% of the last


def test_a_well_supported_road_is_taken_as_read() -> None:
    det = RoadDetector()
    det._blend(_straight_path(0.0), 120.0)
    assert np.allclose(det._blend(_straight_path(0.2), 160.0)[:, 0], 0.2)


def test_a_road_clearly_elsewhere_is_not_dragged_towards_the_old_one() -> None:
    det = RoadDetector()
    det._blend(_straight_path(0.0), 120.0)  # as when the car is picked up and put down
    assert np.allclose(det._blend(_straight_path(1.0), 0.0)[:, 0], 1.0)


def test_a_wrong_motion_estimate_wears_off_within_a_few_pictures() -> None:
    det = RoadDetector()
    det._blend(_straight_path(0.5), 120.0)
    for _ in range(6):
        out = det._blend(_straight_path(0.0), 0.0)
    assert np.abs(out[10:-10, 0]).max() < 0.03


def test_the_last_road_is_forgotten_once_the_road_is_lost() -> None:
    det = RoadDetector()
    det._shown = _straight_path(0.0)
    det.process(Frame(np.full((360, 640, 3), 180, np.uint8), 0, 0.0))
    assert det._shown is None
