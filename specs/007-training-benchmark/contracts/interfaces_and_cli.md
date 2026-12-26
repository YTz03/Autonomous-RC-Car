# Interface and Command Contracts: Training and Benchmark

## 1. Commands

Run in the container, as `python -m autonomous_rc_car.training_benchmark <command>`.

| Command | What it does |
|---|---|
| `measure [--config FILE] [--against FILE]` | Drives seeds 1 to 10 on every track and prints the table. With `--against` it drives both settings and says which is better |
| `train [--hours 8] [--trial]` | Starts with the settings in use, runs rounds, then the confirmation, the exam and the report. `--trial` goes through every step in at most 10 minutes: 2 rounds of 4 variations with 4 starts, then its last middle goes straight to an exam of 4 starts (40 drives, about 6 minutes; no confirmation). It never recommends settings, and `accept` refuses it |
| `train --continue` | Goes on with the newest training that is not finished |
| `accept [FOLDER]` | Shows the 8 old and new numbers, asks for a yes, then puts the new ones into `config/default.yaml`. Without a folder: the newest finished training that is not a trial |
| `undo` | Puts the numbers from before the last accept back |

- `measure` and `train` take `--at-once N` (default 2): how many drives run at the same time.
- A round is 16 variations with 4 starts each (64 drives). The confirmation is 4 settings on 80 starts each (320 drives), and the exam is the old and the new settings on 80 starts each (160 drives).
- `--hours` includes the confirmation and the exam (480 drives). A new round only starts if it and both of these still fit. Time while stopped does not count.
- After each round one line shows: the round, clean laps of its drives, the lap time that all drives so far point to (against the start), the clean laps that change against the start in %, hours used and left. The confirmation and the exam print one line per setting, with its clean and finished laps out of 80.
- If no setting passes the confirmation, the start settings are kept, no exam is driven, and `accept` refuses the training.
- `--config FILE` uses another settings file, and `--root FOLDER` another place than `trainings/`. For `measure`, a file only needs the numbers that differ from `config/default.yaml`, so `best.yaml` works.
- `train --continue` keeps the time limit the training was started with.
- `Ctrl+C` stops at once (exit code 130); at most one unfinished round, or one setting of the confirmation or the exam, is lost.
- If a drive's process is killed, new ones are made and only the lost part is repeated; after 3 times in a row the training stops and can be continued.
- `accept` warns if the exam did not recommend the new settings, and still needs a yes.
- Exit code 0: done. 1: a wrong setting, nothing to continue or accept, or the code changed since the training was stopped.

## 2. Functions

```python
# drives.py
drive(cfg: PipelineConfig, control: ControlConfig, start: Start, max_duration_s=LAP_LIMIT_S) -> DriveResult
measure(cfg, settings: list[ControlConfig], starts: list[Start], at_once=2, *, pool=None, max_duration_s=LAP_LIMIT_S) -> list[list[DriveResult]]
better(new, old, new_max_speed=0.0, old_max_speed=0.0) -> bool   # FR-005: safer before faster; top speed last
table(results) -> str

# training.py
learn(rows: list[dict], starts: int) -> (clean_effect, lap_effect)   # straight-line fits over all rounds so far, one value per varied number
train(folder, hours=8.0, trial=False, at_once=2, *, config_path, plan=None, seed=None, measure=None) -> Path   # also continues a folder; returns the report; plan, seed and measure are for tests
judge(old, new, old_speed, new_speed, trial) -> (recommended, reason)      # FR-015; the reason says which laps are lost

# report.py
write_report(folder, exam) -> Path

# accept.py
accept(folder, config_path) -> None
undo(config_path, root) -> None
```

- `drive` uses `make_simulator`, `RoadDetector` and `DrivingController(control, real_car(...))`, as every other run.
- An error inside `drive` becomes `DriveResult.error`; the other drives go on.
- Training writes only inside `trainings/`. Only `accept` and `undo` change `config/default.yaml`, and only the 8 numbers in `control:`.

## 3. Changes in `003-driving-controller`

- `ControlConfig` gets `straight_speed`, `corner_speed`, `line_distance`, `line_weight`, `full_speed_room`, `corner_ease` and `brake_distance`, with today's constants as defaults.
- Unknown keys and values outside the limits of `data-model.md` raise `ConfigError` before a run starts.
- `meta.json` of every run already contains all `control:` settings, so it also records the trained ones (FR-017).
