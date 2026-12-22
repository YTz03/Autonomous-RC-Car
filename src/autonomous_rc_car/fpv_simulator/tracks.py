"""Closed-loop track layouts, custom mat loader, and top-down canvas rendering."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from autonomous_rc_car.fpv_simulator.backgrounds import floor_texture

_N_CENTERLINE = 600
_PX_PER_M = 260.0


@dataclass(frozen=True)
class TrackLayout:
    """Closed-loop track geometry, top-down mat canvas, and pose projection."""

    name: str
    centerline_xy: np.ndarray
    arc_s: np.ndarray
    total_length_m: float
    lane_width_m: float
    map_canvas: np.ndarray
    px_per_m: float
    origin_xy_m: tuple[float, float]
    start_pose: tuple[float, float, float]
    floor_bgr: tuple[int, int, int] = (58, 54, 52)

    def world_to_px(self, xy: np.ndarray) -> np.ndarray:
        """Convert world (N, 2) meter coordinates to (N, 2) map canvas pixels."""
        ox, oy = self.origin_xy_m
        px = np.round((xy[:, 0] - ox) * self.px_per_m).astype(np.int32)
        py = np.round((oy - xy[:, 1]) * self.px_per_m).astype(np.int32)
        return np.column_stack([px, py])

    def project_pose(self, x: float, y: float) -> tuple[float, float, float]:
        """Return (s_arc_m, signed_offset_m, tangent_yaw_rad) for world (x, y).

        signed_offset_m follows 002/003 convention: + means lane center is left of car.
        """
        pts = self.centerline_xy
        diffs = pts - np.array([x, y], dtype=np.float64)
        d2 = np.einsum("ij,ij->i", diffs, diffs)
        idx = int(np.argmin(d2))
        n = len(pts)
        nxt = (idx + 1) % n
        seg = pts[nxt] - pts[idx]
        seg_len = float(np.hypot(seg[0], seg[1]))
        if seg_len < 1e-9:
            yaw = 0.0
            proj_t = 0.0
        else:
            yaw = math.atan2(float(seg[1]), float(seg[0]))
            proj_t = float(
                np.clip(
                    ((x - pts[idx, 0]) * seg[0] + (y - pts[idx, 1]) * seg[1]) / (seg_len**2),
                    0.0,
                    1.0,
                )
            )
        cx = float(pts[idx, 0] + proj_t * seg[0])
        cy = float(pts[idx, 1] + proj_t * seg[1])
        s_arc = float(self.arc_s[idx] + proj_t * seg_len) % self.total_length_m

        tx, ty = math.cos(yaw), math.sin(yaw)
        nx, ny = -ty, tx
        car_left_m = (x - cx) * nx + (y - cy) * ny
        signed_offset_m = -car_left_m
        return s_arc, signed_offset_m, yaw


def _resample_closed_loop(raw_xy: np.ndarray, n_pts: int = _N_CENTERLINE) -> tuple[np.ndarray, np.ndarray, float]:
    closed = np.vstack([raw_xy, raw_xy[0:1]])
    seg_lens = np.hypot(np.diff(closed[:, 0]), np.diff(closed[:, 1]))
    cum_s = np.concatenate([[0.0], np.cumsum(seg_lens)])
    total_len = float(cum_s[-1])

    target_s = np.linspace(0.0, total_len, n_pts, endpoint=False)
    xs = np.interp(target_s, cum_s, closed[:, 0])
    ys = np.interp(target_s, cum_s, closed[:, 1])
    resampled = np.column_stack([xs, ys])
    return resampled, target_s, total_len


def _filleted_closed_polygon(
    vertices: list[tuple[float, float]],
    radius: float = 0.36,
    arc_pts: int = 24,
    line_pts: int = 24,
) -> np.ndarray:
    """Build a C1-smooth closed loop by rounding each polygon corner with a circular arc."""
    verts = [np.array(v, dtype=np.float64) for v in vertices]
    n = len(verts)
    pts: list[np.ndarray] = []

    for i in range(n):
        p_prev = verts[(i - 1) % n]
        p_curr = verts[i]
        p_next = verts[(i + 1) % n]

        v_in = p_curr - p_prev
        v_out = p_next - p_curr
        len_in = float(np.linalg.norm(v_in))
        len_out = float(np.linalg.norm(v_out))
        u_in = v_in / len_in
        u_out = v_out / len_out

        cross = float(u_in[0] * u_out[1] - u_in[1] * u_out[0])
        dot = float(np.clip(np.dot(u_in, u_out), -1.0, 1.0))
        turn = math.acos(dot)
        if turn < 1e-4 or abs(cross) < 1e-6:
            pts.append(p_curr)
            continue

        half_turn = 0.5 * turn
        max_d = 0.45 * min(len_in, len_out)
        d = min(radius * math.tan(half_turn), max_d)
        eff_r = d / math.tan(half_turn)

        t_start = p_curr - d * u_in
        t_end = p_curr + d * u_out

        sign = 1.0 if cross > 0.0 else -1.0
        n_in = np.array([-sign * u_in[1], sign * u_in[0]], dtype=np.float64)
        center = t_start + eff_r * n_in

        ang0 = math.atan2(float(t_start[1] - center[1]), float(t_start[0] - center[0]))
        ang1 = ang0 + sign * turn
        for a in np.linspace(ang0, ang1, arc_pts, endpoint=True):
            pts.append(center + eff_r * np.array([math.cos(a), math.sin(a)], dtype=np.float64))

        # Add straight segment samples toward next corner's entry
        next_prev = p_curr
        next_curr = p_next
        next_next = verts[(i + 2) % n]
        nv_in = next_curr - next_prev
        nv_out = next_next - next_curr
        nlen_in = float(np.linalg.norm(nv_in))
        nlen_out = float(np.linalg.norm(nv_out))
        nu_in = nv_in / nlen_in
        nu_out = nv_out / nlen_out
        nturn = math.acos(float(np.clip(np.dot(nu_in, nu_out), -1.0, 1.0)))
        nd = min(radius * math.tan(0.5 * nturn), 0.45 * min(nlen_in, nlen_out)) if nturn > 1e-4 else 0.0
        seg_end = next_curr - nd * nu_in
        for alpha in np.linspace(0.0, 1.0, line_pts, endpoint=False)[1:]:
            pts.append((1.0 - alpha) * t_end + alpha * seg_end)

    return np.asarray(pts, dtype=np.float64)


def _generate_centerline(name: str) -> tuple[np.ndarray, np.ndarray, float]:
    if name == "oval":
        half_straight = 0.80
        r = 0.65
        pts: list[tuple[float, float]] = []
        # Bottom straight (left -> right)
        for x in np.linspace(-half_straight, half_straight, 100, endpoint=False):
            pts.append((float(x), -r))
        # Right semicircle (-pi/2 -> pi/2)
        for ang in np.linspace(-0.5 * math.pi, 0.5 * math.pi, 100, endpoint=False):
            pts.append((half_straight + r * math.cos(ang), r * math.sin(ang)))
        # Top straight (right -> left)
        for x in np.linspace(half_straight, -half_straight, 100, endpoint=False):
            pts.append((float(x), r))
        # Left semicircle (pi/2 -> 3*pi/2)
        for ang in np.linspace(0.5 * math.pi, 1.5 * math.pi, 100, endpoint=False):
            pts.append((-half_straight + r * math.cos(ang), r * math.sin(ang)))
        raw = np.asarray(pts, dtype=np.float64)
    elif name == "s_curve":
        t = np.linspace(0.0, 2.0 * math.pi, 400, endpoint=False)
        r = 1.20 + 0.42 * np.cos(2.0 * t)
        x = r * np.cos(t) * 1.25
        y = r * np.sin(t) * 0.95
        raw = np.column_stack([x, y])
    elif name == "hairpin":
        t = np.linspace(0.0, 2.0 * math.pi, 400, endpoint=False)
        r = 1.15 + 0.25 * np.cos(t) + 0.22 * np.cos(2.0 * t)
        x = r * np.cos(t) * 1.35
        y = r * np.sin(t) * 0.90
        raw = np.column_stack([x, y])
    elif name == "tight_circuit":
        # Technical circuit with 90-degree corners and a 120-degree switchback chicane
        vertices = [
            (-1.80, -1.30),
            (-0.20, -1.30),
            (-0.20, -0.20),
            (1.70, -0.20),
            (1.70, 1.30),
            (0.20, 1.30),
            (-0.65, 0.35),
            (-1.80, 1.15),
        ]
        raw = _filleted_closed_polygon(vertices, radius=0.36)
    else:
        raise ValueError(f"Unknown built-in track: {name!r}")

    return _resample_closed_loop(raw, _N_CENTERLINE)


def _compute_normals(centerline: np.ndarray) -> np.ndarray:
    nxt = np.roll(centerline, -1, axis=0)
    prv = np.roll(centerline, 1, axis=0)
    tang = nxt - prv
    norms = np.hypot(tang[:, 0], tang[:, 1])
    norms = np.where(norms < 1e-9, 1.0, norms)
    tx = tang[:, 0] / norms
    ty = tang[:, 1] / norms
    return np.column_stack([-ty, tx])


def build_track(
    name: str,
    lane_width_m: float = 0.30,
    style: str = "dark_on_light",
    custom_mat_path: str | None = None,
    custom_mat_width_m: float = 4.0,
    background: str = "real",
) -> TrackLayout:
    """Build a closed-loop TrackLayout with pre-rendered top-down mat canvas."""
    centerline, arc_s, total_len = _generate_centerline(name)

    seg0 = centerline[1] - centerline[0]
    start_yaw = math.atan2(float(seg0[1]), float(seg0[0]))
    start_pose = (float(centerline[0, 0]), float(centerline[0, 1]), start_yaw)

    if style == "dark_on_light":
        floor_bgr = (58, 54, 52)
        mat_bgr = (222, 224, 226)
        edge_bgr = (22, 22, 24)
        dash_bgr = (24, 24, 26)
    elif style == "light_on_dark":
        floor_bgr = (110, 106, 102)
        mat_bgr = (42, 42, 48)
        edge_bgr = (235, 235, 240)
        dash_bgr = (220, 220, 230)
    else:
        raise ValueError(f"Unknown track style: {style!r}")

    if custom_mat_path is not None:
        mat_img = cv2.imread(str(Path(custom_mat_path)), cv2.IMREAD_COLOR)
        if mat_img is None:
            raise ValueError(f"Failed to read custom_mat_path image: {custom_mat_path}")
        h_m, w_m = mat_img.shape[:2]
        px_per_m = float(w_m) / float(custom_mat_width_m)
        origin_xy = (-0.5 * custom_mat_width_m, 0.5 * (h_m / px_per_m))
        return TrackLayout(
            name=name,
            centerline_xy=centerline,
            arc_s=arc_s,
            total_length_m=total_len,
            lane_width_m=lane_width_m,
            map_canvas=mat_img,
            px_per_m=px_per_m,
            origin_xy_m=origin_xy,
            start_pose=start_pose,
            floor_bgr=floor_bgr,
        )

    mat_pad_m = 0.55
    floor_pad_m = 0.85
    total_pad = mat_pad_m + floor_pad_m
    min_x = float(centerline[:, 0].min()) - total_pad
    max_x = float(centerline[:, 0].max()) + total_pad
    min_y = float(centerline[:, 1].min()) - total_pad
    max_y = float(centerline[:, 1].max()) + total_pad

    w_px = int(math.ceil((max_x - min_x) * _PX_PER_M))
    h_px = int(math.ceil((max_y - min_y) * _PX_PER_M))
    if background == "real":
        canvas = floor_texture((h_px, w_px), _PX_PER_M)
    elif background == "synthetic":
        canvas = np.full((h_px, w_px, 3), floor_bgr, dtype=np.uint8)
    else:
        raise ValueError(f"Unknown background: {background!r}")

    # White/dark rectangular track mat inside floor margin
    mx0 = int(round(floor_pad_m * _PX_PER_M))
    my0 = int(round(floor_pad_m * _PX_PER_M))
    mx1 = w_px - mx0
    my1 = h_px - my0
    cv2.rectangle(canvas, (mx0, my0), (mx1, my1), mat_bgr, -1)

    layout = TrackLayout(
        name=name,
        centerline_xy=centerline,
        arc_s=arc_s,
        total_length_m=total_len,
        lane_width_m=lane_width_m,
        map_canvas=canvas,
        px_per_m=_PX_PER_M,
        origin_xy_m=(min_x, max_y),
        start_pose=start_pose,
        floor_bgr=floor_bgr,
    )

    normals = _compute_normals(centerline)
    half_w = 0.5 * lane_width_m
    left_xy = centerline + half_w * normals
    right_xy = centerline - half_w * normals

    left_px = layout.world_to_px(left_xy)
    right_px = layout.world_to_px(right_xy)
    edge_thick = max(3, int(round(0.015 * _PX_PER_M)))
    cv2.polylines(canvas, [left_px], isClosed=True, color=edge_bgr, thickness=edge_thick, lineType=cv2.LINE_AA)
    cv2.polylines(canvas, [right_px], isClosed=True, color=edge_bgr, thickness=edge_thick, lineType=cv2.LINE_AA)

    # Dashed center line
    dash_period = 0.13
    dash_len = 0.07
    dash_thick = max(2, int(round(0.012 * _PX_PER_M)))
    center_px = layout.world_to_px(centerline)
    n_pts = len(centerline)
    for i in range(n_pts):
        if (arc_s[i] % dash_period) < dash_len:
            p0 = (int(center_px[i, 0]), int(center_px[i, 1]))
            p1 = (int(center_px[(i + 1) % n_pts, 0]), int(center_px[(i + 1) % n_pts, 1]))
            cv2.line(canvas, p0, p1, dash_bgr, thickness=dash_thick, lineType=cv2.LINE_AA)

    return layout
