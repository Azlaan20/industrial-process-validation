# Industrial process monitoring, control and validation

[![CI](https://github.com/Azlaan20/industrial-process-validation/actions/workflows/ci.yml/badge.svg)](https://github.com/Azlaan20/industrial-process-validation/actions/workflows/ci.yml) [![Licence](https://img.shields.io/badge/licence-MIT-blue)](LICENSE)

A simulated two-tank pumping process with everything around it that a real one would need: a PLC-style controller, Modbus TCP, checked measurements, alarms, interlocks, fault detection, an operator screen, and a validation with fixed limits.

**[Open the recorded runs in the browser](https://azlaan20.github.io/industrial-process-validation/)** (replay only) · [Results](docs/RESULTS.md) · [Error analysis](docs/EVALUATION.md)

![Operator screen during a leak: process schematic, controller state, alarms, levels and residuals](docs/figures/screen.png)

> A simulation for engineering education. It was never connected to real equipment, it is not a safety system, and no independent person has reviewed it.

## What it shows

| Area | Content |
|---|---|
| [Process](docs/PROCESS_MODEL.md) | mass balances, pump curve, valve and orifice flow, checked for conservation of volume |
| [Control](docs/CONTROL_DESIGN.md) | on-off, P, PI, and PI with feedforward and anti-windup, tuned with the SIMC rules |
| [Controller logic](docs/PLC_LOGIC.md) | fixed scan, eight states, timers, latched alarms, six interlocks, two blocks also in Structured Text |
| [Communication](docs/COMMUNICATION.md) | real Modbus TCP on localhost with sequence numbers, time stamps and checksums |
| [Fault detection](docs/FAULT_MODEL.md) | fixed limits against model residuals with CUSUM, on the same runs |
| [Validation](docs/VALIDATION_PROTOCOL.md) | 47 scenarios, 1,630 held-out simulations, limits frozen before the run |

## Results

**14 of 15 limits, fixed before the run, were met.** In one of 16 held-out scenarios a level deviated by 31.3 mm instead of at most 30 mm. The result stays as scored.

| Simulation, held-out | Limits (baseline) | Residuals and checks |
|---|---|---|
| Faults found, 672 of 28 types | 46.7 % | **96.6 %** |
| Correct alarms | 48.9 %, [with a caveat](docs/EVALUATION.md#the-baseline-is-weaker-than-it-had-to-be) | 99.4 % |

No forbidden output, no forbidden state transition and no interlock violation in 1,144 random runs.

| Control, median of 60 runs | PI | PI with feedforward |
|---|---|---|
| Deviation after a demand step | 14.2 mm | **3.7 mm** |
| Integral of the absolute error | 7.4 m s | **4.2 m s** |

| Measured data, 23 recordings of a real rig | Limits | Residuals |
|---|---|---|
| F1 | 0.758 | 0.755, **no advantage** |

Weak points: a slow valve (9 of 24 missed), a pressure transmitter with a scale error (13 of 24 missed), and the wrong cause for about a third of the flow meter faults FT101 and FT102.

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
- The fault types in the held-out runs were known during development. Only their values were new.
- The level switches never fail in the simulation. The interlock results depend on that.
- Controller and field device run in one process and talk through a local socket. Python on a desktop system gives no real-time guarantee.
- The Structured Text covers the state machine and the interlocks. It was compiled and compared in CI, never run on a PLC.
- Nothing here meets, or was checked against, IEC 61508 or IEC 61511.

## Documentation

[Architecture](docs/ARCHITECTURE.md) · [Process model](docs/PROCESS_MODEL.md) · [Control design](docs/CONTROL_DESIGN.md) · [Controller logic](docs/PLC_LOGIC.md) · [Communication](docs/COMMUNICATION.md) · [Faults and detection](docs/FAULT_MODEL.md) · [Validation protocol](docs/VALIDATION_PROTOCOL.md) · [Results](docs/RESULTS.md) · [Evaluation](docs/EVALUATION.md) · [Testing](docs/TESTING.md) · [Reference tables](docs/REFERENCE.md) · [Reproducibility](docs/REPRODUCIBILITY.md) · [Running it](docs/DEPLOYMENT.md) · [Security](docs/SECURITY.md) · [Changelog](CHANGELOG.md)

Developed with AI-assisted programming tools. Licence: [MIT](LICENSE).
