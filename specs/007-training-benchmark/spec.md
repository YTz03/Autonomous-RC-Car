# Feature Specification: Training and Benchmark

**Feature Branch**: `007-training-benchmark`
**Created**: 2026-12-25
**Updated**: 2026-12-26
**Status**: Built. The first long training (8 hours, 2026-12-25) found no settings worth keeping. A scoring that luck cannot decide (User Story 6) was built on 2026-12-26. The 2.5-hour training of 2026-12-27 with the new scoring found faster settings, and the ones two thirds of the way towards the fastest are in use after a separate exam ([RESULTS §9](../../docs/RESULTS.md#9-training)). Open: the owner's drives with trained settings (SC-008).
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
- Q: How much may speed count against clean laps? → A: Nothing. Clean laps without leaving the road are the priority, speed comes next: slower but safer is preferred. Settings with fewer clean laps in total are never recommended, however fast they are. (This replaces an earlier answer that counted up to 2 of 80 fewer as equal.) *Changed on 2026-12-26, see below.*

### Session 2026-12-26 (the owner)

- Q: What should the exam do with settings that are much faster but have slightly fewer clean laps? → A: Allow a tiny loss: up to 2 of 80 clean laps fewer, only if they are at least 3 seconds faster per lap. The report shows the loss clearly, and the owner still decides. In every other case the rule stays: never fewer clean laps.
- Q: How many clean laps may be lost on one single track? → A: 2 instead of 1. The limit of 1 refused many settings that were just as safe ([research.md](./research.md), section 8). The total limit stays.

### Decision 2026-12-26 (the owner)

- The scoring of the training is corrected before the detector fix of `002-lane-perception` goes on.
- Reason: in the 2,208 practice drives, laps without leaving the road stayed at 75 to 81% whatever the corner speed was, while the lap time fell from about 29 to 20 seconds. The training judged each setting on 8 drives and put clean laps first. One lucky or unlucky lap decided, and speed almost never counted.
- Safer before faster stays the rule. What changes is that a difference luck can explain no longer counts as "safer".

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

1. **Given** today's settings, **When** a training is started, **Then** it begins with them, tries variations in the simulator, and always remembers where all drives so far point to.
2. **Given** a running training, **When** I look at it, **Then** I see how far it is, about how long it still takes, and what the drives so far say about lap time and clean laps against the start.
3. **Given** a training that was stopped, or a computer that was restarted, **When** I continue it, **Then** it goes on and at most the unfinished round is lost.
4. **Given** I only want to see that it works, **When** I start a short trial, **Then** it goes through all the steps in a few minutes.

---

### User Story 3 - An honest exam, and my decision (Priority: P1)

As a student, I want the trained settings to be tested on starts they have never seen, and to decide myself whether the car uses them.

**Why this priority**: Settings can look good only because they fit the laps they practised on. Such settings fail on race day.

**Independent Test**: Give the exam settings that are good only on the practice starts, and check that they are not recommended.

**Acceptance Scenarios**:

1. **Given** a finished training, **When** the exam runs, **Then** it uses only starts that the training never used, and compares the trained settings with the ones from before.
2. **Given** trained settings that are not better in the exam, or worse than FR-015 allows, **When** the report is written, **Then** it says so and recommends keeping the old ones.
3. **Given** trained settings that are at least 3 seconds faster per lap with 1 or 2 clean laps fewer of 80, **When** the report is written, **Then** it recommends them and says first how many clean laps they cost. With 3 fewer, or less than 3 seconds faster, it recommends keeping the old ones.
4. **Given** trained settings that are better, **When** I accept them, **Then** the simulator, web app and real car use them, and I can go back to the old ones in one step.
5. **Given** I accept nothing, **Then** the car drives exactly as before.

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

### User Story 6 - Judge settings so that luck does not decide (Priority: P1)

As a student, I want the training to notice when settings are just as clean but clearly faster, so that a night of training gives me something worth keeping.

**Why this priority**: Without it, a longer training only collects more luck.

**Independent Test**: Give the training made-up drive results in which some settings are equally clean and much faster, and others are faster but less clean. It must end near the first and stay away from the second.

**Acceptance Scenarios**:

1. **Given** settings that are as clean as the reference as far as the drives can tell, and clearly faster, **When** a round is judged, **Then** they are preferred.
2. **Given** settings that are faster but clearly less clean, **When** a round is judged, **Then** they are not preferred, however fast they are.
3. **Given** two settings whose clean laps differ by no more than luck explains, **When** they are compared in practice, **Then** they count as equally clean.
4. **Given** settings that looked good in one round, **When** they are candidates for the exam, **Then** they have been driven again on more starts first.
5. **Given** a number whose effect the simulator cannot show, **When** the training ends, **Then** this number keeps its old value and the report says why.

---

### Edge Cases

- All variations of a round are less clean than the reference: one round alone changes little, because all rounds count together. If they still expect a loss for everything faster, the search moves back towards settings without one.
- Many small losses in clean laps, each explained by luck, add up over the rounds: they are noticed, because settings are always compared with the ones the training started from and not only with the last round.
- No candidate passes the confirmation: the settings in use are kept, no exam is driven, and the report says so with the numbers of the confirmation. This is a normal result when speed costs clean laps.
- On a track where most laps fail whatever the numbers are: it still counts, but it cannot hide a clear difference on the other tracks.

- Settings that make the car stand still or crawl: they do not finish a lap, so they lose against settings that do.
- Settings that are fast but touch the lines: they lose against slower clean ones.
- A lap that a car of this kind cannot drive (a U-turn tighter than its turning circle): the training may improve it by a different line or speed, but the car's turning circle is never changed to make it easier.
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
- **FR-005**: Safer comes before faster. Settings are better in this order: more laps without leaving the road, then more finished laps, then shorter lap times. Every clean lap counts: slower settings with one more clean lap are better, and speed MUST never make up for a lap that left the road, with the one exception for the exam in FR-015. Lap times are compared on the starts that both settings finished. A lap counts as finished within 60 s, as in `004-fpv-simulator`.

**Training**

- **FR-006**: The training MUST only change numbers of the driving controller. It MUST NOT change the road detection, the simulator, the simulated car, the real car's calibration, or any safety limit (stopping on a lost road, E-STOP, watchdog).
- **FR-007**: Every number it may change MUST have a lowest and a highest sensible value, and MUST be a setting outside the code that is checked before a run (see `003-driving-controller`, FR-013).
- **FR-008**: It MUST practise on all four tracks and judge settings on all of them together, never on one track alone.
- **FR-009**: It MUST begin with the settings in use, MUST keep using a copy of all settings made at that moment, whatever is changed later, and MUST save after every round the settings that all drives so far point to. It MUST NOT call settings the best because of the few drives of one round.
- **FR-010**: It MUST save its progress after every round, and be able to stop and continue.
- **FR-011**: It MUST show its progress and the time still needed.
- **FR-012**: It MUST offer a full training and a short trial, and a limit on the time.
- **FR-022** (later, when the simulator can show higher speeds; until then FR-026): It MUST also find the best top speed (`control.max_speed`), up to 100%, whatever value is set now. The trained settings MUST include it, and the owner MUST be able to change it later like any other setting.
- **FR-013**: It MUST leave enough of the computer free that the computer stays usable.

- **FR-019** (later): The training MUST be able to practise in the simulator's fast mode (`004-fpv-simulator`, FR-015).
- **FR-020** (later): Settings found in fast mode MUST be confirmed in normal drives, as in FR-001, before they are kept as the best.
- **FR-021** (later): It MUST compare fast and normal drives of the same settings before a full training, and MUST use normal drives only if the two do not agree well enough on which settings are better.

**Judging in practice**

- **FR-023**: In practice, clean laps and lap times MUST be judged from all drives of the training together, not from the few drives of one setting. The training MUST move towards the fastest settings for which all these drives together expect no loss of clean laps against the start. FR-005 stays the rule for the exam and the benchmark.
- **FR-024**: Every round and the confirmation MUST also drive the settings the training started from, on the same starts, so that small losses cannot add up unnoticed.
- **FR-025**: Before settings go to the exam, they MUST be confirmed on more starts than one round uses, and the number of starts MUST be enough to notice a loss of 1 clean lap in 10. The confirmation MUST use the rule of FR-015, so that it sends nothing to the exam that the exam would refuse with the same result. If no candidate passes, the settings in use MUST be kept without an exam.
- **FR-026**: A number whose effect the simulator cannot show MUST keep the value it had, and the report MUST say so. Today this is the top speed above about 35% gas, about which the simulator knows nothing. It replaces FR-022 until the simulator can show higher speeds.

**Exam and use**

- **FR-014**: The exam MUST use starts that were never used in the training, and every training MUST have exam starts of its own. The starts of the exam MUST be the same for the old and the new settings.
- **FR-015**: It MUST recommend new settings only if they are better by FR-005 in the exam, or if they are at least 3 seconds faster per lap (on the starts both finished) and have at most 2 of 80 clean laps and at most 2 of 80 finished laps fewer in total. In both cases they may have at most 2 clean laps fewer on any single track. If clean or finished laps were lost, the report MUST say so in its first sentence, with the numbers. A short trial MUST never recommend settings. The report MUST always show the real counts.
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
- **SC-003**: Starting from settings that were made worse on purpose, a training finds better ones. This is checked with made-up results, because a real one would take 2.5 more hours.
- **SC-004**: A full training with its exam ends within 8 hours on the owner's Mac; the short trial within 10 minutes.
- **SC-005**: A training that is stopped and continued loses at most one round of work.
- **SC-006**: After a full training, the report either recommends settings by FR-015, or clearly recommends keeping the old ones, also when no candidate passed the confirmation and no exam was driven.
- **SC-007**: Without accepting anything, a drive before and after a training gives the same commands.
- **SC-008**: Trained settings have driven the real car on both boards before they are used in a race.
- **SC-011**: With made-up results in which faster settings are equally clean, a training of 5 rounds (about 2.5 hours in GitHub Codespaces) chooses settings at least 3 seconds faster per lap in at least 9 of 10 tries. With results in which every faster setting is less clean, at most 1 of 10 trainings recommends settings that lose more than 3 percentage points of clean laps. (Corrected in Plan: the first version asked for more than any method can tell from so few drives, see [research.md](./research.md), section 8.)
- **SC-012**: Starting from the settings of 2026-12-25, a training of at most 2.5 hours finds settings that are at least 3 seconds faster per lap in the exam and are recommended by FR-015, or the report shows which clean laps the speed cost.
- **SC-009** (later): In fast mode at least 5 times as many drives are done in the same time as in normal drives without video.
- **SC-010** (later): Of pairs of settings that clearly differ in normal drives, fast mode picks the same winner in at least 80%.

## Assumptions

- User Story 6 changes only the training. The detector, the controller and the simulator stay as they are, and the settings must be checked again after the detector fix.
- The settings that drove about 8 seconds faster in a side test on 2026-12-26 had 14 of 20 clean laps against 17. That is too few laps to say whether the speed costs safety.
- The starting result to beat is the hand-set controller of 2026-12-25: 18 of 20 laps finished, 16 of them without leaving the road ([002 research, section 15](../002-lane-perception/research.md#15-results)). It is measured again on the exam starts.
- Only a regular car is simulated. Better in the simulator is not proof for the real car (SC-008): in a comparison with one real drive, the simulated car ended within 5 cm in 74% of the 3 s pieces.
- The exam shows how the car does on our two boards, not on a track it has never seen.
- A page for training in the web app is not part of this. It can be added later.
