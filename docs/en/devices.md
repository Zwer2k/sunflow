# Supported devices

[Deutsch](../geraete.md) · **English**

Sunflow works with profiles (`profiles/`): a profile says which entities of a Home Assistant
integration provide which values and how a device is controlled. Devices without an integration
are connected directly via Modbus TCP.

In Sunflow itself, **Settings → Integrations → “Which devices does Sunflow support?”** shows this list
with search and filters, and whether the integration is installed in your Home Assistant and the
profile in use. Devices Sunflow finds but cannot match to a profile are listed under **“Not
recognized”** with the reason and a **“Report device”** link that opens a prefilled form on GitHub.

## Legend

**Test status**

| Symbol | Meaning |
|---|---|
| ✅ | tested on real hardware |
| 🧪 | tested against a simulated device with the integration's entity keys, not yet on hardware |
| – | not applicable |

**Battery actions**

| Action | Meaning |
|---|---|
| Auto | self-consumption, the device regulates itself |
| Hold | do not discharge, PV may still charge |
| Charge | force charging, also from the grid |
| Discharge | force discharging, also into the grid |
| Limit charging / limit discharging | at most the planned power |

If a device cannot perform an action, Sunflow does not plan it or uses the closest one, e.g.
"Hold" instead of "Limit discharging". Without "Charge" there is no charging from the grid.

## Inverters and batteries

| Device | Connection | Profile | Measures | Battery actions | PV curtailment | Requirements | Measuring tested | Control tested |
|---|---|---|---|---|---|---|---|---|
| Sofar HYD-KTL (2nd gen.) | solax_modbus (Sofar plugin) | `solax_modbus/sofar` | PV per string, external PV, battery, grid, consumption, meters | all, power-exact (passive mode window) | – | Passive mode (set on takeover) | ✅ | ✅ |
| Sofar HYD-KTL (2nd gen.) without battery | solax_modbus (Sofar plugin) | `solax_modbus/sofar_without_battery` | PV per string, external PV, grid, consumption, meters | – | – | – | 🧪 | – |
| SolaX X1/X3 Hybrid Gen4/Gen5 | solax_modbus (SolaX plugin) | `solax_modbus/solax_gen4_5` | PV, battery, grid, consumption, meters | Auto, Hold, Charge, Discharge | – | Remote Control Mode 1 of the integration | 🧪 | 🧪 |
| Growatt SPH with battery (e.g. SPH 4000–10000TL3 BH-UP) | solax_modbus (Growatt plugin) | `solax_modbus/growatt_hybrid` | PV, PV per string, battery, grid (import minus export), consumption, meters | Auto, Charge, Discharge (VPP remote control) | – | VPP function (set by Sunflow on takeover and in the device test) | ✅ | ✅ (charge, auto) |
| Growatt MOD/MIN and SPH without battery | solax_modbus (Growatt plugin) | `solax_modbus/growatt_pv` | PV, PV per string, meters | – | – | – | ✅ | – |
| Deye micro inverters (e.g. SUN-M80G3) | solarman (HACS, davidrapan) | `solarman/deye_micro` | PV (AC), PV per input, meters | – | – | – | ✅ | – |
| Huawei SUN2000 with LUNA2000 | huawei_solar | `huawei_solar/sun2000_luna2000` | PV per string, battery, grid (with smart meter), meters | Auto, Hold, Charge, Discharge | yes | Installer login in the integration | 🧪 | 🧪 |
| Huawei SUN2000 without battery | huawei_solar | `huawei_solar/pv_only` | PV, PV per string, meters | – | yes | Curtailment: installer login | ✅ | 🧪 (curtailment) |
| SolarEdge StorEdge / Home Hub | solaredge_modbus (Core) | `solaredge_modbus/storedge` | PV, battery, grid (with meter), consumption (from AC power and meter), meters | all | – | Battery remote control (set on takeover) | 🧪 | 🧪 |
| SolarEdge without battery (all models, e.g. SE9K) | solaredge_modbus (Core) | `solaredge_modbus/without_battery` | PV, with a meter also grid and consumption (from PV and grid), meters | – | – | – | 🧪 | – |
| SolarEdge StorEdge / Home Hub | solaredge_modbus (HACS, binsentsu) | `solaredge_modbus/binsentsu_storedge` | PV, battery, grid (with meter), consumption (from AC power and meter), meters | all | – | Switch on battery and meter in the integration; check the maximum charge and discharge power on takeover (the integration does not provide them); charging from the grid needs an AC charge policy other than "Disabled" | 🧪 | 🧪 |
| SolarEdge without battery (all models) | solaredge_modbus (HACS, binsentsu) | `solaredge_modbus/binsentsu_without_battery` | PV, with a meter also grid and consumption (from PV and grid), meters | – | – | Switch on the meter in the integration | 🧪 | – |
| SolarEdge without battery (all models) | solaredge_modbus_multi (HACS, WillCodeForCats) | `solaredge_modbus_multi/without_battery` | PV, with Synergy per unit, with a meter also grid and consumption (from PV and grid), meters; several inverters one by one | – | – | – | 🧪 | – |
| SolarEdge StorEdge / Home Hub | solaredge_modbus_multi (HACS, WillCodeForCats) | `solaredge_modbus_multi/storedge` | PV, battery, grid (with meter), consumption (from AC power and meter), meters | all | – | Enable "Detect batteries" and "Storage Control" in the integration (meters are detected by default); charging from the grid needs an AC charge policy other than "Disabled" | ✅ | ✅ |
| Fronius Symo/Primo GEN24 Plus | fronius (Core) | `fronius/gen24` | PV, PV per string (with one inverter), battery, grid, consumption, meters | Auto, Hold, Limit charging, Limit discharging | yes | Enable Modbus TCP with battery control in the inverter; to curtail, enter "Max. AC power" in the parameters (rated power) | 🧪 | 🧪 |
| Fronius without battery (GEN24, Symo, Primo) | fronius (Core) | `fronius/without_battery` | PV, PV per string (with one inverter), with a meter also grid and consumption, meters | – | yes (GEN24 only) | To curtail: enable Modbus TCP in the inverter and enter "Max. AC power" in the parameters (rated power) | 🧪 | 🧪 (curtailing) |
| GoodWe ET/EH/BT | goodwe (Core) | `goodwe/hybrid` | PV, PV per string, battery, grid, consumption, meters | Auto, Charge, Discharge (full power only) | – | – | 🧪 | 🧪 |
| Kostal Plenticore plus / G3 | kostal_plenticore (Core) | `kostal_plenticore/plenticore` | PV per string, battery, grid, consumption | Auto, Hold | yes | – | 🧪 | 🧪 |
| Victron ESS (GX with Multi/Quattro) | direct, Modbus TCP | `modbus/victron_gx` | PV (MPPT and AC-coupled), battery, grid | Auto, Hold, Charge (full power only) | – | Enable Modbus TCP in the GX | 🧪 | 🧪 |
| E3/DC home power stations, all models (e.g. S10 E, S10 E Pro, S10 Mini, S10 X, Quattroporte) | e3dc_rscp (HACS, torbennehmer) | `e3dc_rscp/home_power_station` | PV, further inverters, battery, grid, consumption (calculated), meters | – | – | – | 🧪 | – |
| E3/DC home power stations, all models (e.g. S10 E, S10 E Pro, S10 X, S20 X Pro, E3/DC one) | e3dc (Core, from Home Assistant 2026.12) | `e3dc/home_power_station` | PV, battery, grid, consumption (calculated) | – | – | Turn on Modbus in the power station, protocol "E3DC" | 🧪 | – |
| Indevolt SolidFlex / PowerFlex (plug-in storage with PV inputs) | indevolt (Core) | `indevolt/indevolt` | PV, PV per input, battery, AC output, meters | Auto, Hold, Limit discharging, Charge, Discharge | – | – | 🧪 | 🧪 |
| Homevolt | homevolt (Core) | `homevolt/homevolt` | Battery | Auto, Hold, Charge, Discharge | – | Local Mode (Sunflow sets it, not stored) | 🧪 | 🧪 |
| Marstek Venus E / D / A (plug-in storage) | marstek_modbus (HACS, Modbus via RS485 gateway or Ethernet) | `marstek_modbus/venus` | Battery, AC power, meters | Auto, Hold, Charge, Discharge | – | RS485 control (Sunflow sets it) | 🧪 | 🧪 |
| Zendure SolarFlow / Hyper / AIO | zendure_ha (HACS, official) via the "Zendure Manager" device | `zendure_ha/manager` | Battery (all Zendure devices together) | Auto, Hold, Charge, Discharge | – | Home meter in the Zendure Manager for "Auto" (smart) | 🧪 | 🧪 |

