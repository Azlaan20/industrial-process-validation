# Process model

A pump lifts water from a reservoir into tank 1. A control valve lets it flow to tank 2. A demand valve lets it run back to the reservoir. The water is always the same, so the total volume can be checked.

![Schematic of the simulated process: reservoir, pump, tank 1, transfer valve, tank 2, demand valve, transmitters and switches](figures/schematic.svg)

The process is invented. No parameter comes from a real plant. The sizes are chosen so that a laboratory rig of this kind would be plausible.

## Equations

All quantities are in SI units. States: levels $h_1, h_2$, pump speed $n$, valve position $x$, reservoir volume $V_r$.

Volume balances:

$$A_1\dot h_1 = q_{in} - q_{12} - q_{leak,1} - q_{over,1}$$

$$A_2\dot h_2 = q_{12} + q_{dist} - q_{out} - q_{leak,2} - q_{over,2}$$

$$\dot V_r = q_{out} - q_{in}$$

**Pump.** With the affinity laws the pump head is $H_0 n^2 - k_p q^2$. The line needs $H_s + k_l q^2$. Both are equal at

$$q_{in} = \sqrt{\frac{H_0 n^2 - H_s}{k_p + k_l}}$$

Below $n = \sqrt{H_s/H_0} = 0.39$ the pump cannot lift the water. A check valve blocks backflow. The discharge pressure is $\rho g (H_0 n^2 - k_p q^2)$.

**Transfer valve.** Orifice equation with an equal-percentage characteristic that closes fully:

$$q_{12} = C_d A_v f(x)\sqrt{2g\,|h_1-h_2|}\;\mathrm{sign}(h_1-h_2),\qquad f(x) = \frac{R^x-1}{R-1}$$

Near zero level difference the square root has an infinite slope. The code uses $\Delta h/(\Delta h^2+\varepsilon^2)^{1/4}$ with $\varepsilon$ = 1 mm, which is the same within 0.01 % above 5 cm.

**Outlet and leaks.** Torricelli: $q = C_d A\sqrt{2gh}$.

**Overflow.** Above the rim at 1.0 m a weir term lets the water out. It counts as lost.

**Actuators.** The pump speed follows its command with a time constant of 0.8 s. The valve has 1.5 s and a largest speed of 0.25 per second.

## Parameters

| Symbol | Value | Meaning |
|---|---|---|
| $A_1$, $A_2$ | 0.060, 0.050 m² | tank areas |
| $C_d$ | 0.62 | discharge coefficient |
| $A_v$, $R$ | 9.7e-4 m², 20 | open valve area, rangeability |
| outlet area | 3.45e-4 m² | open demand valve |
| $H_0$, $H_s$ | 8.0 m, 1.2 m | shut-off head, lift |
| $k_p$, $k_l$ | 0.90e7, 0.989e7 s²/m⁵ | losses of pump and line |
| $\rho$, $g$ | 998 kg/m³, 9.81 m/s² | water at about 20 °C |
| $V_r(0)$ | 0.130 m³ | reservoir at the start |

At full speed the pump gives about 0.6 L/s. In normal operation about 0.3 L/s flows, so tank 1 would fill from 0.6 m to the rim in about 80 s if the valve closed.

## Assumptions

- Incompressible water at constant temperature. No inertia of the water in the pipes.
- Flat water surface, constant tank area, tank inlet above the water.
- Turbulent flow in every orifice, also at small openings.
- Leaks sit at the bottom of a tank. Leaked water does not return.
- Sensors have a first-order lag, a fixed delay for the flow meters, and white noise. Real sensors also have hysteresis and coloured noise.
- The level switches are ideal unless a switch fault is injected. Each is either right, dead or stuck on, see [fault model](FAULT_MODEL.md).

## Truth model and design model

| | Truth, `physics.py` | Design model, `design_model.py` |
|---|---|---|
| Used by | simulation, evaluator | controller, detection |
| Dynamics | tanks, actuators, sensors | static curves only |
| Parameters | up to ±10 % off, faults | nameplate values |
| Leaks, overflow, reservoir | yes | no |

## Checks

| Check | Result |
|---|---|
| Total volume over 6,000 steps with leaks, overflow and inflow | constant within 1e-12 m³ |
| Step 0.1 s against 0.01 s after 300 s | levels equal within 1 µm |
| Own fourth-order Runge-Kutta against SciPy `solve_ivp` with tolerance 1e-9 | equal within 10 µm |
| Draining of tank 2 against the closed solution $\sqrt{h(t)} = \sqrt{h_0} - ct/2$ | equal within 10 µm |
| Steady state | all flows equal |

All of them are tests in `tests/test_process.py`. They show that the equations are solved correctly. They do not show that the equations describe a real plant.
