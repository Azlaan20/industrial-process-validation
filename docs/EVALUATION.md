# Evaluation

All numbers: [RESULTS.md](RESULTS.md). Rules and limits: [VALIDATION_PROTOCOL.md](VALIDATION_PROTOCOL.md). Everything here is simulation unless a section says otherwise.

**There are three evaluations.** Version 1 met 14 of 15 limits: one held-out scenario of 16 failed. That result stays as it was scored. Version 2 changed the control, the detector and the baseline, got a new frozen protocol with nine more limits, and was scored once on new random runs: **24 of 24 limits met.** Version 3 repaired the naming of causes and was scored once on new runs: **28 of 28 limits met.**

## Third evaluation: is the cause right?

**Why a worn pump got a wrong name.** A worn pump gives less pressure. The detector saw the low pressure, had no second hint, and blamed the pressure transmitter. That was wrong in 11 of 24 runs. Both causes can be told apart: wear changes the pressure depending on the flow, a broken transmitter does not. The detector now compares how well each explanation fits. Until that is clear it names both.

| Same 672 faults, new seeds | Before | Now |
|---|---|---|
| Worn pump: true cause among the named ones | 16 of 24 | **24 of 24** |
| All faults found | 669 | 669 |
| of these with a wrong cause | 14 | **6** |
| with only the true cause | **359** | 348 |

**The price:** the detector says "one of these two" a little more often.

**Was a trip missed in the second evaluation?** It reported "17 of 20 tripped". The three others were looked up: tank 2 peaked at 0.78 to 0.89 m, below the limit of 0.90 m. No trip was needed, none was missed. The third evaluation counts this properly: with at most one failed level channel a trip was needed in 76 of 100 runs and came in all 76. With **two** failed channels it was needed in 16 and came in none.

**Ten fault types that no run had used before.** All 80 are found. The cause is right in 71. It is wrong in 9, and 7 of these are one type: **a valve position sensor with a constant error is named as another fault in 7 of 8 runs.** This was left as it is, because a change would need another new test.

**Still weak:** the flow meter FT101 with a constant error gets a wrong name in 4 of 24 runs. With two faults at once a true cause is among the named ones in 80 %.

### Measured data, second look

All 34 recordings had been seen, so this is an analysis and no fresh test. Settings for each file were chosen on other files.

- **The residual method has no advantage**, in none of three variants. The interval of the difference to simple limits always includes zero.
- **Averaging helps:** limits on the mean of 15 to 30 rows reach F1 0.80 instead of 0.75, with 32 % instead of 48 % false alarms. This is what should be used on such data.
- **The reason is drift.** In 28 of 34 files a signal moves by more than one standard deviation while the rig is still healthy. A relation learned from the first 400 rows does not hold afterwards, for limits and residuals alike.

## Second evaluation: what changed

| Problem of version 1 | Change | Version 1 | Version 2 |
|---|---|---|---|
| Fouled valve that becomes free (H11) | the controller measures the remaining valve capacity from flow and opening | 31.3 mm, limit 30 | **9.2 mm** |
| 40 random cases of the same kind, 95 % | the same | 49.6 mm | 14.0 mm |
| Baseline with false alarms at the start | the check waits until the valve has moved | 328 | 0 |
| Slow valve, missed | test of the first opening, and of every large movement | 9 of 24 | 0 of 24 |
| Pressure transmitter with a scale error, missed | second, tighter limit after commissioning | 13 of 24 | 2 of 24 |
| Wrong cause for FT101, FT102 | comparison of all three flow meters | 8 and 9 of 24 | 2 of 24 each |
| Tank 2 with a dead level switch | second channel from the transmitter, one of two trips | 0 of 20 tripped | 17 of 20, as with a healthy switch |

**The comparison with the baseline is fair now.** Fixed limits also have a precision of 100 % and no false alarm. What remains is the recall: 44.9 % against 99.7 %.

**What got worse:** a worn pump is always found, but in 11 of 24 cases it is now named as another fault. In version 1 this happened in 1 of 24. No limit covered this, so "24 of 24" does not show it.

**What is still weak**

- The cause is named in 97.8 % of the found faults, but it is the *only* named cause in just 54 %.
- With two faults at once, at least one is reported in 119 of 120 runs. The named cause is right in 77 %, and wrong with certainty in 8 %.
- With other plant equations recall falls to 96.4 % (other pipes), with 0.36 false alarms per hour.
- If the switch is dead **and** the transmitter reads 30 % too low, nothing trips (0 of 20). Two channels do not cover two failures.
- In the switch test water enters from outside. The controller closes its valve, but the tank overflows in 13 of 20 runs in every version. A trip cannot stop water that it does not control.
- The held-out scenarios were known from version 1, H11 included. New are the random runs, the plants with other equations, the fault pairs and the switch failures. The fault *types* were known.

The sections below describe version 1, unless they say otherwise.

## The scenario that failed

H11: the transfer valve loses 40 % of its area at 260 s and becomes free again at 460 s. The level of tank 2 had to stay within 30 mm.

| | Largest deviation |
|---|---|
| while the valve is fouled | 27 mm |
| after it suddenly becomes free | 31.3 mm, above 30 mm for 11 s |

The integral has learned to open the valve further. When the restriction disappears, too much water flows until the integral has moved back. The limit of 30 mm was an estimate made before the freeze, without a run. The detector would allow a remedy, for example slower integration while a fouled valve is reported. Version 2 solves it in another way, see above.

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

### Which detector to use on measured data

All 34 files, 5 folds, settings always chosen on the other folds. Every file had been scored before, so this is an analysis and **no fresh test**.

| Method | F1 per row | Difference to the first row, 95 % interval | False alarm rate | Files with an early alarm |
|---|---|---|---|---|
| **Limits on averaged rows** | 0.800 | | 31.6 % | 11 |
| Limits, alarm must last several rows | 0.770 | -0.058 to -0.003 | 46.1 % | 22 |
| Residuals on averaged rows | 0.798 | -0.043 to +0.035 | 25.0 % | 8 |
| Residuals, relation may bend with the load | 0.791 | -0.031 to +0.009 | 29.7 % | 12 |
| Limits or residual | 0.813 | -0.005 to +0.037 | 30.1 % | 10 |
| Limits and residual | 0.813 | -0.005 to +0.037 | 29.9 % | 10 |

**Recommendation: limits on averaged signals.** No residual or combination is better by more than chance. The residuals need a fitted relation and gain nothing for it here. Earlier variants with another scale or with the squared residual of all signals did not help either ([results](RESULTS.md)). More tuning on these 34 files would only fit the files.

The residuals stay in the simulated plant, where the model structure is known and they find faults that limits miss. Even the best method alarms in a quarter to a third of the healthy rows, too often for a real plant.

These numbers are not comparable with the published SKAB ranking, because the split and the training differ.

## What this shows and what it does not

| Statement | Support |
|---|---|
| The software follows its specification | tests, 59 scenarios, 1,144 and twice 1,440 random runs without a forbidden output |
| The result can be repeated | every run is recalculated in CI on Linux and compared with the stored result from Windows |
| Residuals find faults that limits miss in this simulation | held-out runs, 28 known and 10 new fault types |
| The method works on a real plant | **not shown**, the only measured test gives no advantage |
| The interlocks are safe | **not shown**. Single switch failures were simulated in version 2, nothing was assessed against a standard |

## References

1. I. D. Katser, V. O. Kozitsin, "Skoltech Anomaly Benchmark (SKAB)", 2020, <https://www.kaggle.com/dsv/1693952>. Data under GPL-3.0, not included here.
