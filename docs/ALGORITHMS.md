# Algorithms
**Project:** The Amazing Race · **Version:** 1.0 · **Related:** [SDD](SDD.md) · [EDD](EDD.md)

This document explains *how* the System sees the lane, decides the controls, simulates the car and tunes itself. Each section lists the inputs, outputs, steps, math, parameters (names match `config/default.yaml`) and failure modes.

---

## 1. Coordinate Frames & Conventions

```
        Image frame                         Vehicle frame (top view)
  (0,0) ───────► u                               X (forward)
    │                                            ▲
    │      FPV image                             │   target ●
    ▼ v                                          │      ╱
                                          Y ◄────┼─────   (Y = left)
                                               rear axle
```

| Symbol | Meaning |
|---|---|
| $(u, v)$ | pixel coordinates, origin top-left |
| $f_x, f_y, c_x, c_y$ | camera intrinsics; $f_x = \frac{W/2}{\tan(\text{HFOV}/2)}$ if uncalibrated |
| $h$ | camera height above ground (m) |
| $\theta$ | camera pitch, positive = looking down (rad) |
| $d$ | camera position ahead of the rear axle (m) |
| $(X, Y)$ | ground point in vehicle frame (m); X forward, Y left |
| $\delta$ | steering angle, positive = left (rad); $\delta_{max}$ = `max_steer_deg` |
| $L$ | wheelbase (m) |

**Command mapping (everywhere):**

$$\text{wheel} = 50 - 50\cdot\operatorname{clip}\!\left(\frac{g_s\,\delta}{\delta_{max}}, -1, 1\right), \qquad \text{speed}\in[0,100]$$

where $g_s$ is the steering gain (`steer_gain`, default 1). Example: wheel 55 % ⇒ slight right turn.

---

## 2. Lane Detection

### 2.0 Pipeline overview
```mermaid
flowchart LR
    A["Frame BGR"] --> B["Resize + blur"]
    B --> C["HSV color masks<br/>white / red / (yellow)"]
    C --> D["ROI polygon"]
    D --> E["Bird's-eye warp (IPM)"]
    E --> F["Histogram peaks"]
    F --> G["Sliding windows"]
    G --> H["Classify lines<br/>solid / dashed, left / right"]
    H --> I["Polynomial fit<br/>(metric)"]
    I --> J["Center-line fusion"]
    J --> K["Temporal tracking<br/>+ confidence"]
    K --> L["Offset, heading,<br/>curvature, target"]
    K --> M["Back-project to image<br/>(yellow overlay)"]
```

### 2.1 Pre-processing
1. Resize to `proc_size` (default 320×240) with `INTER_AREA` → ~4× fewer pixels than 640×480.
2. Gaussian blur 5×5 to suppress sensor noise and JPEG blocks.
3. Optional undistortion with calibrated `dist` (only if the FPV lens is strongly fisheye; precompute `cv2.initUndistortRectifyMap` once and use `remap`).
4. Convert to HSV.

### 2.2 Marking segmentation
The mat is a **dark blue/grey road** with **white solid edge lines**, a **white dashed center line**, and **red/white curbs** on bends. Markings are found by color:

| Mask | Rule (OpenCV HSV: H∈[0,180), S,V∈[0,255]) |
|---|---|
| White | $S < s_{max}$ **and** $V > v_{min}$ |
| Red | $(H < 10 \lor H > 170)$ **and** $S > s_{min}$ **and** $V > v_{min}$ |
| Yellow (optional) | $18 \le H \le 35$ **and** $S > s_{min}$ |

**Adaptive brightness:** lighting changes between rooms/videos, so $v_{min}$ is set per frame as
$v_{min} = \max(v_{floor},\ P_{97}(V_{ROI}))$ where $P_{97}$ is the 97th percentile of V inside the ROI (markings are the brightest ~3 % of road pixels). Smoothed over time with EMA.

Then: `mask = white | red`, morphological **open** (3×3) to remove speckles, **close** (5×5) to fill gaps.

