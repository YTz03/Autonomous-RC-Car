"""Real-time color-agnostic lane perception and overlay rendering."""

from autonomous_rc_car.core_pipeline.config import SimConfig
from autonomous_rc_car.lane_perception.detector import LaneDetector
from autonomous_rc_car.lane_perception.floor_plane import GENERATED
from autonomous_rc_car.lane_perception.road_detector import RoadDetector
from autonomous_rc_car.lane_perception.overlay import LaneOverlayRenderer

__all__ = ["LaneDetector", "LaneOverlayRenderer", "RoadDetector", "detector_for"]


def detector_for(source: str, cfg=None, sim=None):
    """The floor-plane road tracker, for the real car, video and simulator alike.

    ``sim`` holds the simulator's settings.  With another camera, road or colours than usual the
    tracker would not know its picture, so then LaneDetector is used.
    """
    if source != "sim":
        return RoadDetector(cfg)
    usual = SimConfig()
    settings = ("style", "custom_mat_path", "lane_width_m", "cam_height_m", "cam_pitch_deg", "cam_hfov_deg")
    if any(getattr(sim or usual, name) != getattr(usual, name) for name in settings):
        return LaneDetector(cfg)
    return RoadDetector(cfg, floors=(GENERATED,))
