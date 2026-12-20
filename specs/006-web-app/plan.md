# Implementation Plan: Smartphone & Desktop Autonomous Control Web Application

**Branch**: `006-web-app` | **Date**: 2026-12-20 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `/workspace/specs/006-web-app/spec.md`

## Summary

Implement the `src/autonomous_rc_car/web_app/` component subpackage (`broadcaster.py`, `config_store.py`, `runs_store.py`, `session.py`, `server.py`, `static/{index.html,style.css,app.js}`), `--web` / `--host` / `--port` CLI entry points in `cli.py`, and optional non-breaking `frame_callback` / `realtime_fps` hooks in `core_pipeline/pipeline.py`. Uses `Flask>=3.0,<4` (already installed in `pyproject.toml`, zero new dependencies) serving a responsive mobile/desktop UI on `0.0.0.0:8000` with `MJPEG` live overlay video, `SSE` `~10 Hz` telemetry, source selection (`video`/`sim`/`car` + `--check`), always-visible Big Red E-STOP (`< 0.2 s`), locked mode switching while active, smooth `keydown`/`keyup` + split two-thumb multi-touch Manual Mode (`ManualDriveSession` with `<= 0.45 s` disconnect auto-stop), session-only config tuning + explicit **Save to Config**, and safe `runs/` history + artifact downloads.

## Technical Context

**Language/Version**: Python 3.11+ inside Docker (`uv` + `pyproject.toml` + `uv.lock`, zero new dependencies); vanilla HTML5/CSS3/ES2020 frontend (zero build step, zero CDN/internet dependency)
**Primary Dependencies**: `Flask>=3.0,<4` (WSGI + Werkzeug dev/threaded server, `flask.testing.FlaskClient`), `opencv-python` (JPEG frame encoding for MJPEG), `PyYAML` (atomic `config/default.yaml` persistence), Python stdlib (`threading`, `queue`, `json`, `pathlib`, `os`, `time`)
**Storage**: Session-only in-memory config with explicit atomic save to `config/default.yaml`; read-only access to `runs/` (`raw.mp4`, `overlay.mp4`, `topdown.mp4`, `log.csv`, `meta.json`) and `data/videos/`
**Testing**: `pytest` + `pytest-cov` inside `autonomous-rc-car` Docker container using Flask `app.test_client()`, loopback `RCCarActuator`, mock `CarCameraSource`, `FpvSimulator`, and `VideoFileSource`
**Target Platform**: `autonomous-rc-car` Linux Docker container (`0.0.0.0:8000`, port `8000:8000` published) accessed by desktop browsers (`localhost:8000`) and smartphone browsers on LAN (`http://<laptop-ip>:8000`)
**Project Type**: Modular Python subpackage under `src/autonomous_rc_car/web_app/` + static mobile-first SPA assets
**Performance Goals**: `< 0.2 s` E-STOP halt, `<= 0.5 s` disconnect auto-stop (`manual_idle_timeout_s = 0.45 s`), zero-lag manual key/touch release, `>= 25 FPS` live sim/video pipeline throughput while streaming MJPEG + SSE
**Constraints**: Zero new Python/npm dependencies; zero manual inputs accepted during `AUTONOMOUS`; mode switching locked while active; strict `runs/` path-traversal protection; backwards-compatible with all `001`–`005` + `training` tests
**Scale/Scope**: 5 Python modules + 3 static web files under `web_app/`, targeted updates (`core_pipeline/pipeline.py`, `cli.py`, `__init__.py`), and 2 test files (`tests/unit/test_web_app.py`, `tests/integration/test_web_api.py`)

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

