# Quickstart: Training and Benchmark

## Check that it works (10 minutes)

```bash
docker compose exec app python -m autonomous_rc_car.training_benchmark train --trial
```

Expected: two rounds, an exam, and a new folder in `trainings/` with `report.md`. The settings of the car have not changed.

## Measure today's settings

```bash
docker compose exec app python -m autonomous_rc_car.training_benchmark measure
```

Expected: a table with finished laps, clean laps and lap times for each track. A second run gives the same table.

## Train overnight

```bash
docker compose exec app python -m autonomous_rc_car.training_benchmark train --hours 8
```

- Plug the Mac in and keep it from sleeping.
- Stop with `Ctrl+C`; go on later with `train --continue`.
- If the Mac is still fast enough to use, add `--at-once 4` to do about 1.5 times as many drives.

## Train in GitHub Codespaces, not on the Mac

Needs the training to be on GitHub, and a sign-in by the owner.

1. On the GitHub page of the repository: **Code** > **Codespaces** > new codespace with options, branch `dev`, machine with 4 cores.
2. In its terminal: `docker compose up -d --build`, then the trial from the first section. Compare its time with the Mac.
3. Start the training with `train --hours 2.5 --at-once 4`. It prints a line after every round, which keeps the codespace awake; set its idle timeout to the longest value in the GitHub settings anyway, because a round can take several minutes. At about 11 s per drive, 2.5 hours give about 5 rounds, and 8 hours about 33.
4. In the morning download the newest folder of `trainings/` into `trainings/` on the Mac, then **stop the codespace**: free hours are limited (the free hours of your plan, see GitHub billing settings).

Start and finish one training on the same machine. Another processor may round differently.

## Decide in the morning

1. Read `report.md` in the newest folder of `trainings/`.
2. `accept` uses the new settings, `undo` goes back.
3. Drive the real car carefully on the class board first, with E-STOP ready.

## Tests

```bash
docker compose exec app pytest tests/unit/test_training_benchmark.py tests/unit/test_config.py tests/unit/test_line_driving.py
docker compose exec app pytest tests/integration/test_training_trial.py
```

| Checked by hand or with a longer run | How |
|---|---|
| SC-003 | Made-up results only (test `test_settings_made_worse_on_purpose_are_improved`). A real check would be `train --hours 2.5` from slower settings (`corner_speed` 1.5, `straight_speed` 4.3, `line_distance` 0.40), not done yet |
| SC-004, SC-006 | One full night |
| SC-007 | The same seed before and after a training gives the same commands |
| SC-008 | Drives of the owner on a class board |
