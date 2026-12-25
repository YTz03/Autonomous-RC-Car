"""Overlay renderer drawing the yellow lane center line, red track lines, Gate 2a controls, and optional diagnostics.

The center line is solid while its dashes are in view and dashed while it is remembered.
"""

from __future__ import annotations

import cv2
import numpy as np

from autonomous_rc_car.core_pipeline.contracts import DrivingCommand, Frame, LanePerceptionResult

_YELLOW_BGR = (0, 255, 255)
_RED_BGR = (0, 0, 255)
_WHITE_BGR = (255, 255, 255)
_STOP_RED_BGR = (80, 80, 255)
_SOURCE_LABELS = {"sim": "SIMULATOR", "car": "REAL CAR", "video": "RECORDING"}
_REMEMBERED = ("EDGES", "MEMORY")  # detector states in which the dashes are not in view
_DASH_PER_WIDTH = 1.0 / 25.0  # length of a drawn dash and of its gap, as a share of the picture width


def _dashed(points: np.ndarray, length: float) -> list[np.ndarray]:
    """The pieces of a polyline that are drawn when it is dashed."""
    along = np.r_[0.0, np.cumsum(np.hypot(*np.diff(points, axis=0).T))]
    pieces = []
    for start in np.arange(0.0, along[-1], 2.0 * length):
        end = min(start + length, along[-1])
        at = np.r_[start, along[(along > start) & (along < end)], end]
        piece = np.column_stack([np.interp(at, along, points[:, i]) for i in (0, 1)])
        pieces.append(np.round(piece).astype(np.int32))
    return pieces


class LaneOverlayRenderer:
    """OverlayStage rendering the yellow center line, red track lines, Gate 2a Wheel/Speed box, and optional diagnostics."""

    def __init__(self, debug_overlay: bool = False, show_controls: bool = True, source: str | None = None) -> None:
        self.source_label = _SOURCE_LABELS.get(source or "")
        self.debug_overlay = bool(debug_overlay)
        self.show_controls = bool(show_controls)

    def render(
        self,
        frame: Frame,
        perception: LanePerceptionResult,
        cmd: DrivingCommand,
    ) -> np.ndarray:
        """Render overlay onto a copy of frame.image without mutating input."""
        vis = frame.image.copy()
        orig_h, orig_w = vis.shape[:2]
        thickness = max(3, int(round(orig_w / 200.0)))

        if perception.valid and perception.debug_info is not None:
            for key in ("left_line_px", "right_line_px"):
                pts = perception.debug_info.get(key)
                if pts is not None and len(pts) >= 2:
                    cv2.polylines(
                        vis,
                        [np.asarray(pts, dtype=np.int32)],
                        isClosed=False,
                        color=_RED_BGR,
                        thickness=thickness,
                        lineType=cv2.LINE_AA,
                    )

        if perception.valid and perception.center_line_px is not None:
            center_pts = np.asarray(perception.center_line_px, dtype=np.int32)
            if len(center_pts) >= 2:
                state = (perception.debug_info or {}).get("state")
                pieces = _dashed(center_pts, orig_w * _DASH_PER_WIDTH) if state in _REMEMBERED else [center_pts]
                cv2.polylines(
                    vis,
                    pieces,
                    isClosed=False,
                    color=_YELLOW_BGR,
                    thickness=thickness,
                    lineType=cv2.LINE_AA,
                )

        box_bottom = 10
        if self.show_controls:
            ctrl_scale = max(0.48, orig_w / 1150.0)
            ctrl_thick = 2 if orig_w >= 480 else 1
            wheel_txt = f"Wheel: {round(cmd.wheel):d}%"
            speed_txt = f"Speed: {round(cmd.speed):d}%"
            (w1, h1), _ = cv2.getTextSize(wheel_txt, cv2.FONT_HERSHEY_SIMPLEX, ctrl_scale, ctrl_thick)
            (w2, h2), _ = cv2.getTextSize(speed_txt, cv2.FONT_HERSHEY_SIMPLEX, ctrl_scale, ctrl_thick)
            pad_x, pad_y, gap_y = 10, 8, 8
            x0, y0 = 10, 10
            x1 = min(orig_w - 2, x0 + max(w1, w2) + 2 * pad_x)
            y1 = min(orig_h - 2, y0 + h1 + h2 + 2 * pad_y + gap_y)
            box_bottom = y1

            roi_bg = vis[y0:y1, x0:x1]
            if roi_bg.size > 0:
                dark = np.full_like(roi_bg, (18, 18, 18))
                cv2.addWeighted(dark, 0.55, roi_bg, 0.45, 0.0, dst=roi_bg)

            txt_color = _STOP_RED_BGR if cmd.state == "FAILSAFE_STOP" else _WHITE_BGR
            cv2.putText(
                vis,
                wheel_txt,
                (x0 + pad_x, y0 + pad_y + h1),
                cv2.FONT_HERSHEY_SIMPLEX,
                ctrl_scale,
                txt_color,
                ctrl_thick,
                cv2.LINE_AA,
            )
            cv2.putText(
                vis,
                speed_txt,
                (x0 + pad_x, y0 + pad_y + h1 + gap_y + h2),
                cv2.FONT_HERSHEY_SIMPLEX,
                ctrl_scale,
                txt_color,
                ctrl_thick,
                cv2.LINE_AA,
            )

        if self.debug_overlay:
            state = (
                perception.debug_info.get("state", "VALID" if perception.valid else "LOST")
                if perception.debug_info is not None
                else ("VALID" if perception.valid else "LOST")
            )
            hud = (
                f"[{cmd.state}] {state} | Conf:{perception.confidence:.2f} | "
                f"Off:{perception.offset_m:+.3f}m | Curv:{perception.curvature:+.2f}"
            )
            font_scale = max(0.45, orig_w / 1400.0)
            hud_y = min(orig_h - 10, box_bottom + 24) if self.show_controls else max(24, int(orig_h * 0.06))
            cv2.putText(
                vis,
                hud,
                (12, hud_y),
                cv2.FONT_HERSHEY_SIMPLEX,
                font_scale,
                _YELLOW_BGR if perception.valid else (0, 0, 255),
                2,
                cv2.LINE_AA,
            )

        if self.source_label:  # top right, clear of the controls box
            scale = max(0.45, orig_w / 1300.0)
            (w, h), _ = cv2.getTextSize(self.source_label, cv2.FONT_HERSHEY_SIMPLEX, scale, 2)
            x, y = orig_w - w - 16, 10 + h + 8
            cv2.rectangle(vis, (x - 6, 10), (x + w + 6, y + 8), (18, 18, 18), -1)
            cv2.putText(vis, self.source_label, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, _WHITE_BGR, 2, cv2.LINE_AA)

        return vis
