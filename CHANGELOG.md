# Changelog

## Unreleased

- Measured data: residuals with a relation that bends with the load, lasting alarms and combinations compared. None beats limits on averaged signals, which are now recommended for measured data

## 1.2.0, 2026-12-23

- Detector: wear of the pump and a wrong pressure transmitter are told apart by how the pressure changes with the flow. While it is unclear, both are named
- Third frozen protocol with four more limits, new seeds and ten fault types that were never used before: 28 of 28 limits met. The earlier results are unchanged
- The evaluation counts whether a trip was needed. The three runs without a trip in 1.1.0 did not need one
- Analysis of the measured SKAB data: still no advantage for residuals, averaged limits are better
- Known weakness: a constant error of the valve position sensor is found but named wrongly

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
