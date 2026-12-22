"""Color-agnostic real-time lane and center-line perception."""

from __future__ import annotations

import math
from typing import Any

import cv2
import numpy as np

from autonomous_rc_car.core_pipeline.config import PerceptionConfig
from autonomous_rc_car.core_pipeline.contracts import Frame, LanePerceptionResult

_BEV_W = 240
_BEV_H = 240
_ARC_NORM = float(_BEV_H - 1.0)
_BEV_LEFT_X = 48.0
_BEV_RIGHT_X = 192.0
_BEV_LANE_PX = _BEV_RIGHT_X - _BEV_LEFT_X  # 144 px nominal BEV span
_DEFAULT_ROAD_W_PX = 115.0
_Y_NEAR_BEV = _BEV_H - 36.0


class LaneDetector:
    """Color-agnostic PerceptionStage using 2D directional contrast + BEV arc-length tracing."""

    def __init__(self, cfg: PerceptionConfig | None = None) -> None:
        self.cfg = cfg or PerceptionConfig()
        self._px_per_m = _BEV_LANE_PX / self.cfg.lane_width_m
        self._max_fwd_m = (_BEV_H - 1.0) / self._px_per_m
        self._H, self._H_inv, self._roi_poly_norm = self._build_homography()

        self._state = "INIT"
        self._smooth_px: np.ndarray | None = None
        self._smooth_py: np.ndarray | None = None
        self._smooth_t_max: float | None = None
        self._last_conf = 0.0
        self._held_frames = 0
        self._ema_med_L: float | None = None
        self._active_polarity: str | None = None
        self._est_road_w_px: float | None = None
        self._triplet_locked: bool = False
        self._triplet_count: int = 0
        self._single_only_frames: int = 0
        self._last_px_per_m: float = self._px_per_m
        self._clutter_blobs: int = 0
        self._l_range_bev: np.ndarray | None = None
        self._mid_locked: bool = False
        self._mid_miss: int = 0
        self._prev_hdg: float | None = None
        self._smooth_l_px: np.ndarray | None = None
        self._smooth_l_py: np.ndarray | None = None
        self._smooth_l_tmax: float | None = None
        self._l_held: int = 0
        self._smooth_r_px: np.ndarray | None = None
        self._smooth_r_py: np.ndarray | None = None
        self._smooth_r_tmax: float | None = None
        self._r_held: int = 0

    def reset(self) -> None:
        """Reset temporal smoothing, polarity hysteresis, and hold-frame state."""
        self._state = "INIT"
        self._smooth_px = None
        self._smooth_py = None
        self._smooth_t_max = None
        self._last_conf = 0.0
        self._held_frames = 0
        self._ema_med_L = None
        self._active_polarity = None
        self._est_road_w_px = None
        self._triplet_locked = False
        self._triplet_count = 0
        self._single_only_frames = 0
        self._last_px_per_m = self._px_per_m
        self._clutter_blobs = 0
        self._l_range_bev = None
        self._mid_locked = False
        self._mid_miss = 0
        self._prev_hdg = None
        self._smooth_l_px = None
        self._smooth_l_py = None
        self._smooth_l_tmax = None
        self._l_held = 0
        self._smooth_r_px = None
        self._smooth_r_py = None
        self._smooth_r_tmax = None
        self._r_held = 0

    def _build_homography(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        w = float(self.cfg.proc_width)
        h = float(self.cfg.proc_height)
        cx = 0.5 * w
        y_top = self.cfg.roi_top_ratio * h
        y_bot = h - 1.0
        top_half = 0.5 * self.cfg.trapezoid_top_width * w
        bot_half = 0.5 * self.cfg.trapezoid_bottom_width * w

        src = np.array(
            [
                [cx - bot_half, y_bot],
                [cx + bot_half, y_bot],
                [cx + top_half, y_top],
                [cx - top_half, y_top],
            ],
            dtype=np.float32,
        )
        dst = np.array(
            [
                [_BEV_LEFT_X, _BEV_H - 1.0],
                [_BEV_RIGHT_X, _BEV_H - 1.0],
                [_BEV_RIGHT_X, 0.0],
                [_BEV_LEFT_X, 0.0],
            ],
            dtype=np.float32,
        )
        H = cv2.getPerspectiveTransform(src, dst)
        H_inv = cv2.getPerspectiveTransform(dst, src)
        roi_poly_norm = np.array(
            [
                [0.0, 1.0],
                [0.0, self.cfg.roi_top_ratio],
                [1.0, self.cfg.roi_top_ratio],
                [1.0, 1.0],
            ],
            dtype=np.float32,
        )
        return H, H_inv, roi_poly_norm

    def _segment_markings(self, small_bgr: np.ndarray) -> tuple[np.ndarray, str]:
        proc_h, proc_w = small_bgr.shape[:2]
        roi_y0 = int(round(self.cfg.roi_top_ratio * proc_h))
        pad_y = min(8, roi_y0)
        ext = small_bgr[roi_y0 - pad_y :, :]
        if ext.size == 0:
            self._clutter_blobs = 0
            return np.zeros((proc_h, proc_w), dtype=np.uint8), "dark_on_light"

        lab_ext = cv2.cvtColor(ext, cv2.COLOR_BGR2Lab)
        L_ext = lab_ext[:, :, 0]
        a_ext = lab_ext[:, :, 1].astype(np.float32)
        b_ext = lab_ext[:, :, 2].astype(np.float32)

        kw = max(15, (proc_w // 12) | 1)
        k_h = cv2.getStructuringElement(cv2.MORPH_RECT, (kw, 1))
        k_v = cv2.getStructuringElement(cv2.MORPH_RECT, (1, 7))

        dark_h = cv2.morphologyEx(
            L_ext, cv2.MORPH_BLACKHAT, k_h, borderType=cv2.BORDER_REPLICATE
        )[pad_y:].astype(np.float32)
        dark_v = cv2.morphologyEx(
            L_ext, cv2.MORPH_BLACKHAT, k_v, borderType=cv2.BORDER_REPLICATE
        )[pad_y:].astype(np.float32)
        light_h = cv2.morphologyEx(
            L_ext, cv2.MORPH_TOPHAT, k_h, borderType=cv2.BORDER_REPLICATE
        )[pad_y:].astype(np.float32)
        light_v = cv2.morphologyEx(
            L_ext, cv2.MORPH_TOPHAT, k_v, borderType=cv2.BORDER_REPLICATE
        )[pad_y:].astype(np.float32)

        L = L_ext[pad_y:]
        a = a_ext[pad_y:]
        b = b_ext[pad_y:]
        blur_a = cv2.blur(a, (kw, 1))
        blur_b = cv2.blur(b, (kw, 1))
        chroma_resp = 1.5 * np.hypot(a - blur_a, b - blur_b)

        rh, rw = L.shape
        y_p0, x_p0, x_p1 = rh // 3, rw // 4, (3 * rw) // 4
        patch = L[y_p0:, x_p0:x_p1]
        med_L = float(np.median(patch)) if patch.size > 0 else float(np.median(L))

        if self.cfg.track_polarity == "auto":
            if self._active_polarity is None or self._ema_med_L is None:
                self._ema_med_L = med_L
                if med_L >= 130.0:
                    self._active_polarity = "dark_on_light"
                elif med_L <= 75.0:
                    self._active_polarity = "light_on_dark"
                else:
                    dp = float(np.percentile(dark_h[y_p0:, x_p0:x_p1], 98)) if patch.size > 0 else 0.0
                    lp = float(np.percentile(light_h[y_p0:, x_p0:x_p1], 98)) if patch.size > 0 else 0.0
                    self._active_polarity = "dark_on_light" if dp >= lp else "light_on_dark"
            else:
                if not (self._active_polarity == "dark_on_light" and med_L < 75.0):
                    self._ema_med_L = 0.05 * med_L + 0.95 * self._ema_med_L
                if self._ema_med_L < 75.0:
                    self._active_polarity = "light_on_dark"
                elif self._ema_med_L > 125.0:
                    self._active_polarity = "dark_on_light"
            polarity = self._active_polarity
        else:
            polarity = self.cfg.track_polarity

        thresh = self.cfg.contrast_threshold
        k_hopen = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 1))
        if polarity == "dark_on_light":
            ema_L = self._ema_med_L if self._ema_med_L is not None else med_L
            road_floor = max(0.62 * ema_L, 76.0) if ema_L >= 100.0 else 0.52 * max(med_L, 60.0)
            flank_w = max(9, (kw // 2) | 1)
            shift_x = flank_w - 1
            edge_m = shift_x + 4
            k_flank_h = cv2.getStructuringElement(cv2.MORPH_RECT, (flank_w, 1))
            k_flank_v = cv2.getStructuringElement(cv2.MORPH_RECT, (1, 7))
            Lf = L.astype(np.float32)

            lmax_h = cv2.dilate(L, k_flank_h)
            L_left = np.pad(lmax_h, ((0, 0), (shift_x, 0)), mode="edge")[:, :-shift_x].astype(np.float32)
            L_right = np.pad(lmax_h, ((0, 0), (0, shift_x)), mode="edge")[:, shift_x:].astype(np.float32)
            L_left[:, :edge_m] = np.maximum(L_left[:, :edge_m], L_right[:, :edge_m])
            L_right[:, rw - edge_m :] = np.maximum(L_right[:, rw - edge_m :], L_left[:, rw - edge_m :])

            blue_ex = 128.0 - b
            blue_wide = cv2.dilate(
                np.maximum(0.0, blue_ex),
                cv2.getStructuringElement(cv2.MORPH_RECT, (25, 9)),
            )
            no_wall_glare = blue_wide < 32.0

            bilat_lum_h = (
                (L_left - Lf >= 0.62 * thresh)
                & (L_right - Lf >= 0.62 * thresh)
                & (np.abs(L_left - L_right) <= 42.0)
                & (np.minimum(L_left, L_right) >= road_floor)
                & no_wall_glare
            )
            am = cv2.blur(a, (9, 1))
            bm = cv2.blur(b, (9, 1))
            al = np.pad(am, ((0, 0), (shift_x, 0)), mode="edge")[:, :-shift_x]
            ar = np.pad(am, ((0, 0), (0, shift_x)), mode="edge")[:, shift_x:]
            bl = np.pad(bm, ((0, 0), (shift_x, 0)), mode="edge")[:, :-shift_x]
            br = np.pad(bm, ((0, 0), (0, shift_x)), mode="edge")[:, shift_x:]
            al[:, :edge_m], bl[:, :edge_m] = ar[:, :edge_m], br[:, :edge_m]
            ar[:, rw - edge_m :], br[:, rw - edge_m :] = al[:, rw - edge_m :], bl[:, rw - edge_m :]
            bilat_chr_h = (
                (chroma_resp >= 1.10 * thresh)
                & (1.5 * np.hypot(a - al, b - bl) >= 0.60 * thresh)
                & (1.5 * np.hypot(a - ar, b - br) >= 0.60 * thresh)
                & (np.hypot(al - ar, bl - br) <= 24.0)
                & (np.minimum(L_left, L_right) >= 0.55 * max(ema_L, 60.0))
            )
            base_raw = (((dark_h >= thresh) & bilat_lum_h) | bilat_chr_h).astype(np.uint8) * 255

            lmax_v = cv2.dilate(L_ext, k_flank_v)
            L_top = np.pad(lmax_v, ((5, 0), (0, 0)), mode="edge")[:-5, :][pad_y:].astype(np.float32)
            L_bot = np.pad(lmax_v, ((0, 5), (0, 0)), mode="edge")[5:, :][pad_y:].astype(np.float32)
            L_bot[-6:, :] = np.maximum(L_bot[-6:, :], L_top[-6:, :])
            bilat_lum_v = (
                (L_top - Lf >= 0.70 * thresh)
                & (L_bot - Lf >= 0.70 * thresh)
                & (np.abs(L_top - L_bot) <= 38.0)
                & (np.minimum(L_top, L_bot) >= road_floor)
                & no_wall_glare
            )
            horiz_raw = ((0.90 * dark_v >= thresh) & bilat_lum_v).astype(np.uint8) * 255
        else:
            base_raw = (np.maximum(light_h, chroma_resp) >= thresh).astype(np.uint8) * 255
            horiz_raw = (0.90 * light_v >= thresh).astype(np.uint8) * 255

        # Preserve thin 1-px horizontal 90-deg corner lines while despeckling vertical noise
        base_clean = cv2.medianBlur(base_raw, 3)
        horiz_clean = cv2.morphologyEx(horiz_raw, cv2.MORPH_OPEN, k_hopen)
        binary_roi = cv2.bitwise_or(base_clean, horiz_clean)

        # Reject 2D terrazzo / floor blotches via fat-blob radius + lateral off-axis neighbor density
        dist_map = cv2.distanceTransform(binary_roi, cv2.DIST_L2, 3)
        n_cc, labels, stats, centroids = cv2.connectedComponentsWithStats(binary_roi, connectivity=8)
        rejected_blobs = 0
        if n_cc > 1:
            areas = stats[1:, cv2.CC_STAT_AREA]
            widths = stats[1:, cv2.CC_STAT_WIDTH]
            heights = stats[1:, cv2.CC_STAT_HEIGHT]
            speck_grid = np.zeros((rh, rw), dtype=np.float32)
            cand_ids = np.where((areas >= 4) & (areas <= 260))[0] + 1
            for cid in cand_ids:
                bw_c = int(widths[cid - 1])
                bh_c = int(heights[cid - 1])
                ar_c = int(areas[cid - 1])
                if ar_c <= 95 or (max(bw_c, bh_c) < 2.8 * min(bw_c, bh_c)):
                    cx_i = min(rw - 1, max(0, int(round(centroids[cid, 0]))))
                    cy_i = min(rh - 1, max(0, int(round(centroids[cid, 1]))))
                    speck_grid[cy_i, cx_i] = 1.0
            wide_specks = cv2.boxFilter(
                speck_grid, -1, (51, 15), normalize=False, borderType=cv2.BORDER_CONSTANT
            )
            col_specks = cv2.boxFilter(
                speck_grid, -1, (13, 15), normalize=False, borderType=cv2.BORDER_CONSTANT
            )
            lat_specks = np.maximum(0.0, wide_specks - col_specks)
            keep_lut = np.zeros(n_cc, dtype=np.uint8)
            for cid in range(1, n_cc):
                ar = int(areas[cid - 1])
                if ar < 4:
                    continue
                x0_c = int(stats[cid, cv2.CC_STAT_LEFT])
                y0_c = int(stats[cid, cv2.CC_STAT_TOP])
                bw = int(widths[cid - 1])
                bh = int(heights[cid - 1])
                sub_lbl = labels[y0_c : y0_c + bh, x0_c : x0_c + bw] == cid
                max_rad = float(dist_map[y0_c : y0_c + bh, x0_c : x0_c + bw][sub_lbl].max())
                span_max = float(max(bw, bh))
                cx_i = min(rw - 1, max(0, int(round(centroids[cid, 0]))))
                cy_i = min(rh - 1, max(0, int(round(centroids[cid, 1]))))
                n_lat = float(lat_specks[cy_i, cx_i])
                if max_rad > 7.5 and span_max < 4.0 * max_rad:
                    rejected_blobs += 1
                    continue
                if ar <= 240 and n_lat >= 2.5 and (bh < 26 or span_max < 4.0 * max_rad):
                    rejected_blobs += 1
                    continue
                if ar <= 65 and bh <= 7 and (ar / float(max(1, bw * bh))) > 0.58 and n_lat >= 1.5:
                    rejected_blobs += 1
                    continue
                keep_lut[cid] = 255
            binary_roi = keep_lut[labels]
        self._clutter_blobs = rejected_blobs

        if float((binary_roi > 0).mean()) > 0.35:
            return np.zeros((proc_h, proc_w), dtype=np.uint8), polarity

        full_mask = np.zeros((proc_h, proc_w), dtype=np.uint8)
        full_mask[roi_y0:, :] = binary_roi
        return full_mask, polarity

    def _nearest_patch_centroid(
        self,
        bev_mask: np.ndarray,
        px: float,
        py: float,
        rad: int,
        *,
        check_clutter: bool = False,
        sharp_turn: bool = False,
    ) -> tuple[float, float, int] | None:
        x0 = max(0, int(round(px - rad)))
        x1 = min(_BEV_W, int(round(px + rad + 1)))
        y0 = max(0, int(round(py - rad)))
        y1 = min(_BEV_H, int(round(py + rad + 1)))
        patch = bev_mask[y0:y1, x0:x1]
        if patch.size == 0:
            return None
        fill = float((patch > 0).mean())
        if fill > 0.68:
            return None
        ys, xs = np.nonzero(patch)
        if len(xs) < 4:
            return None
        if sharp_turn:
            sx0 = max(0, int(round(px - 13)))
            sx1 = min(_BEV_W, int(round(px + 14)))
            sy0 = max(0, int(round(py - 13)))
            sy1 = min(_BEV_H, int(round(py + 14)))
            sur = bev_mask[sy0:sy1, sx0:sx1]
            if sur.size > 0 and float((sur > 0).mean()) > 0.32:
                return None
        if (
            check_clutter
            and fill > 0.45
            and (int(xs.max()) - int(xs.min()) >= 11)
            and (int(ys.max()) - int(ys.min()) >= 11)
        ):
            return None

        lx, ly = px - x0, py - y0
        idx = int(np.argmin((xs - lx) ** 2 + (ys - ly) ** 2))
        near = ((xs - xs[idx]) ** 2 + (ys - ys[idx]) ** 2) <= 36.0
        if int(near.sum()) >= 4:
            xs = xs[near]
            ys = ys[near]
        return float(xs.mean() + x0), float(ys.mean() + y0), int(len(xs))

    def _trace_2d_arc(
        self,
        bev_mask: np.ndarray,
        start_x: float,
        start_y: float,
        step_ds: float = 12.0,
        max_steps: int = 26,
    ) -> tuple[list[tuple[float, float]], int]:
        pts: list[tuple[float, float]] = []
        cx, cy = float(start_x), float(start_y)
        vx, vy = 0.0, -1.0
        cum_turn = 0.0
        empty_streak = 0
        total_px = 0
        fan_angles = (0.0, -0.35, 0.35, -0.75, 0.75, -1.15, 1.15)

        for step in range(max_steps):
            hit: tuple[float, float, int, float] | None = None
            if step == 0:
                res = self._nearest_patch_centroid(bev_mask, cx, cy, rad=9)
                if res is not None:
                    hit = (res[0], res[1], res[2], 0.0)
            else:
                best_score = 1e9
                for ang in fan_angles:
                    if len(pts) < 3 and abs(ang) > 0.45:
                        continue
                    if cy < 32.0 and abs(ang) > 0.40:
                        continue
                    if abs(cum_turn) > 0.75 and (cum_turn * ang < 0.0) and abs(ang) > 0.40:
                        continue
                    ca, sa = math.cos(ang), math.sin(ang)
                    pvx = vx * ca - vy * sa
                    pvy = vx * sa + vy * ca
                    if pvy > 0.20:
                        continue
                    px = cx + step_ds * pvx
                    py = cy + step_ds * pvy
                    if not (1.0 <= px < _BEV_W - 1.0 and 1.0 <= py < _BEV_H - 1.0):
                        continue
                    rad = 8 if abs(ang) < 0.1 else 7
                    res = self._nearest_patch_centroid(
                        bev_mask,
                        px,
                        py,
                        rad=rad,
                        check_clutter=(abs(ang) > 0.20 or abs(cum_turn) > 0.50),
                        sharp_turn=(abs(ang) > 0.45 or abs(cum_turn) > 0.70),
                    )
                    if res is None:
                        continue
                    mx, my, cnt = res
                    dist = math.hypot(mx - cx, my - cy)
                    if dist < 5.0:
                        continue
                    if empty_streak > 0 and abs(ang) > 0.45:
                        continue
                    score = abs(ang) * 8.0 + abs(dist - step_ds) * 0.4
                    if score < best_score:
                        best_score = score
                        hit = (mx, my, cnt, ang)
                        if abs(ang) < 0.1:
                            break

            if hit is not None:
                mx, my, cnt, ang = hit
                total_px += cnt
                if pts:
                    ddx, ddy = mx - pts[-1][0], my - pts[-1][1]
                    d = math.hypot(ddx, ddy)
                    if d > 1e-3:
                        nvx, nvy = ddx / d, ddy / d
                        cum_turn += math.atan2(vx * nvy - vy * nvx, vx * nvx + vy * nvy)
                        blend = 0.72 if abs(ang) > 0.25 else 0.55
                        vx = blend * nvx + (1.0 - blend) * vx
                        vy = blend * nvy + (1.0 - blend) * vy
                        vn = math.hypot(vx, vy)
                        if vn > 1e-6:
                            vx /= vn
                            vy /= vn
                cx, cy = mx, my
                pts.append((cx, cy))
                empty_streak = 0
            else:
                empty_streak += 1
                cx += step_ds * vx
                cy += step_ds * vy
                if empty_streak >= 3 or not (0.0 <= cx < _BEV_W and 0.0 <= cy < _BEV_H):
                    break

        return pts, total_px

    def _fit_quad_s(
        self,
        s_arr: np.ndarray,
        x_arr: np.ndarray,
        y_arr: np.ndarray,
        w_arr: np.ndarray,
    ) -> tuple[np.ndarray, np.ndarray]:
        t = s_arr / _ARC_NORM
        span_t = float(t.max() - t.min()) if len(t) >= 2 else 0.0
        if len(t) >= 4 and span_t >= 0.20:
            lam = 0.008 if span_t >= 0.40 else 0.035
            A = np.column_stack([t * t, t, np.ones_like(t)])
            AW = A * w_arr[:, None]
            lhs = A.T @ AW + np.diag([lam, 1e-6, 1e-8])
            try:
                px = np.linalg.solve(lhs, AW.T @ x_arr)
                py = np.linalg.solve(lhs, AW.T @ y_arr)
            except np.linalg.LinAlgError:
                px = np.polyfit(t, x_arr, deg=2, w=w_arr)
                py = np.polyfit(t, y_arr, deg=2, w=w_arr)
            px[0] = float(np.clip(px[0], -260.0, 260.0))
            py[0] = float(np.clip(py[0], -260.0, 260.0))
            return px, py
        if len(t) >= 2 and span_t >= 0.05:
            lx = np.polyfit(t, x_arr, deg=1, w=w_arr)
            ly = np.polyfit(t, y_arr, deg=1, w=w_arr)
            return (
                np.array([0.0, float(lx[0]), float(lx[1])], dtype=np.float64),
                np.array([0.0, float(ly[0]), float(ly[1])], dtype=np.float64),
            )
        return (
            np.array([0.0, 0.0, float(np.average(x_arr, weights=w_arr))], dtype=np.float64),
            np.array([0.0, 0.0, float(np.average(y_arr, weights=w_arr))], dtype=np.float64),
        )

    def _extract_bev_candidates(
        self, bev_mask: np.ndarray, cam_mask: np.ndarray | None = None
    ) -> list[dict[str, Any]]:
        kernel_1d = np.ones(9, dtype=np.float32) / 9.0
        bot_hist = np.convolve(
            (bev_mask[_BEV_H // 2 :, :] > 0).sum(axis=0).astype(np.float32),
            kernel_1d,
            mode="same",
        )
        low_hist = np.convolve(
            (bev_mask[(2 * _BEV_H) // 3 :, :] > 0).sum(axis=0).astype(np.float32),
            kernel_1d,
            mode="same",
        )
        mid_hist = np.convolve(
            (bev_mask[_BEV_H // 4 : (3 * _BEV_H) // 4, :] > 0).sum(axis=0).astype(np.float32),
            kernel_1d,
            mode="same",
        )

        min_peak_sep = 16
        min_peak_val = max(4.0, 0.035 * _BEV_H)
        seeds: list[tuple[int, int]] = []
        max_seeds = 6

        for col in np.argsort(bot_hist)[::-1]:
            if bot_hist[col] < min_peak_val:
                break
            c = int(col)
            if all(abs(c - s[0]) >= min_peak_sep for s in seeds):
                seeds.append((c, _BEV_H // 2))
            if len(seeds) >= max_seeds:
                break

        if len(seeds) < max_seeds:
            for col in np.argsort(low_hist)[::-1]:
                if low_hist[col] < 3.5:
                    break
                c = int(col)
                if all(abs(c - s[0]) >= min_peak_sep for s in seeds):
                    seeds.append((c, (2 * _BEV_H) // 3))
                if len(seeds) >= max_seeds:
                    break

        if len(seeds) < max_seeds:
            for col in np.argsort(mid_hist)[::-1]:
                if mid_hist[col] < min_peak_val:
                    break
                c = int(col)
                if all(abs(c - s[0]) >= min_peak_sep for s in seeds):
                    seeds.append((c, _BEV_H // 4))
                if len(seeds) >= max_seeds:
                    break

        raw_candidates: list[dict[str, Any]] = []
        for sx, sy0 in seeds:
            strip = bev_mask[sy0:, max(0, sx - 8) : min(_BEV_W, sx + 9)]
            ys, _ = np.nonzero(strip)
            if len(ys) == 0:
                continue
            start_y = sy0 + int(ys.max())
            pts, total_px = self._trace_2d_arc(bev_mask, float(sx), float(start_y))
            if len(pts) < 3:
                continue
            raw_candidates.append({"pts": np.array(pts, dtype=np.float32), "total_px": total_px})

        raw_candidates.sort(key=lambda c: (len(c["pts"]), c["total_px"]), reverse=True)
        deduped: list[dict[str, Any]] = []
        for cand in raw_candidates:
            pa = cand["pts"]
            duplicate = False
            for kept in deduped:
                pb = kept["pts"]
                dists = np.min(
                    np.hypot(pa[:, None, 0] - pb[None, :, 0], pa[:, None, 1] - pb[None, :, 1]),
                    axis=1,
                )
                if float(np.median(dists)) < 14.0:
                    duplicate = True
                    break
            if not duplicate:
                deduped.append(cand)

        proc_h, proc_w = cam_mask.shape[:2] if cam_mask is not None else (0, 0)
        candidates: list[dict[str, Any]] = []
        for cand in deduped:
            pts_arr = cand["pts"]
            fit_rms = 0.0
            for trim in (0, 2, 4, 6):
                sub_pts = pts_arr[: len(pts_arr) - trim] if trim > 0 else pts_arr
                if len(sub_pts) < 3:
                    break
                diffs = np.diff(sub_pts, axis=0)
                seg_lens = np.hypot(diffs[:, 0], diffs[:, 1])
                cum_s = np.concatenate([[0.0], np.cumsum(seg_lens)])
                arc_len = float(cum_s[-1])
                if arc_len < 24.0:
                    break
                px, py = self._fit_quad_s(
                    cum_s, sub_pts[:, 0], sub_pts[:, 1], np.ones(len(sub_pts), dtype=np.float64)
                )
                t = cum_s / _ARC_NORM
                rx = sub_pts[:, 0] - np.polyval(px, t)
                ry = sub_pts[:, 1] - np.polyval(py, t)
                fit_rms = float(np.sqrt(np.mean(rx * rx + ry * ry)))
                seg_angs = np.arctan2(diffs[:, 1], diffs[:, 0])
                dang = (np.diff(seg_angs) + np.pi) % (2.0 * np.pi) - np.pi
                ang_jitter = float(np.mean(np.abs(np.diff(dang)))) if len(dang) >= 2 else 0.0
                lim_rms = 10.5 if trim == 0 else 8.0
                if fit_rms <= lim_rms and not (fit_rms > 5.0 and ang_jitter > 0.50):
                    pts_arr = sub_pts
                    break
            else:
                continue

            diffs = np.diff(pts_arr, axis=0)
            seg_lens = np.hypot(diffs[:, 0], diffs[:, 1])
            cum_s = np.concatenate([[0.0], np.cumsum(seg_lens)])
            arc_len = float(cum_s[-1])
            y_min = float(pts_arr[:, 1].min())
            y_max = float(pts_arr[:, 1].max())
            y_span = y_max - y_min
            if arc_len < 24.0 or y_span < 20.0:
                continue
            if y_min > 0.68 * _BEV_H and y_span < 0.35 * arc_len:
                continue

            n_probe = max(10, int(arc_len / 2.0))
            s_probe = np.linspace(0.0, arc_len, n_probe)
            xp = np.interp(s_probe, cum_s, pts_arr[:, 0])
            yp = np.interp(s_probe, cum_s, pts_arr[:, 1])
            hits = np.zeros(n_probe, dtype=bool)
            for idx, (rx_p, ry_p) in enumerate(zip(xp, yp)):
                xi, yi = int(round(float(rx_p))), int(round(float(ry_p)))
                x0, x1 = max(0, xi - 5), min(_BEV_W, xi + 6)
                y0, y1 = max(0, yi - 1), min(_BEV_H, yi + 2)
                if x1 > x0 and y1 > y0 and np.any(bev_mask[y0:y1, x0:x1] > 0):
                    hits[idx] = True

            row_continuity = float(hits.mean())
            cam_continuity = row_continuity
            cam_gaps = 0

            def _count_gaps(h_arr: np.ndarray, min_g: int) -> int:
                ng = 0
                gl = 0
                seen = False
                for hf in h_arr:
                    if hf:
                        if seen and gl >= min_g:
                            ng += 1
                        gl = 0
                        seen = True
                    elif seen:
                        gl += 1
                return ng

            n_gaps = _count_gaps(hits, 3)

            if cam_mask is not None and proc_h > 0 and proc_w > 0:
                probe_bev = np.column_stack([xp, yp]).reshape(-1, 1, 2).astype(np.float32)
                probe_cam = cv2.perspectiveTransform(probe_bev, self._H_inv).reshape(-1, 2)
                cam_hits = np.zeros(n_probe, dtype=bool)
                for idx_c, (ux, uy) in enumerate(probe_cam):
                    ui, vi = int(round(float(ux))), int(round(float(uy)))
                    u0, u1 = max(0, ui - 2), min(proc_w, ui + 3)
                    v0, v1 = max(0, vi - 1), min(proc_h, vi + 2)
                    if u1 > u0 and v1 > v0 and np.any(cam_mask[v0:v1, u0:u1] > 0):
                        cam_hits[idx_c] = True
                cam_continuity = float(cam_hits.mean())
                cam_gaps = _count_gaps(cam_hits, 2)

            span = int(round(arc_len))
            is_dashed = (
                (n_gaps >= 2 and row_continuity < 0.74)
                or (row_continuity < 0.65 and span >= 45)
                or (cam_gaps >= 2 and cam_continuity < 0.86)
                or (cam_gaps >= 1 and cam_continuity < 0.75 and span >= 40)
            )
            is_solid = (not is_dashed) and (row_continuity >= 0.74) and (span >= 28)

            bot_pts = pts_arr[: min(4, len(pts_arr))]
            if len(bot_pts) >= 2 and float(bot_pts[:, 1].max() - bot_pts[:, 1].min()) >= 6.0:
                slope, intercept = np.polyfit(bot_pts[:, 1], bot_pts[:, 0], deg=1)
                x_near = float(np.clip(slope * _Y_NEAR_BEV + intercept, -0.3 * _BEV_W, 1.3 * _BEV_W))
            else:
                x_near = float(bot_pts[0, 0])

            top_b = pts_arr[min(4, len(pts_arr) - 1)]
            bot_b = pts_arr[0]
            cand_hdg = math.atan2(
                -(float(top_b[0]) - float(bot_b[0])),
                max(1e-3, -(float(top_b[1]) - float(bot_b[1]))),
            )

            candidates.append(
                {
                    "pts": pts_arr,
                    "x_near": x_near,
                    "x_bot": float(np.median(bot_pts[:, 0])),
                    "y_min": y_min,
                    "y_max": y_max,
                    "y_span": y_span,
                    "fwd_reach": (_BEV_H - 1.0) - y_min,
                    "cand_hdg": cand_hdg,
                    "span": span,
                    "arc_len": arc_len,
                    "row_continuity": row_continuity,
                    "cam_continuity": cam_continuity,
                    "is_dashed": is_dashed,
                    "is_solid": is_solid,
                    "fill_ratio": min(1.0, arc_len / _ARC_NORM),
                    "total_px": cand["total_px"],
                    "fit_rms": fit_rms,
                }
            )

        return candidates

    def _offset_2d_normal(self, pts: np.ndarray, d_right_px: float) -> np.ndarray:
        """Offset a 2D BEV polyline perpendicular to its tangent (+d = shift RIGHT, -d = LEFT)."""
        diffs = np.diff(pts, axis=0)
        cum_s = np.concatenate([[0.0], np.cumsum(np.hypot(diffs[:, 0], diffs[:, 1]))])
        if float(cum_s[-1]) < 1e-3:
            out = pts.astype(np.float64).copy()
            out[:, 0] += d_right_px
            return out
        px, py = self._fit_quad_s(
            cum_s, pts[:, 0], pts[:, 1], np.ones(len(pts), dtype=np.float64)
        )
        t = cum_s / _ARC_NORM
        dxdt = 2.0 * px[0] * t + px[1]
        dydt = 2.0 * py[0] * t + py[1]
        spd = np.hypot(dxdt, dydt)
        spd = np.where(spd < 1e-4, 1.0, spd)
        out = np.empty_like(pts, dtype=np.float64)
        out[:, 0] = pts[:, 0] + d_right_px * (-dydt / spd)
        out[:, 1] = pts[:, 1] + d_right_px * (dxdt / spd)
        return out

    def _pair_parallel_std(
        self, cand_a: dict[str, Any], cand_b: dict[str, Any]
    ) -> float | None:
        pa = cand_a["pts"]
        pb = cand_b["pts"]
        y_hi = min(float(pa[:, 1].max()), float(pb[:, 1].max()))
        y_lo = max(float(pa[:, 1].min()), float(pb[:, 1].min()), 0.30 * _BEV_H)
        if y_hi - y_lo < 15.0:
            return None
        sel = (pa[:, 1] >= y_lo) & (pa[:, 1] <= y_hi)
        pts_a = pa[sel]
        if len(pts_a) < 2:
            return None
        dists = np.min(
            np.hypot(pts_a[:, None, 0] - pb[None, :, 0], pts_a[:, None, 1] - pb[None, :, 1]),
            axis=1,
        )
        return float(np.std(dists))

    @staticmethod
    def _clamp_center_within_borders(
        center_pts: np.ndarray,
        left_pts: np.ndarray | None,
        right_pts: np.ndarray | None,
    ) -> np.ndarray:
        """Trim any center points that cross outside left/right lane borders at matching y."""
        keep = len(center_pts)
        for idx, (xc, yc) in enumerate(center_pts):
            if idx < 2:
                continue
            if left_pts is not None and len(left_pts) >= 2:
                ly_min, ly_max = float(left_pts[:, 1].min()), float(left_pts[:, 1].max())
                if ly_min <= yc <= ly_max:
                    xl = float(np.interp(yc, left_pts[:, 1][::-1], left_pts[:, 0][::-1]))
                    if xc < xl - 4.0:
                        keep = min(keep, idx)
                        break
            if right_pts is not None and len(right_pts) >= 2:
                ry_min, ry_max = float(right_pts[:, 1].min()), float(right_pts[:, 1].max())
                if ry_min <= yc <= ry_max:
                    xr = float(np.interp(yc, right_pts[:, 1][::-1], right_pts[:, 0][::-1]))
                    if xc > xr + 4.0:
                        keep = min(keep, idx)
                        break
        return center_pts[: max(2, keep)]

    def _classify_and_fuse(
        self, candidates: list[dict[str, Any]]
    ) -> tuple[
        np.ndarray | None,
        np.ndarray | None,
        float,
        dict[str, Any] | None,
        int,
        float,
        str,
        float,
        float,
    ]:
        active_w_px = (
            self._est_road_w_px if self._est_road_w_px is not None else _DEFAULT_ROAD_W_PX
        )
        px_per_m = active_w_px / self.cfg.lane_width_m

        if not candidates:
            return None, None, 0.6, None, 0, 0.5, "none", px_per_m, active_w_px

        bev_cx = 0.5 * _BEV_W
        prev_x_near = (
            float(np.polyval(self._smooth_px, 0.15)) if self._smooth_px is not None else None
        )
        prev_hdg = self._prev_hdg
        corridor_half = (
            (0.95 + 0.15 * self._held_frames) * active_w_px
            if (prev_x_near is not None and self._held_frames <= 2)
            else None
        )

        if self._triplet_locked and self._est_road_w_px is not None:
            w_min = 0.72 * active_w_px
            w_max = 1.28 * active_w_px
        elif self._est_road_w_px is not None and self._triplet_count > 0:
            w_min = 0.65 * active_w_px
            w_max = 1.40 * active_w_px
        else:
            w_min = 48.0
            w_max = 185.0
        sep_min = 0.32 * active_w_px if self._est_road_w_px is not None else 22.0
        sep_max = 0.68 * active_w_px if self._est_road_w_px is not None else 96.0

        def _is_mid_match(c: dict[str, Any]) -> bool:
            if prev_x_near is None or not self._mid_locked:
                return False
            if abs(c["x_near"] - prev_x_near) > 0.22 * active_w_px:
                return False
            if prev_hdg is not None and abs(c["cand_hdg"] - prev_hdg) > 0.45:
                return False
            return True

        hypotheses: list[
            tuple[
                float,
                str,
                dict[str, Any] | None,
                dict[str, Any] | None,
                dict[str, Any] | None,
                float | None,
                float,
                int,
                float,
            ]
        ] = []

        def _score_hypothesis(
            bonus: float,
            kind: str,
            left_c: dict[str, Any] | None,
            center_c: dict[str, Any] | None,
            right_c: dict[str, Any] | None,
            obs_w_px: float | None,
            x_near_h: float,
            n_bound: int,
        ) -> None:
            used = [x for x in (left_c, center_c, right_c) if x is not None]
            if kind != "triplet" and corridor_half is not None and prev_x_near is not None:
                if abs(x_near_h - prev_x_near) > corridor_half:
                    return
            max_reach = max((x["fwd_reach"] for x in used), default=0.0)
            min_reach = min((x["fwd_reach"] for x in used), default=0.0)
            in_turn = prev_hdg is not None and abs(prev_hdg) > 0.28
            if max_reach < (46.0 if in_turn else 68.0):
                return
            if self._smooth_px is None and len(used) == 2 and min_reach < 45.0 and max_reach < 80.0:
                return
            if self._l_range_bev is not None and self._clutter_blobs >= 2:
                w_chk = obs_w_px if obs_w_px is not None else active_w_px
                sample_specs: list[tuple[np.ndarray, float]] = []
                if center_c is not None:
                    sample_specs.append((center_c["pts"], -0.25 * w_chk))
                    sample_specs.append((center_c["pts"], +0.25 * w_chk))
                else:
                    if left_c is not None:
                        sample_specs.append((left_c["pts"], +0.25 * w_chk))
                    if right_c is not None:
                        sample_specs.append((right_c["pts"], -0.25 * w_chk))
                strip_meds: list[float] = []
                all_v: list[np.ndarray] = []
                for ref_pts, of in sample_specs:
                    if len(ref_pts) < 2:
                        continue
                    idx_s = np.linspace(0, len(ref_pts) - 1, min(10, len(ref_pts))).astype(int)
                    sp = ref_pts[idx_s]
                    d_xy = np.gradient(sp, axis=0)
                    dn = np.hypot(d_xy[:, 0], d_xy[:, 1])
                    dn = np.where(dn < 1e-4, 1.0, dn)
                    nx = -d_xy[:, 1] / dn
                    ny = d_xy[:, 0] / dn
                    sx = np.round(sp[:, 0] + of * nx).astype(int)
                    sy = np.round(sp[:, 1] + of * ny).astype(int)
                    ok_m = (sx >= 3) & (sx < _BEV_W - 3) & (sy >= 3) & (sy < _BEV_H - 3)
                    if np.any(ok_m):
                        vs = self._l_range_bev[sy[ok_m], sx[ok_m]]
                        strip_meds.append(float(np.median(vs)))
                        all_v.append(vs)
                if all_v:
                    med_all = float(np.median(np.concatenate(all_v)))
                    max_strip = max(strip_meds)
                    if med_all > 32.0 or max_strip > 44.0:
                        return

            mean_hdg = float(np.mean([x["cand_hdg"] for x in used])) if used else 0.0
            if prev_hdg is not None and self._held_frames <= 2 and kind != "triplet":
                if abs(mean_hdg - prev_hdg) > 0.68:
                    return

            if obs_w_px is not None and self._est_road_w_px is not None:
                w_score = max(0.0, 1.0 - abs(obs_w_px - active_w_px) / (0.45 * active_w_px))
            elif obs_w_px is not None:
                w_score = 0.85
            else:
                w_score = 0.55
            mean_rms = float(np.mean([x.get("fit_rms", 0.0) for x in used])) if used else 0.0
            cost = bonus + 0.14 * mean_rms
            if center_c is not None and _is_mid_match(center_c):
                cost -= 0.55
            if obs_w_px is not None and self._est_road_w_px is not None:
                cost += 0.85 * abs(obs_w_px - active_w_px) / active_w_px
            if prev_x_near is not None:
                jump_w = 2.0 if kind == "triplet" else 2.5
                cost += jump_w * abs(x_near_h - prev_x_near) / active_w_px
                if prev_hdg is not None:
                    hdg_w = 0.25 if kind == "triplet" else 0.55
                    cost += hdg_w * abs(mean_hdg - prev_hdg)
            else:
                cost += 1.2 * abs(x_near_h - bev_cx) / active_w_px
            hypotheses.append(
                (cost, kind, left_c, center_c, right_c, obs_w_px, w_score, n_bound, x_near_h)
            )

        n_c = len(candidates)
        for i in range(n_c):
            for j in range(i + 1, n_c):
                ci, cj = candidates[i], candidates[j]
                left_c, right_c = (ci, cj) if ci["x_near"] <= cj["x_near"] else (cj, ci)
                w_obs = right_c["x_near"] - left_c["x_near"]
                min_edge_cont = min(left_c["row_continuity"], right_c["row_continuity"])
                if w_min <= w_obs <= w_max and min_edge_cont >= 0.62:
                    p_std = self._pair_parallel_std(left_c, right_c)
                    if p_std is None or p_std < 0.34 * w_obs:
                        mid_x = 0.5 * (left_c["x_near"] + right_c["x_near"])
                        matched_center: dict[str, Any] | None = None
                        has_skew_inner_solid = False

                        for k, ck in enumerate(candidates):
                            if k == i or k == j:
                                continue
                            if (
                                left_c["x_near"] + 0.16 * w_obs
                                < ck["x_near"]
                                < right_c["x_near"] - 0.16 * w_obs
                            ):
                                if abs(ck["x_near"] - mid_x) <= 0.24 * w_obs:
                                    if matched_center is None or abs(ck["x_near"] - mid_x) < abs(
                                        matched_center["x_near"] - mid_x
                                    ):
                                        matched_center = ck
                                elif ck["is_solid"]:
                                    has_skew_inner_solid = True

                        if matched_center is not None and not has_skew_inner_solid:
                            if p_std is None or p_std < 0.33 * w_obs:
                                _score_hypothesis(
                                    -2.5,
                                    "triplet",
                                    left_c,
                                    matched_center,
                                    right_c,
                                    w_obs,
                                    mid_x,
                                    2,
                                )
                        elif (
                            not left_c["is_dashed"]
                            and not right_c["is_dashed"]
                            and not has_skew_inner_solid
                            and (p_std is None or p_std < 0.28 * w_obs)
                        ):
                            _score_hypothesis(
                                -1.2,
                                "solid_pair",
                                left_c,
                                None,
                                right_c,
                                w_obs,
                                mid_x,
                                2,
                            )

                sep = abs(ci["x_near"] - cj["x_near"])
                if sep_min <= sep <= sep_max:
                    p_std = self._pair_parallel_std(ci, cj)
                    if p_std is None or p_std < 0.28 * (2.0 * sep):
                        cand_pairs: list[tuple[dict[str, Any], dict[str, Any], float]] = []
                        if ci["is_dashed"] != cj["is_dashed"]:
                            dashed_c = ci if ci["is_dashed"] else cj
                            solid_c = cj if ci["is_dashed"] else ci
                            if solid_c["is_solid"] or solid_c["row_continuity"] >= 0.65:
                                cand_pairs.append((dashed_c, solid_c, -1.20))
                        elif _is_mid_match(ci) and not _is_mid_match(cj):
                            cand_pairs.append((ci, cj, -1.15))
                        elif _is_mid_match(cj) and not _is_mid_match(ci):
                            cand_pairs.append((cj, ci, -1.15))
                        elif (
                            self._triplet_locked
                            and self._est_road_w_px is not None
                            and 0.36 * active_w_px <= sep <= 0.62 * active_w_px
                        ):
                            for mid_try, edge_try in ((ci, cj), (cj, ci)):
                                x_missing = 2.0 * mid_try["x_near"] - edge_try["x_near"]
                                bns = -0.90
                                if 32.0 <= x_missing <= _BEV_W - 32.0:
                                    bns += 0.95
                                elif x_missing < 18.0 or x_missing > _BEV_W - 18.0:
                                    bns -= 0.25
                                if mid_try["cam_continuity"] + 0.06 < edge_try["cam_continuity"]:
                                    bns -= 0.20
                                cand_pairs.append((mid_try, edge_try, bns))

                        for mid_c, edge_c, bns in cand_pairs:
                            if edge_c["x_near"] < mid_c["x_near"]:
                                _score_hypothesis(
                                    bns,
                                    "dashed_solid",
                                    edge_c,
                                    mid_c,
                                    None,
                                    2.0 * sep,
                                    mid_c["x_near"],
                                    1,
                                )
                            else:
                                _score_hypothesis(
                                    bns,
                                    "dashed_solid",
                                    None,
                                    mid_c,
                                    edge_c,
                                    2.0 * sep,
                                    mid_c["x_near"],
                                    1,
                                )

        for cand in candidates:
            if self._smooth_px is None:
                if (
                    cand["fwd_reach"] < 95.0
                    or cand["fit_rms"] > 4.5
                    or cand["row_continuity"] < 0.78
                    or self._clutter_blobs >= 3
                ):
                    continue
            elif self._clutter_blobs >= 5:
                continue

            if cand["is_dashed"] or _is_mid_match(cand):
                b_single = -0.35 if _is_mid_match(cand) else 0.0
                _score_hypothesis(b_single, "single", None, cand, None, None, cand["x_near"], 1)
            else:
                _score_hypothesis(
                    0.0,
                    "single",
                    cand,
                    None,
                    None,
                    None,
                    cand["x_near"] + 0.5 * active_w_px,
                    1,
                )
                _score_hypothesis(
                    0.0,
                    "single",
                    None,
                    None,
                    cand,
                    None,
                    cand["x_near"] - 0.5 * active_w_px,
                    1,
                )

        if not hypotheses:
            return None, None, 0.6, None, 0, 0.5, "none", px_per_m, active_w_px

        hypotheses.sort(key=lambda h: h[0])
        _, best_kind, left_cand, center_cand, right_cand, obs_w_px, width_score, n_bound, best_x_near = hypotheses[0]

        if prev_x_near is not None:
            if best_kind == "triplet":
                if self._held_frames <= 1:
                    max_trip_jump = (0.48 + 0.25 * self._held_frames) * active_w_px
                    if abs(best_x_near - prev_x_near) > max_trip_jump:
                        return None, None, 0.6, None, 0, 0.5, "rejected", px_per_m, active_w_px
            elif not (self._held_frames >= 1 and best_kind == "dashed_solid"):
                max_jump_px = (0.50 + 0.22 * self._held_frames) * active_w_px
                if abs(best_x_near - prev_x_near) > max_jump_px:
                    return None, None, 0.6, None, 0, 0.5, "rejected", px_per_m, active_w_px

        if center_cand is not None:
            self._mid_locked = True
            self._mid_miss = 0
        else:
            self._mid_miss += 1
            if self._mid_miss > self.cfg.hold_frames:
                self._mid_locked = False

        if (
            best_kind == "triplet"
            and obs_w_px is not None
            and center_cand is not None
            and left_cand is not None
            and right_cand is not None
        ):
            clamped_w = float(np.clip(obs_w_px, 48.0, 185.0))
            mid_sym = abs(
                (center_cand["x_near"] - left_cand["x_near"])
                - (right_cand["x_near"] - center_cand["x_near"])
            ) / max(1.0, obs_w_px)
            if mid_sym <= 0.24:
                self._triplet_count += 1
                if not self._triplet_locked or self._est_road_w_px is None:
                    self._est_road_w_px = (
                        clamped_w
                        if self._est_road_w_px is None
                        else 0.35 * clamped_w + 0.65 * self._est_road_w_px
                    )
                    if self._triplet_count >= 3:
                        self._triplet_locked = True
                elif 0.82 <= obs_w_px / self._est_road_w_px <= 1.18:
                    self._est_road_w_px = 0.08 * clamped_w + 0.92 * self._est_road_w_px
        elif not self._triplet_locked and obs_w_px is not None and (
            best_kind == "solid_pair"
            or (best_kind == "dashed_solid" and self._est_road_w_px is None)
        ):
            clamped_w = float(np.clip(obs_w_px, 48.0, 185.0))
            if self._est_road_w_px is None:
                self._est_road_w_px = clamped_w
            else:
                self._est_road_w_px = 0.20 * clamped_w + 0.80 * self._est_road_w_px

        active_w_px = (
            self._est_road_w_px if self._est_road_w_px is not None else _DEFAULT_ROAD_W_PX
        )
        px_per_m = active_w_px / self.cfg.lane_width_m

        curves: list[tuple[np.ndarray, float]] = []
        left_pts = left_cand["pts"].astype(np.float64) if left_cand is not None else None
        right_pts = right_cand["pts"].astype(np.float64) if right_cand is not None else None
        center_pts: np.ndarray | None = None
        if center_cand is not None:
            center_pts = self._clamp_center_within_borders(
                center_cand["pts"].astype(np.float64), left_pts, right_pts
            )

        if self.cfg.lane_mode == "road":
            if center_pts is not None:
                w_c = 1.6 if best_kind == "triplet" else 1.2
                curves.append((center_pts, w_c))
            if left_pts is not None:
                curves.append((self._offset_2d_normal(left_pts, +0.5 * active_w_px), 1.0))
            if right_pts is not None:
                curves.append((self._offset_2d_normal(right_pts, -0.5 * active_w_px), 1.0))
        else:
            shift_px = (
                +0.25 * active_w_px
                if self.cfg.lane_mode == "right_lane"
                else -0.25 * active_w_px
            )
            if center_pts is not None:
                curves.append((self._offset_2d_normal(center_pts, shift_px), 1.4))
            if left_pts is not None:
                curves.append(
                    (self._offset_2d_normal(left_pts, +0.5 * active_w_px + shift_px), 1.0)
                )
            if right_pts is not None:
                curves.append(
                    (self._offset_2d_normal(right_pts, -0.5 * active_w_px + shift_px), 1.0)
                )

        all_s: list[np.ndarray] = []
        all_x: list[np.ndarray] = []
        all_y: list[np.ndarray] = []
        all_w: list[float] = []
        max_s = 0.0
        for cpts, cw in curves:
            if len(cpts) < 2:
                continue
            s0 = max(0.0, (_BEV_H - 1.0) - float(cpts[0, 1]))
            diffs = np.diff(cpts, axis=0)
            s = s0 + np.concatenate([[0.0], np.cumsum(np.hypot(diffs[:, 0], diffs[:, 1]))])
            max_s = max(max_s, float(s[-1]))
            all_s.append(s)
            all_x.append(cpts[:, 0])
            all_y.append(cpts[:, 1])
            all_w.append(cw)

        if not all_s or max_s < 20.0:
            return None, None, 0.6, None, 0, 0.5, "none", px_per_m, active_w_px

        s_arr = np.concatenate(all_s)
        x_arr = np.concatenate(all_x)
        y_arr = np.concatenate(all_y)
        w_arr = np.concatenate([np.full(len(s), cw, dtype=np.float64) for s, cw in zip(all_s, all_w)])
        raw_px, raw_py = self._fit_quad_s(s_arr, x_arr, y_arr, w_arr)
        raw_t_max = float(np.clip(max_s / _ARC_NORM, 0.14, 0.92))

        best_span = 0
        for cand in (left_cand, center_cand, right_cand):
            if cand is not None:
                best_span = max(best_span, int(cand["span"]))

        debug_pts = {
            "left_bev": left_cand["pts"] if left_cand is not None else None,
            "right_bev": right_cand["pts"] if right_cand is not None else None,
            "center_seen": center_cand is not None,
            "center_dashed": bool(center_cand["is_dashed"]) if center_cand is not None else False,
            "n_boundaries": n_bound,
            "best_span": best_span,
        }
        return (
            raw_px,
            raw_py,
            raw_t_max,
            debug_pts,
            n_bound,
            width_score,
            best_kind,
            px_per_m,
            active_w_px,
        )

    def _bev_pts_to_orig_px(
        self,
        bev_pts: np.ndarray,
        orig_w: int,
        orig_h: int,
    ) -> np.ndarray:
        pts = bev_pts.reshape(-1, 1, 2).astype(np.float32)
        proc_pts = cv2.perspectiveTransform(pts, self._H_inv).reshape(-1, 2)
        scale_x = orig_w / float(self.cfg.proc_width)
        scale_y = orig_h / float(self.cfg.proc_height)
        orig_pts = np.empty_like(proc_pts)
        orig_pts[:, 0] = proc_pts[:, 0] * scale_x
        orig_pts[:, 1] = proc_pts[:, 1] * scale_y
        return np.round(orig_pts).astype(np.int32)

    def _update_outer_poly(
        self,
        obs_pts: np.ndarray | None,
        prev_px: np.ndarray | None,
        prev_py: np.ndarray | None,
        prev_tmax: float | None,
        held: int,
        center_bev_pts: np.ndarray | None,
        offset_px: float,
    ) -> tuple[np.ndarray | None, np.ndarray | None, float | None, int]:
        alpha = self.cfg.smoothing_alpha
        if obs_pts is not None and len(obs_pts) >= 2:
            pts_f = obs_pts.astype(np.float64)
            s0 = max(0.0, (_BEV_H - 1.0) - float(pts_f[0, 1]))
            diffs = np.diff(pts_f, axis=0)
            s = s0 + np.concatenate([[0.0], np.cumsum(np.hypot(diffs[:, 0], diffs[:, 1]))])
            if float(s[-1]) >= 18.0:
                rpx, rpy = self._fit_quad_s(
                    s, pts_f[:, 0], pts_f[:, 1], np.ones(len(pts_f), dtype=np.float64)
                )
                rtm = float(np.clip(float(s[-1]) / _ARC_NORM, 0.14, 0.92))
                if prev_px is not None and prev_py is not None:
                    npx = alpha * rpx + (1.0 - alpha) * prev_px
                    npy = alpha * rpy + (1.0 - alpha) * prev_py
                    ntm = 0.5 * rtm + 0.5 * (prev_tmax if prev_tmax is not None else rtm)
                else:
                    npx, npy, ntm = rpx, rpy, rtm
                return npx, npy, ntm, 0
        if (
            prev_px is not None
            and prev_py is not None
            and held < max(self.cfg.hold_frames, 12)
            and center_bev_pts is not None
            and len(center_bev_pts) >= 4
        ):
            est_pts = self._offset_2d_normal(center_bev_pts, offset_px)
            s0 = max(0.0, (_BEV_H - 1.0) - float(est_pts[0, 1]))
            diffs = np.diff(est_pts, axis=0)
            s = s0 + np.concatenate([[0.0], np.cumsum(np.hypot(diffs[:, 0], diffs[:, 1]))])
            rpx, rpy = self._fit_quad_s(
                s, est_pts[:, 0], est_pts[:, 1], np.ones(len(est_pts), dtype=np.float64)
            )
            npx = 0.35 * rpx + 0.65 * prev_px
            npy = 0.35 * rpy + 0.65 * prev_py
            return npx, npy, prev_tmax, held + 1
        return None, None, None, 0

    def _eval_outer_orig_px(
        self,
        opx: np.ndarray | None,
        opy: np.ndarray | None,
        otmax: float | None,
        orig_w: int,
        orig_h: int,
    ) -> np.ndarray | None:
        if opx is None or opy is None:
            return None
        tm = float(otmax if otmax is not None else 0.7)
        td = np.linspace(0.0, tm, 20)
        bx = np.polyval(opx, td)
        by = np.polyval(opy, td)
        vp = (by >= 0.0) & (by <= _BEV_H - 1.0) & (bx >= -40.0) & (bx <= _BEV_W + 40.0)
        if vp.sum() < 2:
            return None
        orig_pts = self._bev_pts_to_orig_px(np.column_stack([bx[vp], by[vp]]), orig_w, orig_h)
        roi_y_px = int(round(self.cfg.roi_top_ratio * orig_h)) - 4
        in_img = (
            (orig_pts[:, 0] >= 0)
            & (orig_pts[:, 0] < orig_w)
            & (orig_pts[:, 1] >= roi_y_px)
            & (orig_pts[:, 1] < orig_h)
        )
        if in_img.sum() < 2:
            return None
        return orig_pts[in_img]

    def process(self, frame: Frame) -> LanePerceptionResult:
        """Detect lane center line and geometric cues from a single FPV Frame."""
        orig_h, orig_w = frame.image.shape[:2]
        small = cv2.resize(
            frame.image,
            (self.cfg.proc_width, self.cfg.proc_height),
            interpolation=cv2.INTER_AREA,
        )
        mask, polarity = self._segment_markings(small)
        bev = cv2.warpPerspective(mask, self._H, (_BEV_W, _BEV_H), flags=cv2.INTER_NEAREST)
        L_small = cv2.cvtColor(small, cv2.COLOR_BGR2Lab)[:, :, 0]
        L_bev = cv2.warpPerspective(L_small, self._H, (_BEV_W, _BEV_H), flags=cv2.INTER_LINEAR)
        k_tex = cv2.getStructuringElement(cv2.MORPH_RECT, (11, 11))
        self._l_range_bev = (
            cv2.dilate(L_bev, k_tex).astype(np.float32)
            - cv2.erode(L_bev, k_tex).astype(np.float32)
        )
        candidates = self._extract_bev_candidates(bev, mask)
        (
            raw_px,
            raw_py,
            raw_t_max,
            debug_pts,
            n_bound,
            width_score,
            best_kind,
            px_per_m,
            active_w_px,
        ) = self._classify_and_fuse(candidates)

        roi_orig = np.column_stack(
            [self._roi_poly_norm[:, 0] * orig_w, self._roi_poly_norm[:, 1] * orig_h]
        ).astype(np.int32)

        if raw_px is not None and raw_py is not None:
            self._last_px_per_m = px_per_m
            center_seen = bool(debug_pts and debug_pts.get("center_seen"))
            center_is_dashed = bool(debug_pts and debug_pts.get("center_dashed"))
            if best_kind == "single" and not (center_seen and self._mid_locked and center_is_dashed):
                self._single_only_frames += 1
            else:
                self._single_only_frames = 0
            raw_conf = min(
                1.0,
                0.35 + 0.35 * min(1.0, n_bound / 2.0) + 0.30 * width_score,
            )
            if best_kind == "dashed_solid":
                raw_conf = min(1.0, max(raw_conf, 0.75))
            elif best_kind == "single":
                best_span = int(debug_pts.get("best_span", 0)) if debug_pts else 0
                if self._smooth_px is None and best_span < 50:
                    raw_conf = min(raw_conf, 0.25)
                elif center_seen and self._mid_locked and (
                    center_is_dashed or self._single_only_frames <= 12
                ):
                    raw_conf = min(max(raw_conf, 0.66), 0.72)
                else:
                    raw_conf = min(raw_conf, 0.58)
                    if self._single_only_frames > 12:
                        raw_conf *= 0.90 ** (self._single_only_frames - 12)

            if self._smooth_px is not None and self._smooth_py is not None:
                if best_kind == "single" and not center_seen:
                    prev_c = float(self._smooth_px[2])
                    raw_c = float(raw_px[2])
                    max_shift_px = 0.25 * active_w_px
                    if abs(raw_c - prev_c) > max_shift_px:
                        raw_px = raw_px.copy()
                        raw_px[2] = prev_c + math.copysign(max_shift_px, raw_c - prev_c)

                raw_dx = 2.0 * float(raw_px[0]) * 0.15 + float(raw_px[1])
                raw_dy = 2.0 * float(raw_py[0]) * 0.15 + float(raw_py[1])
                raw_hdg = math.atan2(-raw_dx, max(1e-3, -raw_dy))

                alpha_pos = (
                    0.55 * self.cfg.smoothing_alpha
                    if (best_kind == "single" and not center_seen)
                    else self.cfg.smoothing_alpha
                )
                alpha_shape = (
                    max(self.cfg.smoothing_alpha, 0.72)
                    if abs(raw_hdg) > 0.25
                    else self.cfg.smoothing_alpha
                )
                a_vec = np.array([alpha_shape, alpha_shape, alpha_pos], dtype=np.float64)
                self._smooth_px = a_vec * raw_px + (1.0 - a_vec) * self._smooth_px
                self._smooth_py = a_vec * raw_py + (1.0 - a_vec) * self._smooth_py
                if self._smooth_t_max is None:
                    self._smooth_t_max = raw_t_max
                elif raw_t_max < self._smooth_t_max:
                    self._smooth_t_max = 0.70 * raw_t_max + 0.30 * self._smooth_t_max
                else:
                    self._smooth_t_max = 0.25 * raw_t_max + 0.75 * self._smooth_t_max
            else:
                self._smooth_px = raw_px
                self._smooth_py = raw_py
                self._smooth_t_max = raw_t_max

            self._last_conf = raw_conf
            self._held_frames = 0
            self._state = "TRACKING"
        else:
            if self._smooth_px is not None and self._held_frames < self.cfg.hold_frames:
                self._held_frames += 1
                self._last_conf = max(0.05, self._last_conf * 0.82)
                self._state = "HOLDING"
                self._l_held += 1
                self._r_held += 1
            else:
                self._smooth_px = None
                self._smooth_py = None
                self._smooth_t_max = None
                self._smooth_l_px = None
                self._smooth_l_py = None
                self._smooth_l_tmax = None
                self._l_held = 0
                self._smooth_r_px = None
                self._smooth_r_py = None
                self._smooth_r_tmax = None
                self._r_held = 0
                self._last_conf = 0.0
                self._held_frames = 0
                self._single_only_frames = 0
                self._mid_locked = False
                self._mid_miss = 0
                self._prev_hdg = None
                self._state = "LOST"
                return LanePerceptionResult(
                    valid=False,
                    confidence=0.0,
                    center_line_px=None,
                    offset_m=0.0,
                    heading_rad=0.0,
                    curvature=0.0,
                    debug_info={
                        "left_line_px": None,
                        "right_line_px": None,
                        "roi_polygon_px": roi_orig,
                        "polarity_used": polarity,
                        "n_boundaries": 0,
                        "held_frames": 0,
                        "state": self._state,
                        "match_kind": best_kind,
                    },
                )

        px = self._smooth_px
        py = self._smooth_py
        assert px is not None and py is not None
        t_max = float(self._smooth_t_max if self._smooth_t_max is not None else 0.85)
        px_per_m_use = self._last_px_per_m
        bev_cx = 0.5 * _BEV_W

        t_near = 0.15
        x_near = float(np.polyval(px, t_near))
        offset_m = (bev_cx - x_near) / px_per_m_use
        dx_dt = 2.0 * float(px[0]) * t_near + float(px[1])
        dy_dt = 2.0 * float(py[0]) * t_near + float(py[1])
        heading_rad = math.atan2(-dx_dt, max(1e-3, -dy_dt))
        self._prev_hdg = heading_rad

        t_k = min(0.42, 0.65 * t_max)
        dx_k = 2.0 * float(px[0]) * t_k + float(px[1])
        dy_k = 2.0 * float(py[0]) * t_k + float(py[1])
        spd_k = max(1e-3, math.hypot(dx_k, dy_k))
        kappa_px = (
            2.0
            * (float(py[1]) * float(px[0]) - float(px[1]) * float(py[0]))
            / (spd_k**3)
        )
        curvature = float(np.clip(kappa_px * px_per_m_use, -6.0, 6.0))

        t_draw = np.linspace(0.0, t_max, 24)
        bev_x = np.polyval(px, t_draw)
        bev_y = np.polyval(py, t_draw)
        valid_pt = (
            (bev_y >= 0.0)
            & (bev_y <= _BEV_H - 1.0)
            & (bev_x >= -60.0)
            & (bev_x <= _BEV_W + 60.0)
        )
        bev_pts = (
            np.column_stack([bev_x[valid_pt], bev_y[valid_pt]])
            if valid_pt.sum() >= 2
            else np.column_stack([bev_x, np.clip(bev_y, 0.0, _BEV_H - 1.0)])
        )
        center_px = self._bev_pts_to_orig_px(bev_pts, orig_w, orig_h)
        fwd_top_y = float(np.min(bev_y[valid_pt])) if valid_pt.any() else 0.0
        vis_fwd_ratio = float(np.clip((_BEV_H - 1.0 - fwd_top_y) / (_BEV_H - 1.0), 0.0, 1.0))

        if raw_px is not None and debug_pts is not None:
            (
                self._smooth_l_px,
                self._smooth_l_py,
                self._smooth_l_tmax,
                self._l_held,
            ) = self._update_outer_poly(
                debug_pts["left_bev"],
                self._smooth_l_px,
                self._smooth_l_py,
                self._smooth_l_tmax,
                self._l_held,
                bev_pts,
                -0.5 * active_w_px,
            )
            (
                self._smooth_r_px,
                self._smooth_r_py,
                self._smooth_r_tmax,
                self._r_held,
            ) = self._update_outer_poly(
                debug_pts["right_bev"],
                self._smooth_r_px,
                self._smooth_r_py,
                self._smooth_r_tmax,
                self._r_held,
                bev_pts,
                +0.5 * active_w_px,
            )

        left_px = self._eval_outer_orig_px(
            self._smooth_l_px, self._smooth_l_py, self._smooth_l_tmax, orig_w, orig_h
        )
        right_px = self._eval_outer_orig_px(
            self._smooth_r_px, self._smooth_r_py, self._smooth_r_tmax, orig_w, orig_h
        )

        return LanePerceptionResult(
            valid=True,
            confidence=round(float(self._last_conf), 4),
            center_line_px=center_px,
            offset_m=float(offset_m),
            heading_rad=float(heading_rad),
            curvature=curvature,
            debug_info={
                "left_line_px": left_px,
                "right_line_px": right_px,
                "roi_polygon_px": roi_orig,
                "polarity_used": polarity,
                "n_boundaries": n_bound if raw_px is not None else 0,
                "held_frames": self._held_frames,
                "state": self._state,
                "match_kind": best_kind if raw_px is not None else "holding",
                "visible_fwd_ratio": round(vis_fwd_ratio, 3),
            },
        )