### 2.3 Region of interest
Pixels above the horizon (room, furniture) are discarded with the polygon `roi_polygon` (normalized coordinates, default: bottom 45 % of the image). This removes most false positives such as white desks and lights.

### 2.4 Inverse Perspective Mapping (bird's-eye view)
Because the track is flat, image ↔ ground is a **homography** $H$.

**Option A – from 4 clicked points** (`tools/calibrate_ipm.py`): click the 4 corners of a straight lane section of known width/length in one frame; `H = cv2.getPerspectiveTransform(src, dst)`.

**Option B – from camera parameters** (used by the simulator, and as a sanity check). For a pixel with normalized coordinates $x = (u-c_x)/f_x$, $y = (v-c_y)/f_y$, the ray hits the ground at

$$X = d + h\,\frac{\cos\theta - y\sin\theta}{\sin\theta + y\cos\theta}, \qquad Y = -\,\frac{h\,x}{\sin\theta + y\cos\theta}$$

valid only below the horizon, i.e. $\sin\theta + y\cos\theta > 0$. The horizon row is $v_h = c_y - f_y\tan\theta$.
Computing $(X, Y)$ for 4 pixels gives $H$ directly.

The BEV image has `bev_size` pixels and scale `px_per_m`: column $= W_b/2 - Y\cdot\text{ppm}$, row $= H_b - (X - X_{min})\cdot\text{ppm}$. Only the binary mask is warped (cheap). Fitting is done in **meters**, so curvature and offsets are physical.

**Blind zone:** the camera cannot see the ground closer than $X_{min} \approx d + h/\tan(\theta + \text{VFOV}/2)$; `x_near_m` must be ≥ $X_{min}$.

### 2.5 Line search — histogram + sliding windows
1. Column histogram of the bottom third of the BEV mask → smooth (box filter) → **peaks** above `min_pix`, separated by ≥ 0.3·`lane_width_m`.
   If a confident previous fit exists, skip the histogram and search ±`margin_px` around the previous polynomials ("search around prior").
2. For each peak: `n_windows` stacked windows of half-width `margin_px` move upward; each window re-centers on the mean x of its pixels if it contains ≥ `min_pix` pixels. Collected pixels form a **line candidate**.
3. Candidate features: pixel count, lateral position at $X_{near}$, **fill ratio** = fraction of windows that contained pixels.

### 2.6 Line classification (role assignment)
| Feature | Solid edge line | Dashed center line | Curb |
|---|---|---|---|
| Fill ratio | > 0.6 | 0.2–0.6, periodic gaps | > 0.6 |
| Color | white | white | red + white |
| Position | outermost | between edges | outside edge on bends |

Role assignment for `lane_mode: road`:
1. Among **solid** candidates, choose the pair $(i, j)$ minimizing $\left|\,|Y_i - Y_j| - W\right| / W$ (with $W$ = `lane_width_m`) → left = larger Y, right = smaller Y. Reject pairs with error > 35 %.
2. If one solid line only: it is the **left** boundary if a dashed line lies to its right (or, if no dashed line, if $Y > 0$), else the **right** boundary.
3. The dashed candidate between them (if any) is kept as an extra center hypothesis.
Red curb pixels are merged into the closest solid line (they run along the outer edge).

For `right_lane` / `left_lane` modes the dashed line becomes one of the two lane boundaries and $W$ is the single-lane width.

### 2.7 Polynomial fitting
Each line is fitted in the vehicle frame with weighted least squares:

$$Y(X) = aX^2 + bX + c$$

(`poly_order: 2`; weights increase for near pixels, which are more accurate). If the fit residual is large, a RANSAC fit (100 iterations, inlier threshold 2 cm) replaces it.

### 2.8 Center-line fusion
Every available piece of evidence proposes a center polynomial; the final center is their **confidence-weighted average** (coefficient-wise):

| Hypothesis (road mode) | Polynomial | Weight |
|---|---|---|
| Both edges | $(p_L + p_R)/2$ | $w_{LR}$ (highest) |
| Left edge only | $p_L - [0, 0, W/2]$ | $w_L$ |
| Right edge only | $p_R + [0, 0, W/2]$ | $w_R$ |
| Dashed center line | $p_D$ | $w_D$ |

