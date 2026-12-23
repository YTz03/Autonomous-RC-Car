# Tasks: A Simulator That Visibly Simulates

Model that does each task in brackets.

## Phase 1: counting (needed by the controller)
- [x] T001 [Sonnet] Lap and exit counting by the approved rule, with tests

## Phase 2: see it
- [x] T002 [Sonnet] Live map beside the camera view
- [x] T003 [Haiku] Car choice in the web app (Jonathan's, regular)
- [x] T004 [Haiku] Source names on every view and saved file
  - `raw.mp4` is left unmarked because road detection reads it; its folder name and `meta.json` name the source.

## Phase 3: real time
- [ ] T005 [Haiku] Measure speed on Jonathan's Mac, part by part
- [x] T006 [Sonnet] Make 60 s of driving take 59 to 61 s (SC-002)
  - On the cloud machine 60 s takes 60.2 s, at 20 to 24 pictures a second (SC-002 asks at least 24). Not measured on the Mac.

## Phase 4: trust
- [x] T007 [Sonnet] Replay test against the three recordings; report the share within 5 cm (SC-006)
  - Measured: 69% of 83 pieces within 5 cm (regular car 74% of 70, Jonathan's car 38% of 13). Target 80% not reached.
- [x] T008 [Haiku] Checks: runs without `data/` and `runs/`, same seed gives same drive, settings match the real car

## Finish
- [ ] T009 Show Jonathan; one commit for the simulator after their yes
