# Results

Generated from `evaluation/results/` by `procval report`. Interpretation: [EVALUATION.md](EVALUATION.md).

## Third evaluation: limits

New seeds, scored once with commit e6019e7: 28 of 28 limits met. The first 24 are those of the second evaluation. Simulation.

| Limit | Result | Required |  |
|---|---|---|---|
| Held-out scenarios passed | 28 | at least 28 | met |
| Critical held-out scenarios passed | 11 | at least 11 | met |
| Invalid state transitions | 0 | at most 0 | met |
| Interlock violations | 0 | at most 0 | met |
| Scans with an output outside RUNNING | 0 | at most 0 | met |
| Detection recall, combined | 0.99554 | at least 0.9 | met |
| Detection precision, combined | 1 | at least 0.8 | met |
| Recall gain over the threshold baseline | 0.53423 | at least 0.1 | met |
| False alarms per hour, combined | 0 | at most 0.5 | met |
| Settling time tank 1, 95 %, s | 68.54 | at most 90 | met |
| Settling time tank 2, 95 %, s | 42.705 | at most 60 | met |
| Overshoot, 95 %, % of the step | 0.46274 | at most 3 | met |
| Steady error, 95 %, m | 0.00047 | at most 0.002 | met |
| Deviation after the demand step, 95 %, m | 0.00413 | at most 0.008 | met |
| Share of runs with less IAE than PI | 1 | at least 0.9 | met |
| Fouled valve that becomes free: deviation, 95 %, m | 0.01351 | at most 0.03 | met |
| False alarms per hour, baseline | 0 | at most 0.5 | met |
| Detection precision, baseline | 1 | at least 0.8 | met |
| Mismatch of 10 to 15 %: recall | 1 | at least 0.85 | met |
| Mismatch of 10 to 15 %: false alarms per hour | 0.09009 | at most 1 | met |
| Other plant equations: lowest recall | 1 | at least 0.8 | met |
| Other plant equations: most false alarms per hour | 0.04505 | at most 1 | met |
| Two faults at once: one is reported | 0.99167 | at least 0.95 | met |
| One failed level switch: valve not closed at the limit | 0 | at most 0 | met |
| Worn pump: true cause named | 1 | at least 0.8 | met |
| Pressure transmitter: true cause named | 1 | at least 0.9 | met |
| All faults: wrong cause named | 0.00897 | at most 0.1 | met |
| One failed level channel: needed trips that did not come | 0 | at most 0 | met |

## Third evaluation: is the cause named correctly?

The same 672 faults for both versions of the detector. *Right:* the true cause is among the named ones. Listed are the fault types with a wrong cause, and all together.

| Fault | Found | Right, before | Right, now | Wrong, before | Wrong, now |
|---|---|---|---|---|---|
| bias, FT101 | 24 | 20 | 20 | 4 | 4 |
| drift, LT101 | 24 | 23 | 23 | 1 | 1 |
| scale, FT102 | 24 | 23 | 23 | 1 | 1 |
| pump degradation | 24 | 16 | 24 | 8 | 0 |
| **all 28 types** | 669 | 655 | 663 | 14 | 6 |
| only the true cause named | 669 | 359 | 348 |  |  |

## Third evaluation: fault types that were never used before

Ten types, 8 runs each, no limit. The detector was not changed for them.

| Fault | Found | Cause among the named ones | Wrong cause |
|---|---|---|---|
| bias, PT101 | 8 of 8 | 8 | 0 |
| bias, ST101 | 8 of 8 | 7 | 1 |
| bias, ZT101 | 8 of 8 | 1 | 7 |
| scale, FT101 | 8 of 8 | 7 | 1 |
| scale, FT103 | 8 of 8 | 8 | 0 |
| scale, LT102 | 8 of 8 | 8 | 0 |
| drift, FT102 | 8 of 8 | 8 | 0 |
| stuck, PT101 | 8 of 8 | 8 | 0 |
| noise, ZT101 | 8 of 8 | 8 | 0 |
| saturation, LT101 | 8 of 8 | 8 | 0 |

