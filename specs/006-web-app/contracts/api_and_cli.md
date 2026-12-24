# HTTP API and CLI Contracts: `006-web-app`

## 1. Endpoints (`web_app/server.py`)

| Method and path | Purpose | Codes |
|---|---|---|
| `GET /` | the page (`static/index.html`) | 200 |
| `GET /api/state` | telemetry snapshot | 200 |
| `GET /api/events` | snapshots as server-sent events (`?once=1` for one) | 200 |
| `GET /api/video.mjpg` | live overlay picture | 200 |
| `GET /api/map.mjpg` | simulator map from above | 200 |
| `GET /api/options` | videos, tracks, tunable settings | 200 |
| `POST /api/car/check` | `{ok, message}` | 200 |
| `POST /api/autonomous/start` | start request | 200, 400, 409, 502 |
| `POST /api/manual/start` | `{dry_run, no_camera}` | 200, 400, 409, 502 |
| `POST /api/manual/input` | `{wheel, speed, reverse}` | 200, 400, 409 |
| `POST /api/manual/trim` | `{steer_trim}` integer | 200, 400, 409 |
| `POST /api/manual/speed-cap` | `{speed_cap_pct}` | 200, 400, 409 |
| `POST /api/stop` | stop, back to idle | 200 |
| `POST /api/estop` | stop at once | 200 |
| `POST /api/config` | session settings; returns the tunable settings | 200, 400, 409 |
| `POST /api/config/save` | write to `config/default.yaml`; `{saved, config}` | 200, 400, 409 |
| `POST /api/config/reset` | drop session settings | 200, 409 |
| `GET /api/runs` | `{runs: [...]}`, newest first | 200 |
| `GET /api/runs/<run_id>/<filename>` | download a run file | 200, 400, 404 |

Errors are `{error: "..."}`. See [data-model.md](../data-model.md) for the payloads.

## 2. CLI

- `--web`: start the server.
- `--host` (default `0.0.0.0`), `--port` (default `8000`).
- `./drive.sh --web` does it from the Mac.
