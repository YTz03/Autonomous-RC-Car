# Quickstart Validation: `003-driving-controller`

All commands run inside the `autonomous-rc-car` Docker container (`/workspace`).

## 1. Run Automated Unit & Integration Tests
```bash
docker compose exec app pytest -v
```
Expected: all `001-core-pipeline`, `002-lane-perception`, and `003-driving-controller` unit + integration tests (including the closed-loop bicycle sanity test) pass with zero regressions.

## 2. Run Complete Gate 2a Pipeline on Provided FPV Videos
```bash
# Default Gate 2a overlay (yellow center line + Wheel: XX% / Speed: YY% corner box)
docker compose exec app python -m autonomous_rc_car --video data/videos/4.mp4
docker compose exec app python -m autonomous_rc_car --video data/videos/8.mp4

# Diagnostic overlay (adds lane edges, ROI, confidence, and controller state)
docker compose exec app python -m autonomous_rc_car --video data/videos/4.mp4 --debug-overlay
```
Expected:
- `overlay.mp4` displays both the curved bright yellow center line and a clean corner box showing `Wheel: XX%` and `Speed: YY%` with 100% 1:1 parity across `raw.mp4`, `overlay.mp4`, `log.csv`, and `meta.json`.
- On driving segments (`4.mp4` frames `0..674`, `8.mp4` all `1455` frames), `wheel` and `speed` remain in `[0, 100]`, steering is smooth without violent chatter, and speed visibly decreases on sharp curves vs. straights.
- Processing throughput `>= 30 FPS` inside the container.
- Visual inspection covers straight, sharp-turn, and end-of-video (`FAILSAFE_STOP` / low-confidence) frames.
