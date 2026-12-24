# Algorithms
**Project:** The Amazing Race · **Version:** 2.0 · **Updated:** 2026-12-24 · **Related:** [SDD](SDD.md) · [EDD](EDD.md)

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
| Heading of a road shape | radians, to the **right** of forward (inside the detector) |
| Offset, heading, curvature, turn rate in the result | positive means **left** |
| Wheel | 0 full left, 50 straight, 100 full right |
| Speed | 0 to 100 %, the controller never reverses (CON-6) |

**Units.** The detector measures in **camera heights** (H): the height of the camera above the floor is 1. It reports metres with

$$1\,\text{H} = \frac{\texttt{lane\_width\_m}}{2.258}$$

where 2.258 is the road width of the home mat in H. These "metres" are a consistent scale, not true sizes: with 0.30, a board road (3.0 H) reads as about 0.40 m, although the real boards are 10 cm wide.

---

## 2. Lane Detection

The road is three parallel lines: solid left edge, dashed centre, solid right edge. The lines are dark on a light floor. Instead of finding lines one by one, the detector (`RoadDetector`) places a whole road shape on the floor and scores how well it matches all dark marks (FR-2).

### 2.0 Pipeline overview
```mermaid
flowchart LR
    A["Camera frame"] --> B["Resize to 320x180"]
    A --> O["Motion from<br/>floor texture"]
    B --> C["Dark thin marks"]
    C --> D["Floor grid"]
    O --> E["Move the known road"]
    D --> F["Follow the road<br/>or search for it"]
    E --> F
    F --> G["Centre line, blended<br/>with the last one"]
    G --> H["Result: path, offset,<br/>confidence, pixel lines"]
```

### 2.1 Floor model: lens and horizon
The camera is described by a focal length $f = 168.5$ px, a centre column $c_u = 162$, one lens distortion number $k_1 = -0.12$ and the image row of the horizon $v_h$ (all for a 320×180 picture). A floor point $(x,z)$ in H is first projected without the lens:

$$u_0 = \frac{f x}{z}, \qquad v_0 = \frac{f}{z} + v_h - 90$$

then bent by the lens:

$$g = 1 + k_1\,\frac{u_0^2+v_0^2}{160^2}, \qquad u = c_u + u_0\,g, \qquad v = 90 + v_0\,g$$

The reverse direction (pixel to floor) undoes the lens by repeating $u_0 = u_d/g$, $v_0 = v_d/g$ six times and then uses $z = f/(v_0+90-v_h)$, $x = u_0 z / f$.

Three floors are known:

| Floor | Horizon row | Road width (H) | Corner radius (H) | Bends |
|---|---|---|---|---|
| `MAT` (home mat) | 0.524 × 180 | 2.258 | 1.269 | no |
| `COURSE` (boards) | 0.524 × 180 | 3.0 | 2.5 | yes |
| `COURSE_VIDEO` (course video) | 0.495 × 180 | 3.0 | 2.5 | yes |

### 2.2 Dark thin marks
1. A black-hat filter (elliptic, 13 px) keeps dark details thinner than the filter.
2. Threshold at `contrast_threshold`.
3. Warp to a floor grid: cells of 0.05 H, $x$ from -6 to 6, $z$ from 1.8 to 7.
4. Two maps: a **tight** one for fitting (a mark is widened a little, and cells right on it count slightly more, so the best fit is centred) and a **wide** one for searching.

### 2.3 Road shapes and score
| Shape | Meaning |
|---|---|
| Straight | three parallel lines |
| Left or right corner | a 90 degree corner with straight road before and after |
| Bend | a chain of 3 arcs, each 11 steps of 0.125 H, each with its own curvature |

Each shape gives five curves: the centre line, the two edges, and the two corridors between them. The **coverage** of a curve is the share of its visible points that lie on a mark, reduced when fewer than 14 points are visible. The score is

$$E = \underbrace{(c_{centre}+c_{left}+c_{right})}_{\text{lines present}} - 1.5\,\underbrace{(c_{gap1}+c_{gap2})}_{\text{corridors must be empty}} - 0.5\,\max(0,\ c_{centre}-0.8)$$

The last term says that the centre line is dashed. Random speckles on a floor also fill the corridors, so they score low (FR-2.1, FR-2.7: the lines, not curb colours, are used).

### 2.4 Finding the road
When no road is known:
1. Score a coarse grid of straight and corner poses on the wide map (a sparse matrix makes this fast).
2. Refine the best 4 of each shape on the tight map in three smaller steps.
3. Subtract a doubt value from corners, because a left corner looks like a right corner driven the other way: $0.12 + 0.4\,|\text{heading}| + 0.5$ if it turns opposite to the last corner.
4. Accept only a clear road: two edges with the dashed line between them, score minus doubt at least 1.95.
5. Lock only when the same road is found in **3 pictures in a row**.

After a board road was found once, a single bend may also be searched for, so one edge may be out of view.

While nothing is found, the floors are tried one after another; the first that shows a clear road is kept until the road has been lost for more than 3 s. With `adapt_tilt`, board roads are also tried with the horizon at 0.47 and 0.55 of the picture height, for cameras mounted with another tilt.

### 2.5 Tracking
Each picture, the known road is first moved by the car's own motion (§2.7), then fitted again in a small neighbourhood.

* **Straight:** also looks for a corner anywhere along it. A new corner must beat the straight by 0.12, score at least 2.05, and show road past the corner. Closer than 2.5 H the corner is certain.
* **After a corner:** once the car points along the second leg, that leg is treated as a straight.
* **Bend:** the road is continued as three arcs from where it enters the view. Candidates are penalised for leaving the road known so far, for changing curvature without reason, for missing lines and for jumping sideways. A straight or corner replaces the bend when it scores nearly as well and continues the same road.
* **One edge only:** in a long turn one clearly seen edge can keep the road alive.