## Third evaluation: was a trip needed, and did it come?

Tank 2 fills from outside, 20 runs per row. A trip is needed when the level passes the limit of 0.90 m.

| Level switch and transmitter | Needed | Missed | Without need | Highest level without a trip, m |
|---|---|---|---|---|
| healthy | 16 | 0 | 0 | 0.826 |
| dead | 16 | 0 | 0 | 0.826 |
| stuck on | 16 | 0 | 4 | none |
| transmitter low | 16 | 0 | 0 | 0.851 |
| transmitter stuck | 12 | 0 | 0 | 0.897 |
| dead, and transmitter 30 % too low | 16 | 16 | 0 | 1.004 |

## Measured data, second look

All 34 files of SKAB, 5 folds, settings always chosen on the other folds. **All files had been scored before, so this is an analysis and no fresh test.**

| Method | F1 | Better than limits by, 95 % interval | False alarm rate | Files with an early alarm |
|---|---|---|---|---|
| Limits on every row, as scored | 0.752 |  | 47.5 % | 30 |
| **Limits on averaged rows** | 0.800 | +0.018 to +0.082 | 31.6 % | 11 |
| Residuals, as scored | 0.749 | -0.020 to +0.014 | 53.6 % | 18 |
| Residuals, scale from rows the fit has not seen | 0.761 | -0.010 to +0.032 | 56.6 % | 17 |
| Squared residual of all signals | 0.756 | -0.014 to +0.025 | 57.2 % | 21 |

## Second evaluation: limits

New seeds, scored once with commit 18d1521: 24 of 24 limits met. The first 15 are those of the first evaluation. Simulation.

| Limit | Result | Required |  |
|---|---|---|---|
| Held-out scenarios passed | 28 | at least 28 | met |
| Critical held-out scenarios passed | 11 | at least 11 | met |
| Invalid state transitions | 0 | at most 0 | met |
| Interlock violations | 0 | at most 0 | met |
| Scans with an output outside RUNNING | 0 | at most 0 | met |
| Detection recall, combined | 0.99702 | at least 0.9 | met |
| Detection precision, combined | 1 | at least 0.8 | met |
| Recall gain over the threshold baseline | 0.54762 | at least 0.1 | met |
| False alarms per hour, combined | 0 | at most 0.5 | met |
| Settling time tank 1, 95 %, s | 68.91 | at most 90 | met |
| Settling time tank 2, 95 %, s | 42.805 | at most 60 | met |
| Overshoot, 95 %, % of the step | 0.4834 | at most 3 | met |
| Steady error, 95 %, m | 0.00057 | at most 0.002 | met |
| Deviation after the demand step, 95 %, m | 0.00385 | at most 0.008 | met |
| Share of runs with less IAE than PI | 1 | at least 0.9 | met |
| Fouled valve that becomes free: deviation, 95 %, m | 0.01395 | at most 0.03 | met |
| False alarms per hour, baseline | 0 | at most 0.5 | met |
| Detection precision, baseline | 1 | at least 0.8 | met |
| Mismatch of 10 to 15 %: recall | 0.98809 | at least 0.85 | met |
| Mismatch of 10 to 15 %: false alarms per hour | 0.13514 | at most 1 | met |
| Other plant equations: lowest recall | 0.96429 | at least 0.8 | met |
| Other plant equations: most false alarms per hour | 0.36036 | at most 1 | met |
| Two faults at once: one is reported | 0.99167 | at least 0.95 | met |
| One failed level switch: valve not closed at the limit | 0 | at most 0 | met |

## Second evaluation: fault detection

672 faults and 72 runs without a fault in each evaluation. The seeds differ, so small differences between the evaluations mean nothing.

