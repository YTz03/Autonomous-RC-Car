# Quickstart Validation: `006-web-app`

All code and tests run inside the `autonomous-rc-car` Docker container (`/workspace`), with port `8000:8000` published in `docker-compose.yml`.

## 1. Offline Automated Verification (No Physical Car Needed)
```bash
docker compose exec app /opt/venv/bin/pytest -v
```
Expected: all `001`–`006` + `training` tests pass with zero regressions.

## 2. Launch the Web App (1 Command)
```bash
./drive.sh --web
```
*(Or directly: `docker compose exec app /opt/venv/bin/python -m autonomous_rc_car --web`)*
- **Laptop browser:** open `http://localhost:8000`
- **Smartphone browser (same Wi-Fi):** open `http://<your-mac-ip>:8000`

## 3. UI Walkthrough
1. **Autonomous Mode:** Pick `sim` (e.g. `oval` or `tight_circuit`), `video`, or `car` (`--check` / `Dry-Run`), tap **Start Autonomous** → watch live yellow-line overlay + telemetry (`FPS`, `Wheel %`, `Speed %`, `Confidence`, `Timer`, `Laps`). Notice mode switching is locked while running.
2. **Big Red E-STOP:** Tap **E-STOP** at any time → halts immediately (`< 0.2 s`).
3. **Smooth Manual Mode:** Tap **Stop** / **E-STOP** if needed, enter **Manual Mode**, hold **W/S/A/D** on laptop (or use the split two-thumb **Left/Right** + **Forward/Reverse** pads on smartphone) → steering + throttle work simultaneously and stop instantly on release (no coasting lag!). Adjust **Steering Trim**, then optionally click **Save to Config** to persist to `config/default.yaml`.
4. **Runs Browser:** Open the **Runs** panel → view completed runs and download `raw.mp4`, `overlay.mp4`, `log.csv`, and `meta.json`.
