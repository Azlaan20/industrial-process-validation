# Results

Generated from `evaluation/results/` by `procval report`. Interpretation: [EVALUATION.md](EVALUATION.md).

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
| medium | 96.4 % | 100.0 % | 0.00 |
| large | 96.4 % | 98.2 % | 0.14 |
| small | 96.9 % | 100.0 % | 0.00 |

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