|  | Limits (baseline), first | Limits (baseline), second | Combined, first | Combined, second |
|---|---|---|---|---|
| Recall | 46.7 % | 44.9 % | 96.6 % | 99.7 % |
| Precision | 48.9 % | 100.0 % | 99.4 % | 100.0 % |
| False alarms | 328 | 0 | 4 | 0 |
| False alarms per hour | 3.87 | 0.00 | 0.05 | 0.00 |
| Median delay, s | 1.7 | 1.5 | 3.1 | 3.1 |
| True cause among the named causes | 38.2 % | 39.7 % | 96.9 % | 97.8 % |
| Wrong component named as certain | 0.0 % | 0.0 % | 3.1 % | 1.6 % |

## Second evaluation: other plants and combined faults

The detector knows only the design model. For two faults at once, one reported fault counts as found.

| Plant | Limits: recall | Combined: recall | Limits: false alarms per hour | Combined: false alarms per hour | Combined: cause named |
|---|---|---|---|---|---|
| Same equations, up to 10 % | 44.9 % | 99.7 % | 0.00 | 0.00 | 97.8 % |
| Parameters off by 10 to 15 % | 47.0 % | 98.8 % | 0.18 | 0.14 | 97.6 % |
| Other pipe law and valve curve, dead band | 46.4 % | 96.4 % | 0.00 | 0.36 | 98.8 % |
| Tapered vessels, other pump curve | 47.0 % | 98.2 % | 0.00 | 0.00 | 99.4 % |
| Two faults at once | 74.2 % | 99.2 % | 0.00 | 0.00 | 77.3 % |

## Second evaluation: fouled valve that becomes free

40 runs per version, 25 to 50 % of the valve area lost. Deviation of tank 2 in mm.

|  | Median | 95 % | Largest |
|---|---|---|---|
| version 1, while fouled | 26.0 | 49.5 | 63.9 |
| version 1, after it becomes free | 29.4 | 49.6 | 63.9 |
| version 2, while fouled | 7.4 | 10.9 | 11.6 |
| version 2, after it becomes free | 8.7 | 14.0 | 14.5 |

## Second evaluation: controllers

Median of 60 runs, same sequence as in the first evaluation.

|  | PI | First version | Second version |
|---|---|---|---|
| Settling time tank 1, s | 61.9 | 66.7 | 66.7 |
| Settling time tank 2, s | 74.3 | 42.2 | 42.0 |
| Deviation after the demand step, mm | 14.0 | 3.6 | 3.6 |
| IAE, m s | 7.37 | 4.19 | 4.19 |
| Actuator travel | 42.8 | 38.9 | 38.8 |

## Second evaluation: failed level switch

Tank 2 fills from outside. 20 runs per row. In the last case both channels are wrong.

| Version and switch | Tripped | Overflow | Valve open above the limit |
|---|---|---|---|
| version 1, healthy | 17 of 20 | 13 of 20 | 0 of 20 |
| version 1, dead | 0 of 20 | 13 of 20 | 0 of 20 |
| version 1, stuck on | 20 of 20 | 13 of 20 | 0 of 20 |
| version 1, dead, and transmitter 30 % too low | 0 of 20 | 15 of 20 | 0 of 20 |
| version 2, healthy | 17 of 20 | 13 of 20 | 0 of 20 |
| version 2, dead | 17 of 20 | 13 of 20 | 0 of 20 |
| version 2, stuck on | 20 of 20 | 13 of 20 | 0 of 20 |
| version 2, dead, and transmitter 30 % too low | 0 of 20 | 15 of 20 | 0 of 20 |

## Limits set before the held-out run

First scored run of the frozen version, commit 173e1e3. Simulation.

