# Architecture

```mermaid
flowchart LR
  subgraph field["Simulated field side"]
    plant["Plant (truth)<br/>physics.py"] --> sensors["Sensors and switches<br/>field.py"]
    sensors --> device["Remote I/O device<br/>watchdog, range check"]
    device --> plant
  end
  subgraph ctrl["Controller, scan 100 ms"]
    acq["1 Input checks"] --> logic["2 State machine,<br/>alarms"] --> out["3 Level control"] --> ilk["Interlocks"] --> write["4 Output write"]
  end
  device -- "Modbus TCP, 22 registers" --> acq
  write -- "Modbus TCP, 4 registers" --> device
  acq --> det["Fault detection<br/>advice only"]
  acq --> hist["Historian<br/>SQLite, buffered"]
  det -. "alarm message" .-> logic
  hmi["Operator screen"] -- "commands with role" --> logic
  acq --> hmi
  faults["Fault injector"] --> plant & sensors & device
  truth["Evaluator"] -.- plant
```

## Rules

| Rule | How it is kept | Checked by |
|---|---|---|
| Control and detection never see the truth | They import `design_model.py`, not `physics.py`, and get the process image only | `test_design_model_does_not_import_the_truth` |
| Detection cannot switch an output | It sets one alarm without a trip. A crash in it is caught | `test_detection_does_not_influence_control`, scenario R03 |
| Interlocks work without the rest | They read the process image only and act after the control step | scenarios S04, R03, H15 |
| The controller works without the HMI and historian | Both read from it. The historian has its own bounded buffer | scenario R02 |
| Same seed, same run | Time is a scan counter. Every random part has its own generator | `test_same_seed_same_run` |
| Real TCP and the in-memory link carry the same registers | One codec for both | `test_tcp_and_memory_give_the_same_run` |

## Two ways to run

**Deterministic.** `Simulation` advances plant, device, controller and detection in one loop as fast as the computer allows. Tests, scenarios and the evaluation use it. The registers go through the codec but not through a socket.

**Live.** `procval serve` runs the same loop against the wall clock. The controller reads and writes over a real Modbus TCP connection on localhost, and the operator screen shows the result. Controller and field device share one process but talk through the socket only.

The online replay has neither. It is a set of static files with recorded runs.

## Modules

| Part | Files |
|---|---|
| Process | `physics.py` (truth), `design_model.py` (what the controller knows), `field.py`, `faults.py` |
| Communication | `registers.py`, `link.py`, `modbus.py` |
| Controller | `plc.py` with `acquisition.py`, `supervisor.py`, `control.py`, `interlocks.py`, `alarms.py`, `commands.py`, `timers.py` |
| Analysis | `detect.py`, `historian.py` |
| Validation | `engine.py`, `scenarios.py`, `scenario_library.yaml`, `stochastic.py`, `control_study.py`, `metrics.py`, `evaluation.py`, `performance.py` |
| Operation | `live.py`, `api.py`, `web/`, `replay.py`, `cli.py`, `report.py` |
