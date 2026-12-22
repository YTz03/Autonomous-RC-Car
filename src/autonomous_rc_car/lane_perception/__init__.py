"""Real-time color-agnostic lane perception and overlay rendering."""

from autonomous_rc_car.lane_perception.detector import LaneDetector
from autonomous_rc_car.lane_perception.road_detector import RoadDetector
from autonomous_rc_car.lane_perception.overlay import LaneOverlayRenderer

__all__ = ["LaneDetector", "LaneOverlayRenderer", "RoadDetector", "detector_for"]


def detector_for(source: str, cfg=None):
    """The real car gets the floor-plane road tracker; simulator and video keep LaneDetector."""
    return RoadDetector(cfg) if source == "car" else LaneDetector(cfg)

