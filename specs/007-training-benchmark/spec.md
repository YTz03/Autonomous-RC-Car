# Feature Specification: Training and Benchmark

**Feature Branch**: `007-training-benchmark`
**Created**: 2026-12-25
**Status**: Built and tried with a short trial. Open: the first long training, and the owner's drives with trained settings.
**Input**: User description: "lets focus on building the training from scratch"

The training finds better numbers for the driving controller by itself. It drives many laps in the simulator, changes the numbers a little each time, and keeps what works better. The benchmark is the exam: it measures any set of numbers the same way, so that two sets can be compared fairly.

It replaces the earlier training, which was removed on 2026-12-24 because it tuned a controller that no longer exists.

## Clarifications

### Session 2026-12-25 (the owner)

- Q: What should the training learn? → A: The numbers of today's controller. The road detector and the way the controller works stay as they are. A neural network that drives is not part of this.
- Q: How long may one full training take? → A: Overnight, up to about 8 hours. It can be stopped and continued.
- Q: Must the simulator be watchable while it trains? → A: No. The training uses a fast mode that shows nothing and runs as fast as the computer allows.
- Q: How do fast and normal drives work together? → A: Fast mode tries many settings, and only its winners are driven again in normal mode. Normal mode has the last word. The training is built with normal drives first; fast mode is added after that.
- Q: What top speed may the training use? → A: It finds the best one, up to 100%. That top speed is part of the trained settings, like every other number, and is used by the simulator and the real car once the settings are accepted. The owner can change it by hand later.
- Q: Clean or fast? → A: Clean first. Speed only decides between settings that are equally clean.
- Q: Which tracks does it practise on? → A: All four. The exam uses new starts on the same tracks.
- Q: Where is it started? → A: In the terminal.
- Q: Fast mode was tried in Plan. It gets lap times right, but not which settings stay on the road. Keep it? → A: Leave it out for now. The training uses normal drives, without video or map and without waiting for the clock. This replaces the two answers about fast mode above.
- Q: Where do long trainings run? → A: In GitHub Codespaces, so that the owner's Mac stays free. The same command also works on the Mac.
- Q: How much may speed count against clean laps? → A: Nothing. Clean laps without leaving the road are the priority, speed comes next: slower but safer is preferred. Settings with fewer clean laps in total are never recommended, however fast they are. (This replaces an earlier answer that counted up to 2 of 80 fewer as equal.)

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Measure how well the car drives (Priority: P1)

As a student, I want one command that drives the car over all tracks from many different starts and gives me a clear result table, so that I know how good the settings are now.

**Why this priority**: Without a fair measurement nobody can say whether training helped. It is also useful without any training.

**Independent Test**: Run the benchmark twice with today's settings and compare the two tables.

**Acceptance Scenarios**:

1. **Given** today's settings, **When** the benchmark runs, **Then** it reports for each track the finished laps, the laps without leaving the road, and the lap times.
2. **Given** the same settings and starts, **When** it runs again, **Then** the result is the same.
3. **Given** two sets of settings, **When** both are measured, **Then** they drive the same tracks from the same starts, and the report says which one is better by the rule of FR-005.

---

### User Story 2 - Train overnight (Priority: P1)

As a student, I want to start the training in the evening and find better settings in the morning, without watching it.

**Why this priority**: This is the training mechanism the assignment asks for.

**Independent Test**: Start from settings that were made worse on purpose, run a short training, and check that it finds better ones.

**Acceptance Scenarios**:

1. **Given** today's settings, **When** a training is started, **Then** it begins with them, tries variations in the simulator, and always remembers the best ones so far.
2. **Given** a running training, **When** I look at it, **Then** I see how far it is, about how long it still takes, and how the best result compares with the start.
3. **Given** a training that was stopped, or a computer that was restarted, **When** I continue it, **Then** it goes on and at most the unfinished round is lost.
4. **Given** I only want to see that it works, **When** I start a short trial, **Then** it goes through all the steps in a few minutes.

---

### User Story 3 - An honest exam, and my decision (Priority: P1)

