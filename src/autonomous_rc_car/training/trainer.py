"""Evolutionary trainer optimizing DrivingController on the simulated tracks."""

from __future__ import annotations

import csv
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import yaml

from autonomous_rc_car.core_pipeline.config import (
    CarConfig,
    ControlConfig,
    PerceptionConfig,
    PipelineConfig,
    SimConfig,
)
from autonomous_rc_car.core_pipeline.pipeline import Pipeline
from autonomous_rc_car.driving_controller.controller import DrivingController
from autonomous_rc_car.fpv_simulator import RaceTelemetry, RoomTrackSimulator
from autonomous_rc_car.lane_perception import detector_for
from autonomous_rc_car.training.genome import mutate_control_config
from autonomous_rc_car.training.scoring import ScoreWeights, score_rollouts


@dataclass(frozen=True)
class TrainingConfig:
    """Hyperparameters for evolutionary controller training."""

    generations: int | None = None
    population: int = 12
    elite_count: int = 3
    mutation_rate: float = 0.40
    mutation_scale: float = 1.0
    tracks: tuple[str, ...] = ("white", "white_reverse", "pink", "pink_reverse")
    sim_duration_s: float = 20.0
    max_off_track_frames: int = 25
    keep_last_generations: int = 5
    keep_every_generations: int = 10
    workers: int = 1
    fast_render: bool = False
    seed: int = 42
    output_dir: str = "runs/training"


@dataclass(frozen=True)
class CandidateResult:
    """Evaluation outcome for a single ControlConfig candidate."""

    control: ControlConfig
    score: float
    telemetries: tuple[RaceTelemetry, ...]


@dataclass(frozen=True)
class TrainingSummary:
    """Summary returned when EvolutionaryTrainer.run() completes."""

    run_dir: Path
    original_score: float
    best_score: float
    best_control: ControlConfig
    generations_completed: int
    retained_generation_files: tuple[Path, ...]
    stopped_early: bool = False


