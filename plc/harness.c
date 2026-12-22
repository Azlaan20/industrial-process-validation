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
  float pump, valve, h[2];
  HIGH_HIGH_data__ hh[2];
  SUPERVISOR_init__(&s, 0);
  OUTPUT_INTERLOCKS_init__(&k, 0);
  HIGH_HIGH_init__(&hh[0], 0);
  HIGH_HIGH_init__(&hh[1], 0);
  while (scanf("%d %d %d %d %d %d %d %d %d %d %d %d %f %f %f %f", &c, &t, &p, &z, &b[0], &b[1], &b[2], &b[3], &b[4], &b[5],
               &b[6], &b[7], &pump, &valve, &h[0], &h[1]) == 16) {
    s.CMD.value = c;
    s.TRIP.value = t;
    s.PERMISSIVE.value = p;
    s.PUMP_STOPPED.value = z;
    SUPERVISOR_body__(&s);
    for (int i = 0; i < 2; i++) {
      hh[i].SWITCH.value = b[i];
      hh[i].LEVEL.value = h[i];
      hh[i].LEVEL_GOOD.value = !b[5];
      HIGH_HIGH_body__(&hh[i]);
    }
    k.LSHH101.value = hh[0].ACTIVE.value;
    k.LSHH102.value = hh[1].ACTIVE.value;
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
