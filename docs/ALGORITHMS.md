# Algorithms
**Project:** The Amazing Race · **Version:** 2.0 · **Updated:** 2026-12-26 · **Related:** [SDD](SDD.md) · [EDD](EDD.md)

This document explains how the program sees the road, decides the command and simulates the car. Settings named here are in `config/default.yaml`; other numbers are constants in the code.

---

## 1. Coordinate Frames & Conventions

```
        Image                               Floor (top view)
  (0,0) ───────► u                                z (forward)
    │                                             ▲
    │      camera picture                         │
    ▼ v                                           │
                                          ────────┼────────► x (right)
                                             floor point below the camera
```

| Quantity | Convention |
|---|---|
| Pixels $(u,v)$ | origin top left |
| Floor points $(x,z)$ | $x$ to the right, $z$ forward, origin below the camera |
| Offset, heading, curvature, turn rate in the result | positive means **left** |
| Wheel | 0 full left, 50 straight, 100 full right |
| Speed | 0 to 100 %, the controller never reverses (CON-6) |

**Units.** The detector measures in **camera heights** (H): the height of the camera above the floor is 1. It reports metres with

$$1\,\text{H} = \frac{\texttt{lane\_width\_m}}{2.258}$$

where 2.258 is a fixed reference number (the road width of the first home mat in H). These "metres" are a consistent scale, not true sizes: with 0.30, a board road (3.0 H) reads as about 0.40 m, although the real boards are 10 cm wide.

---

## 2. Lane Detection

The road has a dashed middle line and a solid line on each side. The detector (`RoadDetector`) finds the painted marks, links the dashes into the middle line, and keeps a small map of the road (FR-2). The lines need not run side by side, and no road width, corner size or board colour is built in.

### 2.0 Pipeline overview
```mermaid
flowchart LR
    A["Camera frame"] --> B["Painted marks"]
    A --> O["Motion from<br/>floor texture"]
    B --> D["Dashes and solid lines<br/>on the floor"]
    D --> E["Keep marks on<br/>the board"]
    E --> F["Link the dashes"]
    F --> G["Edge lines"]
    O --> H["Remembered map"]
    G --> H
    H --> I["Result: path, offset,<br/>confidence, pixel lines"]
```

### 2.1 Painted marks
1. The picture is resized to 640×360.
2. A black-hat filter (elliptic, 27 px) keeps dark details thinner than the filter.
3. A pixel is paint if it is above `contrast_threshold` and above half of the strongest paint next to it.
4. Touching pixels form one mark. Very small specks and the rows just under the horizon are ignored.

While no road is known, dark paint is tried first and then light paint on a dark floor (top-hat filter).

### 2.2 Floor view: lens and horizon
The camera is described by a focal length $f = 168.5$ px, a centre column $c_u = 162$, one lens distortion number $k_1 = -0.12$ and the image row of the horizon $v_h$ (all for a 320×180 picture). A floor point $(x,z)$ in H is first projected without the lens:

$$u_0 = \frac{f x}{z}, \qquad v_0 = \frac{f}{z} + v_h - 90$$

then bent by the lens:

$$g = 1 + k_1\,\frac{u_0^2+v_0^2}{160^2}, \qquad u = c_u + u_0\,g, \qquad v = 90 + v_0\,g$$

The reverse direction (pixel to floor) undoes the lens by repeating $u_0 = u_d/g$, $v_0 = v_d/g$ six times and then uses $z = f/(v_0+90-v_h)$, $x = u_0 z / f$.

There is one camera model, with the horizon at 0.51 of the picture height. Drawn roads are found with the horizon from 0.468 to 0.555.

Each mark is placed on the floor and measured there:

| Mark | Size (H) |
|---|---|
| Dash | 0.10 to 1.95 long, under 0.4 wide, longer than wide (unless the picture cuts it off) |
| Solid line | longer than a dash (or a shorter, wide bend), and long and thin in the picture |

### 2.3 Board colour rule
A dash counts only if the floor on both of its sides has the same colour. Once the board's colour is known (learned from the dashes), one side must also look like it. This refuses the edge of the board and floor seams. The detector also checks whether the floor just in front of the car is still the board.

