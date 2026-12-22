# Communication

Controller and field device talk Modbus TCP [1, 2] with `pymodbus`, on the loopback address only. The register map is in [REFERENCE.md](REFERENCE.md#modbus-registers).

| | Unit 1, field device | Unit 2, controller status |
|---|---|---|
| Read | function 4, complete block of 22 registers | function 4, 13 registers |
| Write | function 16, complete block of 4 registers | refused |
| Everything else | exception 1, 2 or 3 | exception 1 or 2 |

Operator commands are not accepted over Modbus at all. They need the HTTP interface with a role token.

## What a frame carries

Modbus TCP has no time stamp, no sequence number and no end-to-end check. The block adds them:

| Field | Purpose |
|---|---|
| `MAP_VERSION` | a changed register map is refused, not misread |
| `SEQ`, `SEQ_ECHO` | finds repeated, swapped and missing samples, and torn blocks |
| `T_MS` | finds old and future data |
| `CRC` | finds altered blocks |
| `SENSOR_OK` | the device's own view of each sensor |

A partial read is refused, because it could mix two samples.

## Checks on arrival

| Finding | Action | Counter |
|---|---|---|
| wrong length, checksum, version or echo | frame refused | `malformed` |
| same sequence number | refused | `duplicate` |
| lower sequence number or older time | refused | `out_of_order` |
| gap in the sequence | accepted, gap counted | `missing` |
| older than 1 s | refused | `stale_frame` |
| more than 0.2 s in the future | refused | `future_timestamp` |
| value outside the valid range, NaN, infinity | value not used, others are | `out_of_range` |

A missing value is held for 0.5 s and then BAD. Without a valid frame for 1 s interlock I4 switches the outputs off. After such an outage any sequence number is accepted, so a device that restarted can come back.

The connection itself comes back alone. The process does not: the operator has to acknowledge, reset and start.

![Age of the data, outputs and levels during and after an interruption of 30 seconds](figures/communication_recovery.png)

## Actuator commands

The device accepts only commands from 0 to 1 and a new sequence number. A repeated number does not feed its watchdog, so a frozen controller cannot keep the pump running.

## Two faults found by tests

- The first server handed each sample out once. A second Modbus client would have taken samples away from the controller. Now reading does not remove the block.
- A new connection attempt waited inside the scan for up to 0.3 s. The live link now connects in a separate thread.

## Not covered

Modbus TCP has no authentication and no encryption. That is why the port stays on localhost. OPC UA with certificates would be the usual next step and is not part of this project.

## References

1. Modbus Organization, "Modbus Application Protocol Specification V1.1b3", 2012.
2. Modbus Organization, "Modbus Messaging on TCP/IP Implementation Guide V1.0b", 2006.
