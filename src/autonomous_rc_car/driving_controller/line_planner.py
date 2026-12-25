"""Chooses the line through the road ahead, like an experienced driver would.

Many steering plans are rolled forward from where the car will be when its next command
acts.  A plan is judged by how far all four wheels stay inside the lines.  Moving to the
outside before a corner, turning in early and running out wide are not rules in here: they
come out by themselves, because those plans keep the wheels furthest from the lines.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import cv2
import numpy as np

from autonomous_rc_car.core_pipeline.config import ControlConfig
from autonomous_rc_car.driving_controller.vehicle import VehicleModel

_SEGMENTS = (1, 2, 4, 6, 7)  # steps driven with each steering choice of a plan
_STEPS = sum(_SEGMENTS)
_CELLS = 28  # cells of the road map across the road
_AROUND = 2.5  # road widths of floor around the road on the map
_ROUNDS = ((0.30, 160), (0.12, 160))  # spread and number of variations around the best plans
_KEEP = 8

# Costs. Distances are shares of the road width.
_OVER_COST = 60.0
_STEER_COST, _CHANGE_COST, _JERK_COST = 0.010, 0.012, 0.010
_PREPARE_COST = 0.10
_SKIP_COST, _BACK_COST = 0.5, 300.0  # cutting across to a later part of the road, driving the wrong way
_TURNED = 0.5  # rad of turning that makes a stretch of road a corner


@dataclass(frozen=True)
class Plan:
    """The chosen line."""

    curvature: np.ndarray  # per step
    margin: np.ndarray  # distance of the outermost wheel to its line per step; below 0 is over it
    step_m: float
    corner: int  # side of the next corner in sight: -1 left, 1 right, 0 none


class _RoadMap:
    """For every spot of floor: how far it is from the road centre, and how far along the road."""

    def __init__(self, path: np.ndarray, width: float) -> None:
        self.cell = width / _CELLS
        self.low = path.min(axis=0) - _AROUND * width
        size = np.ceil((path.max(axis=0) + _AROUND * width - self.low) / self.cell).astype(int) + 1
        px = (path - self.low) / self.cell
        lines = np.full((size[1], size[0]), 255, np.uint8)
        cv2.polylines(lines, [np.round(px * 16).astype(np.int32)], False, 0, 1, cv2.LINE_8, 4)
        _, labels = cv2.distanceTransformWithLabels(lines, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
        rows, cols = np.nonzero(lines == 0)
        nearest = np.empty(len(rows) + 1, np.int64)
        spots = np.column_stack([cols, rows]).astype(np.float32)
        away = ((spots[:, None] - px[None].astype(np.float32)) ** 2).sum(axis=2)
        nearest[labels[rows, cols]] = away.argmin(axis=1)
        i = nearest[labels]
        along = np.gradient(path, axis=0)
        along /= np.maximum(np.linalg.norm(along, axis=1, keepdims=True), 1e-9)
        arc = np.r_[0.0, np.cumsum(np.hypot(*np.diff(path, axis=0).T))]
        x = self.low[0] + self.cell * np.arange(size[0]) - path[i, 0]
        z = self.low[1] + self.cell * np.arange(size[1])[:, None] - path[i, 1]
        self.aside = (x * along[i, 1] - z * along[i, 0]).astype(np.float32).ravel()  # right is positive
        self.arc = (arc[i] + x * along[i, 0] + z * along[i, 1]).astype(np.float32).ravel()
        self.columns, self.rows = int(size[0]), int(size[1])

    def spots(self, x: np.ndarray, z: np.ndarray) -> np.ndarray:
        i = np.clip((x - self.low[0]) / self.cell + 0.5, 0, self.columns - 1).astype(np.intp)
        j = np.clip((z - self.low[1]) / self.cell + 0.5, 0, self.rows - 1).astype(np.intp)
        return j * self.columns + i


def corner_ahead(path: np.ndarray, start: int = 0) -> tuple[int, int]:
    """Side of the next corner on the path (-1 left, 1 right, 0 none) and where it begins."""
    steps = np.diff(path, axis=0)
    turn = np.unwrap(np.arctan2(steps[:, 0], steps[:, 1]))[start:]
    if len(turn) < 2:
        return 0, len(path)
    turned = np.flatnonzero(np.abs(turn - turn[0]) >= _TURNED)
    if len(turned) == 0:
        return 0, len(path)
    side = 1 if turn[turned[0]] > turn[0] else -1
    begun = np.flatnonzero(np.abs(turn[: turned[0] + 1] - turn[0]) <= 0.1)
    return side, start + int(begun[-1])


def _straight_on(path: np.ndarray, extra: float) -> np.ndarray:
    """The path with a straight piece added to both ends."""
    n = min(4, len(path) - 1)
    out, back = path[-1] - path[-1 - n], path[0] - path[n]
    out, back = (d / max(np.linalg.norm(d), 1e-9) for d in (out, back))
    return np.vstack([path[0] + extra * back, path, path[-1] + extra * out])


class LinePlanner:
    """Finds the steering that keeps all wheels furthest inside the road ahead."""

    def __init__(self, vehicle: VehicleModel, cfg: ControlConfig) -> None:
        self.vehicle = vehicle
        self.cfg = cfg
        # 1 is the tightest left turn, -1 the tightest right turn
        first, later = (1.0, 0.6, 0.3, 0.1, 0.0, -0.1, -0.3, -0.6, -1.0), (1.0, 0.5, 0.0, -0.5, -1.0)
        fan = np.array(np.meshgrid(first, later, later, later, indexing="ij"), dtype=np.float32).reshape(4, -1).T
        self._fan = np.column_stack([fan[:, 0], fan])  # the first two choices start equal
        self._spread = np.random.default_rng(7).normal(size=(max(n for _, n in _ROUNDS), len(_SEGMENTS))).astype(np.float32)
        self.reset()

    def reset(self) -> None:
        self._last: np.ndarray | None = None

    def plan(
        self, path: np.ndarray, width: float, pose: tuple[float, float, float], curvature: float, next_corner: int = 0
    ) -> Plan:
        """Best plan from a rear axle pose, for a car that is turning with ``curvature``."""
        road = _RoadMap(_straight_on(np.asarray(path, float), 1.5 * width), width)
        side, begins = corner_ahead(path)
        prepare = self._outside(path, begins, width, side or next_corner)
        start = curvature / (self.vehicle.max_left if curvature > 0 else self.vehicle.max_right)

        plans = self._fan if self._last is None else np.vstack([self._fan, self._last])
        cost, margin = self._judge(plans, road, width, pose, start, prepare)
        for spread, n in _ROUNDS:
            best = np.argpartition(cost, _KEEP)[:_KEEP]
            tries = np.clip(plans[best][np.arange(n) % _KEEP] + spread * self._spread[:n], -1.0, 1.0)
            new_cost, new_margin = self._judge(tries, road, width, pose, start, prepare)
            plans, cost, margin = np.vstack([plans[best], tries]), np.r_[cost[best], new_cost], np.vstack([margin[best], new_margin])
        i = int(cost.argmin())
        self._last = plans[i]
        return Plan(self._curvature(plans[i : i + 1])[0], margin[i], self.vehicle.step_m, side)

    def _outside(self, path, begins: int, width: float, side: int) -> tuple[float, float]:
        """Where to be on a straight, right of its centre, and how far along the road that holds."""
        car = self.vehicle
        if side == 0 and abs(car.max_left - car.max_right) > 0.15 * max(car.max_left, car.max_right):
            side = -1 if car.max_left < car.max_right else 1  # be ready for the harder one
        room = max(0.0, 0.5 * width - car.half_width_m - self.cfg.line_distance * width)
        arc = float(np.hypot(*np.diff(path[: begins + 1], axis=0).T).sum()) + 1.5 * width
        return -side * room, arc

    def _curvature(self, plans: np.ndarray) -> np.ndarray:
        turn = np.repeat(plans, _SEGMENTS, axis=1)
        return np.where(turn > 0, turn * self.vehicle.max_left, turn * self.vehicle.max_right)

    def _judge(self, plans, road: _RoadMap, width, pose, start, prepare) -> tuple[np.ndarray, np.ndarray]:
        car, step = self.vehicle, self.vehicle.step_m
        turn = self._curvature(plans) * step
        x0, z0, h0 = pose
        middle = h0 + np.cumsum(turn, axis=1) - 0.5 * turn
        x = x0 - np.cumsum(np.sin(middle), axis=1) * step
        z = z0 + np.cumsum(np.cos(middle), axis=1) * step
        h = middle + 0.5 * turn
        s, c = np.sin(h), np.cos(h)
        out = np.zeros(x.shape, np.float32)
        for ahead in (0.0, car.wheelbase_m):
            for beside in (-car.half_width_m, car.half_width_m):
                spots = road.spots(x - ahead * s + beside * c, z + ahead * c + beside * s)
                np.maximum(out, np.abs(road.aside[spots]), out=out)
        margin = 0.5 * width - out
        inside = margin / width
        near = np.maximum(0.0, self.cfg.line_distance - inside)
        over = np.maximum(0.0, -inside)
        cost = (self.cfg.line_weight * near**2 + _OVER_COST * over**2).mean(axis=1)

        spots = road.spots(x, z)
        arc = road.arc[spots]
        # the road must be followed, not left for another part of it, nor driven backwards
        jump = np.diff(arc, axis=1)
        cost += _SKIP_COST * (jump > 4.0 * step).mean(axis=1) + _BACK_COST * (jump < -0.3 * step).mean(axis=1)
        place, until = prepare
        straight = arc < until
        cost += _PREPARE_COST * (straight * ((road.aside[spots] - place) / width) ** 2).mean(axis=1)

        cost += _STEER_COST * (plans**2 @ np.array(_SEGMENTS, np.float32)) / _STEPS
        cost += _CHANGE_COST * (np.diff(plans, axis=1) ** 2).mean(axis=1)
        cost += _JERK_COST * (plans[:, 0] - start) ** 2
        return cost, margin
