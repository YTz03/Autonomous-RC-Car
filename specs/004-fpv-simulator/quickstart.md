# Quickstart Validation: `004-fpv-simulator` (Gate 2b)

All commands run inside the `autonomous-rc-car` Docker container (`/workspace`).

## 1. Run Automated Unit & Integration Tests
```bash
docker compose exec app pytest -v
```
Expected: all `001`, `002`, `003`, and `004` unit + integration tests pass with zero regressions.

## 2. Run Closed-Loop Gate 2b Simulation via CLI
```bash
# Default Gate 2b run (white mat oval, mild camera realism ON, 60s max)
docker compose exec app python -m autonomous_rc_car --source sim

# Alternate built-in tracks & dark-mat style
docker compose exec app python -m autonomous_rc_car --source sim --track s_curve
docker compose exec app python -m autonomous_rc_car --source sim --track hairpin
docker compose exec app python -m autonomous_rc_car --source sim --sim-style light_on_dark --no-record
```
Expected:
- Completes `>= 1` full lap in `< 60 s` with `0` lane exits on the default track, and completes laps across `oval`, `s_curve`, and `hairpin`.
- `overlay.mp4` shows realistic simulated FPV frames with the bright yellow center line and `Wheel: XX%` / `Speed: YY%` box at 100% 1:1 parity with `raw.mp4`, `log.csv`, and `meta.json` (including `race_telemetry`).
- Headless throughput `>= 30 FPS` on CPU inside Docker.
- Visual inspection of extracted `overlay.mp4` frames confirms realistic road perspective, horizon, yellow center line, and `Wheel`/`Speed` card.
