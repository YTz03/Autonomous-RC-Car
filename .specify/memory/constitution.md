# Autonomous RC-Car Constitution

## Core Principles

### I. Container-Only & Reproducible Environment (NON-NEGOTIABLE)
All development, execution, and testing MUST run inside the `autonomous-rc-car` Docker container with dependencies managed via `uv` (`pyproject.toml` and `uv.lock`). Nothing may depend on host-installed Python packages. Specific feature libraries, UI or visualization mechanisms, and internal tooling MUST be chosen during `/speckit-plan` rather than locked upfront.
**Rationale:** Separating fixed environment boundaries from feature-level tool choices keeps the setup reproducible across teammates while leaving design decisions to each planning phase.

### II. Source-Agnostic Autonomous Core (NON-NEGOTIABLE)
Perception and control logic MUST be decoupled from the input/output source so the same driving solution runs across recorded FPV videos, the simulator, and the physical RC car. Driving logic MUST NOT hard-code track geometry, because the competition track may change.
**Rationale:** Guaranteeing source-agnostic perception and control ensures Gate 2a and Gate 2b work transfers directly to the physical race car on unseen track layouts.

### III. Real-Time Autonomy & Assignment Contracts (NON-NEGOTIABLE)
Driving during a race MUST be 100% autonomous with zero human in the loop after start. Control outputs MUST represent steering (`wheel`, `50%` = straight) and forward throttle (`speed`, no reverse needed). Real-time overlays MUST mark the lane center line in yellow and display the required Wheel and Speed controls. Every race run MUST record the original video, the overlay video, and a CSV of `<time, frame, wheel, speed>` commands at the original video frame rate.
**Rationale:** These contracts come directly from the Ex4 assignment requirements and deliverables.

### IV. Safety & Fail-Safe Operation (NON-NEGOTIABLE)
Every hardware control path MUST provide an immediate emergency stop and automatic fail-safe stopping if the lane or communication/video stream is lost. Exact safety mechanisms and timeouts are defined during `/speckit-specify` and `/speckit-plan`.
**Rationale:** Autonomous indoor driving requires deterministic stopping guarantees before any speed optimization.

### V. KISS & Student Accessibility
The repository and workflow MUST stay simple, readable, and fun for non-CS students. Operator control MUST be exposed through a simple smartphone-accessible web application (assignment Requirement 2). Tunable parameters MUST live in external configuration rather than scattered magic numbers.
**Rationale:** Assignment Guideline 5 and Requirement 2 mandate a simple, accessible system usable by any student.

### VI. Realistic Simulation & Generalizable Tuning
The simulation MUST match the physical FPV video and mini RC car control behavior as closely as possible and be validated against real data. Training/tuning and benchmarking MUST evaluate generalization across tracks and videos rather than overfitting to a single track.
**Rationale:** Honest sim-to-real validation and held-out evaluation ensure tuned controllers generalize to the actual race track.

### VII. Verification Before Advancement (NON-NEGOTIABLE)
Verification is **test-verified per feature**: automated tests MUST be written alongside each feature, executed inside the Docker container, and pass its milestone criteria before advancing (strict TDD-first is not mandated). Bug fixes MUST include regression tests. Specific test frameworks, metrics, and coverage thresholds are chosen in each feature's `/speckit-plan`.
**Rationale:** Automated verification inside the container catches regressions early while keeping the workflow practical and avoiding premature tool lock-in.

## Fixed Environment & Assignment Constraints

- **Environment:** Docker container (`autonomous-rc-car`), `uv` (`pyproject.toml` + `uv.lock`), Python 3.11+.
- **Package Root:** `src/autonomous_rc_car/` — code MUST be organized into descriptive per-component subpackages matching the project roadmap (`core_pipeline/`, `lane_perception/`, `driving_controller/`, `fpv_simulator/`, `training_benchmark/`, `car_bridge/`, `web_app/`, `race_validation/` — full names, no abbreviated folder names), keeping `__init__.py`, `__main__.py`, and `cli.py` at the package root. Internal file layouts within each component subpackage are decided during that feature's `/speckit-plan` phase.
- **Car Connectivity:** Wi-Fi IP-based video stream and control link (exact protocol, ports, and packet format are specified once the course "starting point" is integrated).
- **Deferred Technical Decisions:** Web framework, computer-vision and control algorithms, simulator implementation, calibration/labeling tools, visualization transport, and internal submodule layouts MUST be decided during each feature's `/speckit-plan` phase. Existing files in `docs/` serve as reference material, not locked implementation mandates.