Notes:

- **Flash values:** Huawei, GoodWe, Kostal, Victron and the operating mode of the Sofar store
  their settings permanently in flash. Sunflow only writes them when they change, and at most as
  often per day as the profile allows. Giving back (battery to self-consumption, lifting a
  curtailment) always works, also when that is used up.
- **Devices connected directly (Modbus TCP, HTTP):** If one does not answer, the others carry on as usual.
  When Home Assistant is out of reach for 30 minutes, they get their own control back.
- **SolarEdge:** The inverter sometimes drops the storage remote control command by itself: after a
  Modbus interruption of about 25 s or more (it comes back with its defaults) and when its status
  changes to MPPT while charging from the grid. The control log shows this as an outside change;
  Sunflow sets the command again with its next control step, usually within a minute.
- **SolarEdge with battery through HACS:** Both HACS integrations read the battery only once it is
  switched on in their options (WillCodeForCats: "Detect batteries", binsentsu: battery 1–3). Without
  that Sunflow may take the plant for one without a battery; the PV power is then too low while charging
  and too high while discharging.
- **SolarEdge with several batteries or meters:** Sunflow reads power and state of charge only from the
  first battery of an inverter. With several meters, check on takeover that "Grid" shows the meter at the
  house connection, and choose it there otherwise.
- **E3/DC:** Sunflow only measures the power station so far; without a battery Sunflow can control there is
  no plan. Control is only possible through `e3dc_rscp` and follows once it has been tried on a device: if
  you want to control it later, choose this integration right away. Only `e3dc_rscp` also measures a second
  inverter; with Home Assistant's own integration take it over as a device of its own. Take the power
  station over through one of the two integrations only, and of several in a farm either the farm controller
  or the single stations, not both.
- **Full power only:** GoodWe and Victron always charge or discharge at full power on command.
  Planning still uses the planned power; the next replan absorbs the difference.
- **Curtailment:** Sunflow only curtails systems released under "Sunflow controls", and only
  when exporting costs money (negative feed-in tariff, above the grid-friendly limit). Sunflow never
  exceeds a limit the inverter already had (e.g. 70 % set by the grid operator) and sets it again
  afterwards. Where the limit is kept in flash (Huawei, Kostal), Sunflow changes it only when the need lasts.
