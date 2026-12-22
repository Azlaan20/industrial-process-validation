# Controller logic

The controller is Python code that works like a PLC program: a fixed scan, no waiting, all timers count scans. It is not a PLC and has no real-time guarantee.

## Scan

One scan takes 100 ms of process time.

1. **Input.** Read the register block, check it, build the process image. Nothing later reads the link again.
2. **Logic.** Take at most one state command, update interlocks, alarms and the state machine.
3. **Control.** Calculate pump and valve commands. Outside RUNNING they are zero.
4. **Output.** Apply the interlocks and write the four output registers.
5. **Recording.** Events, counters and samples are read by the HMI and the historian after the scan.

An error in step 2 or 3 is caught, gives zero outputs in the same scan and raises the alarm CONTROLLER.

## State machine

```mermaid
stateDiagram-v2
  [*] --> OFF
  OFF --> INITIALISING: power on
  INITIALISING --> READY: data valid for 2 s
  INITIALISING --> FAULT: trip, or 30 s without success
  READY --> RUNNING: start
  RUNNING --> HOLD: hold
  HOLD --> RUNNING: start
  RUNNING --> STOPPING: stop
  HOLD --> STOPPING: stop
  STOPPING --> READY: pump stands still
  STOPPING --> FAULT: trip, or 10 s
  READY --> FAULT: trip
  RUNNING --> FAULT: trip
  HOLD --> FAULT: trip
  FAULT --> RECOVERY: reset, no trip left
  RECOVERY --> READY: data valid for 5 s
  RECOVERY --> FAULT: trip
```

INITIALISING, READY, FAULT and RECOVERY can also be powered off. The complete table is in [REFERENCE.md](REFERENCE.md#state-transitions).

- Outputs are enabled in RUNNING only.
- A trip wins over every command.
- There is no way from FAULT to RUNNING without a reset **and** a new start by the operator. Power off and on is the other way. It also needs a new start, and valid data for 2 s.
- A test runs all states with all commands and inputs. Another one shows that a random walk reaches every transition in the table and no other.

## Alarms

An alarm has a condition, a delay (on-delay timer), a hysteresis where the signal is analogue, and is latched or not. The table is in [REFERENCE.md](REFERENCE.md#alarms).

| Action | Effect |
|---|---|
| Acknowledge | marks the alarm as seen. It never clears it and never switches an output |
| Reset | clears a latched alarm if its condition has gone **and** it was acknowledged |

Before the controller is armed (OFF and INITIALISING) alarms do not latch. Otherwise the missing data in the very first scan would stop every start.

![State of the controller and alarms during an emergency stop with commands that come too early](figures/alarm_timeline.png)

## Interlocks

Six conditions switch outputs off after the control step, in the same scan. The level switches are independent of the level transmitters. Since the second version, I1 and I2 trip when the switch reports a high level **or** a good transmitter reads 0.90 m or more (one out of two). One dead switch no longer leaves the tank without protection. A transmitter that reads too high can now cause a trip without need.

**This does not cover a double failure.** With a dead switch and a transmitter that reads 30 % too low, neither channel sees the level, and the tank overflows. The same holds while the transmitter has no good value, although I6 stops the process after such a loss. The interlocks do not use the state machine, the alarms, the detection or the HMI. They latch until a reset after the condition has gone.

The field device has a second barrier: without a new command for 2 s its watchdog switches the outputs off, also when the controller is dead.

This is an educational simulation. It is not a safety function and says nothing about IEC 61508 or IEC 61511.

## Structured Text

[`plc/supervisor.st`](../plc/supervisor.st) contains the state machine, the high-level voting and the interlocks as IEC 61131-3 function blocks. CI compiles the file with the open source compiler MATIEC and feeds 200,000 scans with random inputs to both versions. Every output of every scan must be equal, and the inputs must reach every transition.

This checks the logic of these three blocks. It does not cover control, alarms or communication, and the file was never loaded into a PLC or a vendor tool.
