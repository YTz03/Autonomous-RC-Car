"""report.md in plain English, and its chart."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
from matplotlib import pyplot as plt  # noqa: E402
from matplotlib.ticker import MaxNLocator  # noqa: E402

from autonomous_rc_car.training_benchmark.drives import summary  # noqa: E402

SENTENCES = {
    "max_speed": "The highest throttle in percent the car may ever use.",
    "straight_speed": "How fast it aims to go on a free straight (camera heights per second).",
    "corner_speed": "How fast it aims to go in the tightest turn (camera heights per second).",
    "line_distance": "How far inside the lines its wheels should stay (share of the road width).",
    "line_weight": "How much it minds coming closer to a line than that.",
    "full_speed_room": "How much free room beside the wheels it wants for full speed (share of the road width).",
    "corner_ease": "How soon it speeds up again when a turn gets less tight.",
    "brake_distance": "How early it slows down before a corner.",
}


def _chart(path: Path, history: list[dict]) -> None:
    rounds = [h["round"] for h in history]
    starts = history[0]["starts"]
    clean = [h["rank"][0] for h in history]
    lap = [-h["rank"][2] if h["rank"][1] else float("nan") for h in history]
    figure, (top, bottom) = plt.subplots(2, 1, figsize=(8, 5.5), sharex=True)
    top.plot(rounds, clean, marker="o", color="#2a78d6")
    top.set_title(f"Clean laps of {starts} (settings in the middle of each round)")
    top.set_ylim(-0.3, starts + 0.3)
    top.yaxis.set_major_locator(MaxNLocator(integer=True))
    bottom.plot(rounds, lap, marker="o", color="#2a78d6")
    bottom.set_title("Mean lap time in seconds (finished laps)")
    bottom.set_xlabel("round")
    bottom.xaxis.set_major_locator(MaxNLocator(integer=True))
    for axes in (top, bottom):
        axes.grid(alpha=0.3)
    figure.tight_layout()
    figure.savefig(path, dpi=110)
    plt.close(figure)


def _cell(results: list) -> str:
    s = summary(results)
    lap = "-" if s["lap_time_s"] is None else f"{s['lap_time_s']:.1f} s"
    offset = "-" if s["offset_m"] is None else f"{s['offset_m']:.3f} m"
    return f"{s['clean']} of {s['starts']} | {s['finished']} | {lap} | {s['exits']} | {offset}"


def write_report(folder: Path, exam) -> Path:
    """Write report.md and progress.png into the training folder."""
    state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    trial = state["trial"]
    if exam.recommended:
        first = f"**Recommendation: use the new settings**, because {exam.reason}."
    else:
        first = f"**Recommendation: keep the old settings.** The new ones are not recommended because {exam.reason}."
    lines = [
        "# Training report", "", first, "",
        "The training tried many variations of 8 numbers of the driving controller in the simulator. "
        "Then an exam let the old and the new numbers drive the same starts, which the training never used. "
        "A lap is *clean* when the car finishes it without leaving the road. Safer counts before faster.",
        "", "## Exam", "",
        "| track | settings | clean laps | finished | mean lap time | times off the road | from the middle |",
        "|---|---|---|---|---|---|---|",
    ]
    tracks = list(dict.fromkeys(r.track for r in exam.old_results))
    for track in tracks + ["total"]:
        for label, results in (("old", exam.old_results), ("new", exam.new_results)):
            part = [r for r in results if track in ("total", r.track)]
            lines.append(f"| {track} | {label} | {_cell(part)} |")
    old_times = {(r.track, r.seed): r.lap_time_s for r in exam.old_results if r.finished}
    both = [(old_times[r.track, r.seed], r.lap_time_s) for r in exam.new_results if r.finished and (r.track, r.seed) in old_times]
    if both:
        old_mean, new_mean = (sum(column) / len(both) for column in zip(*both))
        lines += [
            "",
            f"Lap times are compared only on the {len(both)} starts that both finished: "
            f"old {old_mean:.1f} s, new {new_mean:.1f} s.",
        ]
    lines += ["", "## The 8 numbers", "", "| setting | old | new | what it does |", "|---|---|---|---|"]
    lines += [f"| `{n}` | {exam.old[n]:g} | {exam.new[n]:g} | {SENTENCES[n]} |" for n in SENTENCES]
    lines += [
        "",
        "The simulator cannot tell top speeds above about 35 % throttle apart, so a high `max_speed` "
        "is not proven by this training.",
        "", "## How it went", "",
        f"{state['round']} rounds, {state['drives']} drives, {state['hours_used']:.2f} hours of work.",
        "", "![clean laps and lap time over the rounds](progress.png)",
    ]
    if state["errors"]:
        lines += ["", "## Errors", "", "These drives failed and count as not finished:", ""]
        lines += [f"- {count} x {text}" for text, count in state["errors"].items()]
    command = "python -m autonomous_rc_car.training_benchmark"
    lines += ["", "## What to do next", ""]
    if trial:
        lines += [f"A trial only shows that everything works. For real results run `{command} train`."]
    else:
        if not exam.recommended:
            lines += ["Nothing needs to be done: the car drives as before. You can still decide otherwise."]
        lines += [
            "",
            f"- Accept the new numbers: `{command} accept {folder}`",
            f"- Go back afterwards: `{command} undo`",
            "- After accepting, drive the real car carefully on the white and the pink board before any race.",
        ]
    _chart(folder / "progress.png", state["history"])
    path = folder / "report.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
