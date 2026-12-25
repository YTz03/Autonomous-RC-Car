# Research & Technical Decisions: `002-lane-perception`

**Date**: 2026-12-13 | **Updated**: 2026-12-25 | **Feature**: [spec.md](./spec.md)

> Sections 9 to 15 describe why and how the detector follows the dashes. They replaced the decisions of sections 1, 4, 6 and 7.

## 1. Fit the whole road at once (replaced)

- Until 2026-12-24 fixed road shapes were scored against all dark marks. Replaced by sections 9 to 11.

## 2. Floor view in camera heights

- **Decision**: Model the camera (focal length, image center, lens distortion, horizon row) and place marks on the floor. The values were fitted on recordings from the car, using a 90 degree corner of known shape.
- **Rationale**: Lengths on the floor do not depend on the distance, so a dash and a solid line can be told apart. `lane_width_m` turns camera heights into meters (it is 2.258 camera heights).
- **Alternatives considered**: A hand-picked perspective trapezoid.

## 3. Dark thin marks

- **Decision**: Black-hat filter, then a threshold (`contrast_threshold`). Light marks on a dark floor use the matching top-hat filter and are tried only when dark paint gives no road. Section 10 sorts the marks.
- **Rationale**: Finds thin lines even when lighting differs across the picture.

## 4. Bends and memory (replaced)

- Continuing the road as arcs, with a memory counted in driven distance, was replaced by section 12.

## 5. Motion from floor texture

- **Decision**: Optical flow on floor corners, converted to floor points, gives sideways, forward and turn motion.
- **Rationale**: The car has no motion sensor.
- **Note**: In simulation (measured 2026-12-24) it reports only about 75-80% of the car's real turning, so the remembered road is also corrected from the lines in view (section 12).

## 6. Other camera tilts (replaced)

- Trying extra floors with other horizons was replaced by one camera model (section 14).

## 7. Board check (replaced)

- The optional board check was replaced by the floor color rule, which is always on (sections 11 and 12).

## 8. Lap counting

- **Decision**: Use the start line (blue band) or a chequered strip when there is one, and the view of the room from the start otherwise. The distance from commanded speed is only used to reject laps that come too early or too late.
- **Rationale**: The real car has only the camera.
- **Alternatives considered**: Counting by distance alone.

## 9. Why today's detector left the board

- **Finding** (two real drives, 2026-12-24): in the bend the outer line makes an almost square corner, while the dashes and the inner line are round. The fixed road of three parallel lines fits nowhere, so the best fit was a wrong place. It ignored dashes in plain view, once took them for an edge line, and still reported 50-74% confidence with paint under less than a quarter of the road.
- **Decision**: stop fitting a fixed road.
- **Alternatives considered**: adding the shape of this board (breaks again on the next track); a neural network (needs many labeled pictures).

## 10. Finding and sorting marks

- **Decision**: filter for thin marks at 640x360. A mark must also reach half the strength of the paint around it. Group the marks, place each on the floor, and measure its length and width. In camera heights: a dash is 0.1 to 1.95 long and under 0.4 wide; a solid line is longer, and long and thin in the picture.
- **Rationale**: real dashes measured 0.4 to 0.6 long on the white boards and up to 1.9 on the pink one. The relative strength keeps far dashes apart that otherwise blur into one line. Without "long and thin", dark blobs on a wall counted as solid lines.
- **Where the limits live**: as named values at the top of the file that uses them, not in the configuration. Nobody should have to tune them for a track.

## 11. Linking dashes

- **Decision**: search for the best row. The way bends evenly from dash to dash, gaps change by less than about 2.4 times, and the floor beside every single link is blank. Later links count less than the first ones, so the dashes right in front of the car decide.
- **Rationale**: checking each link instead of the whole row keeps the good near part when something far away is wrong. Letting near dashes decide stopped the detector from following the start line and long far lines. Together these two raised the hand-marked pictures from 82% to 99%.
- **Starting a road**: it must come from under the car, have a clean floor beside it, and be drawn with one pen: dashes of about the same thickness, on floor of one color. After the board was left, this keeps the car from taking marks on a wall for a road.
- **Color**: compared with the board the car is on, so no color is built in. The picture is darker in its corners, so only the better side of a dash has to match.

## 12. When no dashes are in view

- **Decision**: remember the middle and the solid lines together as one small map. Move it with the car's motion, then shift and turn the whole map until its lines match the picture. Past the last known dash, go on beside the solid line at its known distance, and straight on where nothing is in view.
- **Rationale**: the measured turning is too small (section 5), so motion alone points the wrong way in a U-turn; the lines show the real turning.
- **Rejected**: placing the middle at a fixed distance from the outer line. That line is squarer than the dashes in a corner, so the middle ended up in the wrong place, and the car stopped or left the road in most pink laps.
- **Limits**: 0.9 s with nothing that matches, and 0.8 s once the floor in front no longer looks like the board.

## 13. Road width for the controller

- **Decision**: report twice the distance from the middle to the nearer edge.
- **Before an edge line has been seen**: `lane_width_m` (0.30 m). It is narrower than the boards, so the car stays near the dashes. With no edge line in view, the last known width is kept.
- **Rationale**: the controller assumes equal sides. This keeps the car between the lines without changing it.
- **Alternatives considered**: a width for each side (changes the contract and the controller; possible later if the car should use the wider side).

## 14. One camera model

- **Decision**: one horizon, at 0.51 of the picture height, instead of trying five floors. The settings `adapt_tilt` and `off_board_check` are removed.
- **Rationale**: linking dashes needs no exact widths.
- **Checked**: drawn roads with the horizon at 0.468 to 0.555 are all found. Real pictures moved up or down to the same range are right in 99 of 104 cases.

## 15. Results

Measured 2026-12-25 with the finished detector.

**Hand-marked pictures and clips** (`tests/integration/test_marked_pictures.py`):

| Check | Before | Now |
|---|---|---|
| Middle on the dashes, white boards (52 pictures) | 50% | 100% |
| Middle on the dashes, pink board (27 pictures) | 56% | 100% |
| Clip of the first home drive | jumps, still trusted off the board | passes |
| Clip of the pink bend | jumps | passes |
| Clip of the start line on the class board | passes | passes |
| Clip of the second home drive | passes | passes |

The dark mat with light dashes is not a condition: the middle is right in all of its marked pictures (40% with dark paint only).

**Simulated laps** (at most 45 s), five starting places (1, 2, 3, 7, 42), finished laps / laps finished without leaving the road:

| Track | Before | Now |
|---|---|---|
| white | 3 / 1 | 5 / 5 |
| white_reverse | 4 / 3 | 5 / 4 |
| pink | 1 / 0 | 3 / 2 |
| pink_reverse | 2 / 1 | 5 / 5 |

- On `pink`, the simulated car swings wide in the right-hand U-turn. In the lap from start 42 it left the board there while the detector still reported the road on the correct side; then the detector let go and the car stopped. This is a limit of how tightly the car turns, not of finding the road.
- Every start that finished a lap before still does, and every lap that was clean before is still clean (SC-010).
- The lap from a given start is sensitive: starting to drive a few pictures later changes which pink laps succeed.

**Other checks**: a road in all of the first 675 pictures of `4.mp4` in the trial, and the finished detector reports the same paths; no road on ten speckled floors, with dark or light specks. Time per picture: median 12 ms, 99% under 18 ms, one picture 35 ms.

**Rules broken on purpose** (color, crossing a line, relative strength, time limits, dashed drawing): the tests fail each time.
