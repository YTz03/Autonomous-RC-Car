"""Commands: measure, train, accept, undo."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from autonomous_rc_car.core_pipeline.config import ConfigError, load_config
from autonomous_rc_car.training_benchmark.accept import accept, undo
from autonomous_rc_car.training_benchmark.drives import BENCHMARK_SEEDS, better, measure, starts_for, table
from autonomous_rc_car.training_benchmark.training import TrainingError, new_folder, train, trainings

DEFAULT_CONFIG = Path("config/default.yaml")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m autonomous_rc_car.training_benchmark")
    commands = parser.add_subparsers(dest="command", required=True)
    add = {name: commands.add_parser(name, help=text) for name, text in (
        ("measure", "drive all tracks and print a table"),
        ("train", "search better settings, then exam and report"),
        ("accept", "use the settings of a training"),
        ("undo", "go back to the settings before the last accept"),
    )}
    for command in add.values():
        command.add_argument("--config", type=Path, default=DEFAULT_CONFIG, help="settings file")
    for name in ("train", "accept", "undo"):
        add[name].add_argument("--root", type=Path, default=Path("trainings"), help="folder of all trainings")
    for name in ("measure", "train"):
        add[name].add_argument("--at-once", type=int, default=2, help="drives at the same time")
    add["measure"].add_argument("--against", type=Path, help="second settings file to compare with")
    add["train"].add_argument("--hours", type=float, help="time limit, 8 if not given; --continue keeps the old one")
    add["train"].add_argument("--trial", action="store_true", help="short run to see that it works")
    add["train"].add_argument("--continue", dest="resume", action="store_true", help="go on with a stopped training")
    add["accept"].add_argument("folder", type=Path, nargs="?", help="default: the newest finished full training")
    return parser


def _measure(args) -> None:
    # a settings file may hold only what differs from config/default.yaml, such as best.yaml
    paths = [args.config] + ([args.against] if args.against else [])
    cfgs = [load_config(override_path=p, default_path=DEFAULT_CONFIG, cli_overrides={"source": "sim"}) for p in paths]
    starts = starts_for(BENCHMARK_SEEDS)
    print(f"{len(paths) * len(starts)} drives, {args.at_once} at once", flush=True)
    results = measure(cfgs[0], [c.control for c in cfgs], starts, args.at_once)
    for path, part in zip(paths, results):
        print(f"\n{path}\n{table(part)}")
    if args.against:
        first, second = (c.control.max_speed for c in cfgs)
        if better(results[0], results[1], first, second):
            print(f"\nBetter: {args.config}")
        elif better(results[1], results[0], second, first):
            print(f"\nBetter: {args.against}")
        else:
            print("\nNeither is better.")


def _train(args) -> None:
    hours = 8.0 if args.hours is None else args.hours
    if args.resume:
        folder = next((f for f, state in trainings(args.root) if state["phase"] != "done"), None)
        if folder is None:
            raise TrainingError("There is no unfinished training to continue.")
        print(f"continuing {folder}", flush=True)
    else:
        folder = new_folder(args.root)
    report = train(folder, hours, args.trial, args.at_once, config_path=args.config)
    print(f"Done. Read {report}")


def _newest_full(root: Path) -> Path:
    done = [(folder, state) for folder, state in trainings(root) if state["phase"] == "done"]
    full = next((folder for folder, state in done if not state["trial"]), None)
    if full is None:
        raise TrainingError(
            "There are only trials, and a trial cannot be accepted. Run 'train' first."
            if done
            else "There is no finished training to accept."
        )
    return full


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if getattr(args, "at_once", 1) < 1:
            raise TrainingError("--at-once must be 1 or more.")
        if args.command == "measure":
            _measure(args)
        elif args.command == "train":
            _train(args)
        elif args.command == "accept":
            folder = args.folder or _newest_full(args.root)
            print(f"training: {folder}")
            accept(folder, args.config)
        else:
            undo(args.config, args.root)
    except (ConfigError, TrainingError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopped." + (" Go on with: train --continue" if args.command == "train" else ""))
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
