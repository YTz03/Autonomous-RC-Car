# Results & Conclusions
**Project:** The Amazing Race · **Assignment To-Do:** #9 (races), #10 (demo), #11 (conclusions)
**Status:** 📝 Template — fill in as experiments and races are completed. Definitions of all metrics: [EDD](EDD.md).

---

## 1. Summary
| Item | Result |
|---|---|
| Gate 2a (overlay on real video) | ⬜ passed on ___ |
| Gate 2b (simulator) | ⬜ passed on ___ |
| Pass criterion (1 lap < 60 s, no exit) | ⬜ |
| Best race: laps in 60 s | ___ |
| Best lap time | ___ s |
| Success rate (races without exit) | ___ / ___ |

## 2. Car & Camera Characterization (EDD §4)
| Experiment | Result |
|---|---|
| E-1 Steering map, trim | max steer ___°, trim ___ % |
| E-2 Speed map, dead-band | max ___ m/s, dead-band ___ % |
| E-3 Latency (camera / command / processing / total) | ___ / ___ / ___ / ___ ms |
| E-4 Camera (HFOV, height, pitch, reproj. error) | ___°, ___ m, ___°, ___ px |

## 3. Simulator Fidelity (EDD §5)
| Metric | Target | Result |
|---|---|---|
| Mean marking-mask IoU | ≥ 0.6 | |
| Horizon difference | ≤ 5 % | |
| Oscillation amplitude difference | ≤ 25 % | |
| Lap-time difference | ≤ 15 % | |

![Sim vs real](media/sim2real.png)

## 4. B-1 Perception Benchmark (real videos, test split)
| Video | Frames | Detection rate | Mean err (px) | Norm. err (%) | Jitter | FPS |
|---|---|---|---|---|---|---|
| | | | | | | |
| **All** | | | | | | |

## 5. B-2 Closed-loop Simulator Benchmark (10 seeds per track)
| Controller | Track | Laps/60 s (mean ± std) | Best lap (s) | Exits | Mean \|e_y\| (cm) | Smoothness | 0-exit seeds |
|---|---|---|---|---|---|---|---|
| BL-1 | T1 | | | | | | |
| BL-2 | T1 | | | | | | |
| OURS | T1 | | | | | | |
| OURS | T4 (held-out) | | | | | | |

Ablations:
| Variant | Laps/60 s | Exits |
|---|---|---|
| OURS | | |
| − latency compensation | | |
| − speed policy | | |
| − domain randomization | | |

## 6. B-3 Real-car Races
| Run ID | Date | Config | Laps | Exits | Best lap (s) | Notes | Files |
|---|---|---|---|---|---|---|---|
| | | | | | | | `runs/<id>/` (raw, overlay, csv) |

Aggregate: laps ___ ± ___, success rate ___ %.

## 7. Class Demo
| Item | Value |
|---|---|
| Date | |
| Result | laps ___, exits ___ |
| Recordings | external video link, overlay video, CSV |

## 8. Conclusions
*Short description of the framework results (To-Do 11):*
* What worked:
* What did not work / limitations:
* Sim-to-real gap observations:
* Most important parameters for performance:

## 9. Lessons Learned & Future Work
* 