- **Hybrid inverters without a battery:** Many integrations create the battery's values even when none is
  connected; the state of charge then reads exactly 0 %. Sunflow then picks the profile without a battery where there
  is one. If the device was already taken over with a battery, or one is added later, the device's page under
  Settings → Devices offers to change it.
- **Sub-devices:** What an integration creates as part of a device (battery, meter, battery modules,
  for Huawei "Batteries" and "Power meter") counts for the device above it. Several Huawei inverters
  on one dongle (cascade) hang below each other in Home Assistant; Sunflow shows each as a device of
  its own, with the battery only on the one it is attached to.

## Meters

| Device | Connection | Profile | Measures | Measuring tested |
|---|---|---|---|---|
| Tibber Pulse (local) | tibber_local | `tibber_local/pulse` | grid import and export at the electricity meter, meter readings | ✅ |
| Electricity meter with IR reading head (EDL21/SML) | edl21 | `edl21/meter` | grid import and export at the electricity meter, meter readings; many meters send the power only after entering the PIN from the grid operator | 🧪 |
| HomeWizard P1 Meter | homewizard | `homewizard/p1` | grid import and export at the meter's P1 port, meter readings | 🧪 |
| powerfox poweropti | powerfox (cloud) | `powerfox/poweropti` | grid import and export at the electricity meter (about every minute), meter readings | 🧪 |
| inexogy (Discovergy) | discovergy (cloud) | `discovergy/meter` | grid import and export at the electricity meter, meter readings | 🧪 |
| Grid meter by hand | any sensors | `generic/grid_meter` | signed grid power or import and export apart, meter readings | 🧪 |
| Load meter by hand | any sensors (an extra meter, a template) | `generic/load_meter` | house consumption, meter reading | 🧪 |

If Sunflow does not recognize your meter (e.g. Tibber via the cloud, DSMR, P1 Monitor, Shelly 3EM
or a template sensor), add it under "Devices → Meters → Grid meter by hand": either one signed grid
power (import positive; optionally export positive) or import and export as two sensors, then Sunflow
computes import minus export. A meter takes precedence over the inverter's grid measurement; the
source can be changed under "Balance check".

## Wallboxes and loadpoints

