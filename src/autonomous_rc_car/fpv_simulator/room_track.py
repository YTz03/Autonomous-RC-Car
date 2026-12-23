"""Simulator of the real tracks in their room, with the real camera and car.

The car is driven by the same steering and throttle bytes as the real one.  Camera and car
were fitted on recordings of 2026-12-23.  Lengths are in centimetres and reported in the
metres implied by ``sim.lane_width_m``, as the detector reports them.
"""

from __future__ import annotations

import json
import math
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import replace

import cv2
import numpy as np

from autonomous_rc_car.car_bridge.protocol import map_throttle_byte, map_wheel_byte
from autonomous_rc_car.core_pipeline.config import CarConfig, SimConfig
from autonomous_rc_car.core_pipeline.contracts import (
    NEUTRAL_STOP,
    DrivingCommand,
    Frame,
    clamp_command,
)
from autonomous_rc_car.fpv_simulator.room_scene import ASSET_DIR, RoomScene
from autonomous_rc_car.fpv_simulator.telemetry import RaceTelemetry, VehicleState
from autonomous_rc_car.lane_perception import floor_plane as fp

# Track name -> asset folder and +1 to drive the way it was recorded or -1 for the other way.
ROOM_TRACKS = {
    "white": ("white", 1), "white_reverse": ("white", -1),
    "pink": ("pink", 1), "pink_reverse": ("pink", -1),
}

ROAD_CM = 10.0  # solid line to solid line on the boards
_AXLE = 2.8  # rear axle behind the camera
_HALF_CAR = 1.25  # the car is 2.5 cm wide
_WHEEL_W, _WHEEL_L = 0.5, 1.0  # a tyre's width and its length on the road, estimated
_LINE_CM = 0.5  # from the road's edge to the far side of the solid line, measured on both boards
LAP_LIMIT_S = 60.0  # a successful lap is quicker and has no line exit
_STEER_LAG_S = 0.03
_DELAY_S, _DELAY_SPREAD = 0.15, 0.05  # command to visible movement
_SHUTTER_S = 0.02
_CAMERA_FPS = 24.8
_THROTTLE_FROM = 7.0  # % throttle below which the car does not move
_THROTTLE_KNOWN = 35.0  # the recordings say little about more than this
_TURN_SLOWDOWN, _SLOW_CURVATURE = 0.76, 0.08
# Each car as (best estimate, lowest, highest): the steering byte it goes straight at, and per side
# the curvature (1/cm) per byte away from straight and the limit that curvature levels off at.  A
# run draws its car from these ranges.  Fitted on the car's path in the recordings; the speed law
# below was checked by replaying the recorded commands.
# A regular car (recording 092756).  Its straight byte is its own: the trim in the car settings
# corrects Jonathan's car and is left out for this one.
_HEALTHY = {
    "straight": (130.0, 129.0, 132.0),
    "left": ((0.00127, 0.00105, 0.00135), (0.108, 0.098, 0.125)),
    "right": ((0.0010, 0.0009, 0.0011), (0.108, 0.095, 0.125)),
    "speed_at_20": 16.4, "power": 2.0, "lag": 0.55,
}
# Jonathan's car (recordings 084910 and 091719): goes straight far from the middle byte.
_WEAK = {
    "straight": (111.0, 107.0, 117.0),
    "left": ((0.00156, 0.0012, 0.0019), (0.079, 0.073, 0.095)),
    "right": ((0.0009, 0.0007, 0.0013), (0.13, 0.09, 0.16)),
    "speed_at_20": 10.2, "power": 1.23, "lag": 0.34,
}
_BACK_ON = 0.08 * ROAD_CM  # an exit ends once every wheel is this far short of leaving the line


