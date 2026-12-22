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
_BEV_LEFT_X = 48.0
_BEV_RIGHT_X = 192.0
_BEV_LANE_PX = _BEV_RIGHT_X - _BEV_LEFT_X  # 144 px nominal BEV span
_DEFAULT_ROAD_W_PX = 115.0
_Y_NEAR_BEV = _BEV_H - 36.0
_S_NEAR_BEV = (_BEV_H - 1.0 - _Y_NEAR_BEV) / (_BEV_H - 1.0)


class LaneDetector:
    """Color-agnostic PerceptionStage using local stripe contrast + BEV geometry."""

    def __init__(self, cfg: PerceptionConfig | None = None) -> None:
        self.cfg = cfg or PerceptionConfig()
        self._px_per_m = _BEV_LANE_PX / self.cfg.lane_width_m
        self._max_fwd_m = (_BEV_H - 1.0) / self._px_per_m
        self._H, self._H_inv, self._roi_poly_norm = self._build_homography()

        self._state = "INIT"
        self._smooth_poly: np.ndarray | None = None
        self._last_conf = 0.0
        self._held_frames = 0
        self._ema_med_L: float | None = None
        self._active_polarity: str | None = None
        self._est_road_w_px: float | None = None
        self._triplet_locked: bool = False
        self._smooth_s_max: float | None = None
        self._last_px_per_m: float = self._px_per_m

    def reset(self) -> None:
        """Reset temporal smoothing, polarity hysteresis, and hold-frame state."""
        self._state = "INIT"
        self._smooth_poly = None
        self._last_conf = 0.0
        self._held_frames = 0
        self._ema_med_L = None
        self._active_polarity = None
        self._est_road_w_px = None
        self._triplet_locked = False
        self._smooth_s_max = None
        self._last_px_per_m = self._px_per_m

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
        roi = small_bgr[roi_y0:, :]
        if roi.size == 0:
            return np.zeros((proc_h, proc_w), dtype=np.uint8), "dark_on_light"

        lab = cv2.cvtColor(roi, cv2.COLOR_BGR2Lab)
        L = lab[:, :, 0]
        a = lab[:, :, 1].astype(np.float32)
        b = lab[:, :, 2].astype(np.float32)

        kw = max(15, (proc_w // 12) | 1)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (kw, 1))

        dark_resp = cv2.morphologyEx(L, cv2.MORPH_BLACKHAT, kernel).astype(np.float32)
        light_resp = cv2.morphologyEx(L, cv2.MORPH_TOPHAT, kernel).astype(np.float32)

        blur_a = cv2.blur(a, (kw, 1))
        blur_b = cv2.blur(b, (kw, 1))
        chroma_resp = 1.5 * np.hypot(a - blur_a, b - blur_b)

        rh, rw = L.shape
        patch = L[rh // 3 :, rw // 4 : (3 * rw) // 4]
        med_L = float(np.median(patch)) if patch.size > 0 else float(np.median(L))

        if self.cfg.track_polarity == "auto":
            if self._active_polarity is None or self._ema_med_L is None:
                self._ema_med_L = med_L
                self._active_polarity = "dark_on_light" if med_L >= 115.0 else "light_on_dark"
            else:
                self._ema_med_L = 0.08 * med_L + 0.92 * self._ema_med_L
                if self._ema_med_L < 95.0:
                    self._active_polarity = "light_on_dark"
                elif self._ema_med_L > 125.0:
                    self._active_polarity = "dark_on_light"
            polarity = self._active_polarity
        else:
            polarity = self.cfg.track_polarity

        thresh = self.cfg.contrast_threshold
        if polarity == "dark_on_light":
            stripe = np.maximum(dark_resp, 0.75 * chroma_resp)
            bg_L = cv2.morphologyEx(L, cv2.MORPH_CLOSE, kernel).astype(np.float32)
            on_road = (bg_L >= 0.52 * med_L) | (chroma_resp >= thresh)
            binary_roi = ((stripe >= thresh) & on_road).astype(np.uint8) * 255
        else:
            stripe = np.maximum(light_resp, chroma_resp)
            binary_roi = (stripe >= thresh).astype(np.uint8) * 255

        binary_roi = cv2.medianBlur(binary_roi, 3)
        if float((binary_roi > 0).mean()) > 0.30:
            return np.zeros((proc_h, proc_w), dtype=np.uint8), polarity

        full_mask = np.zeros((proc_h, proc_w), dtype=np.uint8)
        full_mask[roi_y0:, :] = binary_roi
        return full_mask, polarity

    def _pick_band_centroid(
        self,
        band: np.ndarray,
        x0: int,
        cur_x: float,
        min_band_px: int,
    ) -> tuple[float, float, int] | None:
        ys, xs = np.nonzero(band)
        if len(xs) < min_band_px:
            return None

        w_band = band.shape[1]
        col_counts = (band > 0).sum(axis=0)
        in_run = False
        runs: list[tuple[int, int, int]] = []
        run_start = 0
        for col in range(w_band):
            if col_counts[col] > 0:
                if not in_run:
                    in_run = True
                    run_start = col
            elif in_run:
                in_run = False
                runs.append((run_start, col - 1, int(col_counts[run_start:col].sum())))
        if in_run:
            runs.append((run_start, w_band - 1, int(col_counts[run_start:w_band].sum())))

        valid_runs = [r for r in runs if r[2] >= min_band_px]
        if valid_runs:
            best_run = min(valid_runs, key=lambda r: abs(0.5 * (r[0] + r[1]) + x0 - cur_x))
            r0, r1, _ = best_run
            sel = (xs >= r0) & (xs <= r1)
            xs_sel = xs[sel]
            ys_sel = ys[sel]
            if len(xs_sel) >= min_band_px:
                return float(xs_sel.mean() + x0), float(ys_sel.mean()), int(len(xs_sel))

        local_target = cur_x - x0
        near = np.abs(xs - local_target) <= 7.0
        if int(near.sum()) >= min_band_px:
            xs_n = xs[near]
            ys_n = ys[near]
            return float(xs_n.mean() + x0), float(ys_n.mean()), int(len(xs_n))

        return float(xs.mean() + x0), float(ys.mean()), int(len(xs))

    def _trace_from_seed(
        self,
        bev_mask: np.ndarray,
        start_x: int,
        start_band: int,
        n_bands: int,
        band_h: int,
        half_margin: int,
        min_band_px: int,
    ) -> tuple[list[tuple[float, float]], int]:
        pts_up: list[tuple[float, float]] = []
        pts_down: list[tuple[float, float]] = []
        total_px = 0

        cur_x = float(start_x)
        dx = 0.0
        empty_streak = 0
        for b in range(start_band, n_bands):
            y1 = _BEV_H - b * band_h
            y0 = max(0, y1 - band_h)
            pred_x = cur_x + dx if pts_up else cur_x
            x0 = max(0, int(round(pred_x - half_margin)))
            x1 = min(_BEV_W, int(round(pred_x + half_margin)))
            if x1 <= x0:
                break
            hit = self._pick_band_centroid(bev_mask[y0:y1, x0:x1], x0, pred_x, min_band_px)
            if hit is not None:
                mx, my_local, cnt = hit
                my = my_local + y0
                total_px += cnt
                if pts_up:
                    step_dx = float(np.clip(mx - pts_up[-1][0], -24.0, 24.0))
                    dx = 0.6 * step_dx + 0.4 * dx
                cur_x = mx
                pts_up.append((mx, my))
                empty_streak = 0
            else:
                empty_streak += 1
                cur_x = pred_x
                if empty_streak > 2:
                    break

        if start_band > 0 and pts_up:
            cur_x = pts_up[0][0]
            dx = 0.0
            empty_streak = 0
            for b in range(start_band - 1, -1, -1):
                y1 = _BEV_H - b * band_h
                y0 = max(0, y1 - band_h)
                pred_x = cur_x + dx if pts_down else cur_x
                x0 = max(0, int(round(pred_x - half_margin)))
                x1 = min(_BEV_W, int(round(pred_x + half_margin)))
                if x1 <= x0:
                    break
                hit = self._pick_band_centroid(bev_mask[y0:y1, x0:x1], x0, pred_x, min_band_px)
                if hit is not None:
                    mx, my_local, cnt = hit
                    my = my_local + y0
                    total_px += cnt
                    prev_x = pts_down[-1][0] if pts_down else pts_up[0][0]
                    step_dx = float(np.clip(mx - prev_x, -24.0, 24.0))
                    dx = 0.6 * step_dx + 0.4 * dx
                    cur_x = mx
                    pts_down.append((mx, my))
                    empty_streak = 0
                else:
                    empty_streak += 1
                    cur_x = pred_x
                    if empty_streak > 2:
                        break

        merged = list(reversed(pts_down)) + pts_up
        merged.sort(key=lambda p: p[1], reverse=True)
        return merged, total_px

    def _extract_bev_candidates(self, bev_mask: np.ndarray) -> list[dict[str, Any]]:
        n_bands = 16
        band_h = _BEV_H // n_bands
        half_margin = 16
        min_band_px = 4

        kernel_1d = np.ones(9, dtype=np.float32) / 9.0
        bot_hist = np.convolve(
            (bev_mask[_BEV_H // 2 :, :] > 0).sum(axis=0).astype(np.float32),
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

        for col in np.argsort(bot_hist)[::-1]:
            if bot_hist[col] < min_peak_val:
                break
            c = int(col)
            if all(abs(c - p[0]) >= min_peak_sep for p in seeds):
                seeds.append((c, 0))
            if len(seeds) >= 6:
                break

        if len(seeds) < 6:
            for col in np.argsort(mid_hist)[::-1]:
                if mid_hist[col] < min_peak_val:
                    break
                c = int(col)
                if all(abs(c - p[0]) >= min_peak_sep for p in seeds):
                    seeds.append((c, n_bands // 4))
                if len(seeds) >= 6:
                    break

        raw_candidates: list[dict[str, Any]] = []
        for start_x, start_band in seeds:
            pts, total_px = self._trace_from_seed(
                bev_mask, start_x, start_band, n_bands, band_h, half_margin, min_band_px
            )
            if len(pts) < 3:
                continue
            pts_arr = np.array(pts, dtype=np.float32)
            raw_candidates.append({"pts": pts_arr, "total_px": total_px})

        raw_candidates.sort(key=lambda c: (len(c["pts"]), c["total_px"]), reverse=True)
        deduped: list[dict[str, Any]] = []
        for cand in raw_candidates:
            pts_a = cand["pts"]
            ya = pts_a[:, 1]
            xa = pts_a[:, 0]
            duplicate = False
            for kept in deduped:
                pts_b = kept["pts"]
                yb = pts_b[:, 1]
                xb = pts_b[:, 0]
                y_lo = max(float(ya.min()), float(yb.min()))
                y_hi = min(float(ya.max()), float(yb.max()))
                if y_hi - y_lo >= 12.0:
                    ys_ov = np.linspace(y_lo, y_hi, 8)
                    xa_i = np.interp(ys_ov, ya[::-1], xa[::-1])
                    xb_i = np.interp(ys_ov, yb[::-1], xb[::-1])
                    if float(np.median(np.abs(xa_i - xb_i))) < 14.0:
                        duplicate = True
                        break
            if not duplicate:
                deduped.append(cand)

        candidates: list[dict[str, Any]] = []
        for cand in deduped:
            pts_arr = cand["pts"]
            ys_desc = pts_arr[:, 1]
            xs_desc = pts_arr[:, 0]
            y_min = int(max(0, round(float(ys_desc.min()))))
            y_max = int(min(_BEV_H - 1, round(float(ys_desc.max()))))
            span = max(1, y_max - y_min + 1)

            ys_asc = ys_desc[::-1]
            xs_asc = xs_desc[::-1]
            rows_probe = np.arange(y_min, y_max + 1, dtype=np.int32)
            xs_probe = np.interp(rows_probe, ys_asc, xs_asc)

            hits = np.zeros(len(rows_probe), dtype=bool)
            for idx, (ry, rx) in enumerate(zip(rows_probe, xs_probe)):
                xi = int(round(float(rx)))
                x0 = max(0, xi - 5)
                x1 = min(_BEV_W, xi + 6)
                if x1 > x0 and np.any(bev_mask[ry, x0:x1] > 0):
                    hits[idx] = True

            row_continuity = float(hits.mean())
            n_gaps = 0
            gap_len = 0
            seen_hit = False
            for h_flag in hits:
                if h_flag:
                    if seen_hit and gap_len >= 4:
                        n_gaps += 1
                    gap_len = 0
                    seen_hit = True
                elif seen_hit:
                    gap_len += 1

            is_dashed = (n_gaps >= 2 and row_continuity < 0.78) or (
                row_continuity < 0.68 and span >= 45
            )
            is_solid = (not is_dashed) and (row_continuity >= 0.78) and (span >= 28)

            bot_pts = pts_arr[: min(4, len(pts_arr))]
            if len(bot_pts) >= 2 and float(bot_pts[:, 1].max() - bot_pts[:, 1].min()) >= 6.0:
                slope, intercept = np.polyfit(bot_pts[:, 1], bot_pts[:, 0], deg=1)
                x_near = float(np.clip(slope * _Y_NEAR_BEV + intercept, -0.3 * _BEV_W, 1.3 * _BEV_W))
            else:
                x_near = float(bot_pts[0, 0])

            candidates.append(
                {
                    "pts": pts_arr,
                    "x_near": x_near,
                    "x_bot": float(np.median(bot_pts[:, 0])),
                    "y_min": float(y_min),
                    "y_max": float(y_max),
                    "span": span,
                    "row_continuity": row_continuity,
                    "is_dashed": is_dashed,
                    "is_solid": is_solid,
                    "fill_ratio": len(pts_arr) / float(n_bands),
                    "total_px": cand["total_px"],
                }
            )

        return candidates

    def _pair_parallel_std(self, cand_a: dict[str, Any], cand_b: dict[str, Any]) -> float | None:
        pa = cand_a["pts"]
        pb = cand_b["pts"]
        y_lo = max(float(pa[:, 1].min()), float(pb[:, 1].min()))
        y_hi = min(float(pa[:, 1].max()), float(pb[:, 1].max()))
        if y_hi - y_lo < 15.0:
            return None
        ys_ov = np.linspace(y_lo, y_hi, 8)
        xa = np.interp(ys_ov, pa[:, 1][::-1], pa[:, 0][::-1])
        xb = np.interp(ys_ov, pb[:, 1][::-1], pb[:, 0][::-1])
        return float(np.std(xb - xa))

    def _fit_poly_norm(
        self,
        ss: np.ndarray,
        uu: np.ndarray,
        weights: np.ndarray | None = None,
    ) -> np.ndarray:
        span_s = float(ss.max() - ss.min()) if len(ss) >= 2 else 0.0
        w = weights if weights is not None else np.ones_like(ss, dtype=np.float64)
        if len(ss) >= 4 and span_s >= 0.22:
            lam_a = 0.004 if span_s >= 0.40 else 0.025
            A = np.column_stack([ss * ss, ss, np.ones_like(ss)])
            AW = A * w[:, None]
            lhs = A.T @ AW + np.diag([lam_a, 1e-6, 1e-8])
            rhs = AW.T @ uu
            try:
                coeffs = np.linalg.solve(lhs, rhs)
            except np.linalg.LinAlgError:
                coeffs = np.polyfit(ss, uu, deg=2, w=w)
            coeffs[0] = float(np.clip(coeffs[0], -220.0, 220.0))
            return coeffs
        if len(ss) >= 2 and span_s >= 0.05:
            lin = np.polyfit(ss, uu, deg=1, w=w)
            return np.array([0.0, float(lin[0]), float(lin[1])], dtype=np.float64)
        return np.array([0.0, 0.0, float(np.average(uu, weights=w))], dtype=np.float64)

    def _offset_curve_normal(
        self,
        ss: np.ndarray,
        uu: np.ndarray,
        d_px: float,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Shift a BEV curve perpendicularly along its left-normal by d_px."""
        p_edge = self._fit_poly_norm(ss, uu)
        du_ds = 2.0 * p_edge[0] * ss + p_edge[1]
        dy_dx = du_ds / (_BEV_H - 1.0)
        norm = np.hypot(1.0, dy_dx)
        s_shift = np.clip(ss - (d_px / (_BEV_H - 1.0)) * (dy_dx / norm), 0.0, 1.0)
        u_shift = uu + d_px / norm
        return s_shift, u_shift

    def _classify_and_fuse(
        self, candidates: list[dict[str, Any]]
    ) -> tuple[np.ndarray | None, dict[str, Any] | None, int, float, str, float, float, float]:
        active_w_px = (
            self._est_road_w_px if self._est_road_w_px is not None else _DEFAULT_ROAD_W_PX
        )
        px_per_m = active_w_px / self.cfg.lane_width_m

        if not candidates:
            return None, None, 0, 0.5, "none", px_per_m, active_w_px, 0.5

        bev_cx = 0.5 * _BEV_W
        prev_x_near: float | None = None
        if self._smooth_poly is not None:
            prev_u_near = float(np.polyval(self._smooth_poly, _S_NEAR_BEV))
            prev_x_near = bev_cx - prev_u_near

        w_min = 0.65 * active_w_px if self._est_road_w_px is not None else 68.0
        w_max = 1.40 * active_w_px if self._est_road_w_px is not None else 178.0
        sep_min = 0.32 * active_w_px if self._est_road_w_px is not None else 36.0
        sep_max = 0.70 * active_w_px if self._est_road_w_px is not None else 92.0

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
            w_score = (
                max(0.0, 1.0 - abs(obs_w_px - active_w_px) / (0.45 * active_w_px))
                if obs_w_px is not None
                else 0.55
            )
            cost = bonus
            if obs_w_px is not None and self._est_road_w_px is not None:
                cost += 0.8 * abs(obs_w_px - active_w_px) / active_w_px
            if prev_x_near is not None:
                cost += 2.2 * abs(x_near_h - prev_x_near) / active_w_px
            else:
                cost += 0.45 * abs(x_near_h - bev_cx) / active_w_px
            hypotheses.append(
                (cost, kind, left_c, center_c, right_c, obs_w_px, w_score, n_bound, x_near_h)
            )

        n_c = len(candidates)
        for i in range(n_c):
            for j in range(i + 1, n_c):
                ci, cj = candidates[i], candidates[j]
                if ci["x_near"] <= cj["x_near"]:
                    left_c, right_c = ci, cj
                else:
                    left_c, right_c = cj, ci

                if not left_c["is_dashed"] and not right_c["is_dashed"]:
                    w_obs = right_c["x_near"] - left_c["x_near"]
                    if w_min <= w_obs <= w_max:
                        p_std = self._pair_parallel_std(left_c, right_c)
                        if p_std is None or p_std < 0.28 * w_obs:
                            mid_x = 0.5 * (left_c["x_near"] + right_c["x_near"])
                            min_edge_cont = min(left_c["row_continuity"], right_c["row_continuity"])
                            matched_center: dict[str, Any] | None = None
                            has_inner_solid = False

                            for k, ck in enumerate(candidates):
                                if k == i or k == j:
                                    continue
                                if (
                                    left_c["x_near"] + 0.18 * w_obs
                                    < ck["x_near"]
                                    < right_c["x_near"] - 0.18 * w_obs
                                ):
                                    if ck["is_dashed"] or ck["row_continuity"] < min_edge_cont - 0.08:
                                        if abs(ck["x_near"] - mid_x) <= 0.22 * w_obs:
                                            matched_center = ck
                                    elif ck["is_solid"]:
                                        has_inner_solid = True

                            if matched_center is not None:
                                if p_std is None or p_std < 0.25 * w_obs:
                                    _score_hypothesis(
                                        -2.2,
                                        "triplet",
                                        left_c,
                                        matched_center,
                                        right_c,
                                        w_obs,
                                        mid_x,
                                        2,
                                    )
                            elif not has_inner_solid:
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

                if ci["is_dashed"] != cj["is_dashed"]:
                    dashed_c = ci if ci["is_dashed"] else cj
                    solid_c = cj if ci["is_dashed"] else ci
                    if solid_c["is_solid"] or solid_c["row_continuity"] >= 0.65:
                        sep = abs(solid_c["x_near"] - dashed_c["x_near"])
                        if sep_min <= sep <= sep_max:
                            p_std = self._pair_parallel_std(dashed_c, solid_c)
                            if p_std is None or p_std < 0.25 * (2.0 * sep):
                                if solid_c["x_near"] < dashed_c["x_near"]:
                                    _score_hypothesis(
                                        -0.95,
                                        "dashed_solid",
                                        solid_c,
                                        dashed_c,
                                        None,
                                        2.0 * sep,
                                        dashed_c["x_near"],
                                        1,
                                    )
                                else:
                                    _score_hypothesis(
                                        -0.95,
                                        "dashed_solid",
                                        None,
                                        dashed_c,
                                        solid_c,
                                        2.0 * sep,
                                        dashed_c["x_near"],
                                        1,
                                    )

        for cand in candidates:
            if cand["is_dashed"]:
                _score_hypothesis(0.0, "single", None, cand, None, None, cand["x_near"], 1)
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
            return None, None, 0, 0.5, "none", px_per_m, active_w_px, 0.5

        hypotheses.sort(key=lambda h: h[0])
        _, best_kind, left_cand, center_cand, right_cand, obs_w_px, width_score, n_bound, best_x_near = hypotheses[0]

        if prev_x_near is not None and best_kind != "triplet":
            if not (self._held_frames >= 1 and best_kind == "dashed_solid"):
                max_jump_px = (0.55 + 0.25 * self._held_frames) * active_w_px
                if abs(best_x_near - prev_x_near) > max_jump_px:
                    return None, None, 0, 0.5, "rejected", px_per_m, active_w_px, 0.5

        if best_kind == "triplet" and obs_w_px is not None:
            clamped_w = float(np.clip(obs_w_px, 72.0, 175.0))
            if not self._triplet_locked or self._est_road_w_px is None:
                self._triplet_locked = True
                self._est_road_w_px = (
                    clamped_w
                    if self._est_road_w_px is None
                    else 0.20 * clamped_w + 0.80 * self._est_road_w_px
                )
            elif 0.80 <= obs_w_px / self._est_road_w_px <= 1.25:
                self._est_road_w_px = 0.08 * clamped_w + 0.92 * self._est_road_w_px
        elif not self._triplet_locked and obs_w_px is not None and (
            best_kind == "solid_pair"
            or (best_kind == "dashed_solid" and self._est_road_w_px is None)
        ):
            clamped_w = float(np.clip(obs_w_px, 72.0, 175.0))
            if self._est_road_w_px is None:
                self._est_road_w_px = clamped_w
            else:
                self._est_road_w_px = 0.15 * clamped_w + 0.85 * self._est_road_w_px

        active_w_px = (
            self._est_road_w_px if self._est_road_w_px is not None else _DEFAULT_ROAD_W_PX
        )
        px_per_m = active_w_px / self.cfg.lane_width_m

        sample_s: list[float] = []
        sample_u: list[float] = []
        sample_w: list[float] = []

        def _bev_to_norm(pts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
            ss = (_BEV_H - 1.0 - pts[:, 1]) / (_BEV_H - 1.0)
            uu = bev_cx - pts[:, 0]
            return ss, uu

        if self.cfg.lane_mode == "road":
            if best_kind == "dashed_solid" and center_cand is not None and (
                left_cand is not None or right_cand is not None
            ):
                cs, cu = _bev_to_norm(center_cand["pts"])
                edge_c = left_cand if left_cand is not None else right_cand
                assert edge_c is not None
                es, eu = _bev_to_norm(edge_c["pts"])
                sign = -1.0 if left_cand is not None else 1.0

                ov_lo = max(float(cs.min()), float(es.min()))
                ov_hi = min(float(cs.max()), float(es.max()))
                if ov_hi - ov_lo >= 0.05:
                    p_c = self._fit_poly_norm(cs, cu)
                    p_e = self._fit_poly_norm(es, eu)
                    s_ov = np.linspace(ov_lo, ov_hi, 8)
                    du_ds = 2.0 * p_e[0] * s_ov + p_e[1]
                    norm = np.hypot(1.0, du_ds / (_BEV_H - 1.0))
                    d_perp = float(np.median(np.abs(np.polyval(p_c, s_ov) - np.polyval(p_e, s_ov)) / norm))
                    d_mag = float(np.clip(d_perp, 0.35 * active_w_px, 0.75 * active_w_px))
                else:
                    d_mag = 0.5 * active_w_px

                es_sh, eu_sh = self._offset_curve_normal(es, eu, sign * d_mag)
                c_min, c_max = float(cs.min()), float(cs.max())
                in_c = (es >= c_min) & (es <= c_max)
                edge_w = np.where(in_c, 0.45, 0.75)

                sample_s.extend(cs.tolist())
                sample_u.extend(cu.tolist())
                sample_w.extend([1.5] * len(cs))
                sample_s.extend(es_sh.tolist())
                sample_u.extend(eu_sh.tolist())
                sample_w.extend(edge_w.tolist())
            else:
                if left_cand is not None and right_cand is not None:
                    ls, lu = _bev_to_norm(left_cand["pts"])
                    rs, ru = _bev_to_norm(right_cand["pts"])
                    p_l = self._fit_poly_norm(ls, lu)
                    p_r = self._fit_poly_norm(rs, ru)
                    ov_lo = max(float(ls.min()), float(rs.min()))
                    ov_hi = min(float(ls.max()), float(rs.max()))
                    if ov_hi - ov_lo >= 0.05:
                        s_grid = np.linspace(ov_lo, ov_hi, 10)
                        u_mid = 0.5 * (np.polyval(p_l, s_grid) + np.polyval(p_r, s_grid))
                        sample_s.extend(s_grid.tolist())
                        sample_u.extend(u_mid.tolist())
                        sample_w.extend([1.0] * len(s_grid))
                    l_ext = ls > ov_hi
                    if np.any(l_ext):
                        ls_sh, lu_sh = self._offset_curve_normal(ls[l_ext], lu[l_ext], -0.5 * active_w_px)
                        sample_s.extend(ls_sh.tolist())
                        sample_u.extend(lu_sh.tolist())
                        sample_w.extend([0.5] * len(ls_sh))
                    r_ext = rs > ov_hi
                    if np.any(r_ext):
                        rs_sh, ru_sh = self._offset_curve_normal(rs[r_ext], ru[r_ext], 0.5 * active_w_px)
                        sample_s.extend(rs_sh.tolist())
                        sample_u.extend(ru_sh.tolist())
                        sample_w.extend([0.5] * len(rs_sh))
                    if not sample_s:
                        s_grid = np.linspace(
                            min(float(ls.min()), float(rs.min())),
                            max(float(ls.max()), float(rs.max())),
                            8,
                        )
                        u_mid = 0.5 * (np.polyval(p_l, s_grid) + np.polyval(p_r, s_grid))
                        sample_s.extend(s_grid.tolist())
                        sample_u.extend(u_mid.tolist())
                        sample_w.extend([0.8] * len(s_grid))
                elif left_cand is not None:
                    ls, lu = _bev_to_norm(left_cand["pts"])
                    ls_sh, lu_sh = self._offset_curve_normal(ls, lu, -0.5 * active_w_px)
                    sample_s.extend(ls_sh.tolist())
                    sample_u.extend(lu_sh.tolist())
                    sample_w.extend([0.75] * len(ls_sh))
                elif right_cand is not None:
                    rs, ru = _bev_to_norm(right_cand["pts"])
                    rs_sh, ru_sh = self._offset_curve_normal(rs, ru, 0.5 * active_w_px)
                    sample_s.extend(rs_sh.tolist())
                    sample_u.extend(ru_sh.tolist())
                    sample_w.extend([0.75] * len(rs_sh))

                if center_cand is not None:
                    cs, cu = _bev_to_norm(center_cand["pts"])
                    w_c = 1.2 if best_kind == "triplet" else 0.90
                    sample_s.extend(cs.tolist())
                    sample_u.extend(cu.tolist())
                    sample_w.extend([w_c] * len(cs))
        else:
            shift_px = -0.25 * active_w_px if self.cfg.lane_mode == "right_lane" else 0.25 * active_w_px
            if self.cfg.lane_mode == "right_lane" and right_cand is not None and center_cand is not None:
                rs, ru = _bev_to_norm(right_cand["pts"])
                cs, cu = _bev_to_norm(center_cand["pts"])
                p_r = self._fit_poly_norm(rs, ru)
                p_c = self._fit_poly_norm(cs, cu)
                ov_lo = max(float(rs.min()), float(cs.min()))
                ov_hi = min(float(rs.max()), float(cs.max()))
                if ov_hi <= ov_lo:
                    ov_lo, ov_hi = 0.05, 0.85
                s_grid = np.linspace(ov_lo, ov_hi, 10)
                u_mid = 0.5 * (np.polyval(p_r, s_grid) + np.polyval(p_c, s_grid))
                sample_s.extend(s_grid.tolist())
                sample_u.extend(u_mid.tolist())
                sample_w.extend([1.0] * len(s_grid))
            elif self.cfg.lane_mode == "left_lane" and left_cand is not None and center_cand is not None:
                ls, lu = _bev_to_norm(left_cand["pts"])
                cs, cu = _bev_to_norm(center_cand["pts"])
                p_l = self._fit_poly_norm(ls, lu)
                p_c = self._fit_poly_norm(cs, cu)
                ov_lo = max(float(ls.min()), float(cs.min()))
                ov_hi = min(float(ls.max()), float(cs.max()))
                if ov_hi <= ov_lo:
                    ov_lo, ov_hi = 0.05, 0.85
                s_grid = np.linspace(ov_lo, ov_hi, 10)
                u_mid = 0.5 * (np.polyval(p_l, s_grid) + np.polyval(p_c, s_grid))
                sample_s.extend(s_grid.tolist())
                sample_u.extend(u_mid.tolist())
                sample_w.extend([1.0] * len(s_grid))
            elif left_cand is not None and right_cand is not None:
                ls, lu = _bev_to_norm(left_cand["pts"])
                rs, ru = _bev_to_norm(right_cand["pts"])
                p_l = self._fit_poly_norm(ls, lu)
                p_r = self._fit_poly_norm(rs, ru)
                ov_lo = max(float(ls.min()), float(rs.min()))
                ov_hi = min(float(ls.max()), float(rs.max()))
                if ov_hi <= ov_lo:
                    ov_lo, ov_hi = 0.05, 0.85
                s_grid = np.linspace(ov_lo, ov_hi, 10)
                u_mid = 0.5 * (np.polyval(p_l, s_grid) + np.polyval(p_r, s_grid)) + shift_px
                sample_s.extend(s_grid.tolist())
                sample_u.extend(u_mid.tolist())
                sample_w.extend([1.0] * len(s_grid))
            elif right_cand is not None:
                rs, ru = _bev_to_norm(right_cand["pts"])
                offset_px = 0.25 * active_w_px if self.cfg.lane_mode == "right_lane" else 0.75 * active_w_px
                rs_sh, ru_sh = self._offset_curve_normal(rs, ru, offset_px)
                sample_s.extend(rs_sh.tolist())
                sample_u.extend(ru_sh.tolist())
                sample_w.extend([0.8] * len(rs_sh))
            elif left_cand is not None:
                ls, lu = _bev_to_norm(left_cand["pts"])
                offset_px = -0.75 * active_w_px if self.cfg.lane_mode == "right_lane" else -0.25 * active_w_px
                ls_sh, lu_sh = self._offset_curve_normal(ls, lu, offset_px)
                sample_s.extend(ls_sh.tolist())
                sample_u.extend(lu_sh.tolist())
                sample_w.extend([0.8] * len(ls_sh))
            elif center_cand is not None:
                cs, cu = _bev_to_norm(center_cand["pts"])
                cs_sh, cu_sh = self._offset_curve_normal(cs, cu, shift_px)
                sample_s.extend(cs_sh.tolist())
                sample_u.extend(cu_sh.tolist())
                sample_w.extend([0.7] * len(cs_sh))

        ss_arr = np.asarray(sample_s, dtype=np.float64)
        uu_arr = np.asarray(sample_u, dtype=np.float64)
        sw_arr = np.asarray(sample_w, dtype=np.float64)
        poly = self._fit_poly_norm(ss_arr, uu_arr, sw_arr)
        s_obs_max = float(ss_arr.max()) if len(ss_arr) > 0 else 0.6

        debug_pts = {
            "left_bev": left_cand["pts"] if left_cand is not None else None,
            "right_bev": right_cand["pts"] if right_cand is not None else None,
            "n_boundaries": n_bound,
        }
        return poly, debug_pts, n_bound, width_score, best_kind, px_per_m, active_w_px, s_obs_max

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

    def _poly_to_orig_px(
        self,
        poly: np.ndarray,
        orig_w: int,
        orig_h: int,
        s_max: float,
    ) -> np.ndarray:
        s_hi = max(0.12, min(0.92, s_max))
        s = np.linspace(0.0, s_hi, 24)
        u = np.polyval(poly, s)
        bev_x = 0.5 * _BEV_W - u
        bev_y = (_BEV_H - 1.0) * (1.0 - s)
        bev_pts = np.column_stack([bev_x, bev_y])
        return self._bev_pts_to_orig_px(bev_pts, orig_w, orig_h)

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
        candidates = self._extract_bev_candidates(bev)
        raw_poly, debug_pts, n_bound, width_score, best_kind, px_per_m, active_w_px, s_obs_max = (
            self._classify_and_fuse(candidates)
        )

        roi_orig = np.column_stack(
            [self._roi_poly_norm[:, 0] * orig_w, self._roi_poly_norm[:, 1] * orig_h]
        ).astype(np.int32)

        if raw_poly is not None:
            self._last_px_per_m = px_per_m
            clamped_s_max = float(np.clip(s_obs_max, 0.35, 0.90))
            if self._smooth_s_max is None:
                self._smooth_s_max = clamped_s_max
            else:
                self._smooth_s_max = 0.35 * clamped_s_max + 0.65 * self._smooth_s_max

            raw_conf = min(
                1.0,
                0.35
                + 0.35 * min(1.0, n_bound / 2.0)
                + 0.30 * width_score,
            )
            if best_kind == "dashed_solid":
                raw_conf = min(1.0, max(raw_conf, 0.72))

            if self._smooth_poly is not None:
                if best_kind == "single":
                    prev_c = float(self._smooth_poly[2])
                    raw_c = float(raw_poly[2])
                    max_shift_px = 0.28 * active_w_px
                    if abs(raw_c - prev_c) > max_shift_px:
                        raw_poly = raw_poly.copy()
                        raw_poly[2] = prev_c + math.copysign(max_shift_px, raw_c - prev_c)

                alpha = (
                    0.55 * self.cfg.smoothing_alpha
                    if best_kind == "single"
                    else self.cfg.smoothing_alpha
                )
                raw_poly = alpha * raw_poly + (1.0 - alpha) * self._smooth_poly

            self._smooth_poly = raw_poly
            self._last_conf = raw_conf
            self._held_frames = 0
            self._state = "TRACKING"
        else:
            if self._smooth_poly is not None and self._held_frames < self.cfg.hold_frames:
                self._held_frames += 1
                self._last_conf = max(0.05, self._last_conf * 0.7)
                self._state = "HOLDING"
            else:
                self._smooth_poly = None
                self._smooth_s_max = None
                self._last_conf = 0.0
                self._held_frames = 0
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
                    },
                )

        poly = self._smooth_poly
        assert poly is not None
        px_per_m_use = self._last_px_per_m
        L_m = (_BEV_H - 1.0) / px_per_m_use
        s_near = 0.15
        a, b, c = float(poly[0]), float(poly[1]), float(poly[2])
        u_near = a * (s_near**2) + b * s_near + c
        offset_m = u_near / px_per_m_use
        du_ds = 2.0 * a * s_near + b
        dy_dx = du_ds / (_BEV_H - 1.0)
        heading_rad = math.atan(dy_dx)
        d2y_dx2 = (2.0 * a / px_per_m_use) / (L_m**2)
        curvature = d2y_dx2 / ((1.0 + dy_dx**2) ** 1.5)

        s_draw_max = self._smooth_s_max if self._smooth_s_max is not None else 0.85
        center_px = self._poly_to_orig_px(poly, orig_w, orig_h, s_draw_max)
        left_px = (
            self._bev_pts_to_orig_px(debug_pts["left_bev"], orig_w, orig_h)
            if debug_pts is not None and debug_pts["left_bev"] is not None
            else None
        )
        right_px = (
            self._bev_pts_to_orig_px(debug_pts["right_bev"], orig_w, orig_h)
            if debug_pts is not None and debug_pts["right_bev"] is not None
            else None
        )

        return LanePerceptionResult(
            valid=True,
            confidence=round(float(self._last_conf), 4),
            center_line_px=center_px,
            offset_m=float(offset_m),
            heading_rad=float(heading_rad),
            curvature=float(curvature),
            debug_info={
                "left_line_px": left_px,
                "right_line_px": right_px,
                "roi_polygon_px": roi_orig,
                "polarity_used": polarity,
                "n_boundaries": n_bound if raw_poly is not None else 0,
                "held_frames": self._held_frames,
                "state": self._state,
            },
        )
