"""Simulator of the real tracks: Jonathan's mat and the teacher's, with the real camera and car.

Unlike the generated tracks this one is meant to go wrong where the real car goes wrong, so
it is driven through the same steering and throttle bytes, detector and controller as the
car.  Motion is modelled in camera heights and reported in the metres implied by
``sim.lane_width_m``.
"""

from __future__ import annotations

import math
from collections import deque

import cv2
import numpy as np

from autonomous_rc_car.car_bridge.protocol import map_throttle_byte, map_wheel_byte
from autonomous_rc_car.core_pipeline.config import CarConfig, SimConfig
from autonomous_rc_car.core_pipeline.contracts import NEUTRAL_STOP, DrivingCommand, Frame, clamp_command
from autonomous_rc_car.fpv_simulator.real_scene import (
    ASSET_DIR, CLASSROOM, HALF_MAT_END_Z, HOME, RealScene,
)
from autonomous_rc_car.fpv_simulator.simulator import RaceTelemetry, VehicleState

ROAD_W = 2.258  # solid edge to solid edge, camera heights
_AXLE = 0.95  # rear axle behind the camera
# The car is 2.5 cm wide and the road of the home mat 6 to 7 cm (Jonathan, 2026-12-22).
_CAR_CM, _ROAD_CM = 2.5, 6.5
_HALF_CAR = 0.5 * _CAR_CM / _ROAD_CM * ROAD_W

# Fitted on nine recordings of the car on the floor (2026-12-21 and 2026-12-22), and checked
# on a tenth one (11:42) that the fit did not use.
# Curvature per steering byte away from straight, and where the steering hits its stop.  To the
# left it stops at 0.125, long before the last byte.  To the right it was still growing at
# 107 bytes (0.25), measured on the right turns of the live run of 12:31:47 on 2026-12-22.
_LEFT_PER_BYTE, _LEFT_STOP = 0.0022, 0.124
_RIGHT_PER_BYTE, _RIGHT_STOP = 0.0024, 1.0
_DELAY_S = 0.40  # command to visible movement: network, servo and camera together
_STEER_LAG_S = 0.13
_DRIVE_LAG_S, _SPEED_UP_S, _SPEED_DOWN_S = 0.10, 0.26, 0.25
_SPEED_AT_20, _SPEED_POWER, _TURN_SLOWDOWN = 3.97, 1.50, 0.61
_THROTTLE_KNOWN = 45.0  # % throttle; the fit says nothing about more than this
_SHUTTER_S = 0.025
_CAMERA_FPS = 24.4
# Where each track starts: camera x and z, heading, and +1 along the road as in the first live
# runs (or in the teacher's video) or -1 for the other way round.  The ``half`` tracks are the mat as it lay on 2026-12-22:
# only the far half, so the road stops at the edge of the paper and a lap is impossible.
_STARTS = {
    "real_mat": (0.0, 0.0, 0.0, 1.0),
    "real_mat_reverse": (0.0, 8.0, math.pi, -1.0),
    "real_mat_half": (0.0, 0.7, 0.0, 1.0),
    "real_mat_half_reverse": (-7.7, 7.8, -0.18, -1.0),  # as the live run of 12:31:47
    "teacher": (0.0, 0.0, 0.0, 1.0),  # as in the video
    "teacher_reverse": (1.63, 14.0, -3.10, -1.0),
}
_BACK_ON = 0.08 * ROAD_W  # this far inside the edge the car counts as back on the road


def _line(name: str) -> np.ndarray:
    return np.loadtxt(ASSET_DIR / name, delimiter=",")