def adaptive_keep_every(current_gen: int, base_every: int = 10) -> int:
    """Scale retention stride by +base_every every 100 generations (1..100: 10, 101..200: 20, ...)."""
    if current_gen <= 1:
        return base_every
    return base_every * (1 + (current_gen - 1) // 100)


def retained_generations(
    current_gen: int,
    *,
    keep_last: int = 5,
    keep_every: int = 10,
) -> set[int]:
    """Return 1-indexed generation numbers to keep: last `keep_last` plus adaptive stride."""
    if current_gen <= 0:
        return set()
    step = adaptive_keep_every(current_gen, base_every=keep_every)
    kept: set[int] = set()
    cutoff = max(1, current_gen - keep_last + 1)
    for g in range(1, current_gen + 1):
        if g >= cutoff or ((g - 1) % step == 0):
            kept.add(g)
    return kept


def _evaluate_candidate_task(
    args: tuple[
        ControlConfig,
        PerceptionConfig,
        SimConfig,
        CarConfig,
        tuple[str, ...],
        float,
        int,
        bool,
        ScoreWeights,
    ],
) -> CandidateResult:
    """Top-level picklable worker function for headless simulation evaluation."""
    (
        control_cfg,
        perception_cfg,
        base_sim_cfg,
        car_cfg,
        tracks,
        sim_duration_s,
        max_off_track,
        fast_render,
        weights,
    ) = args
    telemetries: list[RaceTelemetry] = []
    for track_name in tracks:
        sim_cfg = replace(
            base_sim_cfg,
            track=track_name,
            max_duration_s=sim_duration_s,
            realism=False,
            width=perception_cfg.proc_width if fast_render else base_sim_cfg.width,
            height=perception_cfg.proc_height if fast_render else base_sim_cfg.height,
        )
        sim = RoomTrackSimulator(sim_cfg, car_cfg, max_off_track_frames=max_off_track)
        detector = detector_for(sim.detector_source, perception_cfg)
        controller = DrivingController(control_cfg)
        pipeline = Pipeline(
            source=sim,
            sink=sim,
            perception=detector,
            control=controller,
            overlay=None,
            recorder=None,
            max_duration_s=sim_duration_s,
        )
        pipeline.run()
        telemetries.append(sim.telemetry())

    score = score_rollouts(telemetries, weights)
    return CandidateResult(control=control_cfg, score=score, telemetries=tuple(telemetries))


def _write_control_yaml(path: Path, control_cfg: ControlConfig, metadata_comment: str | None = None) -> None:
    """Write a standalone YAML override file loadable via `--config <path>`."""
    payload: dict[str, Any] = {"control": control_cfg.to_dict()}
    text = yaml.safe_dump(payload, sort_keys=False)
    if metadata_comment:
        text = f"# {metadata_comment}\n{text}"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _find_latest_generation(gen_dir: Path) -> tuple[int, Path] | None:
    """Return (highest_gen_num, path) among `gen_*_best.yaml`, or None if empty."""
    latest_num = 0
    latest_path: Path | None = None
    for path in gen_dir.glob("gen_*_best.yaml"):
        parts = path.stem.split("_")
        if len(parts) >= 2 and parts[1].isdigit():
            num = int(parts[1])
            if num > latest_num:
                latest_num = num
                latest_path = path
    if latest_path is None:
        return None
    return latest_num, latest_path


def _load_control_yaml(path: Path, fallback: ControlConfig) -> ControlConfig:
    """Load ControlConfig overrides from a saved generation YAML file."""
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    ctrl = data.get("control")
    if not isinstance(ctrl, dict):
        return fallback
    valid_fields = {k: v for k, v in ctrl.items() if hasattr(fallback, k)}
    return replace(fallback, **valid_fields)


class EvolutionaryTrainer:
    """Headless evolutionary optimizer for DrivingController parameters."""

    def __init__(
        self,
        app_cfg: PipelineConfig,
        train_cfg: TrainingConfig | None = None,
        weights: ScoreWeights | None = None,
    ) -> None:
        self.app_cfg = app_cfg
        self.train_cfg = train_cfg or TrainingConfig()
        self.weights = weights or ScoreWeights()
        if self.train_cfg.generations is not None and self.train_cfg.generations < 1:
            raise ValueError("generations must be >= 1 or None (unlimited)")
        if self.train_cfg.population < 1:
            raise ValueError("population must be >= 1")
        if self.train_cfg.elite_count < 1:
            raise ValueError("elite_count must be >= 1")

    def _evaluate_batch(
        self,
        candidates: Sequence[ControlConfig],
        executor: ProcessPoolExecutor | None,
    ) -> list[CandidateResult]:
        tasks = [
            (
                cand,
                self.app_cfg.perception,
                self.app_cfg.sim,
                self.app_cfg.car,
                self.train_cfg.tracks,
                self.train_cfg.sim_duration_s,
                self.train_cfg.max_off_track_frames,
                self.train_cfg.fast_render,
                self.weights,
            )
            for cand in candidates
        ]
        if executor is not None and len(tasks) > 1:
            return list(executor.map(_evaluate_candidate_task, tasks))
        return [_evaluate_candidate_task(t) for t in tasks]

    def _prune_generations(self, gen_dir: Path, current_gen: int) -> None:
        keep = retained_generations(
            current_gen,
            keep_last=self.train_cfg.keep_last_generations,
            keep_every=self.train_cfg.keep_every_generations,
        )
        for path in gen_dir.glob("gen_*_best.yaml"):
            stem_parts = path.stem.split("_")
            if len(stem_parts) >= 2 and stem_parts[1].isdigit():
                gen_num = int(stem_parts[1])
                if gen_num not in keep:
                    path.unlink(missing_ok=True)

    def run(self, run_dir: Path | None = None) -> TrainingSummary:
        """Execute evolutionary training, resuming from the highest saved generation if present."""
        out_dir = Path(run_dir) if run_dir is not None else Path(self.train_cfg.output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        gen_dir = out_dir / "generations"
        gen_dir.mkdir(parents=True, exist_ok=True)

        rng = np.random.default_rng(self.train_cfg.seed)
        original_control = self.app_cfg.control

        # Preserve the untouched original algorithm separately (never overwrite if already saved)
        orig_path = out_dir / "original_config.yaml"
        if not orig_path.exists():
            _write_control_yaml(
                orig_path,
                original_control,
                metadata_comment="Original baseline controller configuration before training",
            )

        # Resume from the highest existing generation file if any are present
        latest = _find_latest_generation(gen_dir)
        if latest is not None:
            start_gen, latest_path = latest
            seed_control = _load_control_yaml(latest_path, original_control)
            print(f"Resuming from highest saved generation: gen {start_gen} ({latest_path.name})")
        else:
            start_gen = 0
            seed_control = original_control

        history_path = out_dir / "history.csv"
        write_header = not history_path.exists()
        executor: ProcessPoolExecutor | None = (
            ProcessPoolExecutor(max_workers=self.train_cfg.workers)
            if self.train_cfg.workers > 1
            else None
        )

        completed_gens = start_gen
        stopped_early = False
        try:
            # Evaluate starting baseline (original or resumed highest generation)
            baseline_res = self._evaluate_batch([seed_control], executor)[0]
            original_score = baseline_res.score
            overall_best = baseline_res

            best_path = out_dir / "best_config.yaml"
            if not best_path.exists():
                _write_control_yaml(
                    best_path,
                    overall_best.control,
                    metadata_comment=(
                        f"Overall best controller (gen={start_gen} baseline, score={overall_best.score:.3f})"
                    ),
                )

            # Seed next generation: starting control + mutated variants
            population: list[ControlConfig] = [seed_control]
            while len(population) < self.train_cfg.population:
                population.append(
                    mutate_control_config(
                        seed_control,
                        rng,
                        mutation_rate=self.train_cfg.mutation_rate,
                        scale=self.train_cfg.mutation_scale,
                    )
                )

            with history_path.open("a", newline="", encoding="utf-8") as fh:
                writer = csv.writer(fh)
                if write_header:
                    writer.writerow(
                        [
                            "generation",
                            "best_score",
                            "mean_score",
                            "overall_best_score",
                            "best_distance_m",
                            "best_laps",
                            "best_lane_exits",
                            "best_elapsed_s",
                        ]
                    )

                gen = start_gen
                target_end = (
                    None
                    if self.train_cfg.generations is None
                    else start_gen + self.train_cfg.generations
                )
                while target_end is None or gen < target_end:
                    gen += 1
                    results = self._evaluate_batch(population, executor)
                    results.sort(key=lambda r: r.score, reverse=True)

                    gen_best = results[0]
                    mean_score = sum(r.score for r in results) / float(len(results))

                    if gen_best.score > overall_best.score:
                        overall_best = gen_best
                        _write_control_yaml(
                            out_dir / "best_config.yaml",
                            overall_best.control,
                            metadata_comment=(
                                f"Overall best controller (gen={gen}, score={overall_best.score:.3f})"
                            ),
                        )

                    # Save this generation's best and prune older generations per retention policy
                    _write_control_yaml(
                        gen_dir / f"gen_{gen:03d}_best.yaml",
                        gen_best.control,
                        metadata_comment=f"Generation {gen} best controller (score={gen_best.score:.3f})",
                    )
                    self._prune_generations(gen_dir, gen)

                    mean_dist = sum(t.distance_m for t in gen_best.telemetries) / len(
                        gen_best.telemetries
                    )
                    total_laps = sum(t.laps_completed for t in gen_best.telemetries)
                    total_exits = sum(t.lane_exits for t in gen_best.telemetries)
                    mean_elapsed = sum(t.elapsed_s for t in gen_best.telemetries) / len(
                        gen_best.telemetries
                    )
                    writer.writerow(
                        [
                            gen,
                            f"{gen_best.score:.3f}",
                            f"{mean_score:.3f}",
                            f"{overall_best.score:.3f}",
                            f"{mean_dist:.3f}",
                            total_laps,
                            total_exits,
                            f"{mean_elapsed:.3f}",
                        ]
                    )
                    fh.flush()
                    completed_gens = gen
                    print(
                        f"Gen {gen:03d} | best={gen_best.score:7.2f} | mean={mean_score:7.2f} | "
                        f"overall_best={overall_best.score:7.2f} | dist={mean_dist:5.2f}m | "
                        f"laps={total_laps} | exits={total_exits}",
                        flush=True,
                    )

                    # Build next generation: elites + mutated children
                    elite_n = min(self.train_cfg.elite_count, len(results))
                    elites = [r.control for r in results[:elite_n]]
                    next_pop: list[ControlConfig] = list(elites)
                    while len(next_pop) < self.train_cfg.population:
                        parent = elites[int(rng.integers(0, len(elites)))]
                        next_pop.append(
                            mutate_control_config(
                                parent,
                                rng,
                                mutation_rate=self.train_cfg.mutation_rate,
                                scale=self.train_cfg.mutation_scale,
                            )
                        )
                    population = next_pop
        except KeyboardInterrupt:
            stopped_early = True
            if executor is not None:
                procs = list((getattr(executor, "_processes", None) or {}).values())
                executor.shutdown(wait=False, cancel_futures=True)
                for proc in procs:
                    try:
                        proc.terminate()
                    except OSError:
                        pass
                executor = None
        finally:
            if executor is not None:
                executor.shutdown(wait=True)

        retained_files = tuple(sorted(gen_dir.glob("gen_*_best.yaml")))
        return TrainingSummary(
            run_dir=out_dir,
            original_score=original_score if "original_score" in locals() else 0.0,
            best_score=overall_best.score if "overall_best" in locals() else 0.0,
            best_control=overall_best.control if "overall_best" in locals() else original_control,
            generations_completed=completed_gens,
            retained_generation_files=retained_files,
            stopped_early=stopped_early,
        )
