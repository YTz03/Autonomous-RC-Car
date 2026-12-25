"""One tiny training with real drives, from start to report, stopped once and continued."""

from __future__ import annotations

from pathlib import Path

import pytest

from autonomous_rc_car.training_benchmark import training
from autonomous_rc_car.training_benchmark.drives import measure, workers

PLAN = training.Plan(
    variations=2, seeds=1, weights=(1,), rounds=2, choice_seeds=0, exam_seeds=1, tracks=("white", "pink_reverse")
)


def test_a_tiny_training_is_stopped_and_continued(tmp_path: Path) -> None:
    folder = tmp_path / "trainings" / "a"
    config = Path("config/default.yaml")
    settings_before = config.read_bytes()

    with workers(2) as pool:
        calls = []

        def stopped_in_round_two(cfg, settings, starts):
            if calls:
                raise KeyboardInterrupt
            calls.append(1)
            return measure(cfg, settings, starts, pool=pool)

        with pytest.raises(KeyboardInterrupt):
            training.train(folder, config_path=config, plan=PLAN, seed=1, measure=stopped_in_round_two)
    assert training.read_state(folder)["round"] == 1

    report = training.train(folder, at_once=2)

    state = training.read_state(folder)
    assert state["phase"] == "done" and state["round"] == 2 and not state["errors"]
    assert state["drives"] == 2 * 2 * 2 + 2 * 2  # two rounds and the exam
    assert any(r["finished"] for r in state["exam"]["old_results"])  # the car really drove
    assert "# Training report" in report.read_text()
    for name in ("settings.yaml", "rounds.csv", "best.yaml", "progress.png"):
        assert (folder / name).exists(), name
    assert config.read_bytes() == settings_before