- **I. Container-Only & Reproducible Environment:** PASS — Uses `Flask>=3.0,<4` already in `pyproject.toml`/`uv.lock` with zero host packages and zero new container dependencies.
- **II. Source-Agnostic Autonomous Core:** PASS — Reuses unchanged `LaneDetector` (`002`), `DrivingController` (`003`), `FpvSimulator` (`004`), and `CarCameraSource`/`RCCarActuator` (`005`) via `Pipeline` (`001`).
- **III. Real-Time Autonomy & Assignment Contracts:** PASS — `AUTONOMOUS` locks mode switching, strictly rejects (`409`) all manual drive/trim/config-save inputs, displays yellow lane line + `Wheel`/`Speed` overlay, and records 1:1 `raw.mp4`/`overlay.mp4`/`log.csv`/`meta.json`.
- **IV. Safety & Fail-Safe Operation:** PASS — Always-visible Big Red E-STOP halts any active mode in `< 0.2 s`; manual disconnect/blur watchdog stops car in `<= 0.45 s`; server shutdown cleanly halts hardware.
- **V. KISS & Student Accessibility:** PASS — One command (`./drive.sh --web`), zero-build vanilla frontend usable in `<= 2` taps on smartphone or laptop, session-only tuning with explicit Save/Reset.
- **VII. Verification Before Advancement (test-verified per feature):** PASS — Comprehensive offline unit & Flask `test_client()` API integration tests inside Docker.
- **Fixed Constraints (`src/autonomous_rc_car/<component>/`, `v1.5.0`):** PASS — Lives cleanly under `src/autonomous_rc_car/web_app/`.

*Post-Phase 1 re-check:* All gates remain PASS.

## Project Structure

### Documentation (this feature)

```text
specs/006-web-app/
├── plan.md              # This file (/speckit-plan command output)
├── research.md          # Phase 0 output
├── data-model.md        # Phase 1 output
├── quickstart.md        # Phase 1 output
├── contracts/           # Phase 1 output
│   ├── interfaces.md    # Broadcaster, SessionManager, ConfigStore, RunsStore, Pipeline hook
│   └── api_and_cli.md   # HTTP REST / SSE / MJPEG endpoints & --web CLI flags
└── tasks.md             # Phase 2 output (/speckit-tasks command)
```

### Source Code (repository root)

```text
src/autonomous_rc_car/
├── __init__.py                                     # Export create_app, SessionManager
├── cli.py                                          # Add --web, --host, --port
├── core_pipeline/
│   └── pipeline.py                                 # Add optional frame_callback & realtime_fps pacing
└── web_app/                                        # Component subpackage (006-web-app)
    ├── __init__.py                                 # Export create_app, SessionManager, FrameBroadcaster, ConfigStore, RunsStore
    ├── broadcaster.py                              # Thread-safe latest-frame JPEG broadcaster for MJPEG
    ├── config_store.py                             # Session-only validated config + atomic YAML Save/Reset
    ├── runs_store.py                               # Safe runs/ listing + path-traversal-guarded artifact lookup
    ├── session.py                                  # Single-session state machine (IDLE/AUTONOMOUS/MANUAL/ESTOP) + watchdog
    ├── server.py                                   # Flask app factory, REST/SSE/MJPEG routes, clean shutdown
    └── static/
        ├── index.html                              # Responsive mobile/desktop single-page control UI
        ├── style.css                               # Touch-friendly layout, Big Red E-STOP, split two-thumb pads
        └── app.js                                  # SSE telemetry, MJPEG feed, keydown/keyup + Pointer Events, Runs UI

tests/
├── unit/
│   └── test_web_app.py                             # Broadcaster, ConfigStore, RunsStore, SessionManager unit tests
└── integration/
    └── test_web_api.py                             # Flask test_client() API, mode lock, E-STOP, manual, runs tests
```

**Structure Decision**: Organize all web server, session coordination, config/runs stores, and static mobile/desktop UI assets under `src/autonomous_rc_car/web_app/` per Constitution `v1.5.0`, reusing `001`–`005` without duplicating driving or safety logic.

## Complexity Tracking

> No Constitution Check violations; nothing to justify.
