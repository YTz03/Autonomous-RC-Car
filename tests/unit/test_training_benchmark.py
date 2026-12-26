"""Training and benchmark (specs/007), with made-up drives instead of the simulator."""

from __future__ import annotations

import hashlib
import io
import json
import math
import os
import re
import shutil
import signal
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import yaml

from autonomous_rc_car.cli import main as run_car
from autonomous_rc_car.core_pipeline.config import TRAINED_LIMITS, load_config
from autonomous_rc_car.training_benchmark import drives, training
from autonomous_rc_car.training_benchmark.__main__ import main as training_command
from autonomous_rc_car.training_benchmark.accept import accept, set_control, undo
from autonomous_rc_car.training_benchmark.drives import DriveResult, Start, better, drive, measure, table

DEFAULT = Path("config/default.yaml")


# ---- which settings are better ----------------------------------------------------------


def laps(clean: int, finished: int, seconds: float, track: str = "white", starts: int = 10) -> list[DriveResult]:
    return [
        DriveResult(track, i, i < finished, i < clean, seconds if i < finished else None, int(i >= clean), 0.01)
        for i in range(starts)
    ]


def test_one_clean_lap_more_wins_although_slower() -> None:
    safe, fast = laps(9, 10, 35.0), laps(8, 10, 25.0)
    assert better(safe, fast) and not better(fast, safe)


def test_more_finished_laps_count_before_speed() -> None:
    assert better(laps(8, 10, 35.0), laps(8, 9, 25.0))
    assert not better(laps(8, 9, 25.0), laps(8, 10, 35.0))


def test_speed_decides_at_equal_counts_then_the_lower_top_speed() -> None:
    assert better(laps(8, 9, 25.0), laps(8, 9, 35.0))
    assert not better(laps(8, 9, 35.0), laps(8, 9, 25.0))
    assert better(laps(8, 9, 30.0), laps(8, 9, 30.0), 50.0, 70.0)
    assert not better(laps(8, 9, 30.0), laps(8, 9, 30.0), 70.0, 50.0)


def test_lap_times_are_compared_on_the_starts_both_finished() -> None:
    old = [DriveResult("white", s, s != 2, s != 2, None if s == 2 else t, 0, 0.0) for s, t in enumerate((20.0, 30.0, 0))]
    # one start more is quick for new, but old did not finish it
    new = [DriveResult("white", s, s != 0, s != 0, None if s == 0 else t, 0, 0.0) for s, t in enumerate((0, 31.0, 10.0))]
    assert better(old, new) and not better(new, old)


def test_a_failed_drive_is_reported_and_not_finished() -> None:
    result = drive(load_config(cli_overrides={"source": "sim"}), None, Start("no_such_track", 1))
    assert not result.finished and not result.clean and "no_such_track" in result.error
    assert "error on no_such_track, start 1" in table([result])


class FakeSim:
    """A made-up simulator: one frame, then the end. The lap and the lane exits are given."""

    def __init__(self, laps_done: int, exits: int, lap_time: float) -> None:
        self.frames = [SimpleNamespace(timestamp_s=0.0)]
        self.laps_done, self.exits, self.lap_time = laps_done, exits, lap_time
        self.lap_share = 0.0

    def read(self) -> SimpleNamespace | None:
        return self.frames.pop() if self.frames else None

    def send(self, command) -> None:
        pass

    def telemetry(self) -> SimpleNamespace:
        return SimpleNamespace(
            laps_completed=self.laps_done, lane_exits=self.exits, elapsed_s=1.0,
            lap_times_s=[self.lap_time] if self.laps_done else [], mean_abs_offset_m=0.01,
        )


@pytest.mark.parametrize(
    ("laps_done", "exits", "lap_time", "finished", "clean", "lap_time_s"),
    [
        (1, 0, 40.0, True, True, 40.0),
        (1, 1, 40.0, True, False, 40.0),
        (0, 0, 0.0, False, False, None),
        (1, 0, 60.0, False, False, None),
    ],
)
def test_a_drive_is_judged_by_its_lap(
    monkeypatch, laps_done: int, exits: int, lap_time: float, finished: bool, clean: bool, lap_time_s: float | None
) -> None:
    cfg = load_config(cli_overrides={"source": "sim"})
    sim = FakeSim(laps_done, exits, lap_time)
    monkeypatch.setattr(drives, "make_simulator", lambda sim_cfg, car_cfg: sim)
    monkeypatch.setattr(drives, "RoadDetector", lambda perception: SimpleNamespace(process=lambda frame: frame))
    monkeypatch.setattr(drives, "DrivingController", lambda control, car: SimpleNamespace(update=lambda road, t: None))
    monkeypatch.setattr(drives, "clamp_command", lambda command: command)
    result = drive(cfg, cfg.control, Start("white", 1))
    assert result.error is None
    assert (result.finished, result.clean, result.lap_time_s, result.exits) == (finished, clean, lap_time_s, exits)


