"""CLI entry point for headless evolutionary training: `python -m autonomous_rc_car.training`."""

from __future__ import annotations

import argparse
import os
import sys
from typing import Sequence

from autonomous_rc_car.core_pipeline.config import ConfigError, load_config
from autonomous_rc_car.training.trainer import EvolutionaryTrainer, TrainingConfig


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="autonomous_rc_car.training",
        description="Run headless evolutionary training on the simulated tracks without video/log clutter.",
    )
    parser.add_argument("--config", type=str, default=None, help="Optional base YAML override file")
    parser.add_argument(
        "--generations",
        type=int,
        default=None,
        help="Optional max generations (default: unlimited until Ctrl+C)",
    )
    parser.add_argument(
        "--population",
        type=int,
        default=None,
        help="Candidates per generation (>= 1); prompted interactively if omitted",
    )
    parser.add_argument("--elites", type=int, default=3, help="Top candidates kept each generation")
    parser.add_argument(
        "--tracks",
        type=str,
        nargs="+",
        default=["white", "white_reverse", "pink", "pink_reverse"],
        choices=["white", "white_reverse", "pink", "pink_reverse"],
        help="Simulator track(s) to evaluate each candidate on (default: all tracks)",
    )
    parser.add_argument(
        "--sim-duration",
        type=float,
        default=20.0,
        help="Max simulated seconds per rollout",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=None,
        help="Parallel worker processes; prompted interactively if omitted",
    )
    parser.add_argument(
        "--fast-render",
        action="store_true",
        default=None,
        help="Render sim at perception resolution (320x180) for ~2-3x faster training",
    )
    parser.add_argument(
        "--no-prompt",
        action="store_true",
        help="Skip interactive prompts and use defaults for any unspecified options",
    )
    parser.add_argument("--seed", type=int, default=42, help="Random seed for mutations")
    parser.add_argument(
        "--runs-dir",
        type=str,
        default="runs/training",
        help="Training output/resume directory (default: runs/training)",
    )
    return parser


def _prompt_population(default_pop: int = 16) -> int:
    print(f"\nHow many cars per generation would you like to run?")
    print(f"  Recommendation: 12-24 cars (more cars explore better, fewer run faster).")
    while True:
        raw = input(f"Cars per generation [default {default_pop}]: ").strip()
        if not raw:
            return default_pop
        if raw.isdigit() and int(raw) >= 1:
            return int(raw)
        print("  Please enter a whole number >= 1.")


def _prompt_compute_profile(cpu_count: int) -> tuple[int, bool]:
    balanced_workers = max(1, cpu_count // 2)
    max_workers = max(1, cpu_count)
    print(f"\nDetected {cpu_count} CPU core(s). Choose a computing resource profile:")
    print(f"  [1] Standard     - 1 worker, full 640x360 render (lowest CPU usage)")
    print(
        f"  [2] Balanced     - {balanced_workers} worker(s), fast 320x180 render (Recommended)"
    )
    print(f"  [3] Max Speed    - {max_workers} worker(s), fast 320x180 render (uses all CPU cores)")
    print(f"  [4] Custom       - choose your own worker count and render mode")
    while True:
        choice = input("Select profile [1-4, default 2]: ").strip() or "2"
        if choice == "1":
            return 1, False
        if choice == "2":
            return balanced_workers, True
        if choice == "3":
            return max_workers, True
        if choice == "4":
            while True:
                w_raw = input(f"Number of parallel workers [1-{max_workers}, default {balanced_workers}]: ").strip()
                if not w_raw:
                    workers = balanced_workers
                    break
                if w_raw.isdigit() and int(w_raw) >= 1:
                    workers = int(w_raw)
                    break
                print("  Please enter a whole number >= 1.")
            fr_raw = input("Enable fast 320x180 training render? [Y/n]: ").strip().lower()
            fast_render = fr_raw not in {"n", "no"}
            return workers, fast_render
        print("  Please enter 1, 2, 3, or 4.")


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        app_cfg = load_config(override_path=args.config, cli_overrides={"source": "sim"})
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    cpu_count = os.cpu_count() or 1
    interactive = (not args.no_prompt) and sys.stdin.isatty()

    population = args.population
    if population is None:
        population = _prompt_population(default_pop=16) if interactive else 12

    workers = args.workers
    fast_render = args.fast_render
    if workers is None and fast_render is None and interactive:
        workers, fast_render = _prompt_compute_profile(cpu_count)
    else:
        workers = workers if workers is not None else 1
        fast_render = bool(fast_render) if fast_render is not None else False

    gen_label = "unlimited" if args.generations is None else str(args.generations)
    print(
        f"\nStarting training: generations={gen_label}, population={population}, "
        f"workers={workers}, fast_render={fast_render}, tracks={args.tracks}"
    )
    print("Emergency stop: press Ctrl+C at any time to immediately halt workers and keep progress.")

    train_cfg = TrainingConfig(
        generations=args.generations,
        population=population,
        elite_count=min(args.elites, population),
        tracks=tuple(args.tracks),
        sim_duration_s=args.sim_duration,
        workers=workers,
        fast_render=fast_render,
        seed=args.seed,
        output_dir=args.runs_dir,
    )
    trainer = EvolutionaryTrainer(app_cfg=app_cfg, train_cfg=train_cfg)
    summary = trainer.run()

    status_label = "Emergency stopped" if summary.stopped_early else "Training complete"
    print(
        f"\n{status_label}: generations={summary.generations_completed} "
        f"original_score={summary.original_score:.2f} best_score={summary.best_score:.2f} "
        f"run_dir={summary.run_dir}"
    )
    print(f"Retained generation configs ({len(summary.retained_generation_files)}):")
    for p in summary.retained_generation_files:
        print(f"  - {p}")
    print(
        f"\nTo simulate and record any saved algorithm, run:\n"
        f"  python -m autonomous_rc_car --source sim --track {args.tracks[0]} "
        f"--config {summary.run_dir / 'best_config.yaml'}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