| Device | Connection | Profile | Control | Phase switching | Vehicle release | Measuring tested | Control tested |
|---|---|---|---|---|---|---|---|
| evcc loadpoint (wallbox or heating rod) | evcc_intg | `evcc_intg/loadpoint` | mode "Now", "PV", "Off" (from evcc 0.316 "Now", "Smart", "Off"); evcc follows the PV surplus itself. When the plan buys only a part of the power: "Min+PV" | by evcc itself (in PV mode) | – | ✅ | – (not confirmed yet) |
| go-e Charger with API v2 (Gemini, HOME+, HOMEfix) | goecharger_mqtt | `goecharger_mqtt/charger` | charge/stop, charging current following PV surplus (amp, at most every 3 min) | 1 ↔ 3 phases by Sunflow (thresholds, delays, minimum interval, daily limit in the parameters) | charging card of the detected vehicle | ✅ | 🧪 (phases), otherwise – (not confirmed yet) |
| go-e Charger V4 via MQTT (without an extra integration) | mqtt (Core), switch on "MQTT Homeassistant" in the go-e app | `mqtt/goe_v4` | charge/stop, charging current following PV surplus (amp sent to the charger's MQTT topic, at most every 3 min). **The HACS integration goecharger_mqtt is recommended** (row above) | 1 ↔ 3 phases by Sunflow | – | 🧪 | 🧪 |
| go-e Charger with API v1 (HOME, older firmware) | goecharger (HTTP) | `goecharger/charger` | allow/lock charging, charging current every minute following PV surplus (amx, no flash writes) | – (fixed phases in the parameters) | – | – (not confirmed yet) | – (not confirmed yet) |
| Peblar Home / Business | peblar (Core) | `peblar/charger` | Charge/stop, current every minute | 1 ↔ 3 phases by Sunflow (if the installation allows) | – | – | – |
| NRGkick Gen2 | nrgkick (Core) | `nrgkick/charger` | Charge/pause, current every minute (0.1 A) | 1 ↔ 3 phases by Sunflow | – | – | – |
| OpenEVSE | openevse (Core) | `openevse/charger` | Charge/stop by override, current every minute | – | – | – | – |
| V2C Trydan | v2c (Core) | `v2c/charger` | Charge/pause, current every minute; switch off the wallbox's dynamic mode | – | – | – | – |
| Wallbox Pulsar, Commander, Copper | wallbox (Core, cloud) | `wallbox/charger` | Charge/pause, current at most every 5 min (cloud) | – | – | – | – |
| Lektrico | lektrico (Core) | `lektrico/charger` | Current by the dynamic limit every minute, 0 A stops | 1 ↔ 3 phases by Sunflow | – | – | – |
| Easee Home / Charge | easee (HACS, cloud) | `easee/charger` | Charge/pause, dynamic limit at most every 5 min (cloud) | 1 ↔ 3 phases by Sunflow (cloud setting, only on change) | – | – | – |
| KEBA KeContact P30 / P40 | keba (HACS, dannerph) | `keba/charger` | Charge/stop, temporary current (currtime) every minute | – | – | – | – |
| Heidelberg Energy Control, Amperfied connect | heidelberg_energy_control (HACS) | `heidelberg_energy_control/charger` | Charge/stop, current every minute (RAM); switch off the box's standby | – | – | – | – |
| Webasto / Ampure Unite, Vestel EVC04 | unite_ev_charger (HACS) | `unite_ev_charger/charger` | Charge/stop, current every minute; integration control mode "external" | 1 ↔ 3 phases by Sunflow | – | – | – |
| cFos Power Brain Wallbox | cfos_powerbrain (HACS) | `cfos_powerbrain/charger` | Charge/stop, current every minute (RAM) | 1 ↔ 3 phases by Sunflow | – | – | – |
| Mennekes AMTRON 4You / 4Business | mennekes_amtron (HACS) | `mennekes_amtron/charger` | HEMS current every minute, 0 A stops; box communication timeout 300 s | – | – | – | – |
| SMA EV Charger | smaev (HACS) | `smaev/charger` | Charge/stop by the session mode, current at most every 5 min | – | – | – | – |
| Fronius Wattpilot | wattpilot (HACS) | `wattpilot/charger` | Charge/stop (frc), current (amp) at most every 3 min | 1 ↔ 3 phases by Sunflow | – | – | – |
| Any OCPP 1.6 wallbox (ABB, Alfen, Easee, go-e, KEBA, Wallbox, Zaptec …) | ocpp (HACS) | `ocpp/chargepoint` | Maximum current as charging profile every minute, 0 A pauses | – | – | – | – |

go-e V4 via MQTT: the charger announces itself to Home Assistant but offers no entity for the charging current.
Sunflow therefore sends it straight to the charger, whose MQTT topic prefix has to be the default
`go-eCharger`. Sunflow cannot read the current set before: on hand-back it sets the largest current of the
device data. Do not take over the same charger through `goecharger_mqtt` as well.

The car's state of charge: Sunflow takes it from the car's integration (Settings → Vehicles). If
the car has no such sensor, the state of charge the wallbox reports counts. Only wallboxes that get
it from the car can do that: evcc, EEBUS and OCPP wallboxes with ISO 15118 (enable the measurand
"SoC" in the OCPP integration). Ordinary AC wallboxes do not know it.

Several cars at one wallbox: add each one under Settings → Vehicles with its own state of charge
sensor and assign it to the wallbox under Settings → Charging. The field "Vehicle state of charge"
of the wallbox takes only one sensor; it disappears once vehicles are assigned to the wallbox and no
sensor is chosen there.

Phase switching (go-e, wallbox parameters): for a planned fixed power (e.g. from the grid)
Sunflow chooses the phases immediately. For PV surplus the average of the last minutes decides:
switching up to 3 phases only after the switch-up delay and only if the plan also expects enough
for the next quarter hour; switching down faster, so that no grid power flows. Minimum interval
and daily limit prevent flapping in changeable weather. When handed back, the wallbox gets its
previous phase mode again.

Charging current of the go-e: Sunflow sets the "Requested current" (`amp`), as evcc does with API
v2 – firmware 56.x does not take the temporary current `amx`. Because the go-e keeps this value,
Sunflow changes it at most every 3 minutes (parameter `current_interval_min`) and restores the
previously set current as soon as the wallbox regulates itself or is handed back. The maximum
current of the go-e is taken from its configured maximum (`ama`, e.g. 32 A for a 22 kW wallbox)
and can be overridden in the parameters. The car's maximum charging power single-phase and
three-phase (Settings → Vehicles, e.g. Fiat 500e: 7.4 kW / 11 kW) limits the current further and
is used for planning.

Protect the 12 V battery (Settings → Vehicles): some cars, e.g. the Fiat 500e, drain their 12 V
auxiliary battery when they stay plugged in for a long time without charging. With a voltage
sensor from the car's integration Sunflow monitors it while the car is plugged into the wallbox.
Below the configured limit (default 12.2 V) the wallbox charges for the configured time (default
5 min) at minimum current and – if it can switch – single-phase; the car then also tops up the
12 V battery. Afterwards the plan applies again. It starts again at the earliest after the pause
(default 60 min), so that a rarely updated sensor does not trigger constantly. If the wallbox is
charging according to plan anyway, that continues. An evcc loadpoint charges in "Min+PV" mode for
this (from evcc 0.316 "Smart" with "always charge"). Only effective while Sunflow controls the wallbox.

### Directly over Modbus TCP

For wallboxes without a suitable integration Sunflow talks to the wallbox itself (Settings →
Devices → Connect directly). The registers come from evcc's drivers. If a wallbox keeps remote
mode only with regular writes, Sunflow writes them while it controls; afterwards the wallbox
falls back to its safe current.

| Device | Profile | Control | Phase switching | Requirements | Measuring verified | Control verified |
|---|---|---|---|---|---|---|
| ABB Terra AC | `modbus/abb_terra_ac` | Charging current every minute (mA), 0 A pauses | – | Enable Modbus TCP in the TerraConfig app | – | – |
| Alfen Eve Single / Double | `modbus/alfen_eve` | Current every minute, renewed every 20 s (validity time) | 1 ↔ 3 phases by Sunflow | Licence "Active Load Balancing", data source "Energy Management System" | – | – |
| Webasto Next / Ampure Unite (new) | `modbus/webasto_next` | Current every minute, life bit every 5 s | – | – | – | – |
| Vestel EVC04, Webasto/Ampure Unite, E.ON vBox | `modbus/vestel_evc04` | Current every minute, alive register every 5 s | 1 ↔ 3 phases by Sunflow (firmware ≥ 3.187) | – | – | – |
| KEBA KeContact P30 c/x | `modbus/keba_p30` | Charge/stop, current every minute (mA), failsafe every 20 s | – | Enable Modbus with the DIP switches or the web interface | – | – |
| Bender CC612/CC613 (Mennekes AMTRON Professional, Webasto Live, Garo, Ensto …) | `modbus/bender_cc613` | Current every minute, 0 A pauses | – | Enable "Modbus TCP Server for energy management systems" | – | – |
| Mennekes AMTRON Xtra / Premium (HCC3) | `modbus/mennekes_hcc3` | Current every minute, 0 A stops | – | – | – | – |
| Phoenix Contact EV-ETH (Wallbe, ESL Walli, E3/DC Easy Connect, Compleo Pro) | `modbus/phoenix_ev_eth` | Charge/stop (coil), current every minute | – | DIP switch 10 on | – | – |
| Compleo eBox Solo / Duo, SENEC.Wallbox, Neoom | `modbus/compleo_ebox` | Power limit in 100 W steps every minute | – | – | – | – |
| cFos Power Brain Wallbox (direct) | `modbus/cfos_powerbrain` | Charge/stop, current every minute (0.1 A) | 1 ↔ 3 phases by Sunflow | Port 4701 | – | – |
| Amperfied connect.home / connect.solar | `modbus/amperfied_connect` | Current every minute (0.1 A), standby off | – | – | – | – |

### Over EEBUS

EEBUS wallboxes (Elli Charger Connect/Pro, Porsche, EVBox Livo, Kontron/Steca and others) are
controlled through the separate App "Sunflow EEBUS". Only that App runs in the host network,
because EEBUS finds devices by mDNS; Sunflow itself stays in the normal App network. Install it,
enter its SKI in the wallbox's app, then choose "EEBUS Wallbox" under Devices → Connect directly
and pair the wallbox found. The first time Sunflow shows a key to enter in the EEBUS App's
configuration under "token": without it the App answers nobody, so no other App can steer the
wallbox. If the wallbox is in another network segment (VLAN) mDNS does not reach, enter its SKI and
IP under "Wallbox in another network segment".

| Device | Profile | Control | Phase switching | Requirements | Measuring verified | Control verified |
|---|---|---|---|---|---|---|
| EEBUS wallbox | `eebus/wallbox` | Current per phase every minute (OPEV), 0 A pauses; the car's state of charge when it reports it | – | App "Sunflow EEBUS" | – | – |

## Vehicles

A car can be set up by hand (choose its SoC, plugged-in and 12 V sensors) or taken over from an
integration (Settings → Vehicles → Source). A vehicle profile then finds its values itself; any
entity can be replaced by your own, e.g. an OBD dongle. The standard is `design/vehicle.md`.

Per car you can also set (Settings → Vehicles → Charging):

- **Minimum SoC:** below it the car charges at once up to it, from the grid if need be.
- **Unknown state of charge:** while the car reports nothing, Sunflow counts from empty since it was
  plugged in. Once the car takes no more although released (10 minutes after charging, 12 minutes
  without starting at all), it counts as full. It may therefore charge beyond its target, up to 100 % or
  its own limit. Without a battery capacity the wallbox regulates itself; "Pause" still applies.
- **Phases of the on-board charger and smallest charge current:** together with the wallbox the
  larger minimum, the smaller maximum and the fewer phases apply. Without an entry Sunflow measures the
  phases: if the car charges for 30 minutes with the power of fewer phases than the wallbox gives, that counts.
- **Resuming after a charging pause costs** (2 kWh by default): meant is charging that stops
  completely and starts again later, not a phase switch or a lower current. After such a pause the
  car often heats its battery again. The plan pauses charging only where that saves more than this
  energy at the tariff price (without the grid signal); otherwise the car keeps charging at the
  smallest current. While it is charging, going on costs nothing. 0 allows any pause.
- **Overhead while charging** (300 W by default): for as long as the car charges, its electronics
  and battery heating draw power on top, whatever the charging power. Slow charging over many
  hours loses more of it, so the plan prefers charging shorter at full power over long at a few
  amps.
- **Extra wear at full charging power** (0.5 ct/kWh by default): fast charging ages the battery a
  little more. The amount applies per kWh at full power and falls with the power down to 0. The
  higher it is, the more the plan charges with less power when there is time. With AC charging the
  effect is small; the value is an estimate.
- **Charge limit in the car:** caps the target in the plan, as the car stops there itself.
- **Allow commands to the car** (off by default): Sunflow sends them at most as often as the profile
  allows. With **Write the target into the car as its charge limit** Sunflow sets the car's limit to
  the target; recommended is to leave the car at 100 % and stop at the target through the wallbox.
  After unplugging, or when Sunflow no longer controls the wallbox, the car gets its own limit back.
- **Wake:** if the car does not charge although allowed, Sunflow tries up to six times after 30 s
  (the wallbox if its profile can, else “Wake” and “Start charging” to the car), then warns. If there is no
  way to wake the car, the warning comes after the same time (some 12 minutes): usually a charge limit or a
  departure time set in the car keeps it from charging.
- **Fetch fresh values when plugged in** (off, with commands allowed): for cars whose cloud rarely
  reports. When the SoC is older than the plug-in at the wallbox, Sunflow wakes the car once per
  plug-in, but not with the 12 V battery below its limit. The vehicle view shows a car as plugged in
  by the wallbox, even while the car itself still reports "no".

| Car | Integration | Profile | Values | Commands | Verified |
|---|---|---|---|---|---|
| Renault / Dacia | renault | `renault/vehicle` | SoC, range, plugged in, charging, charge limit, charge power, odometer | charge limit, start, stop | – |
| Tesla (Fleet API) | tesla_fleet | `tesla_fleet/vehicle` | SoC, range, plugged in, charging, charge limit, charge power, odometer, max. current | charge limit, start, stop, current, wake | – |
| Tesla (Teslemetry) | teslemetry | `teslemetry/vehicle` | SoC, range, plugged in, charging, charge limit, charge power, odometer, max. current | charge limit, start, stop, current, wake | – |
| Tesla (Tessie) | tessie | `tessie/vehicle` | SoC, range, plugged in, charging, charge limit, charge power, odometer, max. current | charge limit, start, stop, current, wake | – |
| Volvo | volvo | `volvo/vehicle` | SoC, range, plugged in, charging, charge limit, charge power, odometer, capacity, max. current | read only | – |
| Audi (Audi connect) | audiconnect (HACS) | `audiconnect/vehicle` | SoC, range, plugged in, charge limit, charge power, odometer, max. current | charge limit, start, stop, wake | – |
| BYD | byd_vehicle (HACS) | `byd_vehicle/vehicle` | SoC, range, plugged in, charging, charge power, odometer | start | – |
| Cupra / SEAT (We Connect) | cupra_we_connect (HACS) | `cupra_we_connect/vehicle` | SoC, range, plugged in, charge limit, charge power, odometer | charge limit, start, stop | – |
| Ford (FordPass) | fordpass (HACS) | `fordpass/vehicle` | SoC, range, charge limit, charge power, odometer | charge limit, start, stop, current, wake | – |
| Kia / Hyundai (Kia Uvo) | kia_uvo (HACS) | `kia_uvo/vehicle` | SoC, range, plugged in, charging, charge limit, charge power, odometer | charge limit, start, stop, wake | – |
| Mercedes-Benz (mbapi2020) | mbapi2020 (HACS) | `mbapi2020/vehicle` | SoC, range, charging, charge limit, charge power, odometer | read only | – |
| Stellantis: Peugeot, Opel, Citroën, DS, Vauxhall; Fiat, Abarth, Jeep, Alfa Romeo, Maserati (Uconnect, beta) | stellantis_vehicles (HACS) | `stellantis_vehicles/vehicle` | SoC, range, plugged in, charging, charge limit, odometer | charge limit, start, stop, wake; via Uconnect only start, wake | – |
| Fiat, Abarth, Jeep, Alfa Romeo, Maserati … (Uconnect) | uconnect (HACS) | `uconnect/vehicle` | SoC, range, plugged in, charging, odometer, 12 V | start, wake | – |
| Polestar | polestar_api (HACS) | `polestar_api/vehicle` | SoC, range, plugged in, charging, charge limit, charge power, odometer | read only | – |
| smart #1/#3/#5 | smarthashtag (HACS) | `smarthashtag/vehicle` | SoC, range, charge limit, charge power, odometer, 12 V | charge limit, start, stop | – |
| Tesla (Tesla Custom) | tesla_custom (HACS) | `tesla_custom/vehicle` | SoC, range, plugged in, charging, charge limit, charge power, odometer | charge limit, start, stop, current, wake | – |
| Volkswagen (We Connect) | volkswagencarnet (HACS) | `volkswagencarnet/vehicle` | SoC, range, plugged in, charge limit, charge power, odometer | charge limit, start, stop | – |
| VW-Konzern (VAG Connect) | vag_connect (HACS) | `vag_connect/vehicle` | SoC, range, plugged in, charge limit, charge power, odometer, 12 V, max. current | charge limit, start, stop, current, wake | – |
| Zeekr | zeekr_ev (HACS) | `zeekr_ev/vehicle` | SoC, range, plugged in, charging, charge power, odometer, 12 V | charge limit, start, stop, wake | – |
| Škoda (MySkoda) | myskoda (HACS) | `myskoda/vehicle` | SoC, range, plugged in, charging, charge limit, charge power, odometer | charge limit, start, stop, wake | – |

## Heat pumps

| Device | Connection | Profile | Measures | Control | Requirements | Measuring tested |
|---|---|---|---|---|---|---|
| Rotex HPSU, Daikin Altherma, ECH₂O (RoCon controller) | Daikin Heat Pump Control (HACS), device "Daikin CAN", plus "Daikin UART" | `daikin_heat_pump_control/rocon` | Flow, flow peak, return, effective flow setpoint, heat output, outside temperature, operating mode, mode of operation, bypass valve, compressor, error code; with UART also the indoor unit's flow, compressor current and speed | "learning only": flow target computed; "learning + control": with heating circuit function "fixed" Max T-Vorlauf, with "weather dependent" heating curve, Raumsoll 1 and Max T-Vorlauf; room thermostat block | Integration with the CAN bus; bridge firmware on the ESPs | 🧪 |
| Elco AEROTOP SPLIT M-CR(X)/M-R(X) (controller of the Ariston group, Energy Manager) | ebusd via MQTT (devices "energymgr" and "heatpump") | `mqtt/ebusd_elco_aerotop` | Flow, return, effective flow setpoint, outside temperature, state, type of temperature control, compressor (frequency), flow rate (heat from it), inverter power, heating curve, room setpoint, error code | Draft: "learning only"; "learning + control" with "fixed flow temperature" through T Soll Z1 – not yet checked on the device, "weather dependent" follows | ebusd with MQTT discovery, writing enabled; the controller's room influence 0 | 🧪 |

The integration [Daikin Heat Pump Control](https://github.com/wrfz/daikin-heat-pump-control) creates one
device per bus: "Daikin CAN" (RoCon, read and write) and "Daikin UART" (indoor unit, read only), both
below their bridge, plus "Daikin Heat Pump" with the values of the water side (heat output, flow peak).
Sunflow recognizes the CAN device and adds it; it reads the water side and the UART device of the same
entry along with it. Flow, return and TVBH come from the bus chosen in the integration under "Flow and
return (CAN/UART)". The entities' keys (end of the
`unique_id`) and the states (`heating`, `hot_water`, `e9001` …) do not depend on the language.

- **Compatibility:** Every minute Sunflow checks each role of the profile: entity present and enabled,
  matching type (e.g. select), unit, every state it reacts to, and for Max T-Vorlauf that the range
  covers the limits and the step is at most 0.5 K. If a required role is missing or does not fit, the
  device is **not compatible**: Sunflow does not use it and names the reason in the summary and the log
  (e.g. "key max_target_flow_temp missing"). A missing optional role only disables that function. When
  adding the device Sunflow enables disabled entities the profile needs.
- **Not reachable:** While all entities are unavailable (bridge away), Sunflow waits and writes
  nothing until they are back.
- **Device not found:** If the integration was deleted and added again, add the device again; what
  was learned then starts anew.
- **States and recording:** Every minute Sunflow reads operating mode, mode of operation, HK function,
  bypass valve, room thermostat and error code and stores the means with the states every 5 minutes
  (table `heat_pump_samples`, kept for a year; part of the export). Only this counts as **valid
  heating**: mode heating/setback/automatic, mode of operation heating, bypass valve at 0 % for
  10 minutes, no after-run (10 minutes after hot water or defrosting), no room thermostat block, no
  fault (error code starting with E; warnings with W do not count), with "weather dependent" the outside
  temperature is not above the heating limit, and the device is reachable and compatible. Only then does
  Sunflow control and learn. While the HPSU limits the flow itself (flow setpoint more than 0.5 K below Max
  T-Vorlauf for longer than 5 minutes, with "weather dependent" below the value of its heating curve; e.g.
  T-Vorlauf Tag or Nacht), Sunflow lowers from that value; a higher one is not written, it would have no
  effect. The log names unknown states, the start and end of a fault, the block on and off and the start
  of the HPSU limiting the flow; `GET /api/v1/heat_pump/status` and Settings → Heat pump show the
  current state.
- **Mode off / learning only / learning + control:** From the room setpoint (thermostat "Haus") and the
  room temperature Sunflow computes a flow target and shows it (Settings → Heat pump, attributes of the
  thermostat). With "learning only" (default) nothing is written to the heat pump; "learning + control"
  switches writing on (Settings → Heat pump); with "off" Sunflow neither learns nor records. With heating
  circuit function "weather dependent" Sunflow sets the HPSU's heating curve (Raumsoll 1 = room setpoint,
  slope so that its flow setpoint is the set value, Max T-Vorlauf = upper limit), only in operating mode
  "heating" (details: [Settings](settings.md)).