def test_a_drive_is_the_same_alone_and_beside_another() -> None:
    cfg = load_config(cli_overrides={"source": "sim"})
    start, other = Start("white", 1), Start("pink", 2)
    alone = drive(cfg, cfg.control, start, max_duration_s=4.0)
    together = measure(cfg, [cfg.control], [start, other], at_once=2, max_duration_s=4.0)[0]
    assert alone.error is None and alone.mean_offset_m > 0.0
    assert together[0] == alone
    assert [r.track for r in together] == ["white", "pink"]


def die_once(cfg, control, start, max_duration_s) -> DriveResult:
    """Stands in for ``drive`` in a worker process: the first one to get here dies."""
    flag = Path(os.environ["DIE_FLAG"])
    if start.seed == 2 and not flag.exists():
        flag.touch()
        os._exit(1)
    return DriveResult(start.track, start.seed, True, True, 20.0 + start.seed, 0, 0.01)


def die_always(cfg, control, start, max_duration_s) -> DriveResult:
    os._exit(1)


@pytest.fixture
def no_hang():
    def give_up(*_):
        raise AssertionError("still waiting for a process that died")

    previous = signal.signal(signal.SIGALRM, give_up)
    signal.alarm(60)
    yield
    signal.alarm(0)
    signal.signal(signal.SIGALRM, previous)


def test_a_dead_worker_does_not_change_the_result(tmp_path: Path, monkeypatch, capsys, no_hang) -> None:
    cfg = load_config(cli_overrides={"source": "sim"})
    starts = [Start("white", seed) for seed in range(1, 5)]
    monkeypatch.setattr(drives, "drive", die_once)
    monkeypatch.setenv("DIE_FLAG", str(tmp_path / "died"))
    result = measure(cfg, [cfg.control, cfg.control], starts, at_once=2)
    assert (tmp_path / "died").exists() and "Repeating" in capsys.readouterr().out
    assert result == measure(cfg, [cfg.control, cfg.control], starts, at_once=2)


def test_workers_that_always_die_end_with_a_message(monkeypatch, capsys, no_hang) -> None:
    cfg = load_config(cli_overrides={"source": "sim"})
    monkeypatch.setattr(drives, "drive", die_always)
    with pytest.raises(training.TrainingError, match="train --continue"):
        measure(cfg, [cfg.control], [Start("white", 1)], at_once=2)
    assert capsys.readouterr().out.count("Repeating") == 2


# ---- made-up worlds with luck (research.md section 8) --------------------------------------

_PACE = {"straight_speed": 0.32, "corner_speed": 0.45, "line_distance": -0.16, "line_weight": -0.05, "corner_ease": 0.12}
_EASE = (2.0, 1.9, 1.0, -0.7)  # how easy each track is
_SLOWER = (0.0, -0.8, 1.2, 1.8)  # seconds each track adds to a lap
_SHARED = 0.8  # how much of the luck belongs to the start, the same for all settings


