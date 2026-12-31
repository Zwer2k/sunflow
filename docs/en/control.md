# Handing over control

[Deutsch](../steuerung.md) · **English**

After setup Sunflow only plans. The devices keep regulating themselves, and in shadow mode
Sunflow records what it would have done differently (Analysis → Shadow mode). Once the plan
looks right to you, you hand over control.

## Switching on

Under **Settings → Sunflow controls** (also with a click on the state at the top, e.g. "Preview"):

1. Every controllable device has its own switch: batteries, wallboxes, hot
   water, own loads and inverters that can curtail. A heat pump is in the list as well; Sunflow controls
   it in the mode "Learning + control", which you choose on its page ([more](settings.md#heat-pump)).
2. Switch on the devices Sunflow should control.
3. Switch on the main switch and confirm.

Sunflow only writes when the main switch **and** the device switch are on. A battery also needs a
passed [device test](installation.md#3-device-test). Below every device it says what Sunflow is doing
with it right now and why, with errors and warnings; for the battery also the current grid target. The
same line ("Now: …") is shown with the device itself under [Control](user-interface.md#control).

The main switch also exists in Home Assistant (entity "Sunflow steuert"), as well as one switch
per device. See [Sunflow integration](integration.md).

## What Sunflow does

Sunflow carries out the plan every minute. What you change takes effect right away: as soon as the new
plan is there (a few seconds) the devices follow it, as they do when a car is plugged in or control is
switched on or off.

- **Battery**: Sunflow applies the planned action, e.g. self-consumption, hold,
  charge from grid, or limited charging or discharging. On the Sofar this is power-exact via the
  passive mode window. Only what the device can do is planned (see [Supported devices](devices.md)).
  A planned partial discharge is energy for the quarter hour: every minute Sunflow spreads what is
  left of it evenly over the rest of the quarter hour. That keeps the grid draw steady; if the house
  needed less so far, the battery may give a little more afterwards. This applies only to devices that keep the
  discharge limit in RAM (Sofar passive mode); devices that store it in flash keep the plan's
  fixed limit.
- **Wallbox**: charges in the planned quarter hours and is locked otherwise. On PV surplus the
  charging current follows the sun. Wallboxes that can (e.g. go-e) are switched between 1 and 3 phases when needed.
- **More or less sun than planned**: Sunflow goes by what the meter shows now. More sun goes to the
  first load in the priorities up to its highest power, then to the next. Less sun is missing in the
  export first, then for the loads below the home battery, the lowest one first. Loads above the battery
  keep their power as long as there is enough sun for them; the battery then charges less. What the plan
  takes from the grid or the battery (e.g. in cheap night hours) does not depend on the sun.
- **Clouds**: when there is too little sun for the smallest power, the load goes on with it for three
  minutes before Sunflow stops it. After that it starts again once the sun has been enough for two minutes.
- **Surplus the plan did not expect**: when the PV forecast is off and power goes to the grid,
  the wallbox and loads with a current or power steps charge anyway, once the surplus lasts two
  minutes and they still need energy. The priority order and its conditions apply here too. A
  load with a battery condition (e.g. the car from 50 % home battery) that is met, or ranked above
  the battery, also counts the battery's charging power as surplus: the car then charges before
  the battery.
- **Hot water and own loads**: switched on and off, or power level or current set, as planned.
- **PV curtailment**: only for released systems and only when exporting costs money (negative
  feed-in tariff or above the grid-friendly limit). Sunflow never exceeds a limit the inverter already
  had (e.g. the grid operator's 70 %) and sets it again afterwards; while that limit cannot be read,
  curtailing waits. When the plan also charges a battery at another inverter, enough PV is left for it. If
  the battery does not take it, it is curtailed after five minutes and offered to the battery again an hour
  later. While PV is curtailed, the page "Control" says so at the top.

Values the device stores permanently in flash (e.g. operating mode) Sunflow only writes when they
change, and at most as often per day as the profile allows.

## Handing back and safeguards

- **Switching off**: when a device or the main switch is switched off, the device gets its previous
  state back right away: battery to self-consumption and its previous mode, wallbox with its previous
  current and phase mode, evcc to its previous mode, and a PV limit is lifted. Own loads without a
  control of their own (heating rod, socket) go off. While a device does not answer, it says "Not handed
  back yet" with what it still does; Sunflow tries again every minute. The same goes for a device you remove
  or disable: the settings then say that it is still open. A heat pump keeps what was written
  last; had Sunflow switched it off, Sunflow releases it again.
- **No current plan**: if the plan is older than 30 minutes or the App stops, Sunflow sets batteries to
  self-consumption, leaves wallboxes to their own logic and switches own loads off. Switched on again by
  hand, they stay on.
- **State of charge of the battery not readable**: loads follow the last plan for up to six hours, the
  battery runs in self-consumption. If a car comes or goes meanwhile, the wallbox regulates itself.
- **Without a controllable battery** there is no plan: wallboxes charge by their own logic, and Sunflow
  leaves own loads as they are. "Pause" always applies, also without a plan.
- **The grid meter reports nothing new**: some meters only send a value every few minutes. Meanwhile
  Sunflow does not move the charging power and the PV limit any further. If the meter shows exactly the same
  value for ten minutes, it counts as failed, and Sunflow goes by the plan alone.
- **Watchdog**: if the App does not respond for ten minutes, the Sunflow integration in Home
  Assistant hands the devices back itself and reports it under "Repairs" ([more](integration.md#watchdog)).
- **Home Assistant not reachable**: devices Sunflow talks to directly (Modbus, HTTP) get their own
  control back after 30 minutes.
- **A command does not arrive**: when Home Assistant shows a device as unavailable, Sunflow says so with the
  device and tries again every minute. Wallboxes that offer some switches only with a car plugged in show no
  error without one. If a stopped device still draws power after five minutes, Sunflow
  stops it once more and warns.
- **Other controllers**: while evcc controls the home battery itself (every battery mode except "normal"),
  Sunflow pauses, also when the App stops: evcc keeps it. If a wallbox is also
  controlled elsewhere (automation, schedule), switch that off there; changes by others are in the log.
- **Inverter restart**: on the Sofar the control values live in RAM only. After a restart the
  battery idles until Sunflow writes the values again in the next minute.

## Log

**Control → Log** shows every command Sunflow sends to controlled
devices: time, action, power, reason, the values written and errors reported by Home Assistant
(e.g. a Modbus exception). An error that repeats every minute appears only once. Also every write to
the heat pump (action "Heat pump", with value and reason); it can be filtered by too.

If someone else changes a setting of a controlled device, e.g. in the manufacturer's app, in an
automation, another App (e.g. Node-RED) or in Home Assistant, the log shows that too, with what Home Assistant knows about the
trigger. The log covers 14 days and is part of the data export.

## Changed settings

**Control → Changed settings** shows every change to the settings and every override in Control with
time, old and new value, for example another strategy or charge limit. It helps to find out later why
Sunflow worked differently on a day. It says when a change came from an action in Home Assistant, from
an AI assistant or from Sunflow itself (learned values, ended overrides); without a note it came from
the interface.

The list starts with the version that introduces it and covers 90 days. Of large values such as the
property scene it only says that they changed. It is part of the data export.

## Temporary overrides

Strategy, mode and target of loads can be changed for a while under
[Control](user-interface.md#control) without touching the settings. From Home Assistant
use the actions `sunflow_ems.set_strategy` and `sunflow_ems.set_consumer`.

There, each battery can be **held** for the chosen time (it gives nothing, PV may still charge it)
or left to run **on its own** (Sunflow only sends "auto", the battery runs its own
self-consumption). "As planned" ends that again. Batteries that cannot be held (GoodWe, Growatt) do
not offer "Hold".