class RealTrackSimulator:
    """FrameSource and CommandSink for a drive on one of the real tracks."""

    # which detector the app should pair with these pictures: the one the real car uses
    detector_source = "car"

    def __init__(self, cfg: SimConfig | None = None, car: CarConfig | None = None, left_stop: float = _LEFT_STOP) -> None:
        self._left_stop = left_stop  # full left; 0.165 is the circle the car drew in Manual
        self.cfg = cfg or SimConfig(track="real_mat")
        self.car = car or CarConfig()
        self._teacher = self.cfg.track.startswith("teacher")
        self._half = self.cfg.track.startswith("real_mat_half")
        self._scene = RealScene(self.cfg.width, self.cfg.height, half_mat=self._half, place=CLASSROOM if self._teacher else HOME)
        self._centre = _line("teacher_centre_line.csv" if self._teacher else "real_centre_line.csv")
        # the teacher's road is not equally wide everywhere, so its painted edges are the limits
        self._edges = [_line(f"teacher_{n}_line.csv").astype(np.float32) for n in ("outer", "inner")] if self._teacher else []
        steps = np.hypot(*(np.roll(self._centre, -1, axis=0) - self._centre).T)
        self._arc = np.concatenate([[0.0], np.cumsum(steps)[:-1]])
        self._length = float(steps.sum())
        self._metres = self.cfg.lane_width_m / ROAD_W
        self._topdown_map: np.ndarray | None = None
        self.reset(seed=self.cfg.seed)

    @property
    def name(self) -> str:
        return "sim"

    @property
    def fps(self) -> float:
        return _CAMERA_FPS

    @property
    def size(self) -> tuple[int, int]:
        return int(self.cfg.width), int(self.cfg.height)

    def reset(
        self, seed: int | None = None, start_offset_m: float = 0.0, start_heading_rad: float = 0.0,
        start_ahead_m: float = 0.0,
    ) -> None:
        """Put the car at the start mark; every seed is a slightly different run."""
        self._rng = rng = np.random.default_rng(self.cfg.seed if seed is None else int(seed))
        vary = 1.0 if self.cfg.realism else 0.0
        # the same command drove the car at 0.67 to 1.46 times the fitted speed from run to run
        self._speed_factor = math.exp(vary * float(np.clip(rng.normal(0.0, 0.25), -0.42, 0.40)))
        self._turn_factor = 1.0 + vary * float(np.clip(rng.normal(0.0, 0.07), -0.15, 0.15))
        self._delay = _DELAY_S + vary * float(rng.uniform(-0.03, 0.05))
        x0, z0, heading0, self._ahead = _STARTS[self.cfg.track]
        aside = -start_offset_m / self._metres + vary * float(rng.normal(0.0, 0.08))
        ahead = start_ahead_m / self._metres
        cam_x = x0 + aside * math.cos(heading0) - ahead * math.sin(heading0)
        cam_z = z0 + aside * math.sin(heading0) + ahead * math.cos(heading0)
        self._heading = heading0 - start_heading_rad + vary * float(rng.normal(0.0, 0.015))
        self._x = cam_x + _AXLE * math.sin(self._heading)
        self._z = cam_z - _AXLE * math.cos(self._heading)
        self._v = self._drive_speed = self._curvature = 0.0
        self._pitch = self._roll = 0.0
        self._active = NEUTRAL_STOP
        self._queue: deque[tuple[float, DrivingCommand]] = deque()
        self._closed = False
        self._frame_index = 0
        self._elapsed = self._distance = 0.0
        self._next_dt = 1.0 / _CAMERA_FPS
        self._laps: list[float] = []
        self._lap_start = self._progress = 0.0
        self._exits = self._off_frames = self._samples = 0
        self._off = False
        self._sum_offset = self._max_offset = 0.0
        self._last_arc = self._locate()[0]
        self._trail: list[tuple[float, float]] = []

    # ---- picture ------------------------------------------------------------------------

    def _camera(self) -> tuple[float, float]:
        return self._x - _AXLE * math.sin(self._heading), self._z + _AXLE * math.cos(self._heading)

    def read(self) -> Frame | None:
        if self._closed or self._elapsed >= self.cfg.max_duration_s - 1e-9:
            return None
        x, z = self._camera()
        still = 0.0 if self.cfg.realism else 1.0
        img = self._scene.render(
            x, z, self._heading, self._pitch, self._roll,
            motion=(self._v * _SHUTTER_S * (1 - still), self._v * self._curvature * _SHUTTER_S * (1 - still)),
        )
        if self.cfg.realism:
            h, w = img.shape[:2]
            img *= float(self._rng.uniform(0.97, 1.03))
            # sensor grain, then the blocks and ringing of the video link
            grain = np.empty((h, w), np.float32)
            cv2.setRNGSeed(int(self._rng.integers(1 << 30)))
            cv2.randn(grain, 0.0, 2.2)
            img = cv2.add(img, cv2.merge([grain, grain, grain]))
            img = np.clip(img, 0, 255).astype(np.uint8)
            ok, data = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 55])
            img = cv2.imdecode(data, cv2.IMREAD_COLOR) if ok else img
        else:
            img = np.clip(img, 0, 255).astype(np.uint8)
        frame = Frame(image=img, frame_index=self._frame_index, timestamp_s=round(self._elapsed, 6))
        self._frame_index += 1
        return frame

    # ---- car ----------------------------------------------------------------------------

    def send(self, cmd: DrivingCommand) -> None:
        """Take the command for the last picture and drive until the next one."""
        if self._closed:
            return
        self._queue.append((self._elapsed + self._delay, clamp_command(cmd)))
        self._drive(self._next_dt)
        jitter = float(self._rng.normal(0.0, 0.006)) if self.cfg.realism else 0.0
        self._next_dt = max(0.02, 1.0 / _CAMERA_FPS + jitter)
        self._score()

    def _target(self) -> tuple[float, float]:
        """Speed and curvature the active command settles at."""
        cmd, car = self._active, self.car
        reverse = cmd.state == "MANUAL_REVERSE"
        # Bytes to the left of straight ahead.  The trim is what makes the car go straight.
        left = car.steer_center + car.steer_trim - map_wheel_byte(cmd.wheel, car)
        left = -left if car.steer_invert else left
        per_byte, stop = (_LEFT_PER_BYTE, self._left_stop) if left > 0 else (_RIGHT_PER_BYTE, _RIGHT_STOP)
        curvature = stop * math.tanh(left * per_byte / stop) * self._turn_factor
        byte = map_throttle_byte(cmd.speed, car, reverse=reverse)
        span = max(1, car.throttle_max - car.throttle_deadband)
        gas = (abs(byte - car.throttle_stop) - (car.throttle_deadband - car.throttle_stop)) / span
        gas = min(_THROTTLE_KNOWN, max(0.0, 100.0 * gas)) if cmd.speed > 0.0 else 0.0
        slow = 1.0 - _TURN_SLOWDOWN * min(1.0, abs(curvature) / 0.13)
        speed = _SPEED_AT_20 * (gas / 20.0) ** _SPEED_POWER * slow * self._speed_factor
        return (-speed if reverse else speed), curvature

    def _drive(self, dt: float) -> None:
        steps = 8
        h = dt / steps
        room = self._scene.place
        for _ in range(steps):
            self._elapsed += h
            while self._queue and self._queue[0][0] <= self._elapsed:
                self._active = self._queue.popleft()[1]
            speed, curvature = self._target()
            if abs(speed) > abs(self._v):
                # the motor needs a moment before the car gets going
                self._drive_speed += (speed - self._drive_speed) * h / _DRIVE_LAG_S
                gain = self._drive_speed - self._v
                self._v += gain * h / _SPEED_UP_S if gain * speed > 0.0 else 0.0
            else:
                self._v += (speed - self._v) * h / _SPEED_DOWN_S
                self._drive_speed = self._v
            self._curvature += (curvature - self._curvature) * h / _STEER_LAG_S
            self._heading += self._v * self._curvature * h
            x = self._x - math.sin(self._heading) * self._v * h
            z = self._z + math.cos(self._heading) * self._v * h
            nose_x, nose_z = x - (_AXLE + 0.2) * math.sin(self._heading), z + (_AXLE + 0.2) * math.cos(self._heading)
            inside = (
                room.wall_left < nose_x < room.wall_right[0] + room.wall_right[1] * nose_z - 0.4
                and room.wall_back < nose_z < room.wall_front - 0.4
            )
            if not inside:
                self._v = self._drive_speed = 0.0  # against the wall
                continue
            self._x, self._z = x, z
            self._distance += abs(self._v) * h
        if self.cfg.realism:
            keep = math.exp(-dt / 0.12)
            kick = math.sqrt(1 - keep * keep) * min(1.0, abs(self._v))
            self._pitch = keep * self._pitch + kick * float(self._rng.normal(0.0, math.radians(0.14)))
            self._roll = keep * self._roll + kick * float(self._rng.normal(0.0, math.radians(0.10)))

    def stop(self) -> None:
        self._v = self._drive_speed = 0.0
        self._active = NEUTRAL_STOP
        self._queue.clear()

    def close(self) -> None:
        self.stop()
        self._closed = True

    # ---- score --------------------------------------------------------------------------

    def _middle(self) -> tuple[float, float]:
        return self._x - 0.5 * _AXLE * math.sin(self._heading), self._z + 0.5 * _AXLE * math.cos(self._heading)

    def _wheels(self) -> list[tuple[float, float]]:
        """Outer sides of the rear and front wheels; the front ones sit under the camera."""
        s, c = math.sin(self._heading), math.cos(self._heading)
        return [
            (self._x - along * s + side * c, self._z + along * c + side * s)
            for along in (0.0, _AXLE)
            for side in (-_HALF_CAR, _HALF_CAR)
        ]

    def _point_inside(self, point: tuple[float, float]) -> float:
        """How far a point is inside the edge of the road; negative outside."""
        if not self._edges:
            away = np.hypot(self._centre[:, 0] - point[0], self._centre[:, 1] - point[1])
            return 0.5 * ROAD_W - float(away.min())
        outer, inner = (cv2.pointPolygonTest(line, point, True) for line in self._edges)
        return min(outer, -inner)

    def _inside(self) -> float:
        """How far the wheel nearest to an edge is inside it; negative once it is over the line."""
        return min(self._point_inside(p) for p in self._wheels())

    def _locate(self) -> tuple[float, float]:
        """Distance along the road and distance from its centre, for the middle of the car."""
        x, z = self._middle()
        away = np.hypot(self._centre[:, 0] - x, self._centre[:, 1] - z)
        i = int(np.argmin(away))
        return float(self._arc[i]), float(away[i])

    def _score(self) -> None:
        arc, offset = self._locate()
        step = (arc - self._last_arc + 0.5 * self._length) % self._length - 0.5 * self._length
        self._last_arc = arc
        self._progress += self._ahead * step
        if self._progress >= self._length * (len(self._laps) + 1):
            self._laps.append(self._elapsed - self._lap_start)
            self._lap_start = self._elapsed
        self._samples += 1
        self._sum_offset += offset
        self._max_offset = max(self._max_offset, offset)
        past_paper = self._half and min(z for _, z in self._wheels()) < HALF_MAT_END_Z
        inside = self._inside()
        if inside < 0.0 or past_paper:
            self._off_frames += 1
            self._exits += not self._off
            self._off = True
        elif inside > _BACK_ON:
            self._off = False
        self._trail.append(self._camera())

    def state(self) -> VehicleState:
        """Pose of the camera in metres, with yaw 0 pointing at the door."""
        x, z = self._camera()
        m = self._metres
        steer = math.atan(self._curvature * _AXLE)
        return VehicleState(z * m, -x * m, self._heading, self._v * m, steer, deque(c for _, c in self._queue))

    def telemetry(self) -> RaceTelemetry:
        m = self._metres
        return RaceTelemetry(
            track=self.cfg.track,
            laps_completed=len(self._laps),
            lap_times_s=tuple(self._laps),
            lane_exits=self._exits,
            off_track_frames=self._off_frames,
            mean_abs_offset_m=self._sum_offset / max(1, self._samples) * m,
            max_abs_offset_m=self._max_offset * m,
            distance_m=self._distance * m,
            elapsed_s=self._elapsed,
            passed_min_goal=bool(self._laps) and self._laps[0] < 60.0 and self._exits == 0,
        )

    # ---- view from above ----------------------------------------------------------------

    def render_topdown(self, size: tuple[int, int] = (640, 480)) -> np.ndarray:
        """The mat from above, lying on its side, with the car and the way it came."""
        out_w, out_h = int(size[0]), int(size[1])
        hud = 36
        # z runs to the right and x downwards, so the long mat fits a wide picture
        z0, z1, x0 = (-10.0, 25.0, -18.5) if self._teacher else (-6.0, 16.0, -11.5)
        place = self._scene.place
        scale = out_w / (z1 - z0)
        if self._topdown_map is None or self._topdown_map.shape[1] != out_w:
            k = place.floor_px
            to_map = np.float32([[0, k / scale, (x0 - place.x0) * k], [-k / scale, 0, (place.z1 - z0) * k]])
            small = cv2.blur(self._scene.floor_map, (7, 7))
            self._topdown_map = cv2.warpAffine(
                small, to_map, (out_w, out_h - hud), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                borderMode=cv2.BORDER_REFLECT,
            )
        view = self._topdown_map.copy()

        def px(points) -> np.ndarray:
            p = np.asarray(points, dtype=np.float64).reshape(-1, 2)
            return np.round(np.column_stack([(p[:, 1] - z0) * scale, (p[:, 0] - x0) * scale])).astype(np.int32)

        if len(self._trail) > 1:
            cv2.polylines(view, [px(self._trail)], False, (0, 140, 255), 2, cv2.LINE_AA)
        fwd = np.array([-math.sin(self._heading), math.cos(self._heading)])
        side = np.array([fwd[1], -fwd[0]])
        rear, w = np.array([self._x, self._z]), _HALF_CAR
        body = [rear + a * fwd + b * side for a, b in ((1.2, w), (1.2, -w), (-0.35, -w), (-0.35, w))]
        cv2.fillPoly(view, [px(body)], (0, 60, 255) if self._off else (0, 190, 60), cv2.LINE_AA)
        out = np.full((out_h, out_w, 3), (32, 28, 28), np.uint8)
        out[hud:] = view
        text = (
            f"Time: {self._elapsed:05.2f}s | Laps: {len(self._laps)} | Exits: {self._exits} | "
            f"{'OFF THE ROAD' if self._off else 'on the road'}"
        )
        cv2.putText(out, text, (12, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (240, 240, 240), 1, cv2.LINE_AA)
        return out
