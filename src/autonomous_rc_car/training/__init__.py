"""Evolutionary simulation-based training for the autonomous driving controller."""

from autonomous_rc_car.training.genome import (
    CONTROL_PARAM_BOUNDS,
    ParamBound,
    enforce_control_invariants,
    mutate_control_config,
)
from autonomous_rc_car.training.scoring import ScoreWeights, score_rollouts, score_telemetry
from autonomous_rc_car.training.trainer import (
    CandidateResult,
    EvolutionaryTrainer,
    TrainingConfig,
    TrainingSummary,
    retained_generations,
)

__all__ = [
    "CONTROL_PARAM_BOUNDS",
    "CandidateResult",
    "EvolutionaryTrainer",
    "ParamBound",
    "ScoreWeights",
    "TrainingConfig",
    "TrainingSummary",
    "enforce_control_invariants",
    "mutate_control_config",
    "retained_generations",
    "score_rollouts",
    "score_telemetry",
]
