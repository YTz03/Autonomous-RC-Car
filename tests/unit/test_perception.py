"""Unit tests for color-agnostic LaneDetector across polarities, curves, and modes."""

from __future__ import annotations

import cv2
import numpy as np

from autonomous_rc_car.core_pipeline.config import PerceptionConfig
from autonomous_rc_car.core_pipeline.contracts import Frame
from autonomous_rc_car.lane_perception.detector import LaneDetector


def _make_synthetic_fpv(
    *,
    width: int = 640,
    height: int = 360,
    bg_bgr: tuple[int, int, int] = (225, 225, 225),
    line_bgr: tuple[int, int, int] = (20, 20, 20),
    offset_m: float = 0.0,
    curve_k: float = 0.0,
    lane_width_m: float = 0.30,
    mask_left: bool = False,
    mask_right: bool = False,
    add_clutter: bool = False,
    add_neighbor_loop: bool = False,
) -> np.ndarray:
    """Render a synthetic FPV road frame by warping a metric BEV road into camera view."""
    bev_w, bev_h = 240, 240
    px_per_m = 144.0 / lane_width_m
    bev = np.full((bev_h, bev_w, 3), bg_bgr, dtype=np.uint8)

    ys = np.arange(bev_h, dtype=np.float32)
    x_fwd = (bev_h - 1.0 - ys) / px_per_m
    y_center = offset_m + curve_k * (x_fwd**2)
    cx = 0.5 * bev_w - y_center * px_per_m
    half_w = 0.5 * lane_width_m * px_per_m

    for row in range(bev_h):
        c = int(round(cx[row]))
        lx = int(round(cx[row] - half_w))
        rx = int(round(cx[row] + half_w))
        if not mask_left and 4 <= lx < bev_w - 4:
            bev[row, lx - 3 : lx + 4] = line_bgr
        if not mask_right and 4 <= rx < bev_w - 4:
            bev[row, rx - 3 : rx + 4] = line_bgr
        if (row // 18) % 2 == 0 and 4 <= c < bev_w - 4:
            bev[row, c - 2 : c + 3] = line_bgr
        if add_neighbor_loop:
            nx = int(round(lx - 38))
            if 4 <= nx < bev_w - 4:
                bev[row, nx - 3 : nx + 4] = line_bgr

    roi_top = 0.55 * height
    y_bot = height - 1.0
    top_half = 0.5 * 0.45 * width
    bot_half = 0.5 * 1.0 * width
    cam_cx = 0.5 * width

    src_bev = np.array(
        [[48, bev_h - 1], [192, bev_h - 1], [192, 0], [48, 0]],
        dtype=np.float32,
    )
    dst_cam = np.array(
        [
            [cam_cx - bot_half, y_bot],
            [cam_cx + bot_half, y_bot],
            [cam_cx + top_half, roi_top],
            [cam_cx - top_half, roi_top],
        ],
        dtype=np.float32,
    )
    H_inv = cv2.getPerspectiveTransform(src_bev, dst_cam)
    img = cv2.warpPerspective(
        bev,
        H_inv,
        (width, height),
        flags=cv2.INTER_LINEAR,
        borderValue=bg_bgr,
    )

    # Upper room background
    img[: int(roi_top), :] = (160, 160, 160)
    if add_clutter:
        cv2.rectangle(img, (20, 20), (140, int(roi_top) - 10), (255, 255, 255), -1)
        cv2.rectangle(img, (width - 140, 20), (width - 20, int(roi_top) - 10), (20, 20, 20), -1)
    return img


def test_centered_straight_and_sign_conventions_across_colors() -> None:
    color_schemes = [
        ((225, 225, 225), (20, 20, 20)),     # dark on light (4.mp4 / 8.mp4 style)
        ((45, 45, 55), (235, 235, 235)),     # light on dark (PDF mat style)
        ((60, 120, 60), (0, 140, 255)),      # orange lines on green mat (arbitrary color)
    ]
    for bg, fg in color_schemes:
        det = LaneDetector()
        img = _make_synthetic_fpv(bg_bgr=bg, line_bgr=fg, offset_m=0.0, curve_k=0.0)
        res = det.process(Frame(image=img, frame_index=0, timestamp_s=0.0))
        assert res.valid is True
        assert res.confidence >= 0.7
        assert abs(res.offset_m) <= 0.03  # <= 10% of 0.30m lane width
        assert abs(res.heading_rad) <= 0.12
        assert res.center_line_px is not None and len(res.center_line_px) >= 10

    # Left offset (+), Right offset (-)
    det_l = LaneDetector()
    res_l = det_l.process(Frame(image=_make_synthetic_fpv(offset_m=0.05), frame_index=0, timestamp_s=0.0))
    assert res_l.valid and res_l.offset_m > 0.01

    det_r = LaneDetector()
    res_r = det_r.process(Frame(image=_make_synthetic_fpv(offset_m=-0.05), frame_index=0, timestamp_s=0.0))
    assert res_r.valid and res_r.offset_m < -0.01

    # Left curve (+), Right curve (-)
    det_cl = LaneDetector()
    res_cl = det_cl.process(Frame(image=_make_synthetic_fpv(curve_k=0.6), frame_index=0, timestamp_s=0.0))
    assert res_cl.valid and res_cl.curvature > 0.1

    det_cr = LaneDetector()
    res_cr = det_cr.process(Frame(image=_make_synthetic_fpv(curve_k=-0.6), frame_index=0, timestamp_s=0.0))
    assert res_cr.valid and res_cr.curvature < -0.1


def test_single_boundary_clutter_smoothing_and_hold_loss() -> None:
    det = LaneDetector(PerceptionConfig(hold_frames=3, smoothing_alpha=0.5))

    # Single boundary fallback (left masked)
    img_single = _make_synthetic_fpv(mask_left=True, add_clutter=True, offset_m=0.0)
    res_single = det.process(Frame(image=img_single, frame_index=0, timestamp_s=0.0))
    assert res_single.valid is True
    assert abs(res_single.offset_m) <= 0.045  # <= 15% of 0.30m lane width

    # Hold and transition to LOST on consecutive blank frames
    blank = np.zeros((360, 640, 3), dtype=np.uint8)
    confs = []
    for k in range(1, 4):
        held = det.process(Frame(image=blank, frame_index=k, timestamp_s=k * 0.04))
        assert held.valid is True
        confs.append(held.confidence)
    assert confs[0] > confs[1] > confs[2]

    lost = det.process(Frame(image=blank, frame_index=4, timestamp_s=0.16))
    assert lost.valid is False
    assert lost.confidence == 0.0
    assert lost.center_line_px is None

    det.reset()
    lost_immediately = det.process(Frame(image=blank, frame_index=0, timestamp_s=0.0))
    assert lost_immediately.valid is False


def test_lane_modes_explicit_polarity_and_resolutions() -> None:
    img = _make_synthetic_fpv(width=848, height=478, bg_bgr=(225, 225, 225), line_bgr=(20, 20, 20))
    frame = Frame(image=img, frame_index=0, timestamp_s=0.0)

    res_road = LaneDetector(PerceptionConfig(lane_mode="road", track_polarity="dark_on_light")).process(frame)
    res_right = LaneDetector(PerceptionConfig(lane_mode="right_lane", track_polarity="dark_on_light")).process(frame)
    res_left = LaneDetector(PerceptionConfig(lane_mode="left_lane", track_polarity="dark_on_light")).process(frame)

    assert res_road.valid and res_right.valid and res_left.valid
    assert res_left.offset_m > res_road.offset_m > res_right.offset_m
    assert res_road.debug_info is not None
    assert res_road.debug_info["polarity_used"] == "dark_on_light"

    # Different resolution (640x480) maps center_line_px back within original bounds
    img_640 = _make_synthetic_fpv(width=640, height=480)
    res_640 = LaneDetector().process(Frame(image=img_640, frame_index=0, timestamp_s=0.0))
    assert res_640.valid
    assert res_640.center_line_px is not None
    assert (res_640.center_line_px[:, 0] >= 0).all()
    assert (res_640.center_line_px[:, 0] <= 640).all()


def test_off_center_steep_curve_and_neighbor_loop_rejection() -> None:
    # Combined off-center + tight curve (full road and single-boundary) preserves genuine curvature
    for mask_l in (False, True):
        det = LaneDetector()
        img_curve = _make_synthetic_fpv(offset_m=0.08, curve_k=0.7, mask_left=mask_l)
        res = det.process(Frame(image=img_curve, frame_index=0, timestamp_s=0.0))
        assert res.valid is True
        assert abs(res.offset_m - 0.08) <= 0.045
        assert res.curvature >= 0.25

    # Neighboring parallel track loop on the same mat must not pull the ego center line
    det_loop = LaneDetector()
    img_loop = _make_synthetic_fpv(offset_m=0.0, curve_k=0.0, add_neighbor_loop=True)
    res_loop = det_loop.process(Frame(image=img_loop, frame_index=0, timestamp_s=0.0))
    assert res_loop.valid is True
    assert abs(res_loop.offset_m) <= 0.03


def test_sharp_90_corner_clutter_occlusion_and_single_decay() -> None:
    # 1. Narrow printed mat (~68 px BEV road width) with 3 lines locks onto triplet
    bev_w, bev_h = 240, 240
    bev_narrow = np.full((bev_h, bev_w, 3), (225, 225, 225), dtype=np.uint8)
    for row in range(bev_h):
        bev_narrow[row, 86 - 2 : 86 + 3] = (20, 20, 20)
        bev_narrow[row, 154 - 2 : 154 + 3] = (20, 20, 20)
        if (row // 14) % 2 == 0:
            bev_narrow[row, 120 - 2 : 120 + 3] = (20, 20, 20)
    det_narrow = LaneDetector()
    src_bev = np.array([[48, bev_h - 1], [192, bev_h - 1], [192, 0], [48, 0]], dtype=np.float32)
    dst_cam = np.array(
        [
            [0.0, 359.0],
            [640.0, 359.0],
            [320.0 + 0.13 * 640.0, 0.58 * 360.0],
            [320.0 - 0.13 * 640.0, 0.58 * 360.0],
        ],
        dtype=np.float32,
    )
    H_inv = cv2.getPerspectiveTransform(src_bev, dst_cam)
    img_narrow = cv2.warpPerspective(bev_narrow, H_inv, (640, 360), borderValue=(225, 225, 225))
    img_narrow[: int(0.58 * 360), :] = (160, 160, 160)
    res_narrow = det_narrow.process(Frame(image=img_narrow, frame_index=0, timestamp_s=0.0))
    assert res_narrow.valid is True
    assert res_narrow.debug_info is not None
    assert res_narrow.debug_info["match_kind"] == "triplet"
    assert abs(res_narrow.offset_m) <= 0.03

    # 2. Continuous center line still locks onto triplet
    bev_solid_mid = bev_narrow.copy()
    bev_solid_mid[:, 120 - 2 : 120 + 3] = (20, 20, 20)
    img_solid_mid = cv2.warpPerspective(bev_solid_mid, H_inv, (640, 360), borderValue=(225, 225, 225))
    img_solid_mid[: int(0.58 * 360), :] = (160, 160, 160)
    res_solid_mid = LaneDetector().process(Frame(image=img_solid_mid, frame_index=0, timestamp_s=0.0))
    assert res_solid_mid.valid is True
    assert res_solid_mid.debug_info is not None
    assert res_solid_mid.debug_info["match_kind"] == "triplet"

    # 3. Dark lens-occlusion frames preserve dark_on_light polarity
    black = np.zeros((360, 640, 3), dtype=np.uint8)
    for k in range(1, 6):
        occ = det_narrow.process(Frame(image=black, frame_index=k, timestamp_s=k * 0.04))
        assert occ.debug_info is not None
        assert occ.debug_info["polarity_used"] == "dark_on_light"

    # 4. Mid-exposure (med_L ~ 105) resolves dark_on_light + triplet
    img_dim = _make_synthetic_fpv(bg_bgr=(105, 105, 105), line_bgr=(20, 20, 20))
    res_dim = LaneDetector().process(Frame(image=img_dim, frame_index=0, timestamp_s=0.0))
    assert res_dim.valid is True
    assert res_dim.debug_info is not None
    assert res_dim.debug_info["polarity_used"] == "dark_on_light"
    assert res_dim.debug_info["match_kind"] == "triplet"

    # 5. Thin 1-px horizontal 90-deg corner stripe is preserved by _segment_markings
    img_horiz = np.full((180, 320, 3), (180, 180, 180), dtype=np.uint8)
    cv2.line(img_horiz, (60, 145), (260, 145), (25, 25, 25), 2)
    det_h = LaneDetector()
    mask_h, pol_h = det_h._segment_markings(img_horiz)
    assert pol_h == "dark_on_light"
    assert int((mask_h[140:150, 80:240] > 0).sum()) > 100

    # 6. Sharp 90-deg left corner in BEV produces positive curvature & reduced visible_fwd_ratio
    bev_corner = np.full((bev_h, bev_w, 3), (225, 225, 225), dtype=np.uint8)
    # Left border bends left at y=145, center bends left at y=125, right border bends left at y=105
    cv2.line(bev_corner, (86, 239), (86, 145), (20, 20, 20), 4)
    cv2.line(bev_corner, (86, 145), (4, 145), (20, 20, 20), 4)
    cv2.line(bev_corner, (120, 239), (120, 125), (20, 20, 20), 4)
    cv2.line(bev_corner, (120, 125), (4, 125), (20, 20, 20), 4)
    cv2.line(bev_corner, (154, 239), (154, 105), (20, 20, 20), 4)
    cv2.line(bev_corner, (154, 105), (4, 105), (20, 20, 20), 4)
    img_corner = cv2.warpPerspective(bev_corner, H_inv, (640, 360), borderValue=(225, 225, 225))
    img_corner[: int(0.58 * 360), :] = (160, 160, 160)
    res_corner = LaneDetector().process(Frame(image=img_corner, frame_index=0, timestamp_s=0.0))
    assert res_corner.valid is True
    assert res_corner.curvature > 0.5
    assert res_corner.debug_info is not None
    assert res_corner.debug_info["visible_fwd_ratio"] < 0.62

    # 7. Single-line HOLDING decay (0.82) stays >= 0.30 for 3 held frames and drops < 0.30 on frame 4
    det_hold = LaneDetector()
    img_single = np.full((360, 640, 3), (225, 225, 225), dtype=np.uint8)
    cv2.line(img_single, (320, 210), (320, 359), (20, 20, 20), 6)
    res_single = det_hold.process(Frame(image=img_single, frame_index=0, timestamp_s=0.0))
    assert res_single.valid and res_single.confidence <= 0.58
    blank = np.full((360, 640, 3), (225, 225, 225), dtype=np.uint8)
    held_confs = [
        det_hold.process(Frame(image=blank, frame_index=k, timestamp_s=k * 0.04)).confidence
        for k in range(1, 5)
    ]
    assert all(c >= 0.30 for c in held_confs[:3])
    assert held_confs[3] < 0.30

    # 8. Persistent single-line clutter (>12 frames) decays below 0.30, and resets on triplet
    det_clutter = LaneDetector()
    img_triplet = _make_synthetic_fpv(offset_m=0.0, curve_k=0.0)
    assert det_clutter.process(Frame(image=img_triplet, frame_index=0, timestamp_s=0.0)).valid
    single_confs = [
        det_clutter.process(Frame(image=img_single, frame_index=k, timestamp_s=k * 0.04)).confidence
        for k in range(1, 23)
    ]
    assert single_confs[0] >= 0.30
    assert single_confs[-1] < 0.30
    recovered = det_clutter.process(Frame(image=img_triplet, frame_index=23, timestamp_s=23 * 0.04))
    assert recovered.valid and recovered.confidence >= 0.70
