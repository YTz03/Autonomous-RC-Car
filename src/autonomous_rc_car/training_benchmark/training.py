"""The training: rounds of variations, saving, continuing, the confirmation and the exam."""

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
    common_lap_times,
    lost_laps,
    measure as measure_drives,
    starts_for,
    summary,
    workers,
)
from autonomous_rc_car.training_benchmark.report import write_report

NAMES = tuple(TRAINED_LIMITS)
VARIED = tuple(n for n in NAMES if n != "max_speed")  # the simulator cannot show what the top speed does
_LOW, _HIGH = (np.log([TRAINED_LIMITS[n][i] for n in VARIED]) for i in (0, 1))
# the search (research.md section 8), on numbers scaled from 0 (lowest limit) to 1 (highest)
_AGE, _PULL = 0.85, 0.15  # weight of each round back in time; pull of the fits towards "no effect"
_SPREAD, _SHRINK, _MIN_SPREAD = 0.22, 0.93, 0.10
_CANDIDATES = 1500  # random settings put into the fits for the next middle
_STEPS = (1 / 3, 2 / 3, 1.0)  # of the way from the start to the last middle, for the confirmation
# the exam rule (FR-015), in laps of the 80 drives of a full exam
_FASTER_S, _MAY_LOSE, _MAY_LOSE_ON_A_TRACK = 3.0, 2, 2
_FIRST_PRACTICE_SEED = 10001
_EXAM_SEEDS = range(1001, 10000)


@dataclass(frozen=True)
class Plan:
    """How big a training is."""

    variations: int = 16  # per round: the middle, the start settings, and random ones around the middle
    seeds: int = 1  # new starts per track in every round
    rounds: int | None = None  # None: as many as the time allows
    confirm_seeds: int = 20  # 0: the last middle goes straight to the exam
    exam_seeds: int = 20
    tracks: tuple[str, ...] = TRACKS

    def round_drives(self) -> int:
        return self.variations * self.seeds * len(self.tracks)

    def end_drives(self) -> int:
        """Confirmation (the start and each step) and exam (old and new)."""
        return ((1 + len(_STEPS)) * self.confirm_seeds + 2 * self.exam_seeds) * len(self.tracks)


FULL = Plan()
TRIAL = Plan(variations=4, rounds=2, confirm_seeds=0, exam_seeds=1)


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


def scale(values: dict) -> np.ndarray:
    """The varied numbers from 0 (lowest) to 1 (highest limit), as ratios."""
    return (np.log([values[n] for n in VARIED]) - _LOW) / (_HIGH - _LOW)


def _settings(base: ControlConfig, x: np.ndarray) -> ControlConfig:
    """``base`` with the varied numbers of the scaled point ``x``."""
    values = np.exp(_LOW + x * (_HIGH - _LOW))
    return replace(base, **{n: float(np.clip(round(float(v), 3), *TRAINED_LIMITS[n])) for n, v in zip(VARIED, values)})


def learn(rows: list[dict], starts: int) -> tuple[np.ndarray, np.ndarray]:
    """Effect of each varied number on the share of clean laps and on the lap time, from all rounds together.

    Two straight-line fits, per full range of each number. ``starts``: drives behind each row.
    """
    rounds = sorted({row["round"] for row in rows})
    points, clean, lap, weight = [], [], [], []
    for number in rounds:
        part = [row for row in rows if row["round"] == number]
        x = np.array([scale(row) for row in part])
        share = np.array([row["clean"] for row in part]) / starts
        times = np.array([np.nan if row["lap_time_s"] == "" else row["lap_time_s"] for row in part], dtype=float)
        finished = ~np.isnan(times)
        times[~finished] = times[finished].mean() if finished.any() else 0.0  # no lap: says nothing about speed
        # without the mean of the round, so a hard round does not count against its settings
        points.append(x - x.mean(axis=0))
        clean.append(share - share.mean())
        lap.append(times - times.mean())
        weight += [_AGE ** (rounds[-1] - number)] * len(part)
    a, w = np.vstack(points), np.array(weight)
    gram = a.T @ (a * w[:, None]) + _PULL * np.eye(len(VARIED))
    return tuple(np.linalg.solve(gram, a.T @ (w * np.concatenate(y))) for y in (clean, lap))


