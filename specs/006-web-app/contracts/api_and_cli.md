# HTTP API & CLI Contracts: `006-web-app`

## 1. HTTP Endpoints (`server.py`)
| Method & Path | Purpose | Status Codes |
| --- | --- | --- |
| `GET /` | Serve responsive mobile/desktop SPA (`static/index.html`) | `200` |
| `GET /api/state` | Return current `TelemetrySnapshot` JSON | `200` |
| `GET /api/events` | Server-Sent Events (`text/event-stream`) telemetry stream | `200` |
| `GET /api/video.mjpg` | Live `multipart/x-mixed-replace` MJPEG overlay stream | `200` |
| `GET /api/options` | Return available videos (`data/videos/*.mp4`), sim tracks (`oval`, `s_curve`, `hairpin`, `tight_circuit`), and current config values | `200` |
| `POST /api/car/check` | Run `check_car_connection()` (`{ok, message}`) | `200` (`ok: true/false`) |
| `POST /api/autonomous/start` | Start autonomous run (`RunLaunchRequest` JSON) | `200`, `400` (invalid), `409` (mode locked / already active), `502` (car/stream error) |
| `POST /api/manual/start` | Enter Manual Mode (`{dry_run, no_camera}`) | `200`, `409` (mode locked / already active), `502` (actuator error) |
| `POST /api/manual/input` | Send `{wheel, speed, reverse}` via `ManualDriveSession.set_command()` | `200`, `400` (invalid), `409` (not in `MANUAL`, e.g. blocked during `AUTONOMOUS`) |
| `POST /api/manual/trim` | Set `{steer_trim}` live during `MANUAL` (or update session config when `IDLE`) | `200`, `400`, `409` (blocked during `AUTONOMOUS`) |
| `POST /api/manual/speed-cap` | Set `{speed_cap_pct}` during `MANUAL` | `200`, `400`, `409` |
| `POST /api/stop` | Gracefully stop active `AUTONOMOUS` or `MANUAL` session (`→ IDLE`) | `200` |
| `POST /api/estop` | Immediate Big Red E-STOP from ANY state (`→ ESTOP`, `< 0.2 s`) | `200` |
| `POST /api/config` | Update & validate session-only parameters | `200`, `400` (`ConfigError`), `409` (locked during `AUTONOMOUS`) |
| `POST /api/config/save` | Atomically persist validated session config to `config/default.yaml` | `200`, `409` (blocked during `AUTONOMOUS`) |
| `POST /api/config/reset` | Discard session overrides and reload `config/default.yaml` | `200`, `409` (blocked during `AUTONOMOUS`) |
| `GET /api/runs` | List completed runs under `runs/` sorted newest-first | `200` |
| `GET /api/runs/<run_id>/<filename>` | Download/view whitelisted deliverable (`raw.mp4`, `overlay.mp4`, `topdown.mp4`, `log.csv`, `meta.json`) | `200`, `400`/`404` (invalid/traversal/missing) |

## 2. CLI Updates (`src/autonomous_rc_car/cli.py`)
- `--web`: launch the Flask web server (`run_web_server(host=args.host, port=args.port)`).
- `--host <addr>`: bind host for `--web` (default `"0.0.0.0"`).
- `--port <int>`: bind port for `--web` (default `8000`).
- Works seamlessly with `./drive.sh --web` (`http://localhost:8000` on laptop, `http://<laptop-ip>:8000` on smartphone).
