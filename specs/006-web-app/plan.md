# Implementation Plan: Smartphone and Desktop Control Web App

**Branch**: `006-web-app` | **Date**: 2026-12-20 | **Updated**: 2026-12-24 | **Spec**: [spec.md](./spec.md)

## Summary

A small Flask server with a plain HTML page. It starts the pipeline in a background thread, streams the camera view and the simulator map as MJPEG, sends telemetry as server-sent events, and drives the real car in manual mode.

## Technical Context

**Language/Version**: Python 3.11; plain HTML, CSS and JavaScript (no build step)
**Primary Dependencies**: Flask, OpenCV, PyYAML
**Storage**: session settings in memory, saved to `config/default.yaml`; runs under `runs/`, videos in `tests/data/videos/`
**Testing**: pytest with Flask `test_client()` and stand-ins for the car
**Target Platform**: `autonomous-rc-car` Docker container, port 8000; desktop and phone browsers
**Project Type**: web application inside the Python package
**Performance Goals**: live simulator view at the camera's 24.8 pictures per second
**Constraints**: works on the car's Wi-Fi without internet; one active session
**Scale/Scope**: one operator

## Constitution Check

- **I. Container only**: PASS.
- **II. Source-agnostic core**: PASS. One `Pipeline` for simulator, recording and car.
- **III. Real-time autonomy**: PASS. Manual input and settings are refused while autonomous.
- **IV. Safety**: PASS. E-STOP, manual auto-stop, stop on shutdown.
- **V. KISS**: PASS. One command, one page.
- **VII. Verification**: PASS. Unit and API tests.

## Project Structure

### Documentation (this feature)

```text
specs/006-web-app/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── tasks.md
├── contracts/
│   ├── interfaces.md
│   └── api_and_cli.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
src/autonomous_rc_car/
├── cli.py                  # --web, --host, --port
├── core_pipeline/pipeline.py   # frame_callback, realtime_fps
└── web_app/
    ├── broadcaster.py      # latest JPEG for the MJPEG streams
    ├── config_store.py     # session settings, save and reset
    ├── runs_store.py       # list runs, safe downloads
    ├── session.py          # modes, runs, E-STOP, manual
    ├── server.py           # routes
    └── static/{index.html,style.css,app.js}
tests/
├── unit/test_web_app.py
└── integration/test_web_api.py
```

**Structure Decision**: All web code stays in `web_app/`.

## Complexity Tracking

No violations to justify.
