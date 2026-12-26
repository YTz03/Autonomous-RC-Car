"""report.md in plain English, and its chart."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
from matplotlib import pyplot as plt  # noqa: E402
from matplotlib.ticker import MaxNLocator  # noqa: E402

from autonomous_rc_car.training_benchmark.drives import common_lap_times, summary  # noqa: E402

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


def _chart(path: Path, state: dict, learn, scale, starts: int) -> None:
    """For every round: what all drives until then expected of its settings, against the start settings."""
    history, rows = state["history"], state["rows"]
    start = scale(rows[0])  # the first variation of the first round is the settings in use
    rounds, lap, clean = [], [], []
    for entry in history:
        clean_effect, lap_effect = learn([r for r in rows if r["round"] <= entry["round"]], starts)
        change = scale(entry["values"]) - start
        rounds.append(entry["round"])
        lap.append(float(change @ lap_effect))
        clean.append(100 * float(change @ clean_effect))
    figure, (top, bottom) = plt.subplots(2, 1, figsize=(8, 5.5), sharex=True)
    top.plot(rounds, lap, marker="o", color="#2a78d6")
    top.set_title("Expected lap time against the start settings (seconds, lower is faster)")
    bottom.plot(rounds, clean, marker="o", color="#2a78d6")
    bottom.set_title("Expected clean laps against the start settings (in 100 drives, higher is safer)")
    bottom.set_xlabel("round")
    bottom.xaxis.set_major_locator(MaxNLocator(integer=True))
    for axes in (top, bottom):
        axes.axhline(0.0, color="#888888", linewidth=1)
        axes.grid(alpha=0.3)
    figure.tight_layout()
    figure.savefig(path, dpi=110)
    plt.close(figure)


def _effects(rows: list[dict], varied: tuple, effects: tuple, scale) -> list[str]:
    """One table line per varied number: what going from the lowest to the highest value tried did."""
    clean_effect, lap_effect = effects
    lines = []
    for i, name in enumerate(varied):
        low, high = (pick(rows, key=lambda r: r[name]) for pick in (min, max))
        width = scale(high)[i] - scale(low)[i]
        lap, clean = float(lap_effect[i] * width), 100 * float(clean_effect[i] * width)
        lap_text = "about the same" if abs(lap) < 0.5 else f"{abs(lap):.1f} s {'longer' if lap > 0 else 'shorter'}"
        clean_text = (
            "about the same" if abs(clean) < 3 else f"{abs(clean):.0f} in 100 {'more' if clean > 0 else 'fewer'}"
        )
        lines.append(f"| `{name}` | {low[name]:g} to {high[name]:g} | {lap_text} | {clean_text} |")
    return lines


def _confirmation(table: list[dict]) -> list[str]:
    lines = [
        "## Confirmation", "",
        "Before the exam, the settings from the start and some steps towards what the training found "
        "drove the same new starts.",
        "", "| settings | clean laps | finished | mean lap time | faster than the start | allowed |",
        "|---|---|---|---|---|---|",
    ]
    for row in table:
        share = row["share"]
        label = "start" if not share else "all the way" if share == 1 else f"{round(3 * share)}/3 of the way"
        lap = "-" if row["lap_time_s"] is None else f"{row['lap_time_s']:.1f} s"
        gain = "-" if not share or row["faster_s"] is None else f"{row['faster_s']:.1f} s"
        allowed = "-" if not share else "yes" if row["allowed"] else "no"
        lines.append(
            f"| {label} | {row['clean']} of {row['starts']} | {row['finished']} | {lap} | {gain} | {allowed} |"
        )
    return lines + [""]


def _cell(results: list) -> str:
    s = summary(results)
    lap = "-" if s["lap_time_s"] is None else f"{s['lap_time_s']:.1f} s"
    offset = "-" if s["offset_m"] is None else f"{s['offset_m']:.3f} m"
    return f"{s['clean']} of {s['starts']} | {s['finished']} | {lap} | {s['exits']} | {offset}"


def _exam_table(exam) -> list[str]:
    lines = [
        "## Exam", "",
        "| track | settings | clean laps | finished | mean lap time | times off the road | from the middle |",
        "|---|---|---|---|---|---|---|",
    ]
    tracks = list(dict.fromkeys(r.track for r in exam.old_results))
    for track in tracks + ["total"]:
        for label, results in (("old", exam.old_results), ("new", exam.new_results)):
            part = [r for r in results if track in ("total", r.track)]
            lines.append(f"| {track} | {label} | {_cell(part)} |")
    common = common_lap_times(exam.old_results, exam.new_results)
    if common:
        count, old_mean, new_mean = common
        lines += [
            "",
            f"Lap times are compared only on the {count} starts that both finished: "
            f"old {old_mean:.1f} s, new {new_mean:.1f} s.",
        ]
    lines += ["", "## The 8 numbers", "", "| setting | old | new | what it does |", "|---|---|---|---|"]
    lines += [f"| `{n}` | {exam.old[n]:g} | {exam.new[n]:g} | {SENTENCES[n]} |" for n in SENTENCES]
    return lines + [""]


def write_report(folder: Path, exam) -> Path:
    """Write report.md and progress.png into the training folder. ``exam``: None if there was none."""
    # imported here, because training imports this module
    from autonomous_rc_car.training_benchmark.training import VARIED, learn, scale

    state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    trial, table, rows = state["trial"], state.get("confirmation"), state["rows"]
    starts = state["plan"]["seeds"] * len(state["plan"]["tracks"])
    if exam is None:
        counts = ", ".join(str(row["clean"]) for row in table[1:])
        first = (
            "**Recommendation: keep the old settings.** None of the settings the training found passed the "
            f"confirmation (clean laps of {table[0]['starts']}: {table[0]['clean']} at the start, {counts} on the "
            "way), so there was no exam."
        )
    elif exam.recommended:
        first = f"**Recommendation: use the new settings**, because {exam.reason}."
    else:
        first = f"**Recommendation: keep the old settings.** The new ones are not recommended because {exam.reason}."
    exam_text = (
        "There was no exam." if exam is None
        else "Then an exam let the old and the new numbers drive the same starts, which the training never used."
    )
    lines = [
        "# Training report", "", first, "",
        "The training tried many variations of the numbers of the driving controller in the simulator and learned "
        f"from all its drives which changes make the car faster and which cost clean laps. {exam_text} "
        "A lap is *clean* when the car finishes it without leaving the road. Safer counts before faster: only "
        "settings at least 3 s faster per lap may lose up to 2 of 80 clean laps.",
        "",
    ]
    if exam is not None:
        lines += _exam_table(exam)
    if table:
        lines += _confirmation(table)
    lines += [
        "## What each number did", "",
        "Rough estimates from all practice drives together: the highest value tried against the lowest.",
        "", "| setting | tried | lap time | clean laps |", "|---|---|---|---|",
    ]
    lines += _effects(rows, VARIED, learn(rows, starts), scale)
    if exam is None or exam.old["max_speed"] == exam.new["max_speed"]:
        kept = table[0]["values"] if exam is None else exam.old
        lines += [
            "",
            f"`max_speed` stayed at {kept['max_speed']:g}: at the speeds of today's controller the car needs only about "
            "28 % throttle, and the simulator knows nothing above 35 %, so the training cannot show what "
            "this number does.",
        ]
    else:  # a training from before the top speed was kept
        lines += [
            "",
            "The simulator cannot tell top speeds above about 35 % throttle apart, so a high `max_speed` "
            "is not proven by this training.",
        ]
    lines += [
        "", "## How it went", "",
        f"{state['round']} rounds, {state['drives']} drives, {state['hours_used']:.2f} hours of work.",
        "", "![expected lap time and clean laps over the rounds](progress.png)",
    ]
    if state["errors"]:
        lines += ["", "## Errors", "", "These drives failed and count as not finished:", ""]
        lines += [f"- {count} x {text}" for text, count in state["errors"].items()]
    command = "python -m autonomous_rc_car.training_benchmark"
    lines += ["", "## What to do next", ""]
    if trial:
        lines += [f"A trial only shows that everything works. For real results run `{command} train`."]
    elif exam is None:
        lines += ["Nothing needs to be done: the car drives as before."]
    else:
        if not exam.recommended:
            lines += ["Nothing needs to be done: the car drives as before. You can still decide otherwise."]
        lines += [
            "",
            f"- Accept the new numbers: `{command} accept {folder}`",
            f"- Go back afterwards: `{command} undo`",
            "- After accepting, drive the real car carefully on the white and the pink board before any race.",
        ]
    _chart(folder / "progress.png", state, learn, scale, starts)
    path = folder / "report.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
