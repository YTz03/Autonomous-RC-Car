"""Put trained numbers into the settings file, and take them out again."""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

import yaml

from autonomous_rc_car.training_benchmark.training import (
    NAMES,
    TrainingError,
    load_exam,
    load_settings,
    numbers,
    read_state,
)


def set_control(text: str, values: dict[str, str]) -> str:
    """The settings text with these values in its ``control:`` section; every other byte stays."""
    lines = text.splitlines(keepends=True)
    start = next((i for i, line in enumerate(lines) if re.match(r"control:\s*(#.*)?$", line.rstrip("\r\n"))), None)
    if start is None:
        raise TrainingError("The settings file has no 'control:' section.")
    indent, last, left = None, start, dict(values)
    for i in range(start + 1, len(lines)):
        stripped = lines[i].strip()
        if not stripped or stripped.startswith("#"):
            continue
        spaces = lines[i][: len(lines[i]) - len(lines[i].lstrip())]
        if not spaces:
            break  # the next section
        indent, last = indent or spaces, i
        found = re.match(rf"({indent}([A-Za-z_]+)[ \t]*:[ \t]*)([^#\r\n]*?)([ \t]*(#[^\r\n]*)?[\r\n]*)$", lines[i])
        if found and found[2] in left:
            lines[i] = found[1] + left.pop(found[2]) + found[4]
    if left:
        end = "\r\n" if "\r\n" in text else "\n"
        if not lines[last].endswith(("\n", "\r")):
            lines[last] += end
        lines[last + 1 : last + 1] = [f"{indent or '  '}{name}: {value}{end}" for name, value in left.items()]
    return "".join(lines)


def _texts(config_path: Path) -> dict[str, str]:
    """The 8 numbers as they are written in the settings file (or their value, if not written)."""
    current = numbers(load_settings(config_path).control)
    written = yaml.load(config_path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)  # keeps "0.30"
    section = written.get("control") or {}
    return {name: section.get(name, str(current[name])) for name in NAMES}


def _write(config_path: Path, values: dict[str, str]) -> None:
    """Check the new file first, then replace the old one in one step."""
    text = set_control(config_path.read_bytes().decode("utf-8"), values)
    part = config_path.with_name(config_path.name + ".part")
    try:
        part.write_bytes(text.encode("utf-8"))
        shutil.copymode(config_path, part)
        written = numbers(load_settings(part).control)
        if written != {name: float(value) for name, value in values.items()}:
            raise TrainingError("The settings file could not be changed safely. Nothing was changed.")
        os.replace(part, config_path)
    finally:
        part.unlink(missing_ok=True)


def _confirm(old: dict[str, str], new: dict[str, str], ask) -> bool:
    print(f"{'setting':<18}{'now':>10}{'after':>10}")
    for name in NAMES:
        print(f"{name:<18}{old[name]:>10}{new[name]:>10}")
    try:
        answer = ask("Type yes to change the settings: ")
    except EOFError:
        answer = ""
    if answer.strip() == "yes":
        return True
    print("Nothing was changed.")
    return False


def accept(folder: Path, config_path: Path, ask=input) -> None:
    """Show old and new, and after a yes write the new numbers."""
    folder, config_path = Path(folder), Path(config_path)
    if not (folder / "state.json").exists():
        raise TrainingError(f"There is no training in {folder}.")
    state = read_state(folder)
    if state["phase"] != "done":
        raise TrainingError(f"The training in {folder} is not finished.")
    if state["trial"]:
        raise TrainingError(f"{folder} was a short trial. Its settings cannot be accepted.")
    if not state["exam"]:
        raise TrainingError(
            f"No settings passed the confirmation of {folder}, so there is nothing to accept. "
            "The settings in use are kept."
        )
    exam = load_exam(state)
    old = _texts(config_path)
    # an unchanged number keeps the way it is written
    new = {n: old[n] if float(old[n]) == exam.new[n] else str(exam.new[n]) for n in NAMES}
    if not exam.recommended:
        print(f"WARNING: the exam did not recommend these settings, because {exam.reason}.")
    if not _confirm(old, new, ask):
        return
    previous = folder.parent / "previous.yaml"
    previous.write_text("control:\n" + "".join(f"  {n}: {v}\n" for n, v in old.items()), encoding="utf-8")
    _write(config_path, new)
    print(f"Changed {config_path}. 'undo' goes back.")


def undo(config_path: Path, root: Path = Path("trainings"), ask=input) -> None:
    """Put back the numbers from before the last accept."""
    config_path, previous = Path(config_path), Path(root) / "previous.yaml"
    if not previous.exists():
        raise TrainingError("There is nothing to undo.")
    before = yaml.load(previous.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)["control"]
    if not _confirm(_texts(config_path), before, ask):
        return
    _write(config_path, before)
    previous.unlink()
    print(f"Changed {config_path} back.")
