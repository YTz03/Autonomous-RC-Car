"""Steering along a known road path for the real car.

The car turns much wider than the road's 90 degree corners, and wider to the left than to
the right.  It therefore uses the whole road like a racing line: it keeps to the outside
before a corner, starts turning early, passes close to the inside edge and runs out to the
outside again.  Every frame a fan of steering plans is rolled forward from where the car
will be once the command takes effect, and the best plan's first step is used.
"""

from __future__ import annotations

import math
from collections import deque

import numpy as np

LEFT, RIGHT = -1, 1  # sides, as in LanePerceptionResult.next_corner

# Measured on recordings of the car, in the metres implied by perception.lane_width_m.
_UNIT = 0.133  # camera height
_AXLE = 0.95 * _UNIT  # rear axle behind the camera
_DELAY_S = 0.35  # from sending a command until the car visibly reacts
# Share of the full curvature that each wheel command gives.  To the left it grows evenly, to
# the right the car hardly reacts at first and then turns in sharply.
_WHEELS = np.array([0.0, 50.0, 62.0, 76.0, 88.0, 100.0])
_LEFT_SHARE = np.array([1.0, 0.0, 0.0, 0.0, 0.0, 0.0])
_RIGHT_SHARE = np.array([0.0, 0.0, 0.12, 0.38, 0.8, 1.0])

_STEP = 0.5 * _UNIT
_PHASES = (3, 5, 6, 8)  # steps with each steering choice; four are enough to plan an S-bend
_EDGE = 0.9 * _UNIT  # the middle of the car should stay this close to the road centre
# On a straight the car drives outside of the centre, ready for the next corner.  This far out
# its outer wheels still stay inside the line, and it moves over gently.
_OUTSIDE = 0.65 * _UNIT
_STRAIGHT_EDGE = 0.75 * _UNIT
_GENTLE = 0.45  # share of the full right steering used on a straight


def bend(path: np.ndarray) -> int:
    """Side of the corner on the path ahead of or under the car, 0 on a straight."""
    ahead = np.diff(path[path[:, 1] > -8.0 * _UNIT], axis=0)
    if len(ahead) < 2:
        return 0
    turn = np.unwrap(np.arctan2(ahead[:, 0], ahead[:, 1]))
    turned = np.flatnonzero(np.abs(turn - turn[0]) >= 0.5)  # an S-bend ends in its first direction
    return 0 if len(turned) == 0 else (RIGHT if turn[turned[0]] > turn[0] else LEFT)


class PathPlanner:
    """Turns a road path and the measured speed into a wheel command (50 = straight)."""

    def __init__(self, max_left: float, max_right: float) -> None:
        self._max_left, self._max_right = max_left, max_right
        # curvature is positive to the left
        choices = np.concatenate(
            [-max_right * np.array([1.0, 0.6, _GENTLE, 0.12]), [0.0], max_left * np.array([0.25, 0.5, 0.75, 1.0])]
        )
        later = np.concatenate([-max_right * np.array([1.0, 0.5]), [0.0], max_left * np.array([0.5, 1.0])])
        plans = np.array(np.meshgrid(choices, later, later, later, indexing="ij")).reshape(len(_PHASES), -1).T
        self._first = plans[:, 0]
        turn = np.cumsum(np.repeat(plans, _PHASES, axis=1), axis=1) * _STEP
        self._sin, self._cos = np.sin(turn).astype(np.float32), np.cos(turn).astype(np.float32)
        self._change = np.abs(np.diff(plans, axis=1)).sum(axis=1) / (max_left + max_right)
        self._curvatures = max_left * _LEFT_SHARE - max_right * _RIGHT_SHARE  # falls with the wheel
        self.reset()

    def reset(self) -> None:
        self._sent: deque[tuple[float, float]] = deque()  # (time, curvature)
        self._corner = 0

    def wheel(self, path: np.ndarray, speed: float, now: float, next_corner: int = 0) -> float:
        corner = bend(path)
        self._corner = corner or next_corner
        off = self._offsets(path[::2], *self._when_command_acts(max(0.0, speed), now)) / _UNIT
        edge = _EDGE if corner else _STRAIGHT_EDGE
        over = np.maximum(0.0, np.abs(off) - edge / _UNIT)
        # off is positive to the right of the road centre
        lane = 0.0 if corner else -self._corner * _OUTSIDE / _UNIT
        weight = 0.03 if corner else 0.25
        cost = (weight * (off - lane) ** 2 + 6.0 * over**2).mean(axis=1) + 0.01 * self._change
        last = self._sent[-1][1] if self._sent else 0.0
        cost += 0.01 * ((self._first - last) / (self._max_left + self._max_right)) ** 2
        if not corner and self._corner == LEFT:  # move over gently before a left corner
            cost[self._first < -1.01 * _GENTLE * self._max_right] = np.inf
        # blend the best few plans, so the wheel does not jump between them
        share = np.exp(-(cost - cost.min()) / 0.003)
        return self._to_wheel(float((share * self._first).sum() / share.sum()))

    def sent(self, wheel: float, now: float) -> None:
        """Remember the command that was really sent, after rate limits."""
        self._sent.append((now, self._to_curvature(wheel)))
        while len(self._sent) > 1 and self._sent[1][0] <= now - _DELAY_S:
            self._sent.popleft()

    def _to_wheel(self, curvature: float) -> float:
        if curvature > 0.95 * self._max_left:
            return 0.0  # surely against the stop
        if curvature < -0.95 * self._max_right:
            return 100.0
        return float(np.interp(-curvature, -self._curvatures, _WHEELS))

    def _to_curvature(self, wheel: float) -> float:
        return float(np.interp(wheel, _WHEELS, self._curvatures))

    def _offsets(self, path: np.ndarray, x: float, z: float, h: float) -> np.ndarray:
        """Signed distance of the middle of the car from the road centre, per plan and step."""
        s = math.sin(h) * self._cos + math.cos(h) * self._sin
        c = math.cos(h) * self._cos - math.sin(h) * self._sin
        car_x = x - np.cumsum(s, axis=1) * _STEP - 0.5 * _AXLE * s
        car_z = z + np.cumsum(c, axis=1) * _STEP + 0.5 * _AXLE * c
        path = path.astype(np.float32)
        dist = (car_x[:, :, None] - path[:, 0]) ** 2 + (car_z[:, :, None] - path[:, 1]) ** 2
        near = np.clip(dist.argmin(axis=2), 1, len(path) - 2)
        along = path[2:] - path[:-2]
        along = along / np.linalg.norm(along, axis=1, keepdims=True)
        tx, tz = along[near - 1, 0], along[near - 1, 1]
        # measured across the road, so points between two path samples stay exact
        return (car_x - path[near, 0]) * tz - (car_z - path[near, 1]) * tx

    def _when_command_acts(self, speed: float, now: float) -> tuple[float, float, float]:
        """Rear axle pose after the commands that are still on their way."""
        x, z, h = 0.0, -_AXLE, 0.0
        for i, (start, curvature) in enumerate(self._sent):
            end = self._sent[i + 1][0] if i + 1 < len(self._sent) else now
            dist = speed * max(0.0, end - max(start, now - _DELAY_S))
            h += curvature * dist
            x -= math.sin(h) * dist
            z += math.cos(h) * dist
        return x, z, h
