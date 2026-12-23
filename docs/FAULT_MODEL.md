# Faults and detection

## Injected faults

| Group | Kinds | Size |
|---|---|---|
| Sensor | bias, drift, scale, noise, stuck, saturation, dropout, loss, invalid | SI unit, SI unit per second, factor, multiple of the noise, share of lost samples |
| Actuator | pump_degradation, pump_limit, pump_trip, valve_slow, valve_stuck | factor on head, speed limit, factor on the valve speed |
| Process | leak1, leak2, inflow2, valve_fouling, demand | flow in m³/s at 0.5 m, flow, factor on the valve area, opening |
| Communication | delay, drop, duplicate, reorder, corrupt, interrupt | seconds or probability |
| Level switch | switch_off, switch_on for LSHH101, LSHH102, LSLL100 | none |
| Software | controller_restart, historian_down, analytics_crash, estop | none |

A change of demand is normal operation and must **not** raise a detection. Every injected fault has a start, an end and a size, so the truth is known.

The sizes of the main experiment were set from the model before the held-out run. A level bias of 3 to 8 cm is well above the noise of 0.8 mm. A leak of 0.04 to 0.09 L/s is 13 to 30 % of the normal flow. Smaller faults are studied separately ([fault size](EVALUATION.md#fault-size)).

## Three strategies on the same data

**Limits (baseline).** Limits for level, deviation from the setpoint, rate of change, actuator feedback and pump flow, with delays. In the first version the check "valve does not follow" compared the position with the command itself and gave false alarms at the start. Now it compares with the command after the normal lag of the actuator.

**Residuals.** Seven differences between measurements that belong together:

| | Compares | Reacts to |
|---|---|---|
| R1 | level 1 with FT101 − FT102 over the tank area | leak 1, LT101, FT101, FT102 |
| R2 | level 2 with FT102 − FT103 over the tank area | leak 2, inflow, LT102, FT102, FT103 |
| R3 | FT101 with the pump curve at ST101 | pump wear, FT101, ST101 |
| R4 | FT102 with the valve law at ZT101 and the levels | fouling, FT102, ZT101, levels |
| R5 | PT101 with the pump head at ST101 and FT101 | PT101, pump wear |
| R6 | ZT101 with the lagged valve command | valve stuck or slow |
| R7 | ST101 with the lagged pump command | pump trip or limit |

R1 and R2 are slow observers: the level is predicted from the flows and corrected with a time constant of 40 s. Each residual is divided by a scale and goes into a two-sided CUSUM [1] with allowance 1 and limit 5 unit-seconds. A short peak passes, a lasting deviation does not.

**Combined.** Residuals, plus checks of each signal alone (frozen value, value at the end of the range, noise power), plus lost signals.

![Residuals R1 to R4 while tank 1 leaks: only the volume balance of tank 1 leaves its band](figures/residuals.png)

## Commissioning

The curves of the plant differ from the design model by up to 10 %. In the second minute of RUNNING the detector learns one fixed factor for each of R3, R4 and R5. Before that these residuals count three times less.

This assumes a healthy plant in that minute. A fault that is already there would be learned as normal, up to 25 %.

## Changes in the second version

| Weakness of the first version | Change |
|---|---|
| Slow valve, 9 of 24 missed | evidence R6s: a likelihood ratio between a healthy and a slow valve, summed over all movements |
| Pressure transmitter, 13 of 24 missed | evidence F5: a second CUSUM on R5 with a tighter scale, active after commissioning |
| Worn pump named as a pressure transmitter | both lower the pressure. Wear changes it with the flow, a wrong transmitter does not. The likelihoods of both explanations are compared (`_wear_or_transmitter` in `detect.py`). Until one is clearly better, the answer names **both** |
| FT101 named as a worn pump | a worn pump also loses pressure (R5), a wrong flow meter hardly does. Without R5 the answer names **both** and says that they cannot be told apart |
| FT102 named as a level sensor | both change R4 and one balance. The answer now names both |
| Plants with other equations gave 5 to 11 false alarms per hour in development | R3 to R5 are silent before commissioning. Afterwards their limits grow with the distance from the point of commissioning: by 12, 35 and 20 % of the change of flow or head since then. R1 and R2 accept a tank area that is 12 % wrong |

The last change costs sensitivity far away from the point of commissioning. The learned factors may now be off by up to 40 % instead of 25 %.

## Naming the cause

The pattern of residuals leads to a cause. The answer always has one of five levels, so the detector does not claim more than it knows: *fault detected*, *fault suspected*, *fault isolated*, *fault not identifiable*, *measurement unavailable*. Some faults cannot be told apart from these signals. A leak at tank 2 and a wrong FT103 look the same, and the detector names both.

The answer is scored 20 s after the detection, with the evidence available at that time.

![True and measured level for a slow drift, a frozen signal and a leak, with the time of detection](figures/fault_trajectories.png)

## Tuning

Scales, limits and delays were set on development runs with the seeds 1 to 99 and on the tuning scenarios. They are frozen in `DetectorTuning`. Three changes came from these runs: the commissioning step, the noise check that ignores real movement, and slightly wider scales.

## References

1. E. S. Page, "Continuous inspection schemes", Biometrika 41 (1954), 100–115.
2. R. Isermann, "Fault-Diagnosis Systems", Springer, 2006.
