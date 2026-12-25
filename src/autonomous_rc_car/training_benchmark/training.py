"""The training: rounds of variations, saving, continuing, the last choice and the exam."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import time
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from functools import partial
from pathlib import Path

import numpy as np
import yaml

from autonomous_rc_car.core_pipeline.config import TRAINED_LIMITS, ControlConfig, PipelineConfig, load_config
from autonomous_rc_car.training_benchmark.drives import (
    TRACKS,
    DriveResult,
    Start,
    TrainingError,
    better,
    measure as measure_drives,
    rank,
    starts_for,
    summary,
    workers,
)
from autonomous_rc_car.training_benchmark.report import write_report

NAMES = tuple(TRAINED_LIMITS)
_LOW, _HIGH = (np.log([TRAINED_LIMITS[n][i] for n in NAMES]) for i in (0, 1))
_FIRST_PRACTICE_SEED = 10001
_EXAM_SEEDS = range(1001, 10000)


@dataclass(frozen=True)
class Plan:
    """How big a training is."""

    variations: int = 12  # per round, the first one is the middle itself
    seeds: int = 2  # new starts per track in every round
    weights: tuple[int, ...] = (4, 3, 2, 1)  # of the best ones, for the new middle
    rounds: int | None = None  # None: as many as the time allows
    choice_seeds: int = 10  # 0: the last middle goes straight to the exam
    exam_seeds: int = 20
    tracks: tuple[str, ...] = TRACKS

    def round_drives(self) -> int:
        return self.variations * self.seeds * len(self.tracks)

    def end_drives(self) -> int:
        """Last choice (3 candidates) and exam (old and new)."""
        return (3 * self.choice_seeds + 2 * self.exam_seeds) * len(self.tracks)


FULL = Plan()
TRIAL = Plan(variations=4, seeds=1, weights=(2, 1), rounds=2, choice_seeds=0, exam_seeds=1)


@dataclass
class ExamResult:
    old: dict[str, float]  # the trained numbers before
    new: dict[str, float]
    old_results: list[DriveResult]
    new_results: list[DriveResult]
    recommended: bool
    reason: str


def load_settings(path: Path) -> PipelineConfig:
    return load_config(default_path=path, cli_overrides={"source": "sim"})


def numbers(control: ControlConfig) -> dict[str, float]:
    return {name: getattr(control, name) for name in NAMES}


def _from_log(x: np.ndarray) -> dict[str, float]:
    return {n: float(np.clip(round(float(np.exp(v)), 3), *TRAINED_LIMITS[n])) for n, v in zip(NAMES, x)}


def fingerprint(package: Path = Path(__file__).resolve().parents[1]) -> str:
    """Changes when the code that drives or judges changes."""
    files = [package / "training_benchmark" / "drives.py", package / "training_benchmark" / "training.py"]
    files.append(package / "car_bridge" / "protocol.py")  # the simulator reads the command bytes with it
    for folder in ("lane_perception", "driving_controller", "fpv_simulator", "core_pipeline"):
        files += [
            f for f in (package / folder).rglob("*") if f.is_file() and (f.suffix == ".py" or "assets" in f.parts)
        ]
    digest = hashlib.sha256()
    for f in sorted(files):
        digest.update(f.relative_to(package).as_posix().encode() + b"\0" + f.read_bytes() + b"\0")
    return digest.hexdigest()


def read_state(folder: Path) -> dict:
    return json.loads((folder / "state.json").read_text(encoding="utf-8"))


def _save(folder: Path, state: dict) -> None:
    """state.json in one step, so a stop never leaves half a file; then the readable files."""
    part = folder / "state.json.part"
    part.write_text(json.dumps(state), encoding="utf-8")
    os.replace(part, folder / "state.json")
    if state["rows"]:
        out = io.StringIO()
        table = csv.DictWriter(out, fieldnames=list(state["rows"][0]), lineterminator="\n")
        table.writeheader()
        table.writerows(state["rows"])
        (folder / "rounds.csv").write_text(out.getvalue(), encoding="utf-8")
    if state["best"]:
        best = yaml.safe_dump({"control": state["best"]}, sort_keys=False)
        (folder / "best.yaml").write_text(best, encoding="utf-8")


def new_folder(root: Path) -> Path:
    stem = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    folder, n = root / stem, 1
    while folder.exists():
        folder, n = root / f"{stem}_{n}", n + 1
    return folder


def trainings(root: Path) -> list[tuple[Path, dict]]:
    """All trainings, newest first."""
    found = []
    for folder in sorted(root.glob("*/state.json"), reverse=True):
        try:
            found.append((folder.parent, read_state(folder.parent)))
        except (OSError, ValueError):
            continue
    return found


def _drive_estimate(at_once: int) -> float:
    """Seconds per drive on the owner's computer, used until a round was timed (research section 4)."""
    return float(np.interp(at_once, [1, 2, 3, 4], [15.0, 8.6, 6.5, 5.7]))