class RoomTrackSimulator:
    """FrameSource and CommandSink for a drive on one of the tracks in the room."""

    # which detector the app should pair with these pictures: the one the real car uses
    detector_source = "car"

    def __init__(
        self,
        cfg: SimConfig | None = None,
        car: CarConfig | None = None,
        *,
        max_off_track_frames: int | None = None,  # training ends a run that stays off the road
        draw_ahead: bool = False,  # for a watched run: draw the next picture while this one is used
    ) -> None:
        self.cfg = cfg or SimConfig()
        self._max_off_track_frames = max_off_track_frames
        self._painter = ThreadPoolExecutor(1, "sim-picture") if draw_ahead else None
        self._pending: Future[Frame] | None = None
        self.car = car or CarConfig()
        folder, self._way = ROOM_TRACKS[self.cfg.track]
        camera = "regular" if self.cfg.healthy_car else "jonathan"
        self._scene = RoomScene(folder, self.cfg.width, self.cfg.height, camera)
        assets = ASSET_DIR / folder
        self._centre, outer, inner = (
            np.loadtxt(assets / f"{name}.csv", delimiter=",") for name in ("centre", "outer", "inner")
        )
        self._edges = [outer.astype(np.float32), inner.astype(np.float32)]
        steps = np.hypot(*(np.roll(self._centre, -1, axis=0) - self._centre).T)
        self._arc = np.concatenate([[0.0], np.cumsum(steps)[:-1]])
        self._length = float(steps.sum())
        meta = json.loads((assets / "scene.json").read_text(encoding="utf-8"))
        # the start mark, and the direction of the road there: the way recorded is ``meta["way"]``
        i = int(np.argmin(np.hypot(*(self._centre - meta["start"]).T)))
        self._along = self._way * int(meta["way"])
        ahead = self._along * (self._centre[(i + 6) % len(steps)] - self._centre[i - 6])
        self._start = (*self._centre[i], math.atan2(-ahead[0], ahead[1]))
        # metres per cm on the detector's scale: a board road is COURSE.road_w camera heights
        # to it, and one camera height is lane_width_m / MAT.road_w metres
        self._metres = self.cfg.lane_width_m * (fp.COURSE.road_w / fp.MAT.road_w) / ROAD_CM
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
        """Put the car at the start mark; every seed is a slightly different car and run."""
        if self._pending is not None:
            self._pending.result()
        self._pending, self._seen_at, self.skipped = None, 0.0, 0
        self._clock_s = 0.0
        self._map: tuple[tuple, np.ndarray] | None = None
        self._rng = rng = np.random.default_rng(self.cfg.seed if seed is None else int(seed))
        vary = 1.0 if self.cfg.realism else 0.0

        def spread(sigma: float, limit: float) -> float:
            return vary * float(np.clip(rng.normal(0.0, sigma), -limit, limit))

        self._model = _HEALTHY if self.cfg.healthy_car else _WEAK

        def drawn(value: tuple[float, float, float]) -> float:
            best, low, high = value
            return float(rng.uniform(low, high)) if vary else best

        self._straight = drawn(self._model["straight"])
        self._turning = tuple(
            (drawn(self._model[side][0]), drawn(self._model[side][1])) for side in ("left", "right")
        )
        self._delay = _DELAY_S + vary * float(rng.uniform(-_DELAY_SPREAD, _DELAY_SPREAD))
        self._speed_factor = math.exp(spread(0.22, 0.4))

        # how the camera happens to sit on this car (radians, positive looks up)
        spread_deg = self.cfg.camera_tilt_spread_deg if self.cfg.healthy_car else 0.0
        tilt_rng = np.random.default_rng([self.cfg.seed if seed is None else int(seed), 1])
        self._tilt = vary * math.radians(float(tilt_rng.uniform(-spread_deg, spread_deg)))
        x, z, heading = self._start
        aside, ahead = -start_offset_m / self._metres + spread(0.3, 0.8), start_ahead_m / self._metres
        x += aside * math.cos(heading) - ahead * math.sin(heading)
        z += aside * math.sin(heading) + ahead * math.cos(heading)
        self._heading = heading - start_heading_rad + spread(0.015, 0.04)
        self._x = x + _AXLE * math.sin(self._heading)  # the rear axle
        self._z = z - _AXLE * math.cos(self._heading)
        self._v = self._curvature = 0.0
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
        self._lap_dirty, self._good_laps = False, 0
        self._sum_offset = self._max_offset = 0.0
        self._last_arc = self._locate()[0]
        self._trail: list[tuple[float, float]] = []

    # ---- picture ------------------------------------------------------------------------

    def _camera(self) -> tuple[float, float]:
        return self._x - _AXLE * math.sin(self._heading), self._z + _AXLE * math.cos(self._heading)

    def _over(self) -> bool:
        if self._closed or self._elapsed >= self.cfg.max_duration_s - 1e-9:
            return True
        return self._max_off_track_frames is not None and self._off_frames >= self._max_off_track_frames

    def keep_up(self, clock_s: float) -> None:
        """Say how long the run has been going on the clock: pictures already too late are not drawn."""
        self._clock_s = float(clock_s)

    def _pass_late_pictures(self) -> None:
        # as with the real camera, the car drives on and the late pictures are never seen
        while self._elapsed < self._clock_s - 1.0 / _CAMERA_FPS and not self._over():
            self._frame_index += 1
            self.skipped += 1
            self._advance()

    def read(self) -> Frame | None:
        if self._painter is None:
            self._pass_late_pictures()
            return None if self._over() else self._picture()
        if self._pending is None:
            self._pass_late_pictures()
            if self._over():
                return None
            self._pending = self._painter.submit(self._picture)
        frame, self._pending = self._pending.result(), None
        # A command takes longer to act (0.10 s or more) than one picture lasts, so the car can
        # already move on, and the next picture be drawn, before this picture's command is known.
        self._seen_at = frame.timestamp_s
        self._advance()
        self._pass_late_pictures()
        if not self._over():
            self._pending = self._painter.submit(self._picture)
        return frame

    def _picture(self) -> Frame:
        x, z = self._camera()
        shutter = _SHUTTER_S if self.cfg.realism else 0.0
        img = self._scene.render(
            x, z, self._heading, self._tilt + self._pitch, self._roll,
            motion=(self._v * shutter, self._v * self._curvature * shutter),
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
            ok, data = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 60])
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
        ahead = self._painter is not None  # then read() has already driven on
        self._queue.append(((self._seen_at if ahead else self._elapsed) + self._delay, clamp_command(cmd)))
        if not ahead:
            self._advance()

    def _advance(self) -> None:
        """Drive until the next picture."""
        self._drive(self._next_dt)
        jitter = float(self._rng.normal(0.0, 0.006)) if self.cfg.realism else 0.0
        self._next_dt = max(0.02, 1.0 / _CAMERA_FPS + jitter)
        self._score()

    def _target(self) -> tuple[float, float]:
        """Speed (cm/s) and curvature (1/cm, left positive) the active command settles at."""
        cmd, car, model = self._active, self.car, self._model
        reverse = cmd.state == "MANUAL_REVERSE"
        # the regular car needs no trim, so the one set for Jonathan's car is not sent to it
        steering = replace(car, steer_trim=0) if self.cfg.healthy_car else car
        left = self._straight - map_wheel_byte(cmd.wheel, steering)
        left = -left if car.steer_invert else left
        per_byte, limit = self._turning[0 if left > 0 else 1]
        curvature = limit * math.tanh(left * per_byte / limit)
        byte = map_throttle_byte(cmd.speed, car, reverse=reverse)
        span = max(1, car.throttle_max - car.throttle_deadband)
        gas = 100.0 * (abs(byte - car.throttle_stop) - (car.throttle_deadband - car.throttle_stop)) / span
        gas = min(_THROTTLE_KNOWN, gas) if cmd.speed > 0.0 else 0.0
        if gas < _THROTTLE_FROM:
            return 0.0, curvature
        slow = 1.0 - _TURN_SLOWDOWN * min(1.0, abs(curvature) / _SLOW_CURVATURE)
        speed = model["speed_at_20"] * (gas / 20.0) ** model["power"] * slow * self._speed_factor
        return (-speed if reverse else speed), curvature

    def _blocked(self, old: tuple[float, float], new: tuple[float, float]) -> bool:
        """Whether something solid stands between two places of the car's nose."""
        for surface in self._scene.surfaces:
            if not surface.solid:
                continue
            x1, z1, x2, z2 = surface.ends
            mx, mz, ex, ez = new[0] - old[0], new[1] - old[1], x2 - x1, z2 - z1
            den = mx * ez - mz * ex
            if abs(den) < 1e-12:
                continue
            t = ((x1 - old[0]) * ez - (z1 - old[1]) * ex) / den
            u = ((x1 - old[0]) * mz - (z1 - old[1]) * mx) / den
            if 0.0 <= t <= 1.0 and 0.0 <= u <= 1.0:
                return True
        return False

    def _nose(self, x: float, z: float) -> tuple[float, float]:
        return x - (_AXLE + 1.0) * math.sin(self._heading), z + (_AXLE + 1.0) * math.cos(self._heading)

    def _drive(self, dt: float) -> None:
        steps = 8
        h = dt / steps
        for _ in range(steps):
            self._elapsed += h
            while self._queue and self._queue[0][0] <= self._elapsed:
                self._active = self._queue.popleft()[1]
            speed, curvature = self._target()
            self._v += (speed - self._v) * h / self._model["lag"]
            self._curvature += (curvature - self._curvature) * h / _STEER_LAG_S
            old = self._nose(self._x, self._z)
            self._heading += self._v * self._curvature * h
            x = self._x - math.sin(self._heading) * self._v * h
            z = self._z + math.cos(self._heading) * self._v * h
            if self._blocked(old, self._nose(x, z)):
                self._v = 0.0
                continue
            self._x, self._z = x, z
            self._distance += abs(self._v) * h
        if self.cfg.realism:
            keep = math.exp(-dt / 0.12)
            kick = math.sqrt(1 - keep * keep) * min(1.0, abs(self._v) / 10.0)
            self._pitch = keep * self._pitch + kick * float(self._rng.normal(0.0, math.radians(0.2)))
            self._roll = keep * self._roll + kick * float(self._rng.normal(0.0, math.radians(0.15)))

    def stop(self) -> None:
        self._v = 0.0
        self._active = NEUTRAL_STOP
        self._queue.clear()

    def close(self) -> None:
        self.stop()
        self._closed = True
        if self._painter is not None:
            self._painter.shutdown(wait=True)

    # ---- score --------------------------------------------------------------------------

    def _wheels(self) -> list[tuple[float, float]]:
        """Outer sides of the rear and front wheels; the front ones sit under the camera."""
        s, c = math.sin(self._heading), math.cos(self._heading)
        return [
            (self._x - along * s + side * c, self._z + along * c + side * s)
            for along in (0.0, _AXLE)
            for side in (-_HALF_CAR, _HALF_CAR)
        ]

    def _inside(self) -> float:
        """How far the wheel nearest to a line is inside the road; negative once over it."""
        outer, inner = self._edges
        return min(
            min(cv2.pointPolygonTest(outer, p, True), -cv2.pointPolygonTest(inner, p, True)) for p in self._wheels()
        )

    def _past_line(self) -> float:
        """How far beyond a solid line the whole of the furthest-out wheel is; positive is an exit."""
        outer, inner = self._edges
        s, c = math.sin(self._heading), math.cos(self._heading)

        def beyond(along: float, side: float) -> float:
            p = (self._x - along * s + side * c, self._z + along * c + side * s)
            return -min(cv2.pointPolygonTest(outer, p, True), -cv2.pointPolygonTest(inner, p, True))

        return max(
            min(
                beyond(axle + da, side * (_HALF_CAR - dw))
                for da in (-0.5 * _WHEEL_L, 0.5 * _WHEEL_L)
                for dw in (0.0, _WHEEL_W)
            )
            for axle in (0.0, _AXLE)
            for side in (-1.0, 1.0)
        ) - _LINE_CM

    def _locate(self) -> tuple[float, float]:
        """Distance along the road and distance from its centre, for the middle of the car."""
        x = self._x - 0.5 * _AXLE * math.sin(self._heading)
        z = self._z + 0.5 * _AXLE * math.cos(self._heading)
        away = np.hypot(self._centre[:, 0] - x, self._centre[:, 1] - z)
        i = int(np.argmin(away))
        return float(self._arc[i]), float(away[i])

    def _score(self) -> None:
        arc, offset = self._locate()
        step = (arc - self._last_arc + 0.5 * self._length) % self._length - 0.5 * self._length
        self._last_arc = arc
        self._progress += self._along * step
        past = self._past_line()
        if past > 0.0:
            self._off_frames += 1
            self._exits += not self._off
            self._off = True
        elif past < -_BACK_ON:
            self._off = False
        self._lap_dirty |= self._off
        if self._progress >= self._length * (len(self._laps) + 1):
            self._laps.append(self._elapsed - self._lap_start)
            self._good_laps += not self._lap_dirty and self._laps[-1] < LAP_LIMIT_S
            self._lap_start, self._lap_dirty = self._elapsed, self._off
        self._samples += 1
        self._sum_offset += offset
        self._max_offset = max(self._max_offset, offset)
        self._trail.append(self._camera())

    def state(self) -> VehicleState:
        """Pose of the camera in metres."""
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
            passed_min_goal=self._good_laps > 0,
            successful_laps=self._good_laps,
        )

    # ---- view from above ----------------------------------------------------------------

    def render_topdown(self, size: tuple[int, int] = (640, 480)) -> np.ndarray:
        """The track from above, with the car and the way it came."""
        out_w, out_h = int(size[0]), int(size[1])
        now = (out_w, out_h, self._elapsed, self._x, self._z, self._heading, self._exits, len(self._laps))
        if self._map is not None and self._map[0] == now:  # asked for by the screen and the recorder
            return self._map[1]
        hud = 36
        scene = self._scene
        low, high = self._edges[0].min(axis=0) - 12.0, self._edges[0].max(axis=0) + 12.0
        scale = min(out_w / (high[0] - low[0]), (out_h - hud) / (high[1] - low[1]))
        left = 0.5 * (low[0] + high[0]) - 0.5 * out_w / scale
        top = 0.5 * (low[1] + high[1]) + 0.5 * (out_h - hud) / scale
        if self._topdown_map is None or self._topdown_map.shape[:2] != (out_h - hud, out_w):
            k = scene.floor_px
            to_map = np.float32([[k / scale, 0, (left - scene.x0) * k], [0, k / scale, (scene.z1 - top) * k]])
            small = cv2.blur(scene._floor[0], (3, 3))
            self._topdown_map = cv2.warpAffine(
                small, to_map, (out_w, out_h - hud), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                borderMode=cv2.BORDER_REFLECT,
            )
        view = self._topdown_map.copy()

        def px(points) -> np.ndarray:
            p = np.asarray(points, dtype=np.float64).reshape(-1, 2)
            return np.round(np.column_stack([(p[:, 0] - left) * scale, (top - p[:, 1]) * scale])).astype(np.int32)

        if len(self._trail) > 1:
            cv2.polylines(view, [px(self._trail)], False, (0, 140, 255), 2, cv2.LINE_AA)
        fwd = np.array([-math.sin(self._heading), math.cos(self._heading)])
        side = np.array([fwd[1], -fwd[0]])
        rear = np.array([self._x, self._z])
        body = [rear + a * fwd + b * side for a, b in ((3.8, _HALF_CAR), (3.8, -_HALF_CAR), (-1.0, -_HALF_CAR), (-1.0, _HALF_CAR))]
        cv2.fillPoly(view, [px(body)], (0, 60, 255) if self._off else (0, 190, 60), cv2.LINE_AA)
        out = np.full((out_h, out_w, 3), (32, 28, 28), np.uint8)
        out[hud:] = view
        text = (
            f"SIMULATOR | Time: {self._elapsed:05.2f}s | Laps: {len(self._laps)} | Exits: {self._exits} | "
            f"{'OFF THE ROAD' if self._off else 'on the road'}"
        )
        cv2.putText(out, text, (12, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (240, 240, 240), 1, cv2.LINE_AA)
        self._map = (now, out)
        return out
