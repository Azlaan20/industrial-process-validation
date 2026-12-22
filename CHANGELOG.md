# Changelog

## 1.1.0, 2026-12-22

- The controller measures the valve capacity. This solves the scenario that failed in 1.0.0
- High level trip from switch or transmitter, one of two. Faults of the switches and twelve new scenarios
- Detector: test of slow valves, tighter pressure check, better separation of the flow meters, limits that grow with the distance from the commissioning point
- Baseline without false alarms at the start
- Plants with other equations, pairs of faults, second frozen protocol. The first result is unchanged
- Known step back: a worn pump is more often named as another fault

## 1.0.0, 2026-12-22

First version.

- Simulated two-tank process with a separate design model for control and detection
- PLC-style controller with state machine, alarms, interlocks and five level controllers
- Modbus TCP on localhost with time stamps, sequence numbers and checksums
- Fault injection, three detection strategies, historian
- 47 deterministic scenarios and a frozen held-out evaluation
- Operator screen, live on localhost and as a recorded replay
- Structured Text version of the state machine and the interlocks, compared by CI
- Test of the detection method on a public measured data set