def _fits(plan: Plan, hours: float, used: float, drive_s: float) -> bool:
    return used * 3600.0 + drive_s * (plan.round_drives() + plan.end_drives()) <= hours * 3600.0


def _too_short(plan: Plan, hours: float, drive_s: float) -> TrainingError:
    need = drive_s * (plan.round_drives() + plan.end_drives()) / 3600.0
    return TrainingError(f"Not even one round fits into {hours:g} h: about {need:.1f} h are needed. Nothing was started.")


def _start(folder: Path, config_path: Path, hours: float, trial: bool, at_once: int, plan: Plan, seed: int | None) -> None:
    cfg = load_config(default_path=config_path, cli_overrides={"source": "sim"})
    if not trial and not _fits(plan, hours, 0.0, _drive_estimate(at_once)):
        raise _too_short(plan, hours, _drive_estimate(at_once))
    used = {s for _, state in trainings(folder.parent) for s in state["exam_seeds"]}
    rng = np.random.default_rng(seed)
    exam_seeds = rng.choice([s for s in _EXAM_SEEDS if s not in used], plan.exam_seeds, replace=False)
    start = np.clip(np.log([max(getattr(cfg.control, n), TRAINED_LIMITS[n][0]) for n in NAMES]), _LOW, _HIGH)

    folder.mkdir(parents=True, exist_ok=True)
    (folder / "settings.yaml").write_text(yaml.safe_dump(cfg.to_dict(), sort_keys=False), encoding="utf-8")
    state = {
        "phase": "rounds",
        "trial": trial,
        "hours": hours,
        "hours_used": 0.0,
        "plan": asdict(plan),
        "limits": TRAINED_LIMITS,
        "fingerprint": fingerprint(),
        "round": 0,
        "drives": 0,
        "drive_s": None,
        "middle": start.tolist(),
        "spread": (0.22 * (_HIGH - _LOW)).tolist(),
        "rng": rng.bit_generator.state,
        "next_seed": _FIRST_PRACTICE_SEED,
        "exam_seeds": [int(s) for s in exam_seeds],
        "history": [],  # the middle of every round and how it did
        "rows": [],
        "best": None,
        "chosen": None,
        "choice_results": [],  # one part per setting driven, so a stop loses little
        "exam_results": [],
        "exam": None,
        "errors": {},
    }
    _save(folder, state)


def _drive_all(state: dict, run, settings: list[ControlConfig], starts: list[Start]) -> list[list[DriveResult]]:
    """Drive, and keep the count, the errors and the time used."""
    began = time.monotonic()
    results = run(settings, starts)
    state["hours_used"] += (time.monotonic() - began) / 3600.0
    state["drives"] += len(settings) * len(starts)
    for r in (r for part in results for r in part if r.error):
        state["errors"][r.error] = state["errors"].get(r.error, 0) + 1
    return results


def _in_pieces(
    folder: Path, state: dict, run, key: str, title: str, settings: list[ControlConfig], starts: list[Start]
) -> list[list[DriveResult]]:
    """Drive one setting after the other, saving each one; after a stop only the rest is driven."""
    done = state[key]
    for control in settings[len(done) :]:
        [results] = _drive_all(state, run, [control], starts)
        done.append([asdict(r) for r in results])
        _save(folder, state)
        s = summary(results)
        print(f"{title} {len(done)} of {len(settings)}: clean {s['clean']}/{s['starts']}, "
              f"finished {s['finished']}/{s['starts']}", flush=True)
    return [[DriveResult(**r) for r in part] for part in done]


