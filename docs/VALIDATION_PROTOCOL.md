# Validation protocol

## Four separate sets

| Set | Used for | Data |
|---|---|---|
| Development | writing the code | scenarios with group `development`, seeds 1 to 99 |
| Tuning | controller and detector parameters | scenarios with group `tuning`, seeds 1 to 99 |
| Held-out | the scored result, run once | scenarios with group `held_out`, seeds 1000 to 1023 |
| Sensitivity | description, no limits | seeds 2000 to 2009 |

Held-out runs differ from development in the seed. The seed draws the plant parameters, noise level, start time, size and sign of the fault, setpoints and demand. The fault **types** are the same. The held-out set therefore shows how the system copes with new values, not with unknown kinds of faults.

## Experiments

| Experiment | Runs |
|---|---|
| Held-out scenarios | 16 |
| Detection: 28 fault types × 24 seeds, and 3 × 24 runs without a fault | 744 |
| Control: 5 controllers × 3 regimes × 20 seeds | 300 |
| Anti-windup on and off × 20 seeds | 40 |
| Fault size: 8 types × 5 sizes × 10 seeds | 400 |
| Noise: 2 controllers × 4 levels × 10 seeds | 80 |
| Sampling interval: 5 values × 10 seeds | 50 |

Mismatch regimes: 11 plant parameters differ from the design model by up to 2 %, 5 % or 10 %, drawn uniformly.

## Freeze

1. `evaluation/protocol.yaml` fixes seeds, sizes and limits.
2. `procval evaluate freeze` stores the SHA-256 of every source file that can change a scored number, of the scenario library and of the protocol.
3. The freeze is committed.
4. `procval evaluate run` refuses to start if a frozen file differs, if the working tree is not clean, or if a result exists.
5. The result stores the commit, the environment and every single run.

**One attempt before the scored run failed.** On 2026-12-22 all simulations of the held-out set had finished when the program stopped with an error in the summary code. No score was calculated, shown or stored. The summary code was corrected, the frozen files were not touched, and the same frozen version was run again. Since then the raw runs are stored before the summary, and a test runs the complete path on development seeds.

After that a change of a frozen file makes a test fail. A later fix would be scored as a **regression run** in a new file. The first result stays.

The file that calculates the summary, `evaluation.py`, is not frozen. The raw runs are stored, so the summary can be calculated again by anybody.

## Second protocol

The first held-out set has been seen, so it is now development data. The changes that followed from it (H11, the baseline and more kinds of faults) are tested on new seeds with [`protocol_v2.yaml`](../evaluation/protocol_v2.yaml). The freeze, the single run and the stored raw runs work as above, in `freeze_v2.json` and `held_out_v2.json`. This time the scoring code is frozen too.

| Experiment | Seeds | Runs |
|---|---|---|
| Held-out scenarios of the first protocol and 12 new ones | - | 28 |
| Detection, as in the first protocol | 5000 to 5023 | 744 |
| Control: PI, first version, second version | 5000 to 5019 | 180 |
| Anti-windup on and off | 5000 to 5019 | 40 |
| A valve gets fouled and becomes free again, both versions | 5200 to 5239 | 80 |
| Plant parameters off by 10 to 15 %, and two plants with **other equations** (pipe friction and dead band, tapered vessels) | from 5300 | 576 |
| Two different faults at once | 5300 to 5419 | 120 |
| One level switch dead, stuck, or dead together with a wrong transmitter, both versions | 5400 to 5419 | 160 |

The 15 limits of the first protocol stay as they were. Nine are new. The false alarms of the baseline are one of them: the first comparison was unfair, because a wrong start-up check gave the baseline 328 false alarms.

*Known before the run, from development seeds:* a dead switch together with a transmitter that reads 30 % too low does not stop the inflow, and the tank overflows. This is shown, not scored.

## Scoring rules

**Detection.** One fault counts once.

- Found: an event starts after the fault starts, before it ends and within 120 s.
- Missed: no such event. An event that was open before the fault does not count.
- False alarm: an event outside the fault and the 60 s after it.
- Precision, recall, F1 and Wilson 95 % intervals [1] use these counts. False alarms per hour use the time without a fault.

**Interlocks.** Judged with the truth, not with what the controller saw. A violation is an output that is still on 0.35 s after the condition became true. While the link is cut the limit is 2.35 s, because only the watchdog of the device can act.

**Control.** Measured on the true level. Settling means the last time outside ±5 mm. A run that never settles counts as infinite.

## Limits

They are listed with the results in [RESULTS.md](RESULTS.md#limits-set-before-the-held-out-run). The control limits follow from the plant: tank 1 needs at least 20 s for the step of 0.10 m at the largest net flow, and the loops are tuned to 12 s and 8 s.

## What kind of evidence this is

| Kind | Status |
|---|---|
| Software correctness | automated tests |
| Validation against the simulation | held-out runs |
| Validation of the detection method on measured data | one public data set, [see here](EVALUATION.md#measured-data) |
| Validation of the tank model against a real rig | not done |
| Review by an independent person | not done |

## References

1. E. B. Wilson, "Probable inference, the law of succession, and statistical inference", Journal of the American Statistical Association 22 (1927), 209–212.

## Third protocol

A worn pump was named as another fault in 11 of 24 runs of the second protocol. The detector was changed on development seeds and tested on new ones with [`protocol_v3.yaml`](../evaluation/protocol_v3.yaml): `freeze_v3.json`, `held_out_v3.json`, seeds from 7000. The version before runs on the same seeds.

New are limits for naming the worn pump and the pressure transmitter, for wrong causes over all faults, and for trips that were needed but did not come. Ten fault types without a limit show what happens with faults the detector was not made for.