### 2.4 Linking the dashes
A search links dashes, from near to far, into the best row. In a row:

* each dash points at the next one,
* the gaps change gradually and the bend is gentle,
* the floor beside each link is blank,
* no solid line is crossed.

The first links count more than later ones, and dashes on the known middle are preferred.

A **new** road is stricter: it comes from near the car, needs 3 dashes (2 if a strong pair was seen for several pictures), few loose dashes beside it, and, with fewer than 4 dashes, a solid line beside it. A road found again must have a similar floor colour and dash spacing. A row away from the known road takes its place only after several pictures.

### 2.5 Edge lines
On each side, the nearest solid line beside the middle is the edge. Its distance is learned while dashes are in view. Without dashes, an edge line is followed from picture to picture, or recognised by that distance.

### 2.6 Remembered map
The map holds the middle line and points of the solid lines, and is moved with the car's motion (§2.7).

* With dashes in view, the middle is drawn through them.
* Without enough dashes, the whole map is shifted and turned until its lines match the solid lines and single dashes in view.
* Past the last known dash, the middle goes on beside a solid line at its known distance. With no line in view it goes on a short way.

| The road is dropped after | Time |
|---|---|
| nothing in view matches it | 0.9 s |
| the floor in front no longer looks like the board | 0.8 s |
| no linked dashes (held by solid lines or single dashes only) | 8 s |

### 2.7 Motion from the floor (odometry)
The car has no motion sensor. Corner points are picked on the near floor of the last picture, followed into the new picture by optical flow (and checked backwards), converted to floor points, and fitted with a shift plus rotation (RANSAC). This gives (right, forward, left turn). Impossible values are rejected; then the last speed and turning are slowly reduced (×0.9). Speed and turn rate are smoothed (weight 0.35 for the new value).

In simulation the turn rate is only about 75-80 % of the real turning.

### 2.8 Result
A new road is reported only after 3 pictures.

| State | Meaning | Confidence |
|---|---|---|
| `TRACKING` | dashes linked in this picture | 0.70 with 2 dashes, +0.07 per further dash, at most 0.98 |
| `EDGES` | held by solid lines or single dashes | 0.70, falling to 0.65 |
| `MEMORY` | nothing in view holds it | 0.5 |
| `LOST` | no road | invalid, 0 |

* `path_m`: the smoothed middle line.
* `offset_m`, `heading_rad`, `curvature`: read 3.5 H ahead. `curvature` is filled in every bend.
* `next_corner`: -1 or 1 when the path ahead clearly bends left or right, else 0.
* `road_width_m`: twice the distance to the nearer edge line; `lane_width_m` until one was seen.
* Also speed, turn rate and pixel lines for the overlay.

The overlay draws the middle in yellow (dashed in `EDGES` and `MEMORY`) and the edge lines in red only when they are in view.

### 2.9 Failure modes
| Failure | What happens |
|---|---|
| Odometry reads too little turning or speed | A remembered road drifts until lines in view correct it; the speed control distrusts very low values |
| Speckled floor | No road on ten drawn speckled floors |
| No dashes from the start | No road is found |
| Camera mounted very differently | Only horizons from 0.468 to 0.555 of the picture are checked |

