# Industrial process monitoring, control and validation

[![CI](https://github.com/Azlaan20/industrial-process-validation/actions/workflows/ci.yml/badge.svg)](https://github.com/Azlaan20/industrial-process-validation/actions/workflows/ci.yml) [![Licence](https://img.shields.io/badge/licence-MIT-blue)](LICENSE)

A simulated two-tank pumping process with everything around it that a real one would need: a PLC-style controller, Modbus TCP, checked measurements, alarms, interlocks, fault detection, an operator screen, and a validation with fixed limits.

**[Open the recorded runs in the browser](https://azlaan20.github.io/industrial-process-validation/)** (replay only) · [Results](docs/RESULTS.md) · [Error analysis](docs/EVALUATION.md)

![Operator screen during a leak: process schematic, controller state, alarms, levels and residuals](docs/figures/screen.png)

> A simulation for engineering education. It was never connected to real equipment, it is not a safety system, and no independent person has reviewed it.

## At a glance

| | |
|---|---|
| **Goal** | Control a simulated two-tank plant like a real one, and let it detect its own faults |
| **My role** | Solo project, developed with AI-assisted programming tools |
| **Result** | Latest test: 28 of 28 limits met in simulation, 99.6 % of 672 injected faults found. On recordings of a real water rig there was no advantage over simple limits |
| **What I learned** | Structured Text and Modbus TCP, after ladder logic in earlier PLC training |
| **Technology stack** | Python, Structured Text (IEC 61131-3), Modbus TCP, FastAPI, Docker |

## What it shows

| Area | Content |
|---|---|
| [Process](docs/PROCESS_MODEL.md) | mass balances, pump curve, valve and orifice flow, checked for conservation of volume |
| [Control](docs/CONTROL_DESIGN.md) | on-off, P, PI, and PI with feedforward and anti-windup, tuned with the SIMC rules |
| [Controller logic](docs/PLC_LOGIC.md) | fixed scan, eight states, timers, latched alarms, six interlocks, three blocks also in Structured Text |
| [Communication](docs/COMMUNICATION.md) | real Modbus TCP on localhost with sequence numbers, time stamps and checksums |
| [Fault detection](docs/FAULT_MODEL.md) | fixed limits against model residuals with CUSUM, on the same runs |
| [Validation](docs/VALIDATION_PROTOCOL.md) | 59 scenarios, two evaluations with limits frozen before the run |

## Results

| Evaluation | Limits met | |
|---|---|---|
| First, version 1.0 | **14 of 15** | one level deviated by 31.3 mm instead of at most 30 mm. The result stays as scored |
| Second, version 1.1 | **24 of 24** | improved control and detection, fairer baseline, nine more limits, new random runs |
| Third, version 1.2 | **28 of 28** | the cause of a fault is named more reliably, four more limits, new random runs, ten new fault types |

| Third evaluation, simulation, held-out | Limits (baseline) | Residuals and checks |
|---|---|---|
| Faults found, 672 of 28 types | 46.1 % | **99.6 %** |
| Correct alarms | 100 % | 100 % |
| Faults of ten types never used before, 80 runs | 30 % | **100 %** |
| Found with other plant equations | 46 % | 100 % |
| Two faults at once, at least one found | 64 % | 99 % |
| True cause among the named causes | | 99.1 % |

No forbidden output, no forbidden state transition and no interlock violation in 1,440 random runs. With at most one broken level channel, tank 2 needed a trip in 76 runs and got it in all 76.

| Control, median of 60 runs | PI | PI with feedforward |
|---|---|---|
| Deviation after a demand step | 14.1 mm | **3.7 mm** |
| Integral of the absolute error | 7.4 m s | **4.2 m s** |

| Measured data, 23 recordings of a real rig | Limits | Residuals |
|---|---|---|
| F1 | 0.758 | 0.755, **no advantage** |

A second look at these recordings confirms it. What does help is simple: **limits on averaged values** (F1 0.80 instead of 0.75).

Weak points: a biased valve position sensor, one of the new fault types, is found but named as another fault in 7 of 8 runs. In half of all cases several possible causes are named instead of one. With two faults at once a true cause is among the named ones in 80 %. [More](docs/EVALUATION.md#third-evaluation-is-the-cause-right)

## Run it

Python 3.11 or newer and [uv](https://docs.astral.sh/uv/), on Windows or Linux:

```
git clone https://github.com/Azlaan20/industrial-process-validation
cd industrial-process-validation
uv sync --no-default-groups
uv run --no-default-groups procval serve
```

Open the second address it prints. Press **Power on**, wait for READY, press **Start**. Then inject a leak or cut the communication and watch the alarms. A container works too: [DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Check it

```
uv sync
uv run pytest -q -n auto --ignore=tests/test_browser.py
uv run procval scenarios
uv run procval evaluate reproduce --part 0 --parts 20
```

**For reviewers, in 20 minutes:**

1. Read the [limitations](#limitations) and the [protocol](docs/VALIDATION_PROTOCOL.md).
2. Compare the freeze commit with the result: `git log --oneline -- evaluation/`.
3. Repeat a part of the evaluation with the command above.
4. Read [`supervisor.py`](src/procval/supervisor.py) and [`interlocks.py`](src/procval/interlocks.py), then try to get an output on in a wrong state.
5. Look at the [detection errors](docs/EVALUATION.md#what-the-detector-gets-wrong).

## Limitations

- Everything is simulated, apart from [one test on public measurements](docs/EVALUATION.md#measured-data). There the residual method was not better than simple limits.
- Detector and simulator are built on the same physics. The detection rates are therefore optimistic, and a real plant would add effects that neither knows.
- The fault types in the held-out runs were known during development. Only their values, their combinations and the plants were new.
- A single dead or stuck level switch is covered by a second channel. If the transmitter is wrong at the same time, nothing trips.
- Controller and field device run in one process and talk through a local socket. Python on a desktop system gives no real-time guarantee.
- The Structured Text covers the state machine, the voting and the interlocks. It was compiled and compared in CI, never run on a PLC.
- Nothing here meets, or was checked against, IEC 61508 or IEC 61511.

## Documentation

[Architecture](docs/ARCHITECTURE.md) · [Process model](docs/PROCESS_MODEL.md) · [Control design](docs/CONTROL_DESIGN.md) · [Controller logic](docs/PLC_LOGIC.md) · [Communication](docs/COMMUNICATION.md) · [Faults and detection](docs/FAULT_MODEL.md) · [Validation protocol](docs/VALIDATION_PROTOCOL.md) · [Results](docs/RESULTS.md) · [Evaluation](docs/EVALUATION.md) · [Testing](docs/TESTING.md) · [Reference tables](docs/REFERENCE.md) · [Reproducibility](docs/REPRODUCIBILITY.md) · [Running it](docs/DEPLOYMENT.md) · [Security](docs/SECURITY.md) · [Changelog](CHANGELOG.md)

Developed with AI-assisted programming tools. Licence: [MIT](LICENSE).
