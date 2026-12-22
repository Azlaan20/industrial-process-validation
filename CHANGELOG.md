# Changelog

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
