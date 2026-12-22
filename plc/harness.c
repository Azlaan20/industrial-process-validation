/* Feeds test vectors from stdin through the compiled function blocks and prints their outputs. */
#include <stdio.h>
#include "accessor.h"
#include "iec_std_lib.h"

TIME __CURRENT_TIME;
BOOL __DEBUG = 0;

#include "POUS.h"
#include "POUS.c"

int main(void) {
  SUPERVISOR_data__ s;
  OUTPUT_INTERLOCKS_data__ k;
  int c, t, p, z, b[8];
  float pump, valve;
  SUPERVISOR_init__(&s, 0);
  OUTPUT_INTERLOCKS_init__(&k, 0);
  while (scanf("%d %d %d %d %d %d %d %d %d %d %d %d %f %f", &c, &t, &p, &z, &b[0], &b[1], &b[2], &b[3], &b[4], &b[5],
               &b[6], &b[7], &pump, &valve) == 14) {
    s.CMD.value = c;
    s.TRIP.value = t;
    s.PERMISSIVE.value = p;
    s.PUMP_STOPPED.value = z;
    SUPERVISOR_body__(&s);
    k.LSHH101.value = b[0];
    k.LSHH102.value = b[1];
    k.LSLL100.value = b[2];
    k.COMM_LOST.value = b[3];
    k.ESTOP.value = b[4];
    k.LEVEL_LOST.value = b[5];
    k.ARMED.value = b[6];
    k.RESET.value = b[7];
    k.PUMP_IN.value = pump;
    k.VALVE_IN.value = valve;
    OUTPUT_INTERLOCKS_body__(&k);
    printf("%d %d %d %d%d%d%d%d%d %.4f %.4f\n", s.STATE.value, s.ENABLED.value, s.REJECTED.value, k.I1.value,
           k.I2.value, k.I3.value, k.I4.value, k.I5.value, k.I6.value, k.PUMP_OUT.value, k.VALVE_OUT.value);
  }
  return 0;
}
