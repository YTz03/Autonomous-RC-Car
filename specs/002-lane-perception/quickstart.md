# Quickstart Validation: `002-lane-perception`

All commands run inside the `autonomous-rc-car` Docker container (`/workspace`).

## 1. Run Automated Unit & Integration Tests
```bash
docker compose exec app pytest -v
```
Expected: all `001-core-pipeline` and `002-lane-perception` unit + integration tests pass with zero regressions.

## 2. Run Yellow Center-Line Perception on Provided FPV Videos
```bash
# Clean yellow center-line overlay on 4.mp4
docker compose exec app python -m autonomous_rc_car --video data/videos/4.mp4

# Clean yellow center-line overlay on 8.mp4
docker compose exec app python -m autonomous_rc_car --video data/videos/8.mp4

# Diagnostic overlay (boundaries + ROI + confidence HUD)
docker compose exec app python -m autonomous_rc_car --video data/videos/4.mp4 --debug-overlay
```
Expected:
- Valid detection rate `>= 90%` on on-track driving frames (`4.mp4` frames `0..674`, `8.mp4` all `1455` frames), `0` mid-run polarity flips, anti-jitter smoothness (`median_d1 <= 8.0 px`, `mean_d2 <= 10.0 px`), and genuine curvature (`max |curvature| >= 0.5`).
- Processing throughput `>= 30 FPS` inside the container.
- `overlay.mp4` shows a smooth, continuous curved yellow center line (`BGR (0, 255, 255)`) clamped to the visible road span (no off-road hooks) with 1:1 parity across `raw.mp4`, `overlay.mp4`, `log.csv`, and `meta.json`.
- Visual inspection covers metric-selected worst-case frames (largest jumps, sharpest turns, off-center curves) in addition to nominal frames.