- **Writing:** The integration writes only while it is master at the bridge and reports an error
  otherwise; Sunflow then takes the value back and tries again later.

Sunflow no longer supports the former ESPHome components (`daikin_rotex_can`, `daikin_rotex_uart`). A
device added with them is removed from the configuration on update, with everything referring to it (the
previous configuration stays as `config.v<n>.json`, `<n>` being its version); add the heat pump again through the integration.

## Own loads

Devices Sunflow does not detect by itself are added in the settings under "Devices → Custom
loads". Power, meter and temperature are optional.

| Type | Profile | Control | Typical devices | Control tested |
|---|---|---|---|---|
| On/off | `generic/switch` | switch (switch, input_boolean) | Shelly, smart plug, e-bike charger | 🧪 |
| Power levels | `generic/stepped` | select with levels in W/kW | ESPHome heating rod with levels | 🧪 |
| Power levels as a number | `generic/level_number` | number: 0 = off, 1, 2, 3 …, power per level entered by hand | heating rod controller that takes the level as a value | 🧪 |
| Stepless power | `generic/setpoint` | number giving the power (e.g. 0–100 % or 0–3000 W) | stepless heating rod controller | 🧪 |
| Relay per phase | `generic/relays` | 1–3 switches, one per phase, with equal power | heating rod with 1–3 elements | 🧪 |
| Target current | `generic/current` | number in A, optional switch | wallbox or heating rod with adjustable current | 🧪 |
| Only measure | `generic/meter` | none – power measurement (sensor), optional meter | stove, washing machine, dryer, dishwasher | – |