Results: [002 research §15](../specs/002-lane-perception/research.md#15-results) and [RESULTS](RESULTS.md).

---

## 2A. Lap Counting (real car)

`LapCounter` uses the picture only. It runs for real-car runs in the web app.

* **Start view:** the upper part of the first 3 pictures (the room) is the reference. Blocks of it are matched in each new picture; the mean of the best 60 % is the match value.
* **Start line:** a blue band across the lower part of the picture, seen in at least 3 pictures with enough white road.
* **Chequered strip:** at least 3 rows with 4 or more white squares whose edges line up.
* **Arming:** nothing counts until the start view was seen (match ≥ 0.6) and then lost (< 0.5) for 90 pictures.
* **Counting:** a line or strip wins over a view match within 60 pictures of it. After the first lap, the next must come after 75 to 125 % of the last lap's distance, where distance is the sum of commanded speed × time.

Known limit: a lap crossed in the last moments of a run can be missing from the app's count, because the counter settles a crossing only afterwards.

---

## 3. Control

The controller (`DrivingController`) takes the path ahead and returns `wheel` and `speed` (FR-3).

```mermaid
flowchart LR
    P["Road path,<br/>speed, turn rate"] --> L["Learn the car"]
    L --> D["Predict over<br/>the delay"]
    D --> C["Compare steering<br/>plans"]
    C --> S["Safe speed and<br/>throttle"]
    S --> R["Rate limits"]
    R --> O["wheel, speed"]
```

### 3.1 Car model
The model (`real_car`) describes a sound 2.5 cm car, measured on recordings. Its sizes are in H, with $1\,\text{H} = 0.30/2.258$ path metres.

| Item | Value |
|---|---|
| Curvature | (straight byte − steering byte) × 0.0026 per H, where the straight byte is `steer_center` + `steer_trim` |
| Rear axle behind camera, wheelbase | 0.95 H |
| Half width | 0.435 H |
| Delay, steering lag, speed lag | 0.20 s, 0.18 s, 0.22 s |
| Speed | $v = 33.7\,\text{H/s}\cdot(\text{throttle}/100)^{1.34}\cdot\big(1-0.56\min(1, \lvert\kappa\rvert/\kappa_s)\big)$, $\kappa_s = 0.135$ per H |
| Speeds used | crawl 1.2 H/s, corner 2.89 H/s, straight 6.46 H/s |
| Smallest throttle that moves | 7 % |

### 3.2 What it learns about this car
Every run starts from the sound car. `TurnLearner` compares the measured curvature (turn rate / speed) with the curvature asked for:

* a side that turns less than 75 % of what was asked (asked steadily for 0.3 s) gets a **stop**: its tightest turn. The stop moves out again when the car turns more;
* a small steady turn with the wheel straight is learned as **drift**, at most 12 % of full steering.

Limits of learning: it needs speed above 0.10 path m/s; values below 25 % of the asked curvature are treated as measuring errors (plain paper shows no motion); nothing is kept between runs; because drift is limited, `steer_trim` should be about right.

`SpeedControl` learns how fast this car really is: a factor real/model that starts above 1, rises quickly, falls slowly, and ignores measurements below half of the expected speed.

### 3.3 Prediction over the delay
A command acts only after the delay. Starting at the rear axle, the car is moved forward 0.2 s in 10 ms steps using the commands already sent. Each step, with steering lag $\tau$:

$$\kappa \mathrel{+}= (\kappa_{cmd}-\kappa)\frac{\Delta t}{\tau+\Delta t}, \qquad h \mathrel{+}= \kappa v\,\Delta t, \qquad x \mathrel{-}= \sin h\; v\,\Delta t, \qquad z \mathrel{+}= \cos h\; v\,\Delta t$$

($h$ positive to the left.) Planning starts from this pose (FR-3.7).

### 3.4 Comparing steering plans
A plan is 20 steps of 0.5 H (about 1.3 path metres), split into pieces of 1, 2, 4, 6 and 7 steps, each with its own steering between -1 (full right) and 1 (full left). Per picture:

1. a fixed fan of 1125 plans (the first two pieces are equal) plus the best plan of the last picture;
2. two rounds of 160 random variations around the 8 best (spread 0.30, then 0.12, fixed seed).

That is about **1450 plans per picture**. A map of the floor gives, for each spot, the distance from the road centre and the distance along the road, so each plan is scored quickly. The **margin** of a step is half the road width minus the distance of the outermost wheel from the centre; below 0 a wheel is over a line.

### 3.5 Cost
With $m$ = margin / road width per step, the cost of a plan is

$$J = \overline{\text{line\_weight}\,\max(0,\text{line\_distance}-m)^2 + 60\,\max(0,-m)^2} + J_{path} + J_{smooth}$$

`line_weight` (7.658) and `line_distance` (0.23) are settings in `control:`; the 60 is fixed in the code.

| Term | Weight | Penalises |
|---|---|---|
| Skipping | 0.5 × share of steps | jumping to a later part of the road |
| Wrong way | 300 × share of steps | driving backwards along the road |
| Prepare | 0.10 | not being on the outer side before the next corner |
| Steering | 0.010 | large steering |
| Change | 0.012 | changes between pieces |
| Jerk | 0.010 | first piece far from the current turn |

The first two plus Prepare form $J_{path}$, the last three $J_{smooth}$. Turning in early and running out wide are not written as rules: they win because they keep the wheels further from the lines.

The wheel command aims at the mean curvature of the first steps of the best plan (as far as the car travels while the wheels turn).

### 3.6 Speed planning
For each step of the chosen plan:

$$\text{ease} = \min\Big(\text{clip}\big(\text{corner\_ease}\,(1-\tfrac{\lvert\kappa\rvert}{\kappa_{max}}),0,1\big),\ \text{clip}\big(\tfrac{\text{margin}}{\text{full\_speed\_room}\,W},0,1\big)\Big)$$

$$v_i = v_{corner} + \text{ease}\,(v_{straight}-v_{corner})$$

$$v_{now} = \min_i\Big(v_i + \frac{d_i}{\text{brake\_distance}\,\tau_v}\Big)$$

($W$ road width, $d_i$ distance to step $i$, $\tau_v$ speed lag.) The settings are `corner_ease` (1.817), `full_speed_room` (0.103) and `brake_distance` (1.247). The speeds are `corner_speed` (2.89) and `straight_speed` (6.461), in camera heights per second. All of them are in `control:`, and the training can change them (§5). So the car slows down before a tight turn (FR-3.3). In `CAUTION` the speed is at most the crawl speed. The throttle comes from the speed model, pushed up a little (at most +20 %) or eased (at most -60 %) while the speed is still wrong, and is capped at `max_speed`.

### 3.7 Rate limits
Per second: wheel at most `max_steer_rate_per_s` (220), speed up at most `max_accel_rate_per_s` (120), down at most `max_decel_rate_per_s` (250) (FR-3.5). The fail-safe stop is not limited.

### 3.8 Fail-safe
`FAILSAFE_STOP` (wheel 50, speed 0) when the road is invalid, the path has fewer than 4 points, a number is not finite, or confidence is below `min_confidence` (0.30). Below `caution_confidence` (0.65) the state is `CAUTION`, else `DRIVING`. There is no separate waiting time in the controller: the detector's memory (§2.6) decides when the road is lost. Watchdog and E-STOP are in the [SDD §9](SDD.md#9-error-handling-and-fail-safe).

### 3.9 Control loop pseudocode
```text
for each picture:
    if road unusable: return (50, 0, FAILSAFE_STOP)
    speed      ← measured speed checked against the model
    car        ← learn(asked curvature, turn rate, speed)
    pose, κ    ← predict(car, commands sent, delay)
    plan       ← best of about 1450 steering plans from pose
    wheel      ← rate_limit(wheel for the start of the plan)
    throttle   ← rate_limit(min(max_speed, throttle(safe_speed(plan))))
    remember the command
```

---

## 4. Simulator

`RoomTrackSimulator` shows the real boards in their room and drives a car model. Lengths are in cm and reported in path metres (a 10 cm road reads as `sim.lane_width_m` × 3.0/2.258). Camera and car were fitted on recordings of 2026-12-23 (FR-6).

### 4.1 Track model
A folder per board (`white`, `pink`) holds `scene.json` (floor picture, its size in cm, walls and furniture, brightness model, start mark), the photos, and `centre.csv`, `inner.csv`, `outer.csv` (the road lines). The `_reverse` tracks use the same data and drive the other way.

<a id="42-fpv-rendering-by-ground-homography"></a>

### 4.2 Camera picture from the floor and room photos
Every pixel is a line of sight from the camera:

* **Lens:** the radius from the image centre $r$ (without lens) appears as $r_d = r\,(1+k_1\rho^2+k_2\rho^4)$ with $\rho = r f/160$; the inverse is looked up in a table, and past the fitted range the curve is kept rising.
* **Camera:** $f = 159.1$ px (for 320×180), centre (162, 90), $k_1 = -0.139$, $k_2 = 0.0022$, pitch -0.8°, roll -1.8°, height 3.68 cm.
* **Walls and furniture:** upright rectangles with their own photos; each pixel takes the nearest one its ray hits.
* **Floor:** where the ray reaches the floor first, the point is $t = h/\text{down}$ along the ray, and the colour is read from the top-view floor photo (smaller copies are used far away).
* Then a brightness and colour correction over the picture and a sharpening step like the camera's.

### 4.3 Car model from the command bytes
The command is turned into the **same bytes** as for the real car (trim set to 0):

$$\kappa = L\,\tanh\!\left(\frac{(b_{straight}-b)\,k}{L}\right)$$

$$v = 16.4\,\Big(\frac{g}{20}\Big)^{2}\Big(1-0.76\min\big(1,\tfrac{\lvert\kappa\rvert}{0.08}\big)\Big)F \quad \text{cm/s}$$

where $b$ is the steering byte, $g$ the throttle percent read from the throttle byte (capped at 35, no motion below 7), $k$ and $L$ the gain and limit of that side, and $F$ a speed factor of the run.

| Value | Best estimate (range) |
|---|---|
| Straight byte | 130 (129–132) |
| Left: $k$, $L$ (1/cm) | 0.00127 (0.00105–0.00135), 0.108 (0.098–0.125) |
| Right: $k$, $L$ | 0.0010 (0.0009–0.0011), 0.108 (0.095–0.125) |
| Speed lag, steering lag | 0.55 s, 0.03 s |
| Delay from command to movement | 0.15 ± 0.05 s |

The rear axle moves as a bicycle model in 8 small steps per picture. Solid objects stop the car. Manual reverse commands drive backwards.

### 4.4 Realism
With `sim.realism`, each seed gives a slightly different car (values drawn from the ranges above, speed factor), start pose and camera tilt (up to ±`camera_tilt_spread_deg`). Pictures get motion blur (shutter 0.02 s), brightness variation, sensor noise, JPEG artefacts and camera shake that grows with speed; the picture interval jitters around 1/24.8 s. A fixed `seed` repeats a run. In a watched run the next picture is drawn ahead, and pictures that are already too late are passed over, like a real camera.

### 4.5 Referee: lane exit & laps
* **Exit:** a whole wheel is past a solid line (0.5 cm wide). The exit ends once every wheel is again 0.8 cm short of that.
* **Progress:** the distance along the centre line, counted in the driving direction from the start mark.
* **Lap:** progress reaches another full length. A **successful** lap takes under 60 s with no exit.
* **Time:** in the terminal a run ends at `sim.max_duration_s` (60 s) or at `--max-duration`; in the web app only at the limit entered there.
* **Results** (`RaceTelemetry`): laps, lap times, exits, frames off the road, mean and largest distance from the centre, driven distance.

### 4.6 Map
`render_topdown()` draws the board from above with the car (red while off the road), its trail and a status line. The web app shows it and saves it as `topdown.mp4`.

### 4.7 Replay comparison
A test (`tests/unit/test_replay.py`) feeds the commands recorded on a real drive to the simulated car in 3 s pieces and compares the end position with the path the real car took. Measured: 74 % of the pieces end within 5 cm. The test fails below 70 %, as an alarm that a change made the simulated car less like the real one. The car model was fitted on this same drive, so it says nothing about a new one.

---

## 5. Training (Parameter Tuning)

**Status: built.** A short trial ran in 6.5 minutes on the owner's Mac, and the first long training (8 hours, 2026-12-25) recommended keeping the old settings. The scoring was changed on 2026-12-26. A 2.5-hour training with it on 2026-12-27 found faster settings; the ones two thirds of the way towards the fastest are in use, after a separate exam ([RESULTS §9](RESULTS.md#9-training)). The search changes 7 numbers in `control:`: `straight_speed`, `corner_speed`, `line_distance`, `line_weight`, `full_speed_room`, `corner_ease` and `brake_distance`. `max_speed` keeps its value (FR-026). The road detector, the car model and the online learning of §3.2 are not changed.

How the search works, in plain words:

1. **Start.** It begins with the settings in use. Every number stays inside its lowest and highest sensible value.
2. **Round.** One setting is the current middle, one is the settings in use, and 14 are random variations around the middle: 16 in all. Each one drives 4 starts, one on each track. Every round uses new starts, and all 16 settings of a round drive the same ones. A drive ends after one lap, after 2 line exits, when the car makes almost no progress for 6 s, or after 60 s.
3. **Learning.** After every round, two straight-line fits over all drives so far say how each number changes the lap time and the share of clean laps. Older rounds count less (0.85 times per round back in time). Each round's mean is taken off first, so a hard round does not count against its settings. The fits pull a little towards "no effect". A drive without a finished lap counts as the mean of its round, so it says nothing about speed.
4. **New middle.** 1,500 random settings near the middle are put into the fits. The goal is the fastest one that the fit expects to be as clean as the settings in use. The middle moves half way to it. If all of them expect a loss, the one with the smallest loss is the goal. The spread of the variations starts at 0.22, shrinks by 7 % per round, and never goes below 0.10, so it keeps looking. Numbers are varied as ratios, so a 10 % change is the same at both ends of a range.
5. **Save.** After every round the progress is written to disk. A stop, or a restart of the computer, loses at most the round in progress, and `train --continue` goes on.
6. **Confirmation.** At the end, the settings in use and 3 steps from them towards the last middle (1/3, 2/3 and all of the way) drive the same 80 new starts, 20 on each track: 320 drives. Each step is judged against the settings in use by the rule of step 7. The fastest one that is allowed goes to the exam. A single lucky variation is never used directly, because luck is large. If none is allowed, the settings in use are kept and no exam is driven.
7. **Exam.** The exam uses 20 starts per track that no training has used before, so 80 starts. The old settings (in use before the training) and the new ones drive the same starts, 160 drives in all. The new settings are recommended if they are better by the rule (more clean laps; or as many clean laps and more finished laps; or as many of both and faster), or if they are at least 3 s faster per lap with at most 2 clean and at most 2 finished laps fewer in total. In both cases they may have at most 2 clean laps fewer on any one track. Settings that lose more are never recommended.
8. **Report.** `report.md` lists the exam table with the real counts, the lost laps in its first sentence, every number with its old and new value, and the recommendation. If no exam was driven, it says so and recommends keeping the old settings. The owner decides with `accept` or `undo`.

A short trial (`train --trial`) runs the same steps with fewer drives: 2 rounds of 4 variations with 4 starts, then an exam of 4 starts. It has no confirmation, and it never recommends settings.

The budget is set with `--hours` (8 by default). It includes the confirmation (320 drives) and the exam (160 drives). A new round starts only if it and those two still fit. At about 11 s per drive in Codespaces, 2.5 hours give about 5 rounds and 8 hours about 33; the training of 2026-12-27 managed 9 rounds (896 drives) in 2.26 hours. The first long training (8 hours, the old version with 12 variations of 8 starts) ran 23 rounds and 2,488 drives in 7.8 hours.

Limits of the search:
* The simulator knows speeds only up to about 35 % throttle. Above that it drives as at 35 %, so `max_speed` is not varied and keeps its value. The top speed must be checked on the real car.
* A small test in the plan phase (throwaway scripts, not the training code) started from slower settings and raised the speed again. It did not show more clean laps, so whether the search also finds more clean laps is not shown yet ([007 research §5](../specs/007-training-benchmark/research.md#5-how-to-search)).

---

## 6. Computational Budget
Measured on the development Mac, in Docker, on `tests/data/videos/4.mp4`:

| Stage | Median time |
|---|---|
| Road detector | median 12 ms (99 % under 18 ms, one picture 35 ms) |
| Controller | about 4 ms |
| Overlay drawing | about 0.3 ms |

A new picture arrives every 40 ms, so there is room to spare (NFR-1, NFR-2). Video encoding runs in its own thread ([SDD §5.8](SDD.md#58-threading-model)).