class World:
    """Made-up drives in which speed is free, has a price, or is free up to a point.

    Pace 0 is the settings of config/default.yaml and pace 1 the fastest numbers, a third quicker.
    """

    def __init__(self, kind: str, salt: int = 0) -> None:
        control = load_config(default_path=DEFAULT, cli_overrides={"source": "sim"}).control
        self.kind, self.salt = kind, salt
        self.weight = np.array(list(_PACE.values())) / sum(map(abs, _PACE.values()))
        self.zero = self.scaled(control)
        self.full = np.abs(self.weight) @ np.where(self.weight > 0, 1 - self.zero, self.zero)

    @staticmethod
    def scaled(control) -> np.ndarray:
        low, high = (np.log([TRAINED_LIMITS[n][i] for n in _PACE]) for i in (0, 1))
        return (np.log([getattr(control, n) for n in _PACE]) - low) / (high - low)

    def pace(self, control) -> float:
        return float((self.scaled(control) - self.zero) @ self.weight / self.full)

    def lap(self, control) -> float:
        return 27.0 * (1 - 0.33 * self.pace(control))

    def loss(self, control) -> float:
        pace = max(self.pace(control), 0.0)
        return {"free": 0.0, "price": 1.6 * pace, "edge": 4 * max(pace - 0.45, 0.0)}[self.kind]

    def clean_share(self, control) -> float:
        """The true share of clean laps."""
        return sum(0.5 * (1 + math.erf((ease - self.loss(control)) / math.sqrt(2))) for ease in _EASE) / len(_EASE)

    def __call__(self, cfg, settings, starts):
        return [[self.one(c, s) for s in starts] for c in settings]

    def one(self, control, start) -> DriveResult:
        track = drives.TRACKS.index(start.track)
        shared = np.random.default_rng([self.salt, start.seed, track]).standard_normal(2)
        digest = hashlib.sha256(repr((self.salt, start.seed, track, self.scaled(control).tolist())).encode()).digest()
        own = np.random.default_rng(int.from_bytes(digest[:8], "big")).standard_normal(2)
        clean = bool(
            _EASE[track] + _SHARED**0.5 * shared[0] + (1 - _SHARED) ** 0.5 * own[0] > self.loss(control)
        )
        seconds = self.lap(control) + _SLOWER[track] + 1.5 * (shared[1] + own[1])
        return DriveResult(start.track, start.seed, clean, clean, float(seconds) if clean else None, int(not clean), 0.01)


def ten_trainings(root: Path, kind: str) -> list[tuple[World, dict]]:
    """10 trainings of 5 rounds from the settings in use, each with its own luck."""
    done = []
    for i in range(10):
        world = World(kind, salt=i)
        folder = root / str(i) / "a"
        done.append((world, run(folder, DEFAULT, training.Plan(rounds=5), world, seed=i)))
    return done


def chosen_control(state: dict):
    control = load_config(default_path=DEFAULT, cli_overrides={"source": "sim"}).control
    return replace(control, **state["chosen"]) if state["chosen"] else control


def recommended_but_less_clean(trainings_done: list[tuple[World, dict]]) -> int:
    start = load_config(default_path=DEFAULT, cli_overrides={"source": "sim"}).control
    return sum(
        bool(state["exam"]) and state["exam"]["recommended"]
        and world.clean_share(chosen_control(state)) < world.clean_share(start) - 0.03
        for world, state in trainings_done
    )


def test_free_speed_is_found(tmp_path: Path) -> None:
    done = ten_trainings(tmp_path, "free")
    laps_chosen = [world.lap(chosen_control(state)) for world, state in done]
    print("free: chosen laps", [round(t, 1) for t in laps_chosen],
          "recommended", sum(bool(s["exam"]) and s["exam"]["recommended"] for _, s in done))
    assert sum(t <= 24.0 for t in laps_chosen) >= 9


@pytest.mark.parametrize("kind", ["price", "edge"])
def test_speed_that_costs_clean_laps_is_rarely_recommended(tmp_path: Path, kind: str) -> None:
    done = ten_trainings(tmp_path, kind)
    worse = recommended_but_less_clean(done)
    print(f"{kind}: chosen laps", [round(w.lap(chosen_control(s)), 1) for w, s in done],
          "recommended", sum(bool(s["exam"]) and s["exam"]["recommended"] for _, s in done), "of them worse", worse)
    assert worse <= 1


def test_settings_made_worse_on_purpose_are_improved(tmp_path: Path) -> None:
    worse = tmp_path / "worse.yaml"
    slower = {"corner_speed": "1.5", "straight_speed": "4.3", "line_distance": "0.4"}
    worse.write_text(set_control(DEFAULT.read_text(encoding="utf-8"), slower), encoding="utf-8")
    world = World("free")
    state = run(tmp_path / "t" / "a", worse, training.Plan(rounds=5), world)
    start = load_config(default_path=worse, cli_overrides={"source": "sim"}).control
    assert state["exam"]["recommended"] and world.lap(chosen_control(state)) < world.lap(start) - 3.0


