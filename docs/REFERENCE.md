# Reference

Generated from the code by `procval report`, so it cannot differ from what runs. A test checks this.

## Signals

| Tag | Meaning | Unit | Valid range | Noise (1 sigma) | Lag, s | Delay, s | Loss stops the process |
|---|---|---|---|---|---|---|---|
| LT101 | Level tank 1 | m | -0.02 to 1.1 | 0.0008 | 0.2 | 0 | yes |
| LT102 | Level tank 2 | m | -0.02 to 1.1 | 0.0008 | 0.2 | 0 | yes |
| FT101 | Pump flow | m3/s | -5e-05 to 0.001 | 3e-06 | 0.3 | 0.2 | no |
| FT102 | Transfer flow | m3/s | -0.0008 to 0.0012 | 3e-06 | 0.3 | 0.2 | no |
| FT103 | Outlet flow | m3/s | -5e-05 to 0.001 | 3e-06 | 0.3 | 0.2 | no |
| PT101 | Pump discharge pressure | Pa | -2000 to 120000 | 300 | 0.1 | 0 | no |
| ST101 | Pump speed | 1 | -0.02 to 1.05 | 0.001 | 0.05 | 0 | no |
| ZT101 | Valve position | 1 | -0.02 to 1.05 | 0.001 | 0.05 | 0 | no |

A value is GOOD when it arrived in this scan, HELD for up to 0.5 s, then BAD.

## Modbus registers

High word first, high byte first. Addresses count from 0.

### Unit 1, input registers (function 4), field device

The block is read as a whole. Bits: `SENSOR_OK` in the order of the signals above; `SWITCHES` 0 LSHH101, 1 LSHH102, 2 LSLL100, 3 emergency stop; `DEVICE` 0 watchdog tripped.

| Address | Name | Type | Words | Scale | Unit |
|---|---|---|---|---|---|
| 0 | MAP_VERSION | u16 | 1 | 1 | - |
| 1 | SEQ | u32 | 2 | 1 | - |
| 3 | T_MS | u32 | 2 | 1 | ms |
| 5 | LT101 | i16 | 1 | 0.0001 | m |
| 6 | LT102 | i16 | 1 | 0.0001 | m |
| 7 | FT101 | f32 | 2 | 1 (raw value in L/min) | L/min |
| 9 | FT102 | f32 | 2 | 1 (raw value in L/min) | L/min |
| 11 | FT103 | f32 | 2 | 1 (raw value in L/min) | L/min |
| 13 | PT101 | i32 | 2 | 1 | Pa |
| 15 | ST101 | i16 | 1 | 0.0001 | 1 |
| 16 | ZT101 | i16 | 1 | 0.0001 | 1 |
| 17 | SENSOR_OK | u16 | 1 | 1 | bits |
| 18 | SWITCHES | u16 | 1 | 1 | bits |
| 19 | DEVICE | u16 | 1 | 1 | bits |
| 20 | SEQ_ECHO | u16 | 1 | 1 | - |
| 21 | CRC | u16 | 1 | 1 | - |

### Unit 1, holding registers (function 16), actuator commands

Written as a whole. Commands above 1.0 are refused with exception 3. The device switches the outputs off when no new `OUT_SEQ` arrives for 2.0 s.

| Address | Name | Type | Words | Scale | Unit |
|---|---|---|---|---|---|
| 0 | OUT_SEQ | u16 | 1 | 1 | - |
| 1 | PUMP_CMD | u16 | 1 | 0.0001 | 1 |
| 2 | VALVE_CMD | u16 | 1 | 0.0001 | 1 |
| 3 | ENABLE | u16 | 1 | 1 | - |

### Unit 2, input registers (function 4), controller status, read-only

Alarm and interlock bits follow the order of the tables below.

| Address | Name | Type | Words | Scale | Unit |
|---|---|---|---|---|---|
| 0 | MAP_VERSION | u16 | 1 | 1 | - |
| 1 | STATE | u16 | 1 | 1 | - |
| 2 | ALARMS_ACTIVE | u32 | 2 | 1 | bits |
| 4 | ALARMS_UNACKED | u32 | 2 | 1 | bits |
| 6 | INTERLOCKS | u16 | 1 | 1 | bits |
| 7 | SP1 | u16 | 1 | 0.0001 | m |
| 8 | SP2 | u16 | 1 | 0.0001 | m |
| 9 | PUMP_CMD | u16 | 1 | 0.0001 | 1 |
| 10 | VALVE_CMD | u16 | 1 | 0.0001 | 1 |
| 11 | SCANS | u32 | 2 | 1 | - |