(Shifting by $W/2$ in the constant term is a good approximation for small heading angles; for strong curves the offset is applied along the normal by resampling points.)

### 2.9 Temporal tracking & confidence
* **Smoothing:** $p_k = \alpha\,p_{raw} + (1-\alpha)\,p_{k-1}$ with $\alpha$ = `smoothing_alpha`.
* **Outlier gate:** if $|c_{raw} - c_{k-1}| > 0.5W$ or $|b_{raw} - b_{k-1}| > 0.5$ while confidence is low → reject the measurement and hold.
* **Hold:** if nothing is detected, keep $p_{k-1}$ for at most `hold_frames` frames (`valid=true`, confidence decays ×0.7 per frame), then `valid=false`.
* **Confidence** ∈ [0, 1]:

$$C = 0.35\,\min\!\left(1,\frac{n_{pix}}{n_{ref}}\right) + 0.25\,\frac{n_{bound}}{2} + 0.2\,e^{-r/\sigma_r} + 0.2\,\max\!\left(0, 1 - \frac{|W_{meas}-W|}{0.35W}\right)$$

with $n_{pix}$ pixels used, $n_{bound}$ boundaries found, $r$ fit residual (m), $W_{meas}$ measured lane width (if both edges seen; else that term uses 0.5).

### 2.10 Geometric outputs
From the center polynomial $p = [a, b, c]$:

| Output | Formula |
|---|---|
| Lateral offset | $e_y = p(X_{near}) = aX_{near}^2 + bX_{near} + c$ (+ = center is to the left) |
| Heading error | $e_\psi = \arctan(2aX_{near} + b)$ |
| Curvature at X | $\kappa(X) = \dfrac{2a}{\left(1 + (2aX + b)^2\right)^{3/2}}$ |
| Preview curvature | $\kappa_{prev} = \max_{X \in [X_{near}, X_{far}]} \lvert\kappa(X)\rvert$ |
| Look-ahead target | point $(X_t, p(X_t))$ with $\sqrt{X_t^2 + p(X_t)^2} = L_d$ (found by sampling); clamped to the farthest **visible** X |

**Overlay:** sample $X \in [X_{near}, X_{far}]$, compute $Y = p(X)$, map to BEV pixels, apply $H^{-1}$ and scale to the original resolution → polyline drawn in **yellow**.

### 2.11 Failure modes & mitigations
| Failure | Mitigation |
|---|---|
| Glare / reflections on the mat | adaptive $v_{min}$, saturation limit, ROI, pair-width check |
| Sharp curve: one line leaves the image | single-line hypothesis + lane-width prior; curbs help |
| White objects off-track (paper, shoes) | ROI + BEV width gate + outlier rejection |
| Motion blur at high speed | blur-tolerant thresholds, temporal smoothing, speed reduction at low confidence |
| Crossing / start-finish markings (perpendicular stripes) | sliding windows track mostly-vertical lines; horizontal blobs rejected by window shape |
| Different track | no track geometry in perception; only `lane_width_m` and colors may need updating |

---

## 3. Control

### 3.1 Pure Pursuit steering
The car is steered to drive an arc through the look-ahead target $(X_t, Y_t)$ (expressed relative to the rear axle; add $d$ if the target is measured from the camera):

$$\alpha = \operatorname{atan2}(Y_t, X_t), \qquad \delta_{pp} = \arctan\!\left(\frac{2L\sin\alpha}{L_d}\right), \qquad L_d = \sqrt{X_t^2 + Y_t^2}$$

**Adaptive look-ahead:** $L_d = \operatorname{clip}(L_0 + k_v\,\hat v,\ L_{min},\ L_{max})$ (`lookahead.*`). Short look-ahead = tight tracking but oscillation; long look-ahead = smooth but cuts corners. Faster ⇒ look further.

**Optional PD correction** (Stanley-like, `pd.*`, default off):

$$\delta = \delta_{pp} + k_e\,e_y + k_\psi\,e_\psi$$