# ---- the search -------------------------------------------------------------------------

# what one full range of each number does to the made-up lap time, in seconds
EFFECT = {"straight_speed": -6.0, "corner_speed": -8.0, "line_distance": 5.0, "corner_ease": -3.0}


def made_lap(values: dict) -> float:
    """Faster the further each number goes its way, so the best lies at the limits."""
    return 40.0 + sum(
        seconds * math.log(values[n] / TRAINED_LIMITS[n][0]) / math.log(TRAINED_LIMITS[n][1] / TRAINED_LIMITS[n][0])
        for n, seconds in EFFECT.items()
    )


class Made:
    """A made-up car: always clean, and its lap time follows ``made_lap``."""

    def __init__(self, stop_after: int | None = None) -> None:
        self.stop_after, self.calls = stop_after, []

    def __call__(self, cfg, settings, starts):
        if len(self.calls) == self.stop_after:
            raise KeyboardInterrupt
        self.calls.append((cfg, settings, starts))
        return [[self.one(c, s) for s in starts] for c in settings]

    def one(self, control, start) -> DriveResult:
        seconds = made_lap(control.to_dict()) + start.seed % 7 / 100
        return DriveResult(start.track, start.seed, True, True, seconds, 0, 0.01)


class Costly(Made):
    """Every setting but the one the training starts from loses all its laps."""

    def one(self, control, start) -> DriveResult:
        result = super().one(control, start)
        if (control.corner_speed, control.straight_speed, control.line_distance) == (1.5, 6.0, 0.3):
            return result
        return DriveResult(start.track, start.seed, False, False, None, 1, 0.01)


@pytest.fixture
def config(tmp_path: Path) -> Path:
    path = tmp_path / "settings.yaml"
    shutil.copy(DEFAULT, path)
    path.write_text(set_control(path.read_text(encoding="utf-8"), {"max_speed": "70", "corner_speed": "1.5"}))
    return path


def small(**changes) -> training.Plan:
    return training.Plan(**{"rounds": 4, "confirm_seeds": 2, "exam_seeds": 3, **changes})


def run(folder: Path, config: Path, plan: training.Plan, made, trial: bool = False, seed: int = 5) -> dict:
    training.train(folder, hours=100, trial=trial, config_path=config, plan=plan, seed=seed, measure=made)
    return training.read_state(folder)


def test_the_search_finds_a_known_best_and_changes_nothing_else(tmp_path: Path, config: Path) -> None:
    before, made = config.read_bytes(), Made()
    state = run(tmp_path / "t" / "a", config, small(rounds=20), made)
    old, chosen = state["exam"]["old"], state["chosen"]
    assert made_lap(chosen) < made_lap(old) - 8.0
    assert chosen["straight_speed"] > old["straight_speed"] and chosen["corner_speed"] > old["corner_speed"]
    assert chosen["line_distance"] < old["line_distance"]
    assert state["exam"]["recommended"]
    start = load_config(default_path=config, cli_overrides={"source": "sim"})
    for cfg, settings, starts in made.calls[:20]:
        assert len(settings) == 16 and [s.track for s in starts] == list(drives.TRACKS)
        assert settings[1] == start.control  # the start settings drive in every round
    for cfg, settings, _ in made.calls:
        for control in settings:
            rest = {k: v for k, v in control.to_dict().items() if k not in TRAINED_LIMITS}
            assert rest == {k: v for k, v in start.control.to_dict().items() if k not in TRAINED_LIMITS}
            assert all(low <= getattr(control, n) <= high for n, (low, high) in TRAINED_LIMITS.items())
            assert control.max_speed == start.control.max_speed == 70  # never varied
    # the first variation of the first round is the settings in use
    assert made.calls[0][1][0] == start.control
    # best.yaml is what all drives point to, not the best of one round
    best = yaml.safe_load((tmp_path / "t" / "a" / "best.yaml").read_text())["control"]
    assert best == state["chosen"] and state["expected"]["lap_change_s"] < -5.0
    report = (tmp_path / "t" / "a" / "report.md").read_text()
    assert "`max_speed` stayed at 70" in report and "What each number did" in report and "Confirmation" in report
    assert config.read_bytes() == before  # a training changes no settings file


