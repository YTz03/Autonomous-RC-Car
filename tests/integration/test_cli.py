"""Integration tests for the `python -m autonomous_rc_car` CLI."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from autonomous_rc_car.cli import main


def test_cli_max_duration_with_config_override(tmp_path: Path, capsys) -> None:
    runs_dir = tmp_path / "runs"
    override = tmp_path / "override.yaml"
    override.write_text(
        f"""
run:
  video_path: "tests/data/videos/4.mp4"
  runs_dir: "{runs_dir}"
  max_duration_s: 0.4
""".strip(),
        encoding="utf-8",
    )

    rc = main(["--config", str(override)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "stopped=duration_limit" in out

    created = [p for p in runs_dir.iterdir() if p.is_dir()]
    assert len(created) == 1
    run_dir = created[0]
    assert (run_dir / "raw.mp4").is_file()
    assert (run_dir / "overlay.mp4").is_file()
    assert (run_dir / "meta.json").is_file()

    with (run_dir / "log.csv").open("r", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    assert len(rows) > 1
    meta = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
    assert meta["stopped_reason"] == "duration_limit"


def test_cli_no_record_and_fail_fast_errors(tmp_path: Path, capsys) -> None:
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()

    rc = main(["--video", "tests/data/videos/4.mp4", "--max-duration", "0.2", "--no-record", "--runs-dir", str(runs_dir)])
    assert rc == 0
    assert list(runs_dir.iterdir()) == []

    rc_missing = main(["--video", "tests/data/videos/does_not_exist.mp4", "--runs-dir", str(runs_dir)])
    assert rc_missing != 0
    assert "Error:" in capsys.readouterr().err
    assert list(runs_dir.iterdir()) == []

    rc_bad_dur = main(["--video", "tests/data/videos/4.mp4", "--max-duration", "-1", "--runs-dir", str(runs_dir)])
    assert rc_bad_dur != 0
    assert "Error:" in capsys.readouterr().err
    assert list(runs_dir.iterdir()) == []