A fit is **sure** from a score of 2.05 (2.3 for a bend). Sure fits reset the memory counters.

### 2.6 Memory limits
Without a sure fit the road is remembered and moved with the car:

| Limit | Value |
|---|---|
| Distance driven | 4.5 H, or 7.0 H in a 90 degree corner |
| Time | 4 s |
| Weak fits on a board road | correct the road, and count only 0.3 toward the limits |
| Pictures without a fit before a new search | 5 |

Beyond a limit the road is dropped and the result is invalid (FR-2.5).

### 2.7 Motion from the floor (odometry)
The car has no motion sensor. Corner points are picked on the near floor of the last picture, followed into the new picture by optical flow (and checked backwards), converted to floor points, and fitted with a shift plus rotation (RANSAC). This gives (right, forward, left turn). Impossible values are rejected; then the last speed and turning are slowly reduced (×0.9). Speed and turn rate are smoothed (weight 0.35 for the new value).

In simulation the turn rate is only about 75-80 % of the real turning.

### 2.8 Steadying the output
* The offsets of the painted lines from the ideal shape (up to 0.2 H) are learned and used.
* The new centre line is pulled sideways toward the last shown one. With support $S$ (how many clear mark points), the weight of the new line is $\text{clip}(S/160,\ 0.4,\ 1)$. If the two differ by more than 0.6 H on average, the new line is taken as it is.
* The side of the road where the mat lies (blank paper or speckled floor) is learned and reported as `next_corner`.

### 2.9 Board check (optional)
With `off_board_check`, the floor inside the road near the car is compared with the room. A picture speaks against the board when that floor is darker than the room and grainy, or, on a coloured board, when most of its colour is gone. When 80 % of pictures say so:

* for 1.0 s: confidence is capped at 0.3 (the controller then only crawls);
* for 1.5 s: the road is reported invalid.

It ends when the share over 1 s falls below half.

### 2.10 Confidence and outputs
| State | Confidence |
|---|---|
| Tracking | $\text{clip}(0.70 + 0.25\,(E - 1.1),\ 0.70,\ 0.98)$ |
| Memory | 0.5 |
| Lost | invalid, 0 |

From the centre line: `path_m` (the path), `road_width_m`, `offset_m` and `heading_rad` read at 3.5 H ahead, `curvature` ($\pm 1/R$ in a corner, 0 on straights and bends), speed, turn rate, and pixel lines for the overlay.

### 2.11 Failure modes
| Failure | What happens |
|---|---|
| **Tight U-turns** | All lines can leave the view and the road is lost; the car stops. A full simulated lap on the pink board fails for this reason |
| Odometry reads too little turning or speed | A remembered road slowly drifts; the speed control distrusts very low values |
| Speckled floor (terrazzo) | Scored low because the corridors are not empty |
| Left or right corner confusion | Doubt value and the three-picture rule |
| Camera mounted very differently | Only horizons from about 0.46 to 0.56 of the picture are covered |
| Light lines on a dark floor | Not supported |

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
| Speeds used | crawl 1.2 H/s, corner 2.1 H/s, straight 6.0 H/s |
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

$$J = \overline{12\,\max(0,0.30-m)^2 + 60\,\max(0,-m)^2} + J_{path} + J_{smooth}$$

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

$$\text{ease} = \min\Big(\text{clip}\big(1.25(1-\tfrac{\lvert\kappa\rvert}{\kappa_{max}}),0,1\big),\ \text{clip}\big(\tfrac{\text{margin}}{0.14\,W},0,1\big)\Big)$$

$$v_i = v_{corner} + \text{ease}\,(v_{straight}-v_{corner})$$

$$v_{now} = \min_i\Big(v_i + \frac{d_i}{1.6\,\tau_v}\Big)$$

($W$ road width, $d_i$ distance to step $i$, $\tau_v$ speed lag.) So the car slows down before a tight turn (FR-3.3). In `CAUTION` the speed is at most the crawl speed. The throttle comes from the speed model, pushed up a little (at most +20 %) or eased (at most -60 %) while the speed is still wrong, and is capped at `max_speed`.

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
* **Time:** the run ends at `sim.max_duration_s` (60 s).
* **Results** (`RaceTelemetry`): laps, lap times, exits, frames off the road, mean and largest distance from the centre, driven distance.

### 4.6 Map
`render_topdown()` draws the board from above with the car (red while off the road), its trail and a status line. The web app shows it and saves it as `topdown.mp4`.

### 4.7 Replay comparison
A test (`tests/unit/test_replay.py`) feeds the commands recorded on a real drive to the simulated car in 3 s pieces and compares the end position with the path the real car took. The test fails if fewer than 70 % of the pieces end within 5 cm; the target of 80 % is not reached yet. The car model was fitted on this same drive, so it says nothing about a new one.

---

## 5. Training (Parameter Tuning)

**Planned: to be rebuilt from scratch.** The program currently has no automatic tuning; only the online learning of §3.2 adapts to the car.

---

## 6. Computational Budget
Measured on the development Mac, in Docker, on `data/videos/4.mp4`:

| Stage | Median time |
|---|---|
| Road detector | about 12 ms |
| Controller | about 4 ms |
| Overlay drawing | about 0.3 ms |

The slowest whole picture (detector + controller) took 31 ms. A new picture arrives every 40 ms, so there is room to spare (NFR-1, NFR-2). Video encoding runs in its own thread ([SDD §5.8](SDD.md#58-threading-model)).