def test_the_search_stays_inside_the_limits(tmp_path: Path, config: Path) -> None:
    state = run(tmp_path / "t" / "a", config, small(rounds=20), Made())
    assert state["chosen"]["straight_speed"] == pytest.approx(16.0, rel=0.15)
    assert state["chosen"]["line_distance"] == pytest.approx(0.15, rel=0.15)
    for row in state["rows"]:
        assert all(low <= row[n] <= high for n, (low, high) in TRAINED_LIMITS.items())


def test_a_setting_without_a_finished_lap_does_not_break_the_fits() -> None:
    values = load_config(cli_overrides={"source": "sim"}).control.to_dict()
    rows = [
        {"round": 1, **values, "clean": 4, "lap_time_s": 30.0},
        {"round": 1, **values, "corner_speed": 3.0, "clean": 0, "lap_time_s": ""},
        {"round": 2, **values, "clean": 0, "lap_time_s": ""},
        {"round": 2, **values, "corner_speed": 3.0, "clean": 0, "lap_time_s": ""},
    ]
    clean, lap = training.learn(rows, 4)
    corner = training.VARIED.index("corner_speed")
    assert clean[corner] < 0 and np.all(lap == 0) and "max_speed" not in training.VARIED


def test_the_search_only_goes_where_no_clean_laps_are_lost_against_the_start() -> None:
    size, corner = len(training.VARIED), training.VARIED.index("corner_speed")
    clean, lap = np.zeros(size), np.zeros(size)
    clean[corner], lap[corner] = -1.0, -10.0  # faster corners cost clean laps
    start = np.full(size, 0.5)

    def corner_after(middle: float, effects) -> float:
        point = start.copy()
        point[corner] = middle
        return training._next_middle(np.random.default_rng(1), point, 0.2, start, effects)[corner]

    assert corner_after(0.5, (0 * clean, lap)) > 0.6  # speed is free: faster
    assert corner_after(0.5, (clean, lap)) <= 0.5  # speed costs clean laps: not faster
    # already too fast: back towards the start, although staying would lose nothing against this middle
    assert corner_after(0.7, (clean, lap)) < 0.62
    assert corner_after(1.0, (clean, lap)) < 0.9  # nothing near is clean enough: the smallest loss