| Limit | Result | Required |  |
|---|---|---|---|
| Held-out scenarios passed | 15 | at least 16 | missed |
| Critical held-out scenarios passed | 7 | at least 7 | met |
| Invalid state transitions | 0 | at most 0 | met |
| Interlock violations | 0 | at most 0 | met |
| Scans with an output outside RUNNING | 0 | at most 0 | met |
| Detection recall, combined | 0.96577 | at least 0.9 | met |
| Detection precision, combined | 0.99387 | at least 0.8 | met |
| Recall gain over the threshold baseline | 0.49851 | at least 0.1 | met |
| False alarms per hour, combined | 0.04717 | at most 0.5 | met |
| Settling time tank 1, 95 %, s | 68.15 | at most 90 | met |
| Settling time tank 2, 95 %, s | 42.9 | at most 60 | met |
| Overshoot, 95 %, % of the step | 0.69425 | at most 3 | met |
| Steady error, 95 %, m | 0.00049 | at most 0.002 | met |
| Deviation after the demand step, 95 %, m | 0.00399 | at most 0.008 | met |
| Share of runs with less IAE than PI | 1 | at least 0.9 | met |

## Software timing

Measured on one computer: Python 3.12.7, Windows-11, 12 logical processors. These are not real-time guarantees.

| Limit | Result | Required |  |
|---|---|---|---|
| Scan with detection, 95 %, ms | 0.1933 | at most 10 | met |
| Modbus read, median, ms | 0.3753 | at most 5 | met |
| Recovery of the link, longest, s | 0.0282 | at most 0.5 | met |
| Peak memory, MB | 54.3 | at most 300 | met |

## Fault detection

672 simulated faults of 28 types with 24 seeds each, and 72 runs without a fault. Brackets: 95 % interval.

|  | Limits (baseline) | Residuals | Combined |
|---|---|---|---|
| Found | 314 | 603 | 649 |
| Missed | 358 | 69 | 23 |
| False alarms | 328 | 4 | 4 |
| Recall | 46.7 % (43.0 % to 50.5 %) | 89.7 % (87.2 % to 91.8 %) | 96.6 % (94.9 % to 97.7 %) |
| Precision | 48.9 % (45.1 % to 52.8 %) | 99.3 % (98.3 % to 99.7 %) | 99.4 % (98.4 % to 99.8 %) |
| F1 | 0.478 | 0.943 | 0.980 |
| False alarms per hour | 3.87 | 0.05 | 0.05 |
| Median delay, s | 1.7 | 7.1 | 3.1 |
| 95 % of delays below, s | 75.6 | 69.0 | 45.3 |
| True cause among the named causes | 38.2 % | 80.4 % | 96.9 % |
| Wrong component named as certain | 0.0 % | 15.9 % | 3.1 % |

## Detection per fault type

Share of faults found, median delay and share with the true cause among the named causes.

| Fault | Limits: found | Combined: found | Median delay, s | Cause named |
|---|---|---|---|---|
| bias:LT101 | 95.8 % | 100.0 % | 1.2 | 100.0 % |
| bias:LT102 | 100.0 % | 100.0 % | 1.1 | 100.0 % |
| bias:FT101 | 4.2 % | 100.0 % | 4.8 | 66.7 % |
| bias:FT103 | 0.0 % | 100.0 % | 20.3 | 100.0 % |
| drift:LT101 | 0.0 % | 100.0 % | 34.1 | 100.0 % |
| drift:LT102 | 0.0 % | 95.8 % | 36.4 | 100.0 % |
| stuck:LT101 | 45.8 % | 100.0 % | 3.0 | 100.0 % |
| stuck:LT102 | 79.2 % | 100.0 % | 3.0 | 100.0 % |
| stuck:FT102 | 0.0 % | 100.0 % | 3.0 | 100.0 % |
| saturation:FT102 | 100.0 % | 100.0 % | 0.8 | 100.0 % |
| noise:LT102 | 0.0 % | 100.0 % | 1.2 | 100.0 % |
| noise:FT101 | 0.0 % | 100.0 % | 1.3 | 100.0 % |
| dropout:LT101 | 100.0 % | 100.0 % | 1.2 | 100.0 % |
| dropout:FT103 | 100.0 % | 100.0 % | 1.2 | 100.0 % |
| loss:LT101 | 100.0 % | 100.0 % | 0.5 | 100.0 % |
| loss:PT101 | 100.0 % | 100.0 % | 0.5 | 100.0 % |
| scale:FT102 | 0.0 % | 100.0 % | 7.8 | 62.5 % |
| scale:PT101 | 0.0 % | 45.8 % | 29.3 | 100.0 % |
| invalid:LT102 | 100.0 % | 100.0 % | 0.5 | 100.0 % |
| pump_degradation | 0.0 % | 100.0 % | 8.1 | 95.8 % |
| pump_limit | 100.0 % | 100.0 % | 3.0 | 95.8 % |
| pump_trip | 87.5 % | 100.0 % | 1.2 | 100.0 % |
| valve_slow | 66.7 % | 62.5 % | 44.9 | 100.0 % |
| valve_stuck | 100.0 % | 100.0 % | 40.2 | 100.0 % |
| leak1 | 0.0 % | 100.0 % | 22.4 | 100.0 % |
| leak2 | 0.0 % | 100.0 % | 21.9 | 95.8 % |
| inflow2 | 0.0 % | 100.0 % | 21.4 | 100.0 % |
| valve_fouling | 29.2 % | 100.0 % | 4.1 | 100.0 % |