As a student, I want the trained settings to be tested on starts they have never seen, and to decide myself whether the car uses them.

**Why this priority**: Settings can look good only because they fit the laps they practised on. Such settings fail on race day.

**Independent Test**: Give the exam settings that are good only on the practice starts, and check that they are not recommended.

**Acceptance Scenarios**:

1. **Given** a finished training, **When** the exam runs, **Then** it uses only starts that the training never used, and compares the trained settings with the ones from before.
2. **Given** trained settings that are not better in the exam, or clearly worse on one of the tracks (FR-015), **When** the report is written, **Then** it says so and recommends keeping the old ones.
3. **Given** trained settings that are better, **When** I accept them, **Then** the simulator, web app and real car use them, and I can go back to the old ones in one step.
4. **Given** I accept nothing, **Then** the car drives exactly as before.

---

### User Story 4 - Understand what was learned (Priority: P2)

As a student who has to explain the project in class, I want to see which numbers changed and what that did.

**Independent Test**: Read the report of a short training without looking at the code.

**Acceptance Scenarios**:

1. **Given** a finished training, **When** I open its report, **Then** I see every changed number with its old and new value and one plain sentence about what it does.
2. **Given** the same report, **Then** it shows how the result improved over time, and the exam table of old against new.

---

### User Story 5 - Practise in fast mode (later, not part of this version)

Tried on 2026-12-25 and left out by the owner's decision ([research.md](./research.md), section 3). Everything marked "later" in this file belongs to it.

As a student, I want the training to skip everything that is only there to be looked at, so that one night is enough for many more tries.

**Why this priority**: More tries find better settings. In a drive without video or map, making the camera picture and finding the road in it still take about 20 of 24 ms per step (measured 2026-12-25). The training itself works without fast mode, only slower.

**Independent Test**: Drive the same settings in fast mode and in normal mode, and compare the results and the time.

**Acceptance Scenarios**:

1. **Given** a training, **When** it practises, **Then** no picture, map or video is made, and it does not wait for the clock.
2. **Given** the best settings from fast mode, **When** a round ends, **Then** they are checked in normal drives with camera picture and road detection before they count as the best.
3. **Given** fast mode ranks settings differently from normal drives, **When** this is noticed, **Then** the report says so, and normal drives decide.

### Edge Cases

- Settings that make the car stand still or crawl: they do not finish a lap, so they lose against settings that do.
- Settings that are fast but touch the lines: they lose against slower clean ones.
- A lap that a car of this kind cannot drive (the tight right-hand U-turn on `pink`): the training may improve it by a different line or speed, but the car's turning circle is never changed to make it easier.
- One simulated drive fails with an error: it is reported and counts as not finished; the training goes on.
- The owner changes the top speed after training: the car uses the owner's value, and the other trained numbers stay. The exam result then no longer applies, because it was measured with the trained speed.
- The computer goes to sleep: the training goes on afterwards.
- The simulator, detector or controller is changed between stopping and continuing: the old results no longer count, and the training says so instead of mixing them.
- The web app or the real car is used while a training runs: the training must not change any setting they use.

## Requirements *(mandatory)*

### Functional Requirements

**Measuring**

- **FR-001**: The benchmark and the exam MUST drive with the same road detection, controller and simulator as a normal run, from the camera picture to the command.
- **FR-002**: It MUST measure every track: both boards in both directions, each from several starts. Every start is a slightly different car, camera and run.
- **FR-003**: It MUST report for each track and in total: finished laps, laps without leaving the road, lap times, line exits and the distance from the middle.
- **FR-004**: The same settings, tracks and starts MUST give the same result.
- **FR-005**: Safer comes before faster. Settings are better in this order: more laps without leaving the road, then more finished laps, then shorter lap times. Every clean lap counts: slower settings with one more clean lap are better, and speed MUST never make up for a lap that left the road. Lap times are compared on the starts that both settings finished. A lap counts as finished within 60 s, as in `004-fpv-simulator`.

**Training**