The **energy demand per day** is what the load should get every day, e.g. 3 kWh for a pool pump. Sunflow
plans it at the cheapest times; what it already got today counts. The day lasts until midnight, with
**Ready by** from one time to the next. If it is empty, Sunflow learns the need from the power
measurement or the meter. Without a power measurement it counts the full power for as long as Sunflow
has the load switched on.

Sunflow does not switch "Only measure" on its own. From the hourly values of the last 8 weeks it learns how
much the device uses per day, on how many days it runs and at which hour usually (workdays and
weekends separately); shown under Analysis → Learning. The devices enter the consumption forecast
individually once there are 14 days of data and the forecast would have been better that way on the
last five days than with the house as a whole.

For appliances you start yourself there is **Show the cheapest start time**: from the 5-minute values
of the last 10 days Sunflow learns a typical run (energy and duration, from two runs on). Planning →
Controllable consumers then shows when it costs least within the next 24 hours, and what it would
cost now. In Home Assistant a sensor and a binary sensor per appliance show it (see
[Sunflow integration](integration.md)), e.g. for a message to your phone.

If Home Assistant can start the appliance (e.g. through Home Connect), choose the button, script or switch for it
under **Remote start**. Sunflow still never starts it by itself: you fill it, allow the remote start on the
appliance and ask for that one run with "Start when cheapest" (or with the switch in Home Assistant), with a
"finished by" time if you like. At the cheapest time Sunflow triggers the start once; if the appliance does not run
10 minutes later, it says so. If you start it yourself before, the run is dropped. While Sunflow does not control,
it starts nothing.