def _next_middle(
    rng: np.random.Generator, middle: np.ndarray, spread: float, start: np.ndarray, effects: tuple
) -> np.ndarray:
    """Half way to the fastest nearby settings that are expected to be as clean as the start."""
    clean_effect, lap_effect = effects
    noise = rng.standard_normal((_CANDIDATES, len(VARIED)))
    near = np.vstack([middle, np.clip(middle + spread * noise, 0.0, 1.0)])
    clean = (near - start) @ clean_effect
    as_clean = np.flatnonzero(clean >= 0)
    if len(as_clean):
        goal = near[as_clean[np.argmin(((near - start) @ lap_effect)[as_clean])]]
    else:
        goal = near[np.argmax(clean)]  # all expect a loss: the smallest one
    return (middle + goal) / 2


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
        "middle": scale(numbers(cfg.control)).tolist(),
        "spread": _SPREAD,
        "rng": rng.bit_generator.state,
        "next_seed": _FIRST_PRACTICE_SEED,
        "exam_seeds": [int(s) for s in exam_seeds],
        "history": [],  # where all drives pointed to after each round
        "rows": [],
        "best": None,  # the settings all drives point to
        "expected": None,  # their lap time and clean laps against the start, as the fits see them
        "chosen": None,  # for the exam; stays None if the confirmation allows nothing
        "confirm_results": [],  # one part per setting driven, so a stop loses little
        "confirmation": None,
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
    """One round: drive variations around the middle, learn from all drives so far, move the middle."""
    rng = np.random.default_rng()
    rng.bit_generator.state = state["rng"]
    middle, start = np.array(state["middle"]), scale(numbers(base))
    noise = rng.standard_normal((plan.variations - 2, len(VARIED)))
    points = np.clip(middle + state["spread"] * noise, 0.0, 1.0)
    # the start settings drive every round, so that small losses cannot add up unnoticed
    settings = [_settings(base, middle), base] + [_settings(base, x) for x in points]
    seed = state["next_seed"]
    starts = starts_for(range(seed, seed + plan.seeds), plan.tracks)

    before = state["hours_used"]
    results = _drive_all(state, run, settings, starts)
    state["drive_s"] = (state["hours_used"] - before) * 3600.0 / (len(settings) * len(starts))

    state["round"] += 1
    state["next_seed"] = seed + plan.seeds
    for r, c in zip(results, settings):
        s = summary(r)
        lap = "" if s["lap_time_s"] is None else round(s["lap_time_s"], 2)
        state["rows"].append(
            {"round": state["round"], **numbers(c), "clean": s["clean"], "finished": s["finished"], "lap_time_s": lap}
        )
    effects = learn(state["rows"], len(starts))
    middle = _next_middle(rng, middle, state["spread"], start, effects)
    state["middle"] = middle.tolist()
    state["spread"] = max(state["spread"] * _SHRINK, _MIN_SPREAD)
    state["rng"] = rng.bit_generator.state

    state["best"] = numbers(_settings(base, middle))
    clean, lap = (float((middle - start) @ effect) for effect in effects)
    start_laps = [row["lap_time_s"] for row in state["rows"][1 :: plan.variations] if row["lap_time_s"] != ""]
    start_lap = sum(start_laps) / len(start_laps) if start_laps else None
    state["expected"] = {"lap_s": start_lap and start_lap + lap, "lap_change_s": lap, "clean_change": clean}
    state["history"].append({"round": state["round"], "values": state["best"]})

    driven = sum(summary(r)["clean"] for r in results)
    lap_text = "no lap of the start settings yet" if start_lap is None else (
        f"lap about {start_lap + lap:.1f} s (start {start_lap:.1f} s)"
    )
    return (
        f"round {state['round']}: clean {driven}/{len(settings) * len(starts)} | all drives point to: {lap_text}, "
        f"clean laps {100 * clean:+.0f} % against the start"
    )


def _confirm(folder: Path, state: dict, plan: Plan, base: ControlConfig, run) -> None:
    """The start and steps towards the last middle on many new starts: the fastest that is allowed is chosen."""
    start, middle = scale(numbers(base)), np.array(state["middle"])
    settings = [base] + [_settings(base, start + share * (middle - start)) for share in _STEPS]
    starts = starts_for(range(state["next_seed"], state["next_seed"] + plan.confirm_seeds), plan.tracks)
    print(f"confirmation: {len(settings) * len(starts)} drives", flush=True)
    results = _in_pieces(folder, state, run, "confirm_results", "confirmation", settings, starts)

    table, fastest, chosen = [], float("-inf"), None
    for share, control, part in zip((0.0, *_STEPS), settings, results):
        common = common_lap_times(results[0], part)
        gain = common[1] - common[2] if common else None
        allowed = share > 0 and judge(results[0], part, base.max_speed, control.max_speed, False)[0]
        s = summary(part)
        table.append({
            "share": share, "values": numbers(control), "starts": s["starts"], "clean": s["clean"],
            "finished": s["finished"], "lap_time_s": s["lap_time_s"], "faster_s": gain, "allowed": allowed,
        })
        if allowed and (chosen is None or (gain or 0.0) > fastest):
            fastest, chosen = gain or 0.0, numbers(control)
    state["confirmation"], state["chosen"] = table, chosen
    if chosen is None:
        print("No settings passed the confirmation: the settings in use are kept, and there is no exam.", flush=True)
        state["expected"] = None