### 3.2 Latency compensation
The image is $\tau$ seconds old when the command takes effect (`latency_s`, measured in [EDD E-3](EDD.md#e-3-end-to-end-latency)). We predict how the car moves during $\tau$ using the commands already sent (kept in a buffer) and the bicycle model (§4.3):

$$\Delta\psi = \int \frac{\hat v}{L}\tan\delta\,dt, \quad \Delta x = \int \hat v\cos\psi\,dt, \quad \Delta y = \int \hat v\sin\psi\,dt$$

and transform the target into the predicted car frame:

$$\begin{bmatrix}X_t'\\Y_t'\end{bmatrix} = R(-\Delta\psi)\left(\begin{bmatrix}X_t\\Y_t\end{bmatrix} - \begin{bmatrix}\Delta x\\\Delta y\end{bmatrix}\right)$$

$\hat v$ comes from the calibrated speed map (speed % → m/s, [EDD E-2](EDD.md#e-2-speed-map)).

### 3.3 Speed policy
Faster on straights, slower in curves, when steering hard, or when unsure:

$$s_{curve} = s_{max}\left(1 - k_c\,\min\!\left(1, \frac{\kappa_{prev}}{\kappa_{ref}}\right)\right), \qquad s_{steer} = s_{max}\left(1 - k_s\frac{|\delta|}{\delta_{max}}\right)$$

$$s = \min(s_{curve}, s_{steer})\cdot g(C), \qquad g(C) = \operatorname{clip}\!\left(\frac{C - c_{low}}{c_{high} - c_{low}}, 0, 1\right)$$

* If the car is moving, $s \ge s_{min}$ (`min_moving`) so the motor doesn't stall in its dead-band.
* In state DEGRADED: $s \le$ `degraded`; in LOST/IDLE/ESTOP: $s = 0$.
* **Physical alternative** (once the speed map is calibrated): $v_{curve} = \sqrt{a_{lat,max}/\kappa_{prev}}$, converted back to %.
* Using **preview** curvature means the car brakes *before* entering a bend.

### 3.4 Smoothing & limits
* Wheel low-pass: $w_k = \beta\,w_{raw} + (1-\beta)\,w_{k-1}$ (`wheel_lowpass_alpha`).
* Wheel rate limit: $|w_k - w_{k-1}| \le r_w\,\Delta t$ (`wheel_rate_per_s`).
* Speed: acceleration limited ($s_k \le s_{k-1} + a\,\Delta t$, `accel_per_s`); **deceleration is immediate** (safety first).

### 3.5 Safety state machine
See [SDD §5.3.1](SDD.md#531-safety-state-machine-fr-34-fr-72). Transitions use confidence thresholds with hysteresis (`c_low` < `c_high`) to avoid flicker, `lost_timeout_s` to stop, and `recover_frames` to resume.

### 3.6 Control loop pseudocode
```text
on each frame (t):
    lane  ← detector.process(frame)
    state ← safety.step(lane, t)
    if state in {IDLE, LOST, ESTOP}: return Command(50 (or decaying), 0, state)
    v̂     ← speed_map(last_speed)
    L_d   ← clip(L0 + k_v·v̂, Lmin, Lmax)
    tgt   ← lane.target_at(L_d)
    tgt'  ← latency_predict(tgt, cmd_buffer, τ)
    δ     ← purepursuit(tgt', L) + k_e·e_y + k_ψ·e_ψ
    wheel ← rate_limit(lowpass(50 − 50·clip(g_s·δ/δmax, −1, 1)))
    speed ← accel_limit(speed_policy(κ_prev, δ, C, state))
    cmd_buffer.push(wheel, speed, t)
    return Command(wheel, speed, state)
```

---

## 4. Simulator

### 4.1 Track model
* `texture.png`: rectified top-down photo of the mat, scale `px_per_m` (from the measured mat size).
* `mask.png`: drivable area (white).
* `centerline.csv`: closed polyline in meters, ordered in the driving direction; cumulative arc length $s$.
* Built by `tools/make_track.py`: click the 4 mat corners → perspective rectification; mask by thresholding the dark road + manual polygon touch-up; centerline by clicking ~30 points → closed Catmull-Rom spline resampled every 1 cm.

### 4.2 FPV rendering by ground homography
A world ground point $(X_w, Y_w, 0)$ is first transformed into the vehicle frame with the car pose $(x, y, \psi)$:

$$\begin{bmatrix}X\\Y\end{bmatrix} = R(-\psi)\begin{bmatrix}X_w - x\\Y_w - y\end{bmatrix}$$

then into camera coordinates (camera axes: x right, y down, z forward; pitched down by $\theta$):

$$\begin{bmatrix}x_c\\y_c\\z_c\end{bmatrix} = \underbrace{\begin{bmatrix}0 & -1 & 0\\ -\sin\theta & 0 & d\sin\theta + h\cos\theta\\ \cos\theta & 0 & -d\cos\theta + h\sin\theta\end{bmatrix}}_{M}\begin{bmatrix}X\\Y\\1\end{bmatrix}, \qquad \begin{bmatrix}u\\v\\1\end{bmatrix} \sim K\begin{bmatrix}x_c\\y_c\\z_c\end{bmatrix}$$

So the full map texture-pixel → image-pixel is a single 3×3 homography

$$H = K\,M\,T_{veh\leftarrow world}(x, y, \psi)\,S_{world\leftarrow tex}$$

and each frame is rendered with one call: `cv2.warpPerspective(texture, H, (W, H))`.
Rows above the horizon $v_h = c_y - f_y\tan\theta$ (plus a small margin) are replaced by a background photo of the classroom (or a gradient), shifted horizontally with yaw for a sense of rotation.

### 4.3 Vehicle dynamics (kinematic bicycle + actuators)
Commands enter a **latency FIFO** of length $\tau$ (`latency_s`), then pass through first-order actuator lags:

$$\dot\delta = \frac{\delta_{cmd} - \delta}{\tau_\delta}, \qquad \dot v = \frac{v_{cmd} - v}{\tau_v}$$

$$\dot x = v\cos\psi, \qquad \dot y = v\sin\psi, \qquad \dot\psi = \frac{v}{L}\tan\delta$$

* $\delta_{cmd}$ from wheel %: inverse of §1 mapping + steering trim/asymmetry (real servos are rarely symmetric).
* $v_{cmd}$ from speed % via the **speed map** with dead-band: $v_{cmd} = 0$ if speed < dead-band, else interpolated from measured points ([EDD E-2](EDD.md#e-2-speed-map)).
* Noise: $\delta \mathrel{+}= \mathcal N(0, \sigma_\delta^2)$, $v \mathrel{\times}= (1 + \mathcal N(0, \sigma_v^2))$.
* Integration: Euler with 4 sub-steps per frame ($\Delta t = 1/\text{fps}$).
* Optional slip: limit lateral acceleration $v^2|\kappa| \le a_{lat,max}$; beyond it the car under-steers (curvature saturates). This reproduces "sliding out" at too high speed.

### 4.4 Camera & image effects (realism)
Applied after rendering, each optional and randomizable (`effects.*`):

| Effect | Implementation | Real-world cause |
|---|---|---|
| Lens distortion | `cv2.remap` with fisheye/radial model from calibration | wide-angle FPV lens |
| Motion blur | linear kernel ∝ speed and yaw rate | low shutter speed |
| Gaussian noise | $\mathcal N(0, \sigma^2)$ per pixel | sensor noise |
| Brightness / contrast / gamma | random per episode + slow drift | lighting |
| Color cast / white balance | per-channel gains | cheap camera |
| JPEG artefacts | encode/decode at quality q | video compression |
| Vignetting | radial darkening | lens |
| Frame drops / jitter | randomly repeat a frame | Wi-Fi stream |

### 4.5 Referee: lane exit & laps
* **Lane exit:** the 4 wheel contact points (from pose, wheelbase and track width) are mapped to texture pixels; if any lies outside `mask.png` ⇒ exit.
* **Progress:** project the car position onto the centerline polyline → arc length $s$; accumulate signed progress $\Delta s$ (handling wrap-around).
* **Lap:** counted when accumulated progress since the last lap ≥ track length **and** the start line is crossed in the driving direction (prevents shortcuts and backward counting). Lap time recorded.
* **Race mode:** 60 s timer; score = completed laps (+ partial progress fraction as tie-breaker); exits recorded according to `exit_policy`.

---

## 5. Training (Parameter Tuning)

"Training" here means **automatically choosing the parameters** of perception and control. No neural network is required.

### 5.1 Perception tuning (on real videos)
* Parameters: `white.s_max`, `white.v_min` / percentile, `red.*`, ROI, `lane_width_m`.
* Data: hand-labeled frames ([EDD B-1](EDD.md#b-1-perception-benchmark-real-videos)).
* Method: grid search; objective = detection rate − λ·mean center error.

### 5.2 Controller tuning (in simulation)
Parameter vector $\boldsymbol\phi$ = {look-ahead $L_0, k_v$; $k_e, k_\psi$; $s_{max}, k_c, k_s$; smoothing $\beta, r_w$}.

**Objective** over tracks $\mathcal T$ and random seeds $\mathcal R$ (domain randomization):

$$J(\boldsymbol\phi) = \frac{1}{|\mathcal T||\mathcal R|}\sum_{T,r}\Big[\,\text{laps} + \text{progress} - \lambda_{exit}\,\text{exits} - \lambda_{off}\,\frac{\overline{|e_y|}}{W} - \lambda_{j}\,\overline{|\Delta \text{wheel}|}\,\Big]$$

with $\lambda_{exit}$ large (e.g. 10) so that **any exit dominates**.

**Search:**
1. Random search: 200 samples in the ranges of the table below (each = a 60 s headless race on every training track × 3 seeds).
2. Local refinement: coordinate descent (or Optuna TPE / CMA-ES if installed) around the best 5.
3. Robustness selection: evaluate the top 5 on the **held-out track** with 10 seeds; choose the highest **worst-case** score with 0 exits.
4. **Speed ladder:** increase $s_{max}$ in steps of 5 % until an exit occurs in any seed; final $s_{max}$ = last safe value − 10 % margin for the real car.

| Parameter | Range |
|---|---|
| $L_0$ (m) | 0.10 – 0.50 |
| $k_v$ (s) | 0 – 0.6 |
| $k_e$, $k_\psi$ | 0 – 2 |
| $s_{max}$ (%) | 30 – 100 |
| $k_c$, $k_s$ | 0 – 0.9 |
| $\beta$ | 0.3 – 1.0 |

**Domain randomization** (per episode): camera pitch ±3°, height ±10 %, HFOV ±5°, latency 50–200 ms, steering trim ±5 %, speed map ±20 %, brightness ±30 %, blur, noise. A controller that survives this range is likely to survive the real car.

### 5.3 Fine-tuning on the real car
Start with the sim-optimal parameters at 60 % of $s_{max}$; run laps; increase speed in 5 % steps while 3 consecutive laps succeed; adjust `trim` if the car drifts on straights; adjust `latency_s` if it oscillates (see [EDD §6.4](EDD.md#64-stage-3--real-car-fine-tuning)).

### 5.4 Optional extension — learned steering (behavioral cloning)
If time allows: generate data in the simulator with an "expert" (pure pursuit on the **ground-truth** centerline), apply domain randomization, train a small CNN (PilotNet-style, 66×200 input) to predict wheel %, and compare to the classic pipeline in benchmark B-2. The classic pipeline remains the primary method (explainable and robust).

---

## 6. Computational Budget (target, 320×240 processing)
| Stage | Target time |
|---|---|
| Resize + blur + HSV + masks | 2 ms |
| BEV warp (mask only) | 1 ms |
| Sliding windows + fit | 2–4 ms |
| Tracking + geometry + control | < 1 ms |
| Overlay at 640×480 | 1–2 ms |
| **Total** | **≤ 10 ms typical (budget 33 ms)** |
Video encoding runs in a separate thread (SDD §5.7).