While an appliance runs, the plan reckons with what it still needs according to its last runs. This applies only to
appliances with at least three runs for which, comparing the runs, it does better than the usual assumption.

If the power level is not a select but a number, choose under "Controlled by":

- **Power levels (number)**: you enter the number of levels (without "off"; suggested from the
  number's maximum) and then the power of each level. 0 is "off". Sunflow writes the largest level
  that fits into the planned power.
- **Stepless power (number)**: you enter the full power, the number's value at full power (e.g. 100
  for percent, 3000 for watts) and the smallest power. Sunflow converts the planned power linearly,
  0 W is 0.

### Heating rod with a relay per phase

"Relay per phase (1–3)" is a heating rod with up to three elements, each switched by its own relay
(Shelly, contactor). Enter the relays for L1–L3 (one is enough) and the power of one element.
Sunflow switches on as many relays as fit into the planned power (with 3 × 2 kW: 2, 4 or 6 kW) and
changes every day which relay comes first, so they wear evenly.

### Charge battery (e-bike, tool batteries)

Some loads charge a battery of their own and are only plugged in at times, e.g. an e-bike charger
on a switchable socket. Under "Custom loads" you can switch on **Charge battery** for them. The load
needs a power measurement.

- **Ready to charge** when the optional "plugged in" entity is on. Without one, Sunflow checks with a
  **test charge**: after the trigger (e.g. the shed door is locked, state `locked`; empty means any
  change) and the set waiting time it switches the load on briefly. If it draws at least the
  threshold, it is ready. Without an SoC entity **Needs charging from** applies: a full battery left
  plugged in only draws a little for its self-discharge (a top-up) – that does not count as ready,
  and switched on it counts as full as long as it never draws more. A value just below the power at
  the start of a charge fits (for an e-bike charging at 110–145 W e.g. 80 W). Under **Control** you
  can also report it by hand as **Plugged in now**
  (or "No longer plugged in").
