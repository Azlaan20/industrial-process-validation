# Control design

Tank 1 is controlled by the pump, tank 2 by the transfer valve. Both levels are integrators, so the plant itself does not settle after a change of flow.

## Controllers compared

| Name | Method |
|---|---|
| `open_loop` | fixed commands of the nominal operating point |
| `on_off` | pump and valve on or off with ±3 cm hysteresis |
| `p` | proportional, with the nominal command as offset |
| `pi` | proportional and integral, acts on the commands directly |
| `pi_ff` | PI that calculates flows, with feedforward and inverse actuator curves. This is the controller of the project |

## Tuning

For a tank with $A\dot h = q$ the gain from flow to level is the integrator $1/(As)$. The small lags of actuator, sensor and scan add up to about $\theta$ = 2 s. The SIMC rules [1] for an integrating process give

$$K_c = \frac{A}{\tau_c+\theta},\qquad T_i = 4(\tau_c+\theta)$$

| | $\tau_c$ | $K_c$ | $T_i$ | Phase margin | Gain margin |
|---|---|---|---|---|---|
| Tank 1 | 12 s | 4.29e-3 m²/s | 56 s | 68° | 10.8 |
| Tank 2 | 8 s | 5.00e-3 m²/s | 40 s | 65° | 7.7 |

Without the delay the closed loop is $As^2 + K_cs + K_c/T_i$ with a damping ratio of exactly 1, so the poles are real. The margins include the delay of 2 s and are calculated in `test_stability_margins`. They hold for the linear model. The simulation covers the nonlinear one.

$\tau_c$ was chosen on development runs: smaller values move the actuators more and gain little.

The plain `pi` controller uses the same rules, divided by the slope of the actuator curve at the nominal point. Its real loop gain therefore changes with the operating point.

## From flow to command

`pi_ff` asks for a flow and inverts the static curves of the design model:

$$n = \sqrt{\frac{H_s+(k_p+k_l)q^2}{H_0}},\qquad x = \log_R\!\left(1+\frac{(R-1)\,q}{C_dA_v\sqrt{2g(h_1-h_2)}}\right)$$

This makes the loop gain almost constant over the working range.

## Feedforward and decoupling

The flow through the valve leaves tank 1 and enters tank 2, so every move of the valve disturbs tank 1. The controller adds the measured transfer flow to the demand on the pump. It also adds the measured outlet flow to the demand on the valve. Both are filtered with 1 s. If a flow meter is lost, its term fades out and the integral takes over (scenario S03).

## Measured valve capacity

Second version, after scenario H11 of the first evaluation. A fouled valve passes less flow than its curve says. In the first version the integral corrected this by asking for more flow. When the restriction disappeared, the integral had to unwind, and tank 2 overshot by 31.3 mm.

The error is a **factor**, not an offset, so it now gets a factor. The controller compares the measured transfer flow with the flow of the design valve at the measured position and head:

$$c = \frac{q_{FT102}}{q_{design}(x_{ZT101},\,h_1-h_2)},\qquad x = f^{-1}(q/c)$$

$c$ is filtered with 2 s, limited to 0.3 to 1.3, and held while a signal is missing or the flow is too small. The upper limit of the integral is the largest flow the valve can pass now, so the integral stops when the valve is fully open.

The price: a wrong FT102, ZT101 or level now also acts through the capacity. Interlocks and alarms do not use it.

## Setpoint weighting

A PI controller on an integrator overshoots after a setpoint step even with real poles, because of its zero. The proportional part therefore sees only 60 % of a setpoint change at once and the rest through a filter with $T_i$. The first version did not do this and overshot by 14 %. Setpoints also move at most 2 cm/s.

## Restart after a pause

Every entry into RUNNING clears the integrals and starts the setpoints at the measured levels. After a pause of 30 s tank 2 had lost 155 mm. The levels came back with at most 3.2 mm (tank 1) and 1.0 mm (tank 2) above the setpoint (`test_restart_after_a_pause_has_no_bump`).

## Anti-windup

While an actuator is at its limit, the integral is corrected by $(u_{lim}-u)/T_i$ (back-calculation [2]). Without it the integral grows during a long step.

![Level and pump command for a large setpoint step with and without anti-windup](figures/anti_windup.png)

## Behaviour

![Levels of both tanks for on-off, P, PI and PI with feedforward during two setpoint steps and a demand step](figures/level_responses.png)

![Flows and actuator commands of the PI controller with feedforward during the same sequence](figures/flows_and_actuators.png)

![Deviation of tank 2 after the demand valve opens from 50 to 62 percent for P, PI and PI with feedforward](figures/disturbance_recovery.png)

Numbers: [RESULTS.md](RESULTS.md#controllers). Interpretation: [EVALUATION.md](EVALUATION.md#control).

## References

1. S. Skogestad, "Simple analytic rules for model reduction and PID controller tuning", Journal of Process Control 13 (2003), 291–309.
2. K. J. Åström, T. Hägglund, "Advanced PID Control", ISA, 2006.