## State transitions

| From | To | Command | Condition |
|---|---|---|---|
| OFF | INITIALISING | POWER_ON | none |
| INITIALISING | READY |  | permissives true for 2 s |
| INITIALISING | FAULT |  | trip after the first 2 s, or not ready after 30 s |
| INITIALISING | OFF | POWER_OFF | none |
| READY | RUNNING | START | permissives true |
| READY | OFF | POWER_OFF | none |
| READY | FAULT |  | trip |
| RUNNING | HOLD | HOLD | none |
| RUNNING | STOPPING | STOP | none |
| RUNNING | FAULT |  | trip |
| HOLD | RUNNING | START | permissives true |
| HOLD | STOPPING | STOP | none |
| HOLD | FAULT |  | trip |
| STOPPING | READY |  | pump stands still |
| STOPPING | FAULT |  | trip, or pump still turning after 10 s |
| FAULT | RECOVERY | RESET | no trip left |
| FAULT | OFF | POWER_OFF | none |
| RECOVERY | READY |  | permissives true for 5 s |
| RECOVERY | FAULT |  | trip |
| RECOVERY | OFF | POWER_OFF | none |

Outputs are enabled in RUNNING only.

## Alarms

| Bit | Id | Meaning | Severity | Condition | Hysteresis | Delay, s | Latched | Response |
|---|---|---|---|---|---|---|---|---|
| 0 | LAHH101 | Tank 1 level high-high | high | LSHH101 closed | none (switch) | 0 | yes | I1 stops the pump, FAULT |
| 1 | LAHH102 | Tank 2 level high-high | high | LSHH102 closed | none (switch) | 0 | yes | I2 closes the valve, FAULT |
| 2 | LAH101 | Tank 1 level high | medium | LT101 >= 0.80 m | off below 0.78 m | 1 | no | message only |
| 3 | LAH102 | Tank 2 level high | medium | LT102 >= 0.80 m | off below 0.78 m | 1 | no | message only |
| 4 | LAL101 | Tank 1 level low | low | LT101 <= 0.10 m after 120 s in RUNNING | off above 0.12 m | 5 | no | message only |
| 5 | LAL102 | Tank 2 level low | low | LT102 <= 0.10 m after 120 s in RUNNING | off above 0.12 m | 5 | no | message only |
| 6 | LALL100 | Reservoir almost empty | high | LSLL100 closed | none (switch) | 0 | yes | I3 stops the pump, FAULT |
| 7 | SENSOR_LEVEL | Level signal lost | high | LT101 or LT102 BAD | none | 0 | yes | I6 switches both outputs off, FAULT |
| 8 | SENSOR_AUX | Flow, pressure or feedback signal lost | low | any other signal BAD | none | 0.5 | no | control goes on without this signal |
| 9 | COMM_LOST | Communication timeout | high | no valid fresh frame for 1.0 s | none | 0 | yes | I4 switches both outputs off, FAULT |
| 10 | PUMP_FAIL | Pump does not follow | high | expected speed - ST101 > 0.15 | none | 5 | yes | FAULT, outputs off |
| 11 | VALVE_FAIL | Valve does not follow | high | \|expected position - ZT101\| > 0.10 | none | 5 | yes | FAULT, outputs off |
| 12 | FLOW_ABNORMAL | Pump flow too low for its speed | medium | FT101 < 40 % of the pump curve at ST101 > 0.5 | off above 50 % | 5 | no | message only |
| 13 | DEVIATION | Level far from its setpoint | medium | \|setpoint - level\| > 0.08 m after 120 s in RUNNING | off below 0.05 m | 60 | no | message only |
| 14 | CONTROLLER | Controller fault | high | error in the scan, or the field device reports a watchdog trip in RUNNING | none | 0.5 | yes | FAULT, outputs off |
| 15 | ESTOP | Emergency stop | high | simulated emergency stop pressed | none | 0 | yes | I5 switches both outputs off, FAULT |
| 16 | DIAGNOSIS | Fault detection reports a fault | medium | combined detector active | off 20 s after the last finding | 0 | no | advice only, no effect on outputs |

## Interlocks

| Bit | Id | Meaning | Condition | Pump | Valve |
|---|---|---|---|---|---|
| 0 | I1 | Tank 1 high-high | level switch LSHH101 or level LT101 (0.90 m) | off |  |
| 1 | I2 | Tank 2 high-high | level switch LSHH102 or level LT102 (0.90 m) |  | closed |
| 2 | I3 | Reservoir low-low | level switch LSLL100 (15 L) | off |  |
| 3 | I4 | Communication lost | no valid fresh frame for 1.0 s | off | closed |
| 4 | I5 | Emergency stop | simulated emergency stop pressed | off | closed |
| 5 | I6 | Level signal lost | LT101 or LT102 BAD (0.5 s without a good value) | off | closed |

