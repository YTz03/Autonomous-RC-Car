# Tasks: Smartphone and Desktop Control Web App

**Spec**: [spec.md](./spec.md) | **Updated**: 2026-12-24

## Built

- [X] T001 `frame_callback` and `realtime_fps` pacing in `core_pipeline/pipeline.py`
- [X] T002 `web_app/broadcaster.py`, `config_store.py`, `runs_store.py`
- [X] T003 `web_app/session.py`: modes, autonomous runs, manual driving with watchdog, E-STOP, settings
- [X] T004 `web_app/server.py`: routes, video and map streams, events, clean shutdown
- [X] T005 `web_app/static/`: page with Autonomous, Manual, Tuning and Runs tabs, pads and keys
- [X] T006 `--web`, `--host`, `--port` in `cli.py`
- [X] T007 Simulator: track choice, live map, skipped-picture count
- [X] T008 Source banner and source name on the picture
- [X] T009 Real car: lap count from the camera, saved with the run
- [X] T010 Tests in `tests/unit/test_web_app.py` and `tests/integration/test_web_api.py`

## Open

- [ ] T011 Time E-STOP against the 0.2 s goal (tests allow 0.35 s)
- [ ] T012 Show the real car's lap count in the runs list