def test_two_and_a_half_hours_give_five_rounds(tmp_path: Path, config: Path, monkeypatch) -> None:
    clock, made = [0.0], Made()

    def slow(cfg, settings, starts):  # 11 s per drive, as in Codespaces
        clock[0] += 11.0 * len(settings) * len(starts)
        return made(cfg, settings, starts)

    monkeypatch.setattr(training, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    folder = tmp_path / "t" / "a"
    training.train(folder, hours=2.5, config_path=config, seed=5, measure=slow)
    state = training.read_state(folder)
    assert training.FULL.round_drives() == 64 and training.FULL.end_drives() == 480
    assert state["round"] >= 5 and state["exam"] and state["hours_used"] <= 2.5


def test_no_exam_and_nothing_to_accept_when_nothing_is_confirmed(tmp_path: Path, config: Path, capsys) -> None:
    before, root = config.read_bytes(), tmp_path / "t"
    whole = run(root / "a", config, small(), Costly())
    assert whole["phase"] == "done" and whole["chosen"] is None and whole["exam"] is None
    assert len(whole["confirm_results"]) == 4 and not whole["exam_results"]
    assert not any(row["allowed"] for row in whole["confirmation"])
    best = yaml.safe_load((root / "a" / "best.yaml").read_text())["control"]
    assert best == whole["confirmation"][0]["values"]  # the settings in use
    report = (root / "a" / "report.md").read_text()
    assert "keep the old settings" in report and "there was no exam" in report and "## Exam" not in report
    assert " accept " not in report
    # also stopped before the last piece of the confirmation and continued
    stopped = root / "b"
    with pytest.raises(KeyboardInterrupt):
        run(stopped, config, small(), Costly(stop_after=7))
    rest = Costly()
    training.train(stopped, measure=rest)
    assert len(rest.calls) == 1 and training.read_state(stopped)["confirmation"] == whole["confirmation"]
    training.train(stopped, measure=rest)  # asking again only writes the report
    assert len(rest.calls) == 1

    assert training_command(["accept", "--root", str(root), "--config", str(config)]) == 1
    assert "nothing to accept" in capsys.readouterr().err and config.read_bytes() == before


def test_the_fastest_allowed_settings_go_to_the_exam(tmp_path: Path, config: Path) -> None:
    state = run(tmp_path / "t" / "a", config, small(), Made())
    start, *steps = state["confirmation"]
    assert not start["allowed"] and all(row["allowed"] for row in steps)
    assert [row["share"] for row in steps] == pytest.approx([1 / 3, 2 / 3, 1])
    assert state["chosen"] == max(steps, key=lambda row: row["faster_s"])["values"] == steps[-1]["values"]


def test_starts_do_not_overlap_and_every_training_has_its_own_exam(tmp_path: Path, config: Path) -> None:
    exams = []
    for name in ("a", "b"):
        made = Made()
        state = run(tmp_path / "t" / name, config, small(exam_seeds=20), made)
        practice = [{(s.track, s.seed) for s in starts} for _, _, starts in made.calls[:-2]]
        practice = [p for i, p in enumerate(practice) if p not in practice[:i]]  # the confirmation repeats its starts
        exam = made.calls[-1][2]
        assert len(practice) == 5  # 4 rounds and the confirmation
        assert set(state["exam_seeds"]) == {s.seed for s in exam}
        assert len(exam) == 80 and {s.track for s in exam} == set(drives.TRACKS)
        assert made.calls[-2][2] == exam  # old and new on the same starts
        used = [seed for part in practice for _, seed in part]
        assert min(used) > 10000 and not set(range(1, 11)) & set(used)
        assert all(not a & b for i, a in enumerate(practice) for b in practice[i + 1 :])
        assert all(1001 <= s.seed <= 9999 for s in exam)
        exams.append(set(state["exam_seeds"]))
    assert not exams[0] & exams[1]


# 4 rounds, then 4 pieces of the confirmation and 2 of the exam: stop in a round and before each piece
@pytest.mark.parametrize("stop_after", [2, 4, 5, 6, 7, 8, 9])
def test_stopping_and_continuing_gives_the_same(tmp_path: Path, config: Path, stop_after: int) -> None:
    whole = run(tmp_path / "whole" / "a", config, small(), Made())
    folder = tmp_path / "stopped" / "a"
    with pytest.raises(KeyboardInterrupt):
        run(folder, config, small(), Made(stop_after=stop_after))
    assert training.read_state(folder)["phase"] != "done"
    rest = Made()
    training.train(folder, measure=rest)
    state = training.read_state(folder)
    assert len(rest.calls) == 10 - stop_after  # nothing that was finished is driven again
    for key in ("phase", "rows", "history", "middle", "expected", "confirmation", "chosen", "exam", "drives",
                "exam_seeds"):
        assert state[key] == whole[key], key


def test_settings_saved_elsewhere_do_not_change_a_training(tmp_path: Path, config: Path) -> None:
    folder, made = tmp_path / "t" / "a", Made(stop_after=1)
    with pytest.raises(KeyboardInterrupt):
        run(folder, config, small(), made)
    config.write_text(set_control(config.read_text(), {"max_steer_rate_per_s": "99.0", "corner_speed": "3.0"}))
    later = Made()
    training.train(folder, measure=later)
    for cfg, settings, _ in later.calls:
        assert cfg.control.max_steer_rate_per_s == 220.0 and cfg.control.corner_speed == 1.5
        assert all(c.max_steer_rate_per_s == 220.0 for c in settings)


def test_changed_code_is_refused(tmp_path: Path, config: Path, monkeypatch, capsys) -> None:
    root = tmp_path / "t"
    with pytest.raises(KeyboardInterrupt):
        run(root / "a", config, small(), Made(stop_after=1))
    monkeypatch.setattr(training, "fingerprint", lambda: "other")

    def driving_would_start(*_, **__):  # if the refusal ever breaks, fail at once instead of driving for hours
        raise AssertionError("a training with changed code was continued")

    monkeypatch.setattr(training, "workers", driving_would_start)
    assert training_command(["train", "--continue", "--root", str(root)]) == 1
    assert "changed" in capsys.readouterr().err


def test_the_fingerprint_follows_the_driving_code_only(tmp_path: Path) -> None:
    package = tmp_path / "package"
    shutil.copytree(Path(training.__file__).parents[1], package, ignore=shutil.ignore_patterns("__pycache__"))
    before = training.fingerprint(package)
    (package / "web_app" / "server.py").write_text("# other\n")
    assert training.fingerprint(package) == before
    (package / "driving_controller" / "controller.py").write_text("# other\n")
    assert training.fingerprint(package) != before


def test_too_little_time_starts_nothing(tmp_path: Path, config: Path) -> None:
    with pytest.raises(training.TrainingError, match="one round"):
        training.train(tmp_path / "t" / "a", hours=0.1, config_path=config, measure=Made())
    assert not (tmp_path / "t").exists()


# ---- exam and decision ------------------------------------------------------------------


def four_tracks(clean: list[int], seconds: float) -> list[DriveResult]:
    return [r for track, n in zip(drives.TRACKS, clean) for r in laps(n, 10, seconds, track)]


@pytest.mark.parametrize(
    ("old_clean", "new_clean", "trial", "recommended", "why"),
    [
        ([8, 8, 8, 8], [8, 8, 8, 8], False, True, "faster"),
        ([8, 8, 8, 8], [7, 9, 9, 8], False, True, "more clean"),
        ([8, 8, 8, 8], [8, 8, 8, 5], False, False, "fewer clean laps in total"),
        ([8, 8, 8, 8], [5, 10, 9, 9], False, False, "on white"),
        ([8, 8, 8, 8], [9, 9, 9, 9], True, False, "trial"),
    ],
)
def test_recommendation(old_clean, new_clean, trial, recommended, why) -> None:
    got, reason = training.judge(four_tracks(old_clean, 30.0), four_tracks(new_clean, 15.0), 70.0, 70.0, trial)
    assert got is recommended and why in reason


def eighty(clean: list[int], finished: list[int], seconds: float) -> list[DriveResult]:
    """20 drives per track, as in the exam."""
    return [
        r for track, c, f in zip(drives.TRACKS, clean, finished) for r in laps(c, f, seconds, track, starts=20)
    ]


@pytest.mark.parametrize(
    ("new_clean", "new_finished", "seconds", "recommended", "why"),
    [
        ([15, 15, 16, 16], [18, 18, 18, 18], 27.0, True, "3.0 s faster"),
        ([15, 15, 16, 16], [18, 18, 18, 18], 27.1, False, "less than 3 s"),
        ([15, 15, 15, 16], [18, 18, 18, 18], 27.0, False, "more than 2 fewer clean"),
        ([16, 16, 16, 16], [17, 17, 18, 18], 27.0, True, "3.0 s faster"),
        ([16, 16, 16, 16], [17, 17, 17, 18], 27.0, False, "more than 2 fewer finished"),
        ([14, 18, 16, 16], [18, 18, 18, 18], 27.0, True, "faster"),
        ([13, 18, 17, 16], [18, 18, 18, 18], 27.0, False, "3 clean laps fewer on white"),
    ],
)
def test_the_exam_rule_at_its_limits(new_clean, new_finished, seconds, recommended, why) -> None:
    old = eighty([16] * 4, [18] * 4, 30.0)
    new = eighty(new_clean, new_finished, seconds)
    got, reason = training.judge(old, new, 70.0, 70.0, False)
    assert got is recommended and why in reason
    for key, counts, before in (("clean", new_clean, 64), ("finished", new_finished, 72)):
        if sum(counts) < before:  # lost laps are always named with their numbers
            assert f"{before - sum(counts)} {key} lap" in reason and f"{sum(counts)} instead of {before} of 80" in reason
    assert not training.judge(old, new, 70.0, 70.0, True)[0]


def test_equal_results_are_not_recommended() -> None:
    same = four_tracks([8, 8, 8, 8], 30.0)
    assert not training.judge(same, same, 70.0, 70.0, False)[0]


def test_settings_good_only_on_practice_starts_are_not_recommended(tmp_path: Path, config: Path) -> None:
    class Overfit(Made):
        def one(self, control, start) -> DriveResult:
            result = super().one(control, start)
            if start.seed >= 10001 or control.corner_speed == 1.5:  # practice, or the old settings
                return result
            return DriveResult(start.track, start.seed, True, False, result.lap_time_s, 1, 0.01)

    state = run(tmp_path / "t" / "a", config, small(), Overfit())
    assert not state["exam"]["recommended"]
    report = (tmp_path / "t" / "a" / "report.md").read_text()
    assert "keep the old settings" in report and "fewer clean laps in total" in report and "accept" in report
    assert (tmp_path / "t" / "a" / "progress.png").stat().st_size > 1000


def test_accept_then_undo_keeps_everything_else(tmp_path: Path, config: Path) -> None:
    config.write_bytes(config.read_bytes().replace(b"  brake_distance: 1.6\n", b"").replace(b"\n", b"\r\n"))
    config.write_bytes(config.read_bytes().replace(b"corner_speed: 1.5", b"corner_speed:   1.5   # mine"))
    before = config.read_bytes()
    folder = tmp_path / "t" / "a"
    state = run(folder, config, small(), Made())
    old, new = state["exam"]["old"], state["exam"]["new"]

    accept(folder, config, ask=lambda _: "no")
    assert config.read_bytes() == before and not (folder.parent / "previous.yaml").exists()

    accept(folder, config, ask=lambda _: "yes")
    used = load_config(default_path=config, cli_overrides={"source": "sim"}).control.to_dict()
    assert {n: used[n] for n in TRAINED_LIMITS} == new != old
    assert b"# mine\r\n" in config.read_bytes()
    untouched = [line for line in before.split(b"\r\n") if not any(line.startswith(f"  {n}:".encode()) for n in new)]
    assert [x for x in config.read_bytes().split(b"\r\n") if x in untouched] == untouched

    runs, recording = tmp_path / "runs", tmp_path / "recording.yaml"
    recording.write_text(re.sub(r"record: \w+", "record: true", config.read_text()))
    assert run_car(["--config", str(recording), "--source", "sim", "--track", "white", "--max-duration", "0.2",
                    "--runs-dir", str(runs), "--no-prompt"]) == 0
    recorded = json.loads(next(runs.glob("*/meta.json")).read_text())["config"]["control"]
    assert {n: recorded[n] for n in TRAINED_LIMITS} == new

    undo(config, folder.parent, ask=lambda _: "no")
    assert config.read_bytes() != before
    undo(config, folder.parent, ask=lambda _: "yes")
    restored = config.read_bytes().replace(b"  brake_distance: 1.6\r\n", b"")  # the key that was added
    assert restored == before
    assert not (folder.parent / "previous.yaml").exists()
    with pytest.raises(training.TrainingError, match="nothing to undo"):
        undo(config, folder.parent, ask=lambda _: "yes")


def test_accept_takes_the_newest_full_training_not_a_newer_trial(tmp_path: Path, config: Path, monkeypatch, capsys) -> None:
    root, before = tmp_path / "t", config.read_bytes()
    run(root / "2026-01-01", config, small(), Made())
    run(root / "2026-01-02", config, training.TRIAL, Made(), trial=True)
    monkeypatch.setattr("sys.stdin", io.StringIO("no\n"))
    assert training_command(["accept", "--root", str(root), "--config", str(config)]) == 0
    assert f"training: {root / '2026-01-01'}" in capsys.readouterr().out
    assert training_command(["accept", str(root / "2026-01-02"), "--config", str(config)]) == 1
    assert "trial" in capsys.readouterr().err and config.read_bytes() == before


def test_a_trial_cannot_be_accepted(tmp_path: Path, config: Path, capsys) -> None:
    root, before = tmp_path / "t", config.read_bytes()
    state = run(root / "a", config, training.TRIAL, Made(), trial=True)
    assert state["round"] == 2 and state["drives"] == 40 and not state["exam"]["recommended"]
    assert state["chosen"] and not state["confirm_results"]  # a trial skips the confirmation
    assert training_command(["accept", "--root", str(root), "--config", str(config)]) == 1
    assert "trial" in capsys.readouterr().err and config.read_bytes() == before


def test_a_missing_key_is_added_at_the_end_of_the_control_section() -> None:
    text = "run:\n  source: sim\ncontrol:\n    max_speed: 70\n\n# the car\ncar:\n  port: 5\n"
    changed = set_control(text, {"max_speed": "55.0", "corner_ease": "1.5"})
    assert changed == text.replace("70", "55.0\n    corner_ease: 1.5")
    assert yaml.safe_load(changed)["control"] == {"max_speed": 55.0, "corner_ease": 1.5}
