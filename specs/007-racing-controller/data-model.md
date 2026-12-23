# Data Model: Racing Controller

- **LanePerceptionResult** (extended): `road_width_m` (solid line to solid line, in the metres of `path_m`), `turn_rate_rad_s` (positive to the left). Both optional.
- **VehicleModel** (frozen): steering curve (Wheel % to curvature), sizes, delays, speed curve, speed limits. Learned fields: `left_stop`, `right_stop` (tightest turns), `drift` (curvature with straight wheels). Built by `real_car(CarConfig)` or `simulated_car(SimConfig)`.
- **Plan**: `curvature` and `margin` per step of `step_m`, `corner` (side of the next corner: -1 left, 1 right, 0 none). `margin` is the distance of the outermost wheel to its line; below 0 is over it.
- Curvature is positive to the left. Wheel % is 0 full left, 50 straight, 100 full right.
