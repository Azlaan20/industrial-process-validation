(* IEC 61131-3 Structured Text version of the supervisory state machine and of the output interlocks.

   It mirrors src/procval/supervisor.py and src/procval/interlocks.py. The continuous integration compiles it with
   the open source compiler MATIEC and compares both versions scan by scan, see scripts/check_st.py.
   It has not been run on a PLC or in a vendor tool. The scan time is 0.1 s. *)

FUNCTION_BLOCK SUPERVISOR
  VAR_INPUT
    CMD : INT;            (* 0 none, 1 power on, 2 power off, 3 start, 4 hold, 5 stop, 6 reset *)
    TRIP : BOOL;
    PERMISSIVE : BOOL;
    PUMP_STOPPED : BOOL;
  END_VAR
  VAR_OUTPUT
    STATE : INT := 0;     (* 0 off, 1 initialising, 2 ready, 3 running, 4 hold, 5 stopping, 6 fault, 7 recovery *)
    ENABLED : BOOL := FALSE;
    REJECTED : BOOL := FALSE;
  END_VAR
  VAR
    IN_STATE : DINT := 0; (* scans since entry *)
    STABLE : DINT := 0;   (* scans with permissives true *)
    NEXT : INT;
    ACCEPTED : BOOL;
  END_VAR
  VAR CONSTANT
    INIT_STABLE : DINT := 20;
    INIT_LIMIT : DINT := 300;
    RECOVERY_STABLE : DINT := 50;
    STOP_LIMIT : DINT := 100;
  END_VAR

  NEXT := STATE;
  ACCEPTED := CMD = 0;
  IF PERMISSIVE THEN STABLE := STABLE + 1; ELSE STABLE := 0; END_IF;

  IF TRIP AND STATE <> 0 AND STATE <> 6 AND NOT (STATE = 1 AND IN_STATE < INIT_STABLE) THEN
    NEXT := 6;            (* a trip wins over every command *)
  ELSIF CMD = 2 AND (STATE = 1 OR STATE = 2 OR STATE = 6 OR STATE = 7) THEN
    NEXT := 0; ACCEPTED := TRUE;
  ELSE
    CASE STATE OF
      0: IF CMD = 1 THEN NEXT := 1; ACCEPTED := TRUE; END_IF;
      1: IF STABLE >= INIT_STABLE AND IN_STATE >= INIT_STABLE THEN NEXT := 2;
         ELSIF IN_STATE >= INIT_LIMIT THEN NEXT := 6;
         END_IF;
      2: IF CMD = 3 AND PERMISSIVE THEN NEXT := 3; ACCEPTED := TRUE; END_IF;
      3: IF CMD = 4 THEN NEXT := 4; ACCEPTED := TRUE;
         ELSIF CMD = 5 THEN NEXT := 5; ACCEPTED := TRUE;
         END_IF;
      4: IF CMD = 3 AND PERMISSIVE THEN NEXT := 3; ACCEPTED := TRUE;
         ELSIF CMD = 5 THEN NEXT := 5; ACCEPTED := TRUE;
         END_IF;
      5: IF PUMP_STOPPED THEN NEXT := 2;
         ELSIF IN_STATE >= STOP_LIMIT THEN NEXT := 6;
         END_IF;
      6: IF CMD = 6 AND NOT TRIP THEN NEXT := 7; ACCEPTED := TRUE; END_IF;
      7: IF STABLE >= RECOVERY_STABLE AND IN_STATE >= RECOVERY_STABLE THEN NEXT := 2; END_IF;
    END_CASE;
  END_IF;

  REJECTED := NOT ACCEPTED;
  IF NEXT <> STATE THEN
    STATE := NEXT; IN_STATE := 0;
  ELSE
    IN_STATE := IN_STATE + 1;
  END_IF;
  ENABLED := STATE = 3;
END_FUNCTION_BLOCK

(* High-high condition, one out of two: the level switch or a valid transmitter reading. *)
FUNCTION_BLOCK HIGH_HIGH
  VAR_INPUT
    SWITCH : BOOL;
    LEVEL : REAL;         (* m *)
    LEVEL_GOOD : BOOL;
  END_VAR
  VAR_OUTPUT
    ACTIVE : BOOL := FALSE;
  END_VAR
  VAR CONSTANT
    TRIP_LEVEL : REAL := 0.90; (* m *)
  END_VAR

  ACTIVE := SWITCH OR (LEVEL_GOOD AND LEVEL >= TRIP_LEVEL);
END_FUNCTION_BLOCK

FUNCTION_BLOCK OUTPUT_INTERLOCKS
  VAR_INPUT
    LSHH101, LSHH102,     (* outputs of HIGH_HIGH *)
    LSLL100, COMM_LOST, ESTOP, LEVEL_LOST : BOOL;
    ARMED : BOOL;
    RESET : BOOL;
    PUMP_IN, VALVE_IN : REAL;
  END_VAR
  VAR_OUTPUT
    I1, I2, I3, I4, I5, I6 : BOOL := FALSE;
    PUMP_OUT, VALVE_OUT : REAL := 0.0;
  END_VAR
  VAR
    KEEP : BOOL;
  END_VAR

  KEEP := ARMED AND NOT RESET;
  I1 := LSHH101 OR (I1 AND KEEP);
  I2 := LSHH102 OR (I2 AND KEEP);
  I3 := LSLL100 OR (I3 AND KEEP);
  I4 := COMM_LOST OR (I4 AND KEEP);
  I5 := ESTOP OR (I5 AND KEEP);
  I6 := LEVEL_LOST OR (I6 AND KEEP);
  PUMP_OUT := PUMP_IN;
  VALVE_OUT := VALVE_IN;
  IF I1 OR I3 OR I4 OR I5 OR I6 THEN PUMP_OUT := 0.0; END_IF;
  IF I2 OR I4 OR I5 OR I6 THEN VALVE_OUT := 0.0; END_IF;
END_FUNCTION_BLOCK

(* A program and a configuration, because the compiler expects a complete project. *)
PROGRAM MAIN
  VAR
    SUP : SUPERVISOR;
    HH1 : HIGH_HIGH;
    ILK : OUTPUT_INTERLOCKS;
  END_VAR
  SUP();
  HH1();
  ILK();
END_PROGRAM

CONFIGURATION CONFIG0
  RESOURCE RES0 ON PLC
    TASK SCAN(INTERVAL := T#100ms, PRIORITY := 0);
    PROGRAM INST0 WITH SCAN : MAIN;
  END_RESOURCE
END_CONFIGURATION