## Development Workflow & Quality Gates

### Full Spec Kit Lifecycle
Every feature MUST follow the complete Spec Kit cycle in order:
1. `/speckit-constitution` — establish or amend project governance when core principles change.
2. `/speckit-specify` — author or update the feature specification (`spec.md`).
3. `/speckit-clarify` — identify and resolve underspecified areas and open questions in `spec.md` before planning.
4. `/speckit-plan` — select tools/libraries and produce technical design, module contracts, and verification plans (`plan.md`).
5. `/speckit-tasks` — generate dependency-ordered, actionable tasks (`tasks.md`).
6. `/speckit-analyze` — run a non-destructive cross-artifact consistency and constitution-alignment audit across `spec.md`, `plan.md`, and `tasks.md` before writing code.
7. `/speckit-implement` — execute `tasks.md` inside the Docker container, writing tests alongside implementation and verifying all checks pass.
8. `/speckit-converge` — assess the implemented codebase against `spec.md`, `plan.md`, and `tasks.md`, appending any unbuilt gaps as new tasks until complete.

### Phase Handoff & Plain-English Summary
Between every phase in the Spec Kit cycle (before moving on to the next phase), the assistant MUST explain to the user in simple, plain English:
1. **What was done** in the phase that just finished.
2. **What the phase's artifact contains and defines** (the key rules, boundaries, and decisions in everyday language).
3. **A short overall summary** of where the feature stands in the 8-step cycle and what happens next.
4. **Post-Clarify Component Breakdown:** Specifically after `/speckit-clarify` (before moving to `/speckit-plan`), the handoff MUST include a simple **Input → Component → Output** diagram and a plain-English explanation of what the component receives, what it does internally, what it returns to downstream components, and why any clarified rules matter.

### Interactive Clarifications
When asking multiple-choice clarification questions (such as during `/speckit-clarify`), the assistant MUST use the interactive Q&A picker box (`ask_question`) rather than plain text alone, placing the recommended option first and clearly marked.

### Assignment Milestone Gates
Milestones MUST be cleared in sequence:
1. **Gate 2a (FPV Video Overlay):** Real-time yellow lane center line and Wheel/Speed controls on provided FPV videos.
2. **Gate 2b (FPV Simulation):** FPV simulation closely matching real video and car behavior, demonstrating the same control solution.
3. **Physical Car Bring-up:** Emergency stop and fail-safe verified before tuning for speed.
4. **Race & Live Demo Readiness:** Reliable pass run (1 full lap in < 1 minute without leaving the lane, fully recorded with original video, overlay video, and CSV) before optimizing for maximum laps in 1 minute.

### Commit Message Style
Suggested and authored commit messages MUST follow Conventional Commits with a structured multi-bullet body:
- **Header:** `<type>(<scope>): <imperative summary>` (types: `feat`, `fix`, `docs`, `refactor`, `test`, `chore`, `build`; `<scope>` uses the Spec Kit feature ID such as `001-video-overlay` for feature work, or an area such as `constitution`, `docker`, or `docs` otherwise; no trailing period).
- **Body:** concise `- ` imperative bullet points (with 2-space hanging indentation on wrapped lines) covering:
  1. Spec Kit artifacts added or updated (`specs/<feature-id>/`), when applicable.
  2. Key modules, files, entry points, and interfaces added or changed.
  3. Main system or user-facing capabilities delivered.
  4. Exact verification summary (passing test count, checks, and smoke checks executed inside the `autonomous-rc-car` Docker container).

Template:
```text
feat(<feature-id>): <concise imperative summary>
- Add complete Spec-Kit documentation under specs/<feature-id>/
- <Key modules, files, entry points, and interfaces added or updated>
- <Main user-facing or system capabilities delivered>
- Verify with <N> passing tests and smoke check inside autonomous-rc-car Docker
```

## Governance

This constitution supersedes ad-hoc development practices. Every `/speckit-plan` and `/speckit-analyze` run MUST verify compliance with all Core Principles and Fixed Constraints; any justified deviation MUST be explicitly documented in the feature `plan.md`.

Amendments require a documented rationale, an update via `/speckit-constitution`, a semantic version bump (`MAJOR` for principle removal or incompatible redefinition, `MINOR` for a new principle or materially expanded guidance, `PATCH` for wording or clarifications), an updated `Last Amended` date, and alignment checks across downstream specs and plans.

**Version**: 1.5.0 | **Ratified**: 2026-12-13 | **Last Amended**: 2026-12-13
