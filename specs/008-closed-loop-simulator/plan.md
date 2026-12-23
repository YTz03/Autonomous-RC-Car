# Implementation Plan: A Simulator That Visibly Simulates

**Date**: 2026-12-23 | **Spec**: [spec.md](./spec.md) | **Base**: `dev` at b91480f

## Summary

The closed loop already exists. Add what makes it visible and trustworthy: a live map, a car choice, clear source names, real-time speed, the approved lap rule and a check against real drives.

## What we know

- From the same start, full left and full right end in different places with different pictures (tested).
- The web app shows only the car's view; the map goes only to the saved video.
- On the cloud machine the web app reached about 16 of 25 pictures a second, so it runs in slow motion. Not measured on Jonathan's Mac.
- A held patch (`realsim_20261223/web_sim_drive_on_dev_b91480f.patch`) has the map, car choice and source names, mixed with hand driving.
- Today an exit is counted as soon as a wheel's outer side crosses the road's edge, which is stricter than the approved rule.

## Technical Context

Python 3.11, Flask, OpenCV, Docker on the Mac; no new dependency.

## Approach

1. **Lap rule**: count an exit only when a whole wheel is past a solid line; a lap is successful under 60 s with no exit.
2. **Map, car choice, labels**: take those parts of the held patch; leave hand driving out.
3. **Real time**: measure on the Mac where the time goes (drawing, detection, controller, sending). Speed up the largest part and pace the run by the clock. If a picture still comes late, skip it as the real camera would and show the count.
4. **Fidelity**: replay the steering and throttle of recordings 084910, 091719 and 092756 from the same start and compare paths in 3 s pieces. Store the three small path files under `tests/data/`.

## Constitution Check

Closed loop (VI): no recording is played back; the fidelity check only reuses commands and measured paths. One commit, approval first (IX): T009.

## Structure

`fpv_simulator/room_track.py`, `web_app/` (session, server, static), `tests/unit/`, `tests/data/`.

## Risks

- The simulated car was fitted on these same recordings, so the fidelity check cannot prove a new drive.
- Real time may not be reachable inside Docker on the Mac; then we report the measured speed.