- **FR-006**: The training MUST only change numbers of the driving controller. It MUST NOT change the road detection, the simulator, the simulated car, the real car's calibration, or any safety limit (stopping on a lost road, E-STOP, watchdog).
- **FR-007**: Every number it may change MUST have a lowest and a highest sensible value, and MUST be a setting outside the code that is checked before a run (see `003-driving-controller`, FR-013).
- **FR-008**: It MUST practise on all four tracks and judge settings on all of them together, never on one track alone.
- **FR-009**: It MUST begin with the settings in use, MUST keep using a copy of all settings made at that moment, whatever is changed later, and MUST keep the best ones found so far.
- **FR-010**: It MUST save its progress after every round, and be able to stop and continue.
- **FR-011**: It MUST show its progress and the time still needed.
- **FR-012**: It MUST offer a full training and a short trial, and a limit on the time.
- **FR-022**: It MUST also find the best top speed (`control.max_speed`), up to 100%, whatever value is set now. The trained settings MUST include it, and the owner MUST be able to change it later like any other setting.
- **FR-013**: It MUST leave enough of the computer free that the computer stays usable.

- **FR-019** (later): The training MUST be able to practise in the simulator's fast mode (`004-fpv-simulator`, FR-015).
- **FR-020** (later): Settings found in fast mode MUST be confirmed in normal drives, as in FR-001, before they are kept as the best.
- **FR-021** (later): It MUST compare fast and normal drives of the same settings before a full training, and MUST use normal drives only if the two do not agree well enough on which settings are better.

**Exam and use**

- **FR-014**: The exam MUST use starts that were never used in the training, and every training MUST have exam starts of its own. The starts of the exam MUST be the same for the old and the new settings.
- **FR-015**: It MUST recommend new settings only if they are better by FR-005 in the exam, so never with fewer clean laps in total, and with at most 1 clean lap fewer on any single track. A short trial MUST never recommend settings. The report MUST always show the real counts.
- **FR-016**: Trained settings MUST NOT be used by any run until the owner accepts them. Going back to the settings from before MUST take one step.
- **FR-017**: Every run with trained settings MUST record which settings it used.
- **FR-018**: The report MUST be understandable without the code: what changed, why the new settings are better or not, and the exam table.

### Key Entities

- **Settings**: one full set of numbers for the controller, with a name and where it came from.
- **Start**: a track and a number that fixes the small differences of car, camera and run. Practice starts and exam starts never overlap.
- **Drive result**: what one drive gave: lap finished or not, lap time, exits, distance from the middle.
- **Training**: its rounds, the best settings so far, and what is needed to continue.
- **Report**: old against new settings in the exam, and the recommendation.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Two benchmarks of the same settings give identical tables.
- **SC-002**: The exam covers at least 40 drives: 4 tracks with at least 10 unseen starts each.
- **SC-003**: Starting from settings that were made worse on purpose, a training of 2 hours finds better ones.
- **SC-004**: A full training with its exam ends within 8 hours on the owner's Mac; the short trial within 10 minutes.
- **SC-005**: A training that is stopped and continued loses at most one round of work.
- **SC-006**: After a full training, the exam either shows settings that are recommended by FR-015, or the report clearly recommends keeping the old ones.
- **SC-007**: Without accepting anything, a drive before and after a training gives the same commands.
- **SC-008**: Trained settings have driven the real car on both boards before they are used in a race.
- **SC-009** (later): In fast mode at least 5 times as many drives are done in the same time as in normal drives without video.
- **SC-010** (later): Of pairs of settings that clearly differ in normal drives, fast mode picks the same winner in at least 80%.

## Assumptions

- The starting result to beat is the hand-set controller of 2026-12-25: 18 of 20 laps finished, 16 of them without leaving the road ([002 research, section 15](../002-lane-perception/research.md#15-results)). It is measured again on the exam starts.
- Only a regular car is simulated. Better in the simulator is not proof for the real car (SC-008): in a comparison with one real drive, the simulated car was close enough in 74% of the pieces, below the goal of 80%.
- The exam shows how the car does on our two boards, not on a track it has never seen.
- A page for training in the web app is not part of this. It can be added later.
