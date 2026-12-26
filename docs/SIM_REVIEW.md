# Technical Review of Related Simulators
**Project:** The Amazing Race · **Version:** 2.0 · **Updated:** 2026-12-24 · **Assignment To-Do:** #3 (review) and #4 (choose/construct the optimal simulation)
**Related:** [SDD §5.5](SDD.md#55-sim--simulator-fr-6) · [ALGORITHMS §4](ALGORITHMS.md#4-simulator) · [EDD §5](EDD.md#5-simulator-fidelity-e-5-sim-to-real-validation)

---

## 1. What we need from a simulator
The assignment asks for an FPV car simulation that is **as close as possible to the real video and to the control nature of the mini RC car**, used to demonstrate and develop the control loop.

| # | Criterion | Weight | Why |
|---|---|---|---|
| C1 | **Visual similarity** to the real FPV video (same mat, low camera, wide lens) | 25 % | Perception must transfer to the real car (gate 2b) |
| C2 | **Small-scale car dynamics** (Ackermann steering, latency, dead-band) | 15 % | Control must transfer |
| C3 | **Custom track** from our mat; changeable layouts | 15 % | "The actual track may change" |
| C4 | **KISS**: install effort, hardware needs (no GPU), code size | 20 % | Usable by every student |
| C5 | **Python API** with direct Wheel/Speed control and frame access | 10 % | Same pipeline as real car |
| C6 | **Headless, faster than real time** | 10 % | Automatic tuning (hundreds of races) |
| C7 | Maintenance, license, documentation | 5 % | Long-term reuse |

## 2. Candidates

### 2.1 Donkey Car Simulator (`gym-donkeycar`, Unity)
Open-source simulator made for the DonkeyCar community (small RC cars with a camera). Provides a gym-style Python API, an FPV camera and several built-in tracks (e.g. generated roads, warehouse, mini-Monaco style circuits). Racing community uses it for virtual races.
* **+** Built for small camera-based RC cars; Python API; widely used for behavioral cloning.
* **−** Prebuilt Unity binaries; adding our exact mat requires Unity editing; visual style differs from our mat; GPU recommended for fast rendering; headless speed-up is limited.

### 2.2 CARLA (Unreal Engine)
Open-source urban driving simulator for full-size autonomous vehicles; high-fidelity sensors, Python API.
* **+** Photorealistic, rich sensors, large community.
* **−** Very heavy (large download, strong GPU needed); full-size cars and roads; custom tiny tracks are hard; far from KISS.

### 2.3 AirSim (Microsoft, Unreal)
Drone and car simulator on Unreal Engine. Microsoft archived the original project (successor effort: Project AirSim).
* **+** Realistic rendering, Python API.
* **−** Archived / uncertain maintenance; heavy; full-size focus.

### 2.4 Webots
Open-source robot simulator (Apache 2.0) with vehicle models, cameras, and Python controllers.
* **+** Good physics, Ackermann vehicles, cameras, cross-platform installer.
* **−** Need to model the mat and car in its scene format; GUI-oriented; moderate learning curve.

### 2.5 Gazebo + ROS 2 (incl. F1TENTH / TurtleBot3 AutoRace worlds)
Standard robotics stack; lane-following worlds exist.
* **+** Industry standard, realistic physics, many models.
* **−** ROS learning curve, Linux-centric, heavy for non-CS students; contradicts KISS.

### 2.6 Duckietown `gym-duckietown`
Python/OpenGL simulator for small lane-following robots on mat-like tiles (white edge lines, yellow dashed center), with domain randomization.
* **+** Small-scale lane following, Python, lightweight, designed for sim-to-real research.
* **−** Differential-drive robot (not Ackermann); Duckietown visual style (yellow center line) differs from our mat; custom textures require map/texture editing.

### 2.7 F1TENTH Gym
Lightweight Python simulator for 1/10-scale racing.
* **+** Fast, Ackermann dynamics, racing focus.
* **−** 2D LiDAR-centric, **no camera rendering** → unsuitable for FPV perception.

### 2.8 Udacity Self-Driving Car Simulator (Unity)
Simple simulator with two tracks for behavioral cloning; socket API.
* **+** Easy to run, camera images, steering/throttle API.
* **−** Fixed tracks, full-size look, no custom mat, unmaintained.

### 2.9 AWS DeepRacer (Gazebo on AWS)
1/18-scale camera car with cloud-based simulation for RL.
* **+** Same scale idea, camera-based.
* **−** Cloud/account-bound; RL-specific workflow; not a local, open, modifiable sim.

### 2.10 Custom room-track FPV simulator (ours)
Python + OpenCV + NumPy, in `src/autonomous_rc_car/fpv_simulator/`. It draws our white and pink boards from a top view of each floor, with the walls and furniture of the room as upright textured rectangles, through a model of the car's own lens and mounting. The car takes the **same steering and throttle bytes** as the real one, with steering and speed laws fitted on a recording, and a delay. Noise, motion blur, camera shake and JPEG damage mimic the cheap camera and video link.
* **+** Shows *our* boards and rooms; the real detector and controller drive it unchanged; no GPU and no extra dependency; laps and line exits are counted by a fixed rule; each seed gives a slightly different car.
* **−** A new track needs new photos, a floor map, three traced lines and surfaces, prepared by hand; no tyre physics; furniture is flat; no shadow of the car.

## 3. Comparison (1 = poor, 5 = excellent)

| Simulator | C1 Visual | C2 Dynamics | C3 Custom track | C4 KISS | C5 Python API | C6 Headless speed | C7 Maint. | **Weighted** |
|---|---|---|---|---|---|---|---|---|
| **Custom room-track (ours)** | **5** | 3 | 3 | 4 | **5** | 3 | 4 | **3.95** |
| Webots | 3 | 5 | 3 | 3 | 4 | 3 | 5 | 3.50 |
| F1TENTH Gym | 1 | 4 | 3 | 5 | 5 | 5 | 4 | 3.50* |
| Duckietown gym | 3 | 2 | 3 | 4 | 5 | 4 | 3 | 3.35 |
| Donkey Car Sim | 3 | 4 | 2 | 3 | 5 | 3 | 4 | 3.25 |
| Gazebo + ROS 2 | 3 | 5 | 3 | 1 | 3 | 3 | 5 | 3.00 |
| Udacity Sim | 2 | 3 | 1 | 4 | 3 | 2 | 1 | 2.45 |
| AWS DeepRacer | 2 | 4 | 2 | 2 | 2 | 2 | 2 | 2.30 |
| CARLA | 2 | 3 | 1 | 1 | 4 | 2 | 5 | 2.15 |
| AirSim | 2 | 3 | 1 | 1 | 4 | 2 | 1 | 1.95 |

\* F1TENTH Gym has no camera, so it fails the mandatory FPV requirement despite its score.

Weighted score = Σ weight × score (weights from §1). The scores are our judgement, not measurements.

The first estimate for our simulator was 4.65. Three scores were lowered after building it:
* **C3** 5 → 3: a new track is more than one new photo.
* **C4** 5 → 4: it is about 700 lines of Python plus hand-made track folders.
* **C6** 5 → 3: it runs headless, but not much faster than real time. On 2026-12-24 (owner's Mac, Docker) it drew about 110 pictures/s; with detection and controller (about 16 ms) that is only somewhat above the camera's 25 pictures/s.

**C1** stays 5 as a judgement; the visual similarity is not measured yet.

## 4. Decision
**Primary:** our **own simulator** of the two real boards in their rooms. It is the only option that shows *our actual tracks* from the car's viewpoint and takes the real car's commands, with no GPU. It is built and in use.

**Secondary (optional validation):** running the same controller in the **Donkey Car Simulator** to show it works on different visuals. Not done.

**Fidelity must be shown, not assumed:** experiments E-1…E-5 ([EDD](EDD.md)). So far, replaying the commands of a real drive puts the simulated car within 5 cm after 3 s in 74 % of 70 pieces (median error 3.0 cm); the car was fitted on that same drive. The visual mask IoU is not measured yet.

## 5. Known limitations of the chosen simulator & mitigations
| Limitation | Mitigation |
|---|---|
| Furniture and walls are flat upright pictures | they are mostly background; the detector looks at the floor |
| Simple car model (no tyre physics) | steering and speed laws fitted on a recording; each seed draws a different car from measured ranges |
| Fitted on recordings of one car and one day | compare with a new real drive (not done) |
| Lighting comes from the photos | small brightness changes and noise; check the detector under class lighting |
| Only two boards | four tracks by driving both ways; a new board must be added by hand |
| Autonomous driving only | reverse and manual driving of the simulator are not supported |