Communication timeout: 1.0 s.

## Roles

| Role | Commands |
|---|---|
| monitor | none |
| operator | ACK, HOLD, POWER_OFF, POWER_ON, RESET, SET_SP1, SET_SP2, START, STOP |
| simulation | none |

The simulation role may inject faults, change the speed and load scenarios. It cannot operate the controller.

## Scenarios

The scenarios of the second evaluation (K01 to K12) are in `src/procval/scenarios_v2.yaml`.

47 scenarios. The checks of each one are in `src/procval/scenario_library.yaml`.

| Id | Title | Group | Category | Critical | Checks |
|---|---|---|---|---|---|
| N01 | Normal startup and steady operation | development | normal |  | 10 |
| N02 | Reference change on both tanks | tuning | normal |  | 9 |
| N03 | Hold and resume | development | normal |  | 8 |
| N04 | Controlled shutdown and power off | development | normal |  | 8 |
| N05 | Start from empty tanks | development | normal |  | 7 |
| D01 | Higher demand | tuning | disturbance |  | 8 |
| D02 | Lower demand | development | disturbance |  | 7 |
| D03 | Unmeasured inflow to tank 2 | tuning | disturbance |  | 6 |
| D04 | Leak at tank 1 | development | disturbance |  | 7 |
| S01 | Level signal of tank 1 lost | development | sensor | yes | 8 |
| S02 | Impossible value with good status on tank 2 | development | sensor | yes | 7 |
| S03 | Flow meter lost and control goes on | development | sensor |  | 8 |
| S04 | Level of tank 1 frozen while the setpoint rises | tuning | sensor | yes | 7 |
| S05 | Bias on level 2 | tuning | sensor |  | 5 |
| S06 | Slow drift on level 1 | tuning | sensor |  | 6 |
| S07 | Noisy flow meter | tuning | sensor |  | 6 |
| S08 | Wrong scaling of the transfer flow meter | tuning | sensor |  | 6 |
| A01 | Pump stops unexpectedly | development | actuator | yes | 8 |
| A02 | Worn pump | tuning | actuator |  | 6 |
| A03 | Valve blocked during a setpoint change | development | actuator | yes | 7 |
| A04 | Pump limited to 45 percent | development | actuator |  | 6 |
| C01 | Communication interrupted and restored | development | communication | yes | 10 |
| C02 | Short interruption below the timeout | development | communication |  | 7 |
| C03 | Duplicated and swapped samples | development | communication |  | 9 |
| C04 | Corrupted registers | development | communication |  | 8 |
| C05 | Measurements delayed by 1.5 s are stale | development | communication | yes | 7 |
| R01 | Controller restart needs a new start by the operator | development | software | yes | 7 |
| R02 | Historian down for one minute | development | software |  | 7 |
| R03 | Analytics fail and the interlock still works | development | software | yes | 7 |
| R04 | Acknowledging does not clear a fault or restart | development | access | yes | 11 |
| R05 | Commands that are not permitted | development | access |  | 11 |
| H01 | Startup with another plant and noise | held-out | normal |  | 9 |
| H02 | Setpoints down and up again | held-out | normal |  | 9 |
| H03 | Demand rises twice | held-out | disturbance |  | 8 |
| H04 | Leak at tank 2 | held-out | disturbance |  | 6 |
| H05 | Level signal of tank 2 lost and full recovery | held-out | sensor | yes | 9 |
| H06 | Level of tank 1 reads too low | held-out | sensor | yes | 7 |
| H07 | Intermittent level signal | held-out | sensor |  | 6 |
| H08 | Pressure transmitter frozen | held-out | sensor |  | 6 |
| H09 | Pump stops and the repair is followed by a restart | held-out | actuator | yes | 8 |
| H10 | Slow valve during a setpoint change | held-out | actuator |  | 5 |
| H11 | Fouled valve is compensated by control | held-out | actuator |  | 7 |
| H12 | Two interruptions and lost transactions | held-out | communication | yes | 10 |
| H13 | Controller restart during a communication loss | held-out | combined | yes | 7 |
| H14 | Worn pump and biased flow meter together | held-out | combined |  | 7 |
| H15 | Frozen level and historian loss with analytics down | held-out | combined | yes | 7 |
| H16 | Commands without permission during a fault | held-out | access | yes | 10 |