def _round(state: dict, plan: Plan, base: ControlConfig, run) -> str:
    """One round: variations around the middle, then the middle moves to the best of them."""
    rng = np.random.default_rng()
    rng.bit_generator.state = state["rng"]
    middle, spread = np.array(state["middle"]), np.array(state["spread"])
    noise = rng.standard_normal((plan.variations - 1, len(NAMES)))
    points = np.vstack([middle, np.clip(middle + spread * noise, _LOW, _HIGH)])
    settings = [replace(base, **_from_log(x)) for x in points]
    seed = state["next_seed"]
    starts = starts_for(range(seed, seed + plan.seeds), plan.tracks)

    before = state["hours_used"]
    results = _drive_all(state, run, settings, starts)
    state["drive_s"] = (state["hours_used"] - before) * 3600.0 / (len(settings) * len(starts))

    keys = [(*rank(r), -c.max_speed) for r, c in zip(results, settings)]
    best = sorted(range(len(keys)), key=keys.__getitem__, reverse=True)[: len(plan.weights)]
    weights = np.array(plan.weights, dtype=float) / sum(plan.weights)
    state["middle"] = (weights @ points[best]).tolist()
    moved = np.sqrt(weights @ (points[best] - middle) ** 2)
    state["spread"] = np.maximum(0.5 * spread + 0.5 * moved, 0.04 * (_HIGH - _LOW)).tolist()

    state["round"] += 1
    state["next_seed"] = seed + plan.seeds
    state["rng"] = rng.bit_generator.state
    for r, c in zip(results, settings):
        s = summary(r)
        lap = "" if s["lap_time_s"] is None else round(s["lap_time_s"], 2)
        state["rows"].append(
            {"round": state["round"], **numbers(c), "clean": s["clean"], "finished": s["finished"], "lap_time_s": lap}
        )
    state["history"].append(
        {"round": state["round"], "values": numbers(settings[0]), "rank": list(keys[0]), "starts": len(starts)}
    )
    top = max(state["history"], key=lambda h: h["rank"])
    state["best"] = top["values"]

    def laps(h: dict) -> str:
        clean, finished, lap_time = h["rank"][:3]
        return f"clean {clean}/{h['starts']}, finished {finished}/{h['starts']}, " + (
            f"lap {-lap_time:.1f} s" if finished else "no lap"
        )

    now, start = state["history"][-1], state["history"][0]
    return f"round {state['round']}: {laps(now)} | best so far: {laps(top)} (start: {laps(start)})"


def _time_left(state: dict, plan: Plan) -> str:
    if not state["trial"]:
        return f"{state['hours_used']:.2f} h used, {max(0.0, state['hours'] - state['hours_used']):.2f} h left"
    drives = (plan.rounds - state["round"]) * plan.round_drives() + plan.end_drives()
    return f"about {drives * state['drive_s'] / 60.0:.0f} min left"


def judge(old: list[DriveResult], new: list[DriveResult], old_speed: float, new_speed: float, trial: bool) -> tuple[bool, str]:
    """Whether the exam recommends the new settings (FR-015), and why."""
    if trial:
        return False, "this was a short trial, and a trial never recommends settings"
    a, b = summary(new), summary(old)
    if a["clean"] < b["clean"]:
        return False, f"they have fewer clean laps in total ({a['clean']} against {b['clean']})"
    for track in dict.fromkeys(r.track for r in old):
        lost = sum(r.clean for r in old if r.track == track) - sum(r.clean for r in new if r.track == track)
        if lost > 1:
            return False, f"they have {lost} clean laps fewer on {track}, and at most 1 is allowed on one track"
    if not better(new, old, new_speed, old_speed):
        return False, "they are not better: not more clean or finished laps, and not faster"
    if a["clean"] > b["clean"]:
        return True, f"they have more clean laps ({a['clean']} against {b['clean']})"
    if a["finished"] > b["finished"]:
        return True, f"they have as many clean laps and finish more ({a['finished']} against {b['finished']})"
    if better(new, old):
        return True, "they have as many clean and finished laps and are faster"
    return True, "they drive as well with a lower top speed"


