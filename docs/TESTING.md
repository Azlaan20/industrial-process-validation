# Testing

```
uv run pytest -q -n auto --ignore=tests/test_browser.py
uv sync --group browser && uv run --group browser playwright install chromium
uv run --group browser pytest -q tests/test_browser.py
```

| File | Covers |
|---|---|
| `test_process.py` | conservation of volume, step size, independent integrator, closed solution, physical limits, separation of truth and controller |
| `test_plc.py` | timers, every state with every command, interlocks, alarm life cycle, roles, error in the scan |
| `test_data.py` | register maps, checksum against a published value, word order, every kind of bad frame, quality codes, historian |
| `test_control.py` | ranking of the controllers, decoupling, anti-windup, tuning rule, stability margins, metrics against a known curve |
| `test_detection.py` | isolation table, CUSUM, scoring rules, study plan |
| `test_scenarios.py` | all development and tuning scenarios, determinism, detection without influence on control |
| `test_modbus.py` | real sockets: same run as in memory, loss and return of the server, refused requests, garbage, two clients |
| `test_api.py` | real server: operation, roles, bad requests, headers |
| `test_browser.py` | Chromium: operation, replay, evaluation page, three widths, light and dark, keyboard, contrast |
| `test_evaluation.py` | freeze, refusal of a second run, comparison, summary follows from the stored runs |
| `test_docs.py` | generated tables, links, figures |

Held-out scenarios are deliberately **not** in the test suite. They run in `procval evaluate`.

## Requirements and tests

| Requirement | Test or scenario |
|---|---|
| Only listed transitions happen | `test_every_state_and_input_gives_an_allowed_transition`, standing check in every scenario |
| Outputs only in RUNNING | standing check in every scenario and every random run |
| High-high level stops the pump, also with a wrong transmitter | S04, H06, H15 |
| Lost level signal stops the process within 0.8 s | S01, S02, H05 |
| Lost flow signal does not stop it | S03 |
| Communication loss gives safe outputs, no automatic restart | C01, H12, `test_controller_stops_and_reconnects` |
| Old, repeated, swapped, broken data are refused | C03, C04, C05, `test_data.py` |
| Emergency stop wins, acknowledging does not clear it | R04, H16 |
| Restart of the controller needs a new start | R01, H13 |
| Failure of detection or historian has no effect on control | R02, R03, H15 |
| Operator limits and roles | R05, H16, `test_api.py` |
| Same seed gives the same run | `test_same_seed_same_run`, CI job `reproduce` |

## CI

| Job | What it does |
|---|---|
| quality | lock file, lint, format, strict types, generated tables, workflow lint |
| tests | Ubuntu and Windows with Python 3.11 and 3.13, branch coverage at least 85 % |
| reproduce | the complete held-out evaluation in four parts, compared run by run |
| structured-text | compiles the Structured Text and compares 200,000 scans |
| browser | Chromium tests |
| container | builds the image and operates the process in it |
| clean-install | wheel in an empty environment on Ubuntu and Windows |
| supply-chain | known vulnerabilities, secrets in the history, software bill of materials |
| CodeQL | Python, JavaScript, workflows |

## Faults that tests found during development

| Found by | Fault | Correction |
|---|---|---|
| Fault runs | flow sensors ignored a fouled valve, because they used the healthy parameters | the same parameters for plant and sensors |
| P controller at start | alarm "valve does not follow" compared with the raw command | comparison with the expected travel |
| Runs with ±10 % mismatch | false alarms of the curve residuals | commissioning step |
| Setpoint step | 14 % overshoot | setpoint weighting |
| Second Modbus client | took samples away from the controller | reading does not remove the block |
| Interruption in live operation | connection attempts slowed the scan | connection in its own thread |
| First start in live operation | alarm of the first scan stayed latched and forced FAULT | latching only when armed |
