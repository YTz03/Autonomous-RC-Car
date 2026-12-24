# Quickstart: `004-fpv-simulator`

Run from the repository root; tests and commands run in the `autonomous-rc-car` container.

## 1. Tests

```bash
docker compose up -d
docker compose exec app pytest tests/unit/test_room_track.py tests/unit/test_replay.py tests/unit/test_sim_checks.py tests/integration/test_gate2b_sim.py tests/integration/test_full_lap.py -rxs
```

Expected: all pass, except two expected failures (xfail): the replay target (80 %) and the lap on `pink`. Add `-s` to see lap times and the replay share.

## 2. Watch a drive

```bash
./drive.sh --web
```

Open `http://localhost:8000`, keep the source on the simulator, pick a track and tap **Start Autonomous**. The camera view and the map appear side by side. See [006-web-app](../006-web-app/quickstart.md).

## 3. Command line

```bash
./drive.sh --source sim --track white
./drive.sh --source sim --track all
./drive.sh --source sim --track pink_reverse --seed 7 --no-realism --no-record
```

Each run prints a `race_telemetry:` line. Recorded runs go to `runs/sim_<track>/` with `raw.mp4`, `overlay.mp4`, `topdown.mp4`, `log.csv` and `meta.json`. Command-line runs are not paced to the clock.