def exam(old: ControlConfig, new: ControlConfig, starts: list[Start], run, trial: bool = False) -> ExamResult:
    """Old and new settings on the same unseen starts. ``run(settings, starts)`` drives them."""
    old_results, new_results = run([old, new], starts)
    recommended, reason = judge(old_results, new_results, old.max_speed, new.max_speed, trial)
    return ExamResult(numbers(old), numbers(new), old_results, new_results, recommended, reason)


def load_exam(state: dict) -> ExamResult:
    saved = state["exam"]
    results = {key: [DriveResult(**r) for r in saved[key]] for key in ("old_results", "new_results")}
    return ExamResult(**{**saved, **results})


def train(
    folder: Path,
    hours: float = 8.0,
    trial: bool = False,
    at_once: int = 2,
    *,
    config_path: Path = Path("config/default.yaml"),
    plan: Plan | None = None,
    seed: int | None = None,
    measure=None,  # measure(cfg, settings, starts); tests pass a made-up one
) -> Path:
    """Train in ``folder``, or continue the training saved there. Returns the report."""
    folder = Path(folder)
    if not (folder / "state.json").exists():
        _start(folder, Path(config_path), hours, trial, at_once, plan or (TRIAL if trial else FULL), seed)
        print(f"training in {folder}", flush=True)
    state = read_state(folder)
    if state["fingerprint"] != fingerprint():
        raise TrainingError(
            f"The code of the simulator, detector or controller changed since {folder} was started. "
            "Its results no longer count: start a new training."
        )
    if state["phase"] == "done":
        return write_report(folder, load_exam(state))
    plan = Plan(**{**state["plan"], "weights": tuple(state["plan"]["weights"]), "tracks": tuple(state["plan"]["tracks"])})
    cfg = load_settings(folder / "settings.yaml")

    if measure is None:
        with workers(at_once) as pool:
            _phases(folder, state, plan, cfg, partial(measure_drives, cfg, at_once=at_once, pool=pool), at_once)
    else:
        _phases(folder, state, plan, cfg, partial(measure, cfg), at_once)
    return folder / "report.md"


def _phases(folder: Path, state: dict, plan: Plan, cfg: PipelineConfig, run, at_once: int) -> None:
    while state["phase"] == "rounds":
        drive_s = state["drive_s"] or _drive_estimate(at_once)
        time_up = not state["trial"] and not _fits(plan, state["hours"], state["hours_used"], drive_s)
        if time_up and not state["round"]:
            raise _too_short(plan, state["hours"], drive_s)
        if time_up or state["round"] == plan.rounds:
            state["phase"] = "choice"
        else:
            line = _round(state, plan, cfg.control, run)
            _save(folder, state)
            print(f"{line} | {_time_left(state, plan)}", flush=True)

    if state["phase"] == "choice":
        last = _from_log(np.array(state["middle"]))
        state["chosen"] = last
        if plan.choice_seeds:
            earlier = sorted(state["history"], key=lambda h: h["rank"], reverse=True)[:2]
            candidates = [replace(cfg.control, **v) for v in [last] + [h["values"] for h in earlier]]
            starts = starts_for(range(state["next_seed"], state["next_seed"] + plan.choice_seeds), plan.tracks)
            print(f"last choice: {len(candidates) * len(starts)} drives", flush=True)
            results = _in_pieces(folder, state, run, "choice_results", "last choice", candidates, starts)
            best = 0
            for i in range(1, len(candidates)):
                if better(results[i], results[best], candidates[i].max_speed, candidates[best].max_speed):
                    best = i
            state["chosen"] = numbers(candidates[best])
        state["best"] = state["chosen"]
        state["phase"] = "exam"
        _save(folder, state)

    if state["phase"] == "exam":
        if not state["exam"]:
            starts = starts_for(state["exam_seeds"], plan.tracks)
            print(f"exam: {2 * len(starts)} drives", flush=True)
            new = replace(cfg.control, **state["chosen"])
            pieces = partial(_in_pieces, folder, state, run, "exam_results", "exam")
            result = exam(cfg.control, new, starts, pieces, state["trial"])
            state["exam"] = asdict(result)
            _save(folder, state)
        write_report(folder, load_exam(state))
        state["phase"] = "done"
        _save(folder, state)
