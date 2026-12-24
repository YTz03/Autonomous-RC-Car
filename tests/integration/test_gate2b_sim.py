"""Simulated drives through the command line."""

from __future__ import annotations

import json
from pathlib import Path

from autonomous_rc_car.cli import main


def test_cli_source_sim_deterministic_and_no_record(tmp_path: Path, capsys) -> None:
    runs_dir = tmp_path / "runs"
    args = ["--source", "sim", "--track", "white", "--seed", "99", "--max-duration", "2.0", "--runs-dir", str(runs_dir)]

    assert main(args) == 0
    assert "race_telemetry:" in capsys.readouterr().out
    assert main(args) == 0
    dirs = sorted(p for p in runs_dir.iterdir() if p.is_dir())
    assert len(dirs) == 2
    assert (dirs[0] / "log.csv").read_text(encoding="utf-8") == (dirs[1] / "log.csv").read_text(encoding="utf-8")
    assert "race_telemetry" in json.loads((dirs[0] / "meta.json").read_text(encoding="utf-8"))

    # --no-record creates no extra directory
    quick = ["--source", "sim", "--track", "pink", "--no-realism", "--max-duration", "0.5", "--no-record"]
    assert main([*quick, "--runs-dir", str(runs_dir)]) == 0
    assert len([p for p in runs_dir.iterdir() if p.is_dir()]) == 2

    # Invalid track fails fast
    assert main(["--source", "sim", "--track", "unknown_track"]) != 0
