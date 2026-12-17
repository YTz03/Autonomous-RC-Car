"""Parameter genome, safe bounds, and random mutation for ControlConfig."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Mapping

import numpy as np

from autonomous_rc_car.core_pipeline.config import ControlConfig


@dataclass(frozen=True)
class ParamBound:
    """Valid range and base Gaussian mutation standard deviation for one parameter."""

    low: float
    high: float
    sigma: float


# Tunable software control parameters ONLY.
# Physical hardware parameters (sim.max_speed_mps, sim.wheelbase_m, control.max_steer_rad,
# car.throttle_max, etc.) are intentionally excluded and remain frozen during training.
CONTROL_PARAM_BOUNDS: Mapping[str, ParamBound] = {
    "k_offset": ParamBound(0.5, 8.0, 0.45),
    "k_heading": ParamBound(0.05, 2.0, 0.12),
    "k_curvature": ParamBound(0.0, 0.50, 0.03),
    "min_speed": ParamBound(10.0, 55.0, 4.0),
    "max_speed": ParamBound(30.0, 100.0, 6.0),
    "k_speed_curvature": ParamBound(0.0, 3.0, 0.20),
    "k_speed_offset": ParamBound(0.0, 6.0, 0.40),
    "k_speed_steer": ParamBound(0.0, 2.0, 0.15),
    "steer_smoothing": ParamBound(0.10, 1.0, 0.08),
    "max_steer_rate_per_s": ParamBound(80.0, 500.0, 35.0),
    "max_accel_rate_per_s": ParamBound(40.0, 350.0, 25.0),
    "max_decel_rate_per_s": ParamBound(80.0, 500.0, 35.0),
    "min_confidence": ParamBound(0.15, 0.50, 0.04),
    "caution_confidence": ParamBound(0.45, 0.90, 0.05),
}


def _clamp(val: float, low: float, high: float) -> float:
    return float(max(low, min(high, val)))


def enforce_control_invariants(cfg: ControlConfig) -> ControlConfig:
    """Clamp all tunable fields to bounds and enforce cross-field ordering invariants."""
    updates: dict[str, float] = {}
    for name, bound in CONTROL_PARAM_BOUNDS.items():
        updates[name] = _clamp(float(getattr(cfg, name)), bound.low, bound.high)

    if updates["min_speed"] > updates["max_speed"]:
        updates["min_speed"] = updates["max_speed"]

    if updates["caution_confidence"] <= updates["min_confidence"] + 0.05:
        updates["caution_confidence"] = _clamp(
            updates["min_confidence"] + 0.05,
            CONTROL_PARAM_BOUNDS["caution_confidence"].low,
            CONTROL_PARAM_BOUNDS["caution_confidence"].high,
        )
        if updates["min_confidence"] >= updates["caution_confidence"]:
            updates["min_confidence"] = max(
                CONTROL_PARAM_BOUNDS["min_confidence"].low,
                updates["caution_confidence"] - 0.05,
            )

    return replace(cfg, **updates)


def mutate_control_config(
    cfg: ControlConfig,
    rng: np.random.Generator,
    *,
    mutation_rate: float = 0.4,
    scale: float = 1.0,
) -> ControlConfig:
    """Return a randomly mutated copy of ControlConfig within safe software bounds."""
    if not (0.0 <= mutation_rate <= 1.0):
        raise ValueError(f"mutation_rate must be in [0, 1], got {mutation_rate!r}")
    if scale < 0.0:
        raise ValueError(f"scale must be >= 0, got {scale!r}")

    if mutation_rate == 0.0 or scale == 0.0:
        return enforce_control_invariants(cfg)

    names = list(CONTROL_PARAM_BOUNDS.keys())
    selected = [name for name in names if float(rng.random()) < mutation_rate]
    if not selected:
        selected = [names[int(rng.integers(0, len(names)))]]

    updates: dict[str, float] = {}
    for name in selected:
        bound = CONTROL_PARAM_BOUNDS[name]
        cur = float(getattr(cfg, name))
        delta = float(rng.normal(0.0, bound.sigma * scale))
        updates[name] = _clamp(cur + delta, bound.low, bound.high)

    return enforce_control_invariants(replace(cfg, **updates))
