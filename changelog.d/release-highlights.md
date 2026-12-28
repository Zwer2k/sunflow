- **Heat pumps – please read before updating:** a new flow temperature control replaces the former heat pump control. SG-Ready and PV surplus for heat pumps are not part of this version and will come back in a later one; preheating is only shown, not carried out yet. A configured heat pump is removed on update (a copy of the previous configuration is kept). Supported are Rotex HPSU, Daikin Altherma and ECH₂O with RoCon controller; Elco AEROTOP SPLIT is a draft. It starts by learning only and writes nothing until you switch the control on. What to do is listed under 0.82.19.
- **Time-variable grid fees (§ 14a EnWG, module 3) and a fixed feed-in limit** (for example 60 %) can be entered; planning, prices and costs take them into account.
- **Batteries:** Sunflow learns the fixed loss while charging and charges from the grid in fewer hours at more power. The analysis shows the measured usable capacity month by month, and the plan explains why it holds the battery.
- **Cars:** "Now" charges at once at full power again. The plan no longer drops to a few amps between full-power stretches, and a car that rarely reports can be asked for fresh values when plugged in.
- **Better forecasts:** clear hours are recognised as clear, which helps PV planes with a short history most. Estimated exchange prices continue from the last published ones without a jump.
- **Analysis and settings:** electricity cost without a battery for comparison, hints on sensors that keep leaving gaps, and a log of every changed setting.
- **Own consumers** can be controlled by a power level as a number or steplessly.
- **Property page:** proposes the horizon from your measurements and reckons strings with different modules.
- **Fixed:** after a restart of a Sofar inverter the battery no longer stays idle; SolarEdge StorEdge no longer counts battery power as PV.

Thanks to [wrfz](https://github.com/wrfz) for the new heat pump control and to [gorbi87](https://github.com/gorbi87) for the SolarEdge reports.