def _time_left(state: dict, plan: Plan) -> str:
    if not state["trial"]:
        return f"{state['hours_used']:.2f} h used, {max(0.0, state['hours'] - state['hours_used']):.2f} h left"
    drives = (plan.rounds - state["round"]) * plan.round_drives() + plan.end_drives()
    return f"about {drives * state['drive_s'] / 60.0:.0f} min left"


def judge(
    old: list[DriveResult], new: list[DriveResult], old_speed: float, new_speed: float, trial: bool
) -> tuple[bool, str]:
    """Whether the new settings are recommended against the old ones (FR-015), and why."""
    recommended, reason = _verdict(old, new, old_speed, new_speed, trial)
    lost = lost_laps(old, new)
    return recommended, f"{reason}; they lose {lost}" if lost else reason


def _verdict(
    old: list[DriveResult], new: list[DriveResult], old_speed: float, new_speed: float, trial: bool
) -> tuple[bool, str]:
    if trial:
        return False, "this was a short trial, and a trial never recommends settings"
    a, b = summary(new), summary(old)
    if b["clean"] - a["clean"] > _MAY_LOSE:
        return False, f"they have more than {_MAY_LOSE} fewer clean laps in total"
    for track in dict.fromkeys(r.track for r in old):
        lost = sum(r.clean for r in old if r.track == track) - sum(r.clean for r in new if r.track == track)
        if lost > _MAY_LOSE_ON_A_TRACK:
            return False, (
                f"they have {lost} clean laps fewer on {track}, "
                f"and at most {_MAY_LOSE_ON_A_TRACK} are allowed on one track"
            )
    if better(new, old, new_speed, old_speed):
        if a["clean"] > b["clean"]:
            return True, f"they have more clean laps ({a['clean']} against {b['clean']})"
        if a["finished"] > b["finished"]:
            return True, f"they have as many clean laps and finish more ({a['finished']} against {b['finished']})"
        if better(new, old):
            return True, "they have as many clean and finished laps and are faster"
        return True, "they drive as well with a lower top speed"
    # not better by the strict rule: much faster settings may still cost very few laps
    common = common_lap_times(old, new)
    much_faster = common is not None and common[1] - common[2] >= _FASTER_S - 1e-9
    if b["finished"] - a["finished"] > _MAY_LOSE:
        return False, f"they have more than {_MAY_LOSE} fewer finished laps in total"
    if much_faster:
        return True, f"they are {common[1] - common[2]:.1f} s faster per lap"
    for key in ("clean", "finished"):
        if a[key] < b[key]:
            return False, f"they have fewer {key} laps in total and are less than {_FASTER_S:g} s faster per lap"
    return False, "they are not better: not more clean or finished laps, and not faster"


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
        return write_report(folder, load_exam(state) if state["exam"] else None)
    plan = Plan(**{**state["plan"], "tracks": tuple(state["plan"]["tracks"])})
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
            state["phase"] = "confirmation"
        else:
            line = _round(state, plan, cfg.control, run)
            _save(folder, state)
            print(f"{line} | {_time_left(state, plan)}", flush=True)

    if state["phase"] == "confirmation":
        if plan.confirm_seeds:
            _confirm(folder, state, plan, cfg.control, run)
        else:
            state["chosen"] = numbers(_settings(cfg.control, np.array(state["middle"])))
        state["best"] = state["chosen"] or numbers(cfg.control)
        state["phase"] = "exam"
        _save(folder, state)

    if state["phase"] == "exam":
        if state["chosen"] and not state["exam"]:
            starts = starts_for(state["exam_seeds"], plan.tracks)
            print(f"exam: {2 * len(starts)} drives", flush=True)
            new = replace(cfg.control, **state["chosen"])
            pieces = partial(_in_pieces, folder, state, run, "exam_results", "exam")
            result = exam(cfg.control, new, starts, pieces, state["trial"])
            state["exam"] = asdict(result)
            _save(folder, state)
        write_report(folder, load_exam(state) if state["exam"] else None)
        state["phase"] = "done"
        _save(folder, state)
