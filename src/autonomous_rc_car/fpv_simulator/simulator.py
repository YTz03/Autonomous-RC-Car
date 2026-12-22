"""Flat-world ground-homography FPV car & track simulator (Gate 2b)."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np

from autonomous_rc_car.core_pipeline.config import SimConfig
from autonomous_rc_car.core_pipeline.contracts import NEUTRAL_STOP, DrivingCommand, Frame, clamp_command
from autonomous_rc_car.fpv_simulator.backgrounds import wall_backdrop
from autonomous_rc_car.fpv_simulator.tracks import TrackLayout, build_track


@dataclass
class VehicleState:
    """Instantaneous kinematic bicycle state and command latency queue."""

    x: float
    y: float
    yaw: float
    speed_mps: float
    steer_rad: float
    cmd_queue: deque[DrivingCommand]


@dataclass(frozen=True)
class RaceTelemetry:
    """Objective per-run race performance summary."""

    track: str
    laps_completed: int
    lap_times_s: tuple[float, ...]
    lane_exits: int
    off_track_frames: int
    mean_abs_offset_m: float
    max_abs_offset_m: float
    distance_m: float
    elapsed_s: float
    passed_min_goal: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "track": self.track,
            "laps_completed": self.laps_completed,
            "lap_times_s": [round(t, 3) for t in self.lap_times_s],
            "lane_exits": self.lane_exits,
            "off_track_frames": self.off_track_frames,
            "mean_abs_offset_m": round(self.mean_abs_offset_m, 4),
            "max_abs_offset_m": round(self.max_abs_offset_m, 4),
            "distance_m": round(self.distance_m, 3),
            "elapsed_s": round(self.elapsed_s, 3),
            "passed_min_goal": self.passed_min_goal,
        }


class FpvSimulator:
    """Source-agnostic FrameSource + CommandSink simulating a mini FPV RC car."""

    def __init__(
        self,
        cfg: SimConfig | None = None,
        *,
        max_off_track_frames: int | None = None,
    ) -> None:
        self.cfg = cfg or SimConfig()
        self._max_off_track_frames = max_off_track_frames
        self.track: TrackLayout = build_track(
            name=self.cfg.track,
            lane_width_m=self.cfg.lane_width_m,
            style=self.cfg.style,
            custom_mat_path=self.cfg.custom_mat_path,
            custom_mat_width_m=self.cfg.custom_mat_width_m,
            background=self.cfg.background,
        )
        self._dt = 1.0 / float(self.cfg.fps)
        self._delay_steps = max(0, int(round(self.cfg.latency_s * self.cfg.fps)))
        self._hfov_rad = math.radians(self.cfg.cam_hfov_deg)
        self._fx = (0.5 * self.cfg.width) / math.tan(0.5 * self._hfov_rad)
        self._cx = 0.5 * self.cfg.width
        self._cy = 0.5 * self.cfg.height
        self._wall_bg = self._build_wall_background(self.cfg.width, self.cfg.height)

        self._rng = np.random.default_rng(self.cfg.seed)
        self._closed = False
        self._frame_index = 0
        self._state = VehicleState(0.0, 0.0, 0.0, 0.0, 0.0, deque())
        self._laps_completed = 0
        self._lap_times_s: list[float] = []
        self._lap_start_s = 0.0
        self._prev_s = 0.0
        self._passed_halfway = False
        self._lane_exits = 0
        self._off_track_frames = 0
        self._currently_off_track = False
        self._sum_abs_offset = 0.0
        self._max_abs_offset = 0.0
        self._offset_samples = 0
        self._distance_m = 0.0
        self._elapsed_s = 0.0

        self.reset(seed=self.cfg.seed)

    @property
    def name(self) -> str:
        return "sim"

    @property
    def fps(self) -> float:
        return float(self.cfg.fps)

    @property
    def size(self) -> tuple[int, int]:
        return (int(self.cfg.width), int(self.cfg.height))

    def _build_wall_background(self, w: int, h: int) -> np.ndarray:
        if self.cfg.background == "real":
            return wall_backdrop(w, h)
        bg = np.empty((h, w, 3), dtype=np.uint8)
        rows = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
        # Subtle indoor classroom wall gradient (warm grey/beige)
        bg[:, :, 0] = np.round(145.0 - 25.0 * rows).astype(np.uint8)
        bg[:, :, 1] = np.round(150.0 - 25.0 * rows).astype(np.uint8)
        bg[:, :, 2] = np.round(154.0 - 22.0 * rows).astype(np.uint8)
        return bg

    def reset(
        self,
        seed: int | None = None,
        start_offset_m: float = 0.0,
        start_heading_rad: float = 0.0,
    ) -> None:
        """Reset car pose, physics state, latency buffer, and telemetry."""
        use_seed = self.cfg.seed if seed is None else int(seed)
        self._rng = np.random.default_rng(use_seed)
        self._closed = False
        self._frame_index = 0

        sx, sy, syaw = self.track.start_pose
        # +start_offset_m shifts lane center left -> car starts right of center
        nx, ny = -math.sin(syaw), math.cos(syaw)
        x0 = sx - start_offset_m * nx
        y0 = sy - start_offset_m * ny
        yaw0 = syaw - start_heading_rad

        q: deque[DrivingCommand] = deque(
            [NEUTRAL_STOP for _ in range(self._delay_steps)]
        )
        self._state = VehicleState(
            x=x0,
            y=y0,
            yaw=yaw0,
            speed_mps=0.0,
            steer_rad=0.0,
            cmd_queue=q,
        )
        s0, _, _ = self.track.project_pose(x0, y0)
        self._laps_completed = 0
        self._lap_times_s = []
        self._lap_start_s = 0.0
        self._prev_s = s0
        self._passed_halfway = False
        self._lane_exits = 0
        self._off_track_frames = 0
        self._currently_off_track = False
        self._sum_abs_offset = 0.0
        self._max_abs_offset = 0.0
        self._offset_samples = 0
        self._distance_m = 0.0
        self._elapsed_s = 0.0

    def _render_fpv(self) -> np.ndarray:
        w, h = self.cfg.width, self.cfg.height
        pitch_deg = self.cfg.cam_pitch_deg
        yaw_jit = 0.0
        if self.cfg.realism:
            pitch_deg += float(self._rng.normal(0.0, 0.25))
            yaw_jit = float(self._rng.normal(0.0, math.radians(0.35)))

        theta = math.radians(max(0.1, min(45.0, pitch_deg)))
        cam_h = self.cfg.cam_height_m
        cos_t = math.cos(theta)
        sin_t = math.sin(theta)

        # 4 car-local ground points ahead of bumper: (x_fwd_m, y_left_m)
        local_pts = [
            (0.20, -0.22),
            (0.20, 0.22),
            (1.15, 0.50),
            (1.15, -0.50),
        ]
        eff_yaw = self._state.yaw + yaw_jit
        cyaw = math.cos(eff_yaw)
        syaw = math.sin(eff_yaw)
        ox, oy = self.track.origin_xy_m
        ppm = self.track.px_per_m

        src_map = np.empty((4, 2), dtype=np.float32)
        dst_img = np.empty((4, 2), dtype=np.float32)
        for i, (xf, yl) in enumerate(local_pts):
            wx = self._state.x + xf * cyaw - yl * syaw
            wy = self._state.y + xf * syaw + yl * cyaw
            src_map[i, 0] = (wx - ox) * ppm
            src_map[i, 1] = (oy - wy) * ppm

            x_cam = -yl
            y_cam = cam_h * cos_t - xf * sin_t
            z_cam = xf * cos_t + cam_h * sin_t
            dst_img[i, 0] = self._cx + self._fx * (x_cam / z_cam)
            dst_img[i, 1] = self._cy + self._fx * (y_cam / z_cam)

        H = cv2.getPerspectiveTransform(src_map, dst_img)
        rendered = cv2.warpPerspective(
            self.track.map_canvas,
            H,
            (w, h),
            flags=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=self.track.floor_bgr,
        )

        v_horizon = int(max(0, min(h, round(self._cy - self._fx * math.tan(theta)))))
        if v_horizon > 0:
            rendered[:v_horizon, :] = self._wall_bg[:v_horizon, :]
            if self.cfg.background != "real":
                cv2.line(rendered, (0, v_horizon), (w - 1, v_horizon), (95, 92, 90), 2)

        if self.cfg.realism:
            rendered = cv2.GaussianBlur(rendered, (3, 3), 0.6)
            bright = float(self._rng.uniform(0.96, 1.04))
            noise = self._rng.normal(0.0, 2.5, size=rendered.shape)
            rendered = np.clip(rendered.astype(np.float32) * bright + noise, 0.0, 255.0).astype(
                np.uint8
            )

        return rendered

    def read(self) -> Frame | None:
        """Emit the next simulated FPV frame, or None at max_duration_s / off-track limit / close."""
        if self._closed or self._elapsed_s >= self.cfg.max_duration_s - 1e-9:
            return None
        if (
            self._max_off_track_frames is not None
            and self._off_track_frames >= self._max_off_track_frames
        ):
            return None
        img = self._render_fpv()
        frame = Frame(
            image=img,
            frame_index=self._frame_index,
            timestamp_s=round(self._elapsed_s, 6),
        )
        self._frame_index += 1
        return frame

    def send(self, cmd: DrivingCommand) -> None:
        """Apply DrivingCommand through latency queue and step bicycle dynamics."""
        if self._closed:
            return
        safe_cmd = clamp_command(cmd)
        self._state.cmd_queue.append(safe_cmd)
        active_cmd = self._state.cmd_queue.popleft()

        # Wheel: 0% -> +max_steer_rad (left), 50% -> 0, 100% -> -max_steer_rad (right)
        target_steer = ((50.0 - active_cmd.wheel) / 50.0) * self.cfg.max_steer_rad
        target_speed = (active_cmd.speed / 100.0) * self.cfg.max_speed_mps

        n_sub = 4
        sub_dt = self._dt / float(n_sub)
        alpha_steer = 1.0 if self.cfg.steer_lag_s <= 1e-6 else min(1.0, sub_dt / self.cfg.steer_lag_s)
        alpha_speed = 1.0 if self.cfg.speed_lag_s <= 1e-6 else min(1.0, sub_dt / self.cfg.speed_lag_s)

        for _ in range(n_sub):
            self._state.steer_rad += alpha_steer * (target_steer - self._state.steer_rad)
            self._state.speed_mps += alpha_speed * (target_speed - self._state.speed_mps)
            v = max(0.0, self._state.speed_mps)
            ds = v * sub_dt
            self._state.x += ds * math.cos(self._state.yaw)
            self._state.y += ds * math.sin(self._state.yaw)
            self._state.yaw += (v / self.cfg.wheelbase_m) * math.tan(self._state.steer_rad) * sub_dt
            self._distance_m += ds

        self._elapsed_s += self._dt
        self._update_telemetry()

    def _update_telemetry(self) -> None:
        s_arc, signed_offset_m, _ = self.track.project_pose(self._state.x, self._state.y)
        total_len = self.track.total_length_m

        if 0.45 * total_len < s_arc < 0.75 * total_len:
            self._passed_halfway = True
        if self._passed_halfway and self._prev_s > 0.75 * total_len and s_arc < 0.25 * total_len:
            self._laps_completed += 1
            self._lap_times_s.append(self._elapsed_s - self._lap_start_s)
            self._lap_start_s = self._elapsed_s
            self._passed_halfway = False
        self._prev_s = s_arc

        abs_off = abs(signed_offset_m)
        self._sum_abs_offset += abs_off
        self._max_abs_offset = max(self._max_abs_offset, abs_off)
        self._offset_samples += 1

        half_lane = 0.5 * self.track.lane_width_m
        if abs_off > half_lane:
            self._off_track_frames += 1
            if not self._currently_off_track:
                self._lane_exits += 1
                self._currently_off_track = True
        elif abs_off < 0.42 * self.track.lane_width_m:
            self._currently_off_track = False

    def stop(self) -> None:
        """Immediately halt simulated throttle and flush command queue."""
        self._state.speed_mps = 0.0
        self._state.cmd_queue.clear()
        for _ in range(self._delay_steps):
            self._state.cmd_queue.append(NEUTRAL_STOP)

    def close(self) -> None:
        """Mark simulator closed and release resources."""
        self.stop()
        self._closed = True

    def state(self) -> VehicleState:
        """Return current simulated VehicleState."""
        return self._state

    def render_topdown(self, size: tuple[int, int] = (640, 480)) -> np.ndarray:
        """Render a top-down bird's-eye view of the track, start/finish line, car, and timer HUD."""
        canvas = self.track.map_canvas.copy()
        ox, oy = self.track.origin_xy_m
        ppm = self.track.px_per_m

        def world_to_px(wx: float, wy: float) -> tuple[int, int]:
            return (int(round((wx - ox) * ppm)), int(round((oy - wy) * ppm)))

        # Draw start/finish line perpendicular to start_pose
        sx, sy, syaw = self.track.start_pose
        nx, ny = -math.sin(syaw), math.cos(syaw)
        half_span = 0.75 * self.track.lane_width_m
        p1 = world_to_px(sx - half_span * nx, sy - half_span * ny)
        p2 = world_to_px(sx + half_span * nx, sy + half_span * ny)
        cv2.line(canvas, p1, p2, (255, 255, 255), 8, lineType=cv2.LINE_AA)
        cv2.line(canvas, p1, p2, (0, 0, 255), 4, lineType=cv2.LINE_AA)

        # Draw scaled rectangular RC car footprint (bicycle rear axle at state.x, state.y)
        wb = self.cfg.wheelbase_m
        rear_x = -0.18 * wb
        front_x = 1.17 * wb
        half_w = 0.325 * wb
        cyaw = math.cos(self._state.yaw)
        syaw = math.sin(self._state.yaw)

        def local_to_px(lx: float, ly: float) -> tuple[int, int]:
            wx = self._state.x + lx * cyaw - ly * syaw
            wy = self._state.y + lx * syaw + ly * cyaw
            return world_to_px(wx, wy)

        body_pts = np.array(
            [
                local_to_px(front_x, -half_w),
                local_to_px(front_x, half_w),
                local_to_px(rear_x, half_w),
                local_to_px(rear_x, -half_w),
            ],
            dtype=np.int32,
        )
        car_color = (0, 60, 255) if self._currently_off_track else (0, 210, 60)
        cv2.fillPoly(canvas, [body_pts], car_color, lineType=cv2.LINE_AA)
        cv2.polylines(canvas, [body_pts], True, (20, 20, 20), 2, lineType=cv2.LINE_AA)

        # Front windshield band and headlights to clearly show car orientation
        windshield_pts = np.array(
            [
                local_to_px(0.85 * wb, -0.78 * half_w),
                local_to_px(0.85 * wb, 0.78 * half_w),
                local_to_px(0.50 * wb, 0.78 * half_w),
                local_to_px(0.50 * wb, -0.78 * half_w),
            ],
            dtype=np.int32,
        )
        cv2.fillPoly(canvas, [windshield_pts], (40, 40, 45), lineType=cv2.LINE_AA)
        for hy in (-0.65 * half_w, 0.65 * half_w):
            cv2.circle(canvas, local_to_px(front_x, hy), 3, (0, 255, 255), -1, lineType=cv2.LINE_AA)

        out_w, out_h = int(size[0]), int(size[1])
        hud_h = 36
        view_h = max(64, out_h - hud_h)
        resized = cv2.resize(canvas, (out_w, view_h), interpolation=cv2.INTER_AREA)

        frame_out = np.zeros((out_h, out_w, 3), dtype=np.uint8)
        frame_out[:hud_h, :] = (28, 28, 32)
        frame_out[hud_h:, :] = resized

        hud_text = (
            f"Time: {self._elapsed_s:05.2f}s  |  Laps: {self._laps_completed}  |  "
            f"Exits: {self._lane_exits}  |  Track: {self.cfg.track}"
        )
        cv2.putText(
            frame_out,
            hud_text,
            (12, 24),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (240, 240, 240),
            1,
            cv2.LINE_AA,
        )
        return frame_out

    def telemetry(self) -> RaceTelemetry:
        """Return current RaceTelemetry snapshot."""
        mean_off = (
            self._sum_abs_offset / float(self._offset_samples) if self._offset_samples > 0 else 0.0
        )
        passed = (
            self._laps_completed >= 1
            and len(self._lap_times_s) >= 1
            and self._lap_times_s[0] < 60.0
            and self._lane_exits == 0
        )
        return RaceTelemetry(
            track=self.cfg.track,
            laps_completed=self._laps_completed,
            lap_times_s=tuple(self._lap_times_s),
            lane_exits=self._lane_exits,
            off_track_frames=self._off_track_frames,
            mean_abs_offset_m=mean_off,
            max_abs_offset_m=self._max_abs_offset,
            distance_m=self._distance_m,
            elapsed_s=self._elapsed_s,
            passed_min_goal=passed,
        )
