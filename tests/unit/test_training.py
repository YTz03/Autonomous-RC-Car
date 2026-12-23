"""Unit and smoke tests for evolutionary simulation-based training."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from autonomous_rc_car.core_pipeline.config import ControlConfig, load_config
from autonomous_rc_car.fpv_simulator.telemetry import RaceTelemetry
from autonomous_rc_car.training.genome import (
    CONTROL_PARAM_BOUNDS,
    mutate_control_config,
)
from autonomous_rc_car.training.scoring import ScoreWeights, score_telemetry
from autonomous_rc_car.training.trainer import (
    EvolutionaryTrainer,
    TrainingConfig,
    retained_generations,
)


def test_mutate_control_config_stays_within_bounds_and_preserves_physical_limits() -> None:
    """Verify mutations stay within safe software bounds and never alter max_steer_rad.

    - Sent to: autonomous_rc_car.training.genome.mutate_control_config
    - Input: Default ControlConfig mutated 50 times with fixed RNG seed
    - Expected Output: All tunable fields stay inside CONTROL_PARAM_BOUNDS, min_speed <= max_speed,
      min_confidence < caution_confidence, and max_steer_rad remains unchanged
    """
    base = ControlConfig()
    rng = np.random.default_rng(123)
    cur = base
    for _ in range(50):
        cur = mutate_control_config(cur, rng, mutation_rate=0.6, scale=1.5)
        for name, bound in CONTROL_PARAM_BOUNDS.items():
            val = float(getattr(cur, name))
            assert bound.low <= val <= bound.high, f"{name}={val} outside [{bound.low}, {bound.high}]"
        assert cur.min_speed <= cur.max_speed
        assert cur.min_confidence < cur.caution_confidence
        assert cur.max_steer_rad == base.max_steer_rad


def test_score_telemetry_rewards_distance_and_penalizes_time_and_exits() -> None:
    """Verify fitness scoring rewards distance/laps and heavily penalizes lane exits and time.

    - Sent to: autonomous_rc_car.training.scoring.score_telemetry
    - Input: Fast clean telemetry vs slow clean telemetry vs off-track telemetry
    - Expected Output: fast_clean > slow_clean > off_track
    """
    weights = ScoreWeights()
    fast_clean = RaceTelemetry(
        track="white",
        laps_completed=1,
        lap_times_s=(12.0,),
        lane_exits=0,
        off_track_frames=0,
        mean_abs_offset_m=0.02,
        max_abs_offset_m=0.05,
        distance_m=10.0,
        elapsed_s=12.0,
        passed_min_goal=True,
    )
    slow_clean = RaceTelemetry(
        track="white",
        laps_completed=1,
        lap_times_s=(25.0,),
        lane_exits=0,
        off_track_frames=0,
        mean_abs_offset_m=0.02,
        max_abs_offset_m=0.05,
        distance_m=10.0,
        elapsed_s=25.0,
        passed_min_goal=True,
    )
    off_track = RaceTelemetry(
        track="white",
        laps_completed=0,
        lap_times_s=(),
        lane_exits=2,
        off_track_frames=20,
        mean_abs_offset_m=0.15,
        max_abs_offset_m=0.30,
        distance_m=10.0,
        elapsed_s=12.0,
        passed_min_goal=False,
    )

    assert score_telemetry(fast_clean, weights) > score_telemetry(slow_clean, weights)
    assert score_telemetry(slow_clean, weights) > score_telemetry(off_track, weights)


def test_retained_generations_matches_last_five_and_adaptive_stride_policy() -> None:
    """Verify retention keeps last 5 gens plus adaptive stride (10 up to 100, 20 up to 200, 30 up to 300).

    - Sent to: autonomous_rc_car.training.trainer.retained_generations
    - Input: current_gen in {50, 125, 225}, keep_last=5, keep_every=10
    - Expected Output: Stride scales to 10, 20, 30 respectively while keeping the last 5
    """
    assert retained_generations(50, keep_last=5, keep_every=10) == {
        1, 11, 21, 31, 41, 46, 47, 48, 49, 50
    }
    assert retained_generations(125, keep_last=5, keep_every=10) == {
        1, 21, 41, 61, 81, 101, 121, 122, 123, 124, 125
    }
    assert retained_generations(225, keep_last=5, keep_every=10) == {
        1, 31, 61, 91, 121, 151, 181, 211, 221, 222, 223, 224, 225
    }


def test_evolutionary_trainer_smoke_run_saves_original_best_and_no_videos(tmp_path: Path) -> None:
    """Verify headless trainer saves original, best, history.csv, retained gens, and zero mp4s.

    - Sent to: autonomous_rc_car.training.trainer.EvolutionaryTrainer.run
    - Input: 7 generations, population 2, 1.0 s sim rollout into tmp_path
    - Expected Output: original_config.yaml, best_config.yaml, history.csv exist;
      generations/ keeps {1, 3, 4, 5, 6, 7} (gen 2 pruned); no .mp4 files created;
      saved YAML loads cleanly via load_config
    """
    app_cfg = load_config(cli_overrides={"source": "sim"})
    train_cfg = TrainingConfig(
        generations=7,
        population=2,
        elite_count=1,
        tracks=("white",),
        sim_duration_s=1.0,
        keep_last_generations=5,
        keep_every_generations=10,
        workers=1,
        seed=7,
        output_dir=str(tmp_path),
    )
    trainer = EvolutionaryTrainer(app_cfg=app_cfg, train_cfg=train_cfg)
    summary = trainer.run(run_dir=tmp_path / "train_smoke")

    assert (summary.run_dir / "original_config.yaml").is_file()
    assert (summary.run_dir / "best_config.yaml").is_file()
    assert (summary.run_dir / "history.csv").is_file()
    assert list(summary.run_dir.rglob("*.mp4")) == []

    kept_names = [p.name for p in summary.retained_generation_files]
    assert kept_names == [
        "gen_001_best.yaml",
        "gen_003_best.yaml",
        "gen_004_best.yaml",
        "gen_005_best.yaml",
        "gen_006_best.yaml",
        "gen_007_best.yaml",
    ]

    # Verify saved YAML is directly usable with `--config`
    reloaded = load_config(
        override_path=summary.run_dir / "best_config.yaml",
        cli_overrides={"source": "sim"},
    )
    assert reloaded.control.min_speed == pytest.approx(summary.best_control.min_speed)
    assert reloaded.sim.max_speed_mps == pytest.approx(app_cfg.sim.max_speed_mps)


def test_trainer_resumes_from_highest_remaining_generation_after_deletion(tmp_path: Path) -> None:
    """Verify deleting the latest generation makes the next run resume from the new highest one.

    - Sent to: autonomous_rc_car.training.trainer.EvolutionaryTrainer.run
    - Input: Run 4 generations, delete gen_004_best.yaml, then run 2 more generations
    - Expected Output: Resumes from gen 3 and completes at gen 5 (creating gen_004 and gen_005)
    """
    app_cfg = load_config(cli_overrides={"source": "sim"})
    run_dir = tmp_path / "train_resume"

    first_cfg = TrainingConfig(
        generations=4,
        population=1,
        elite_count=1,
        tracks=("white",),
        sim_duration_s=0.4,
        workers=1,
        seed=11,
        output_dir=str(run_dir),
    )
    EvolutionaryTrainer(app_cfg=app_cfg, train_cfg=first_cfg).run(run_dir=run_dir)
    assert (run_dir / "generations" / "gen_004_best.yaml").is_file()

    # Delete generation 4 so generation 3 is now the highest
    (run_dir / "generations" / "gen_004_best.yaml").unlink()

    second_cfg = TrainingConfig(
        generations=2,
        population=1,
        elite_count=1,
        tracks=("white",),
        sim_duration_s=0.4,
        workers=1,
        seed=12,
        output_dir=str(run_dir),
    )
    resumed = EvolutionaryTrainer(app_cfg=app_cfg, train_cfg=second_cfg).run(run_dir=run_dir)
    assert resumed.generations_completed == 5
    assert (run_dir / "generations" / "gen_004_best.yaml").is_file()
    assert (run_dir / "generations" / "gen_005_best.yaml").is_file()

