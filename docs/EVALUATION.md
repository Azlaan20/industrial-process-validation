# Evaluation

All numbers: [RESULTS.md](RESULTS.md). Rules and limits: [VALIDATION_PROTOCOL.md](VALIDATION_PROTOCOL.md). Everything here is simulation unless a section says otherwise.

**14 of 15 limits were met.** One held-out scenario of 16 failed. The result stays as it was scored, and nothing was changed afterwards.

## The scenario that failed

H11: the transfer valve loses 40 % of its area at 260 s and becomes free again at 460 s. The level of tank 2 had to stay within 30 mm.

| | Largest deviation |
|---|---|
| while the valve is fouled | 27 mm |
| after it suddenly becomes free | 31.3 mm, above 30 mm for 11 s |

The integral has learned to open the valve further. When the restriction disappears, too much water flows until the integral has moved back. The limit of 30 mm was an estimate made before the freeze, without a run. The detector would allow a remedy, for example slower integration while a fouled valve is reported. That is not built.

## Control

![Integral of the error, deviation after the demand step and actuator travel of the five controllers](figures/controller_comparison.png)

- PI with feedforward has the smallest IAE in all 60 runs. Against plain PI the median IAE falls from 7.4 to 4.2 m s and the deviation after a demand step from 14.2 to 3.7 mm.
- It is not better everywhere. Tank 1 settles after 67 s, with plain PI after 62 s and with P after 44 s. P keeps a lasting error, about 16 mm on tank 2 after the demand step in the example run.
- The feedforward needs three working flow meters. A wrong flow meter moves the level until the integral corrects it.
- Without anti-windup the large step ends at the high-high switch: 38 % overshoot and a trip. With it the overshoot is 3.2 %.

![Error and actuator travel for more sensor noise and for longer sampling intervals](figures/noise_and_sampling.png)

Three times the noise hardly changes the error but triples the actuator travel, which would wear out a real valve. Sampling every 0.5 s instead of 0.1 s has no visible effect, because the fastest loop has a time constant of 8 s.

## Detection

![Share of faults found per type for limits and for the combined method](figures/detection_by_fault.png)

The combined method finds 649 of 672 faults, limits find 314. The reason is feedback control: it holds the measured level at the setpoint, so a leak or a drifting level sensor is invisible for a limit on that level. The balance of the flows still shows it.

![Time between the start of a fault and its detection for each run, by fault type](figures/detection_delay.png)

### The baseline is weaker than it had to be

Limits reach a precision of only 49 %. An analysis after the run shows why: **all 328 false alarms come from one check in the first seconds of operation.** The valve needs several seconds to open, and the delay of the check "valve does not follow" is too short for that. Without this check at the start the baseline would have had no false alarm at all, and its precision would be as good as that of the residual method.

This is a mistake in the tuning of the baseline, not a property of fixed limits. The score is unchanged. `scripts/baseline_false_alarms.py` repeats the count.

The limit "recall gain over the baseline" does not depend on this. The comparison of **precision** and of **false alarms per hour** does, and should not be used as an argument for the residual method.

### What the detector gets wrong

| Weakness | Numbers | Reason |
|---|---|---|
| Slow valve | 9 of 24 missed, limits miss 8 | visible only while the valve moves far. In steady operation nothing differs |
| Pressure transmitter with a scale error | 13 of 24 missed | errors below about 15 % stay inside the tolerance for the pump curve |
| Drift of LT102 | 1 of 24 missed | one of the slowest drifts, 0.41 mm/s |
| Flow meter FT101 with a bias | wrong cause in 8 of 24 | named as a worn pump. Both change the relation of flow and speed |
| Flow meter FT102 with a scale error | wrong cause in 9 of 24 | named as a fault of level sensor LT102. The slow balance of tank 1 had not reacted yet |
| False alarms | 4 in 84.8 h, all with 10 % mismatch | one of them in a run without any fault |

A leak is never named with certainty. The detector gives it together with the sensors that would look the same. "Cause named" in the tables means that the true cause is among the named ones.

### Fault size

![Share of faults found for fault sizes from a quarter to one and a half times the main experiment](figures/fault_strength.png)

The high recall belongs to the chosen sizes. At half the size the combined method still finds 60 to 100 % of these eight fault types, at a quarter only 0 to 40 %.

### Model mismatch

![Detection quality, false alarms and control error for parameter errors of 2, 5 and 10 percent](figures/model_mismatch.png)

Recall is the same for 2 % and 10 % mismatch, because the detector learns three correction factors in the second minute of operation. That assumes a healthy plant in this minute.

## Measured data

The tank model has no measured counterpart. The detection **method** was tested on SKAB [1], a public data set from a real water circulation rig with a pump and valves. Its signals differ, so a linear relation between them replaces the tank model. It is learned from the first 400 rows of each file. Three settings were chosen on 11 development files. The other 23 files were scored once.

| | Limits | Residuals |
|---|---|---|
| F1 per row | 0.758 | 0.755 |
| Anomalies found | 22 of 23 | 22 of 23 |
| Files with an alarm before the anomaly | 20 | 11 |

**The residual method is not better than simple limits here**, and both raise far too many alarms. An alarm that is always on would already reach 0.695. The good simulation result does not carry over. In the simulation the detector knows the correct structure of the plant. Here it only has a linear fit of a short, healthy piece, and the rig drifts afterwards.

These numbers are not comparable with the published SKAB ranking, because the split and the training differ.

## What this shows and what it does not

| Statement | Support |
|---|---|
| The software follows its specification | tests, 47 scenarios, 1,144 random runs without a forbidden output |
| The result can be repeated | every run is recalculated in CI on Linux and compared with the stored result from Windows |
| Residuals find faults that limits miss in this simulation | held-out runs, with known fault types |
| The method works on a real plant | **not shown**, the only measured test gives no advantage |
| The interlocks are safe | **not shown**, the switches are ideal and nothing was assessed against a standard |

## References

1. I. D. Katser, V. O. Kozitsin, "Skoltech Anomaly Benchmark (SKAB)", 2020, <https://www.kaggle.com/dsv/1693952>. Data under GPL-3.0, not included here.