## Detection and model mismatch

Plant parameters differ from the design model by up to 2, 5 or 10 %.

| Mismatch | Recall | Precision | False alarms per hour |
|---|---|---|---|
| small | 96.9 % | 100.0 % | 0.00 |
| medium | 96.4 % | 100.0 % | 0.00 |
| large | 96.4 % | 98.2 % | 0.14 |

## Controllers

Median of 60 runs per controller: 20 seeds in three mismatch regimes, same sequence of setpoint steps and a demand step.

|  | Open loop | On-off | P | PI | PI with feedforward |
|---|---|---|---|---|---|
| Settling time tank 1, s | not reached in 60 of 60 | not reached in 59 of 60 | 43.6 | 62.0 | 66.8 |
| Settling time tank 2, s | not reached in 60 of 60 | not reached in 50 of 60 | 32.5 | 74.4 | 42.1 |
| Overshoot tank 1, % | 0.0 | 29.0 | 2.5 | 0.7 | 0.0 |
| Steady error tank 1, mm | 131.03 | 10.75 | 2.80 | 0.36 | 0.18 |
| Steady error tank 2, mm | 89.83 | 3.15 | 3.80 | 1.04 | 0.05 |
| Deviation after the demand step, mm | 159.6 | 46.7 | 21.6 | 14.2 | 3.7 |
| IAE, m s | 105.09 | 25.89 | 11.65 | 7.41 | 4.19 |
| ISE, m2 s | 12.623 | 0.981 | 0.277 | 0.250 | 0.209 |
| Actuator travel | 0.0 | 39.1 | 42.9 | 42.7 | 38.7 |
| Time at a limit, s | 0.0 | 0.0 | 3.5 | 0.0 | 0.0 |

## Anti-windup

Setpoint step of 0.40 m that keeps the pump at its limit. Median of 20 seeds.

|  | With anti-windup | Without |
|---|---|---|
| Overshoot, % | 3.2 | 38.2 |
| Highest level, m | 0.763 | 0.903 |

## Measured data: SKAB water circulation rig

23 held-out recordings of a real test rig from a public data set. The method is tested here, not the tank model. An alarm that is always on is shown for comparison.

|  | Limits | Residuals | Either | Always on |
|---|---|---|---|---|
| F1 per row | 0.758 | 0.755 | 0.757 | 0.695 |
| Precision | 69.0 % | 64.7 % | 63.9 % | 53.3 % |
| Recall | 84.3 % | 90.8 % | 92.8 % | 100.0 % |
| False alarm rate | 43.2 % | 56.6 % | 59.7 % | 100.0 % |
| Anomalies found | 22 | 22 | 22 | 23 |
| Files with an alarm before the anomaly | 20 | 11 | 21 | 22 |