- **Planned** only while it is ready, with PV surplus or cheap power and by "Ready by" as usual.
  Until then it is switched off.
- **How much**: from the state of charge with an SoC entity and the battery capacity, else with the
  energy per charge. Sunflow replaces the starting value with the mean of the last charges once it
  has measured them. Without an SoC it plans 25 % more time as a reserve in case a charge takes longer.
- **In one go**: a battery charges in one block if at all possible, not in pieces (easier on it,
  especially in the cold). Once a charge runs, Sunflow simply goes on at an equal price.
- **Window over, but not full**: Sunflow switches off at the end of the planned window, but the load
  stays ready. Only the rest of the charge (at least a fifth) is planned then, by "Ready by" or in
  the next cheap window.
- **Full or unplugged**: if the power stays below the threshold for the set time while charging,
  Sunflow switches off. Only the next trigger or plugging in makes it ready again.
- Switching only happens while Sunflow controls the load (Settings → Sunflow controls).

## Battery modules

The Live view shows the values per module of a battery as a tower (click on the battery).

| Device | Integration | Profile | Values per module | Measuring tested |
|---|---|---|---|---|
| Sofar BTS 5K | solax_modbus (HACS, with the extended battery data) | `solax_modbus/sofar_bts` | state of charge, voltage, current, temperature, cell voltages, SOH, cycles, capacity, alarms | ✅ |
| Huawei LUNA2000 | huawei_solar (HACS, wlcrs) | `huawei_solar/luna2000` | per pack: state of charge, power, voltage, current, temperature; without pack values the tower as one module. The integration creates the tower and pack entities disabled: enable them in Home Assistant | 🧪 |
| SolarEdge battery (e.g. BYD Battery-Box, SolarEdge Home Battery) | solaredge_modbus_multi (HACS, WillCodeForCats) | `solaredge_modbus_multi/battery` | per battery: state of charge, power, voltage, current, temperature, SOH, fault | ✅ |

## A device is missing or has been tested?

If you have tested a device from the table on real hardware, please report it with integration
version and device model; the test status here will then be updated. A new device needs a
profile in `profiles/` (schema: `schema/profile.schema.json`). The existing profiles show how
roles, actions and limits are described.
Module optimizers have profiles of their own in `profiles/optimizers/` (schema:
`schema/optimizer.schema.json`), battery modules in `profiles/battery_modules/` (schema:
`schema/battery_module.schema.json`). They name the integration, how a device is recognised as
optimizer or module and which entity delivers which value. Values an integration does not have are
simply left out.
