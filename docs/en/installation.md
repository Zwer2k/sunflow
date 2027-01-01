# Installation and setup

[Deutsch](../installation.md) · **English**

## Requirements

- Home Assistant OS or Supervised (for Apps, formerly "add-ons"), version 2026.10 or later.
- The integrations of your devices are set up in Home Assistant, e.g. `solax_modbus` for the
  inverter, `goecharger_mqtt` for the wallbox, Solcast or Forecast.Solar for the PV forecast and
  an integration for the electricity price. See [Supported devices](devices.md) and
  [Electricity prices](prices.md) for what Sunflow knows.
- Some devices without an integration (e.g. Victron GX) Sunflow connects directly via Modbus TCP.

Home Assistant is not strictly needed: started as a process of its own without `SUNFLOW_HA_TOKEN` (see
[README](../../README.md#development)), Sunflow works only with devices you connect directly. There are no
messages about a missing connection then. Histories and learning from the database of Home Assistant are not
available; the location comes from the property, the time zone from the computer.

## Install the App

1. In Home Assistant open **Settings → Apps → App store → ⋮ → Repositories** and add
   `https://github.com/Zwer2k/sunflow`.
2. Install **Sunflow**.
3. Start the App and enable "Show in sidebar". Sunflow opens in its panel.

Updates appear like for any other App once a new version is published.

### Install the integration (optional)

The Sunflow integration brings the learned PV forecast into the Energy dashboard and sensors for
your own automations. Search for **Sunflow** in HACS, install it and restart Home Assistant.
Home Assistant then offers it as discovered under **Settings → Devices & services**, and "Add
integration" also connects it to the running App without any input. Without a running App it
says so. Details: [Sunflow integration](integration.md).

### Sunflow or Sunflow Edge

The repository offers two Apps:

- **Sunflow**: the released versions. For normal use.
- **Sunflow Edge**: the current development state, with an update for every change. For
  trying new features; the Supervisor builds it on the device, which takes a few minutes.

Start only one of them. If both run, neither controls anything until one is stopped.

To switch, use **Export data** under **Analysis → Shadow mode** in the current App, install and
start the other App, stop the current one, and use **Import export** there with **With
configuration**. Control stays off afterwards until you switch it on again under
[Control](control.md). Create a new key for the MCP server in the new App.

## Setup step by step

On first start Sunflow walks you through what is needed in five steps: **Integrations**,
**Devices**, **Device test**, **Tariff & forecast** and **Summary**. A bar at the top shows how far you
are; **Next** moves on. The other areas (balance check, optimizers, vehicles, charging, heat pump,
consumers, planning, display) are not part of the first setup: the summary links them, and once it is
completed every area is reached directly from the sidebar of the settings. The sections below follow
the order of that sidebar.

Only "no device" blocks the setup. Missing electricity price, PV forecast or feed-in tariff
produce warnings, and Sunflow falls back to substitutes (fixed price, self-consumption only).

### 1. Integrations

![Integrations](../images/en/settings-integrations.png)

Sunflow lists the integrations in your Home Assistant that it knows, with the devices found;
"Show unused" shows the ones not in use. Tick what Sunflow should use. An integration counts as in
use once a device or its optimizers are taken over. Unticking removes everything taken over from it,
with its settings, after a confirmation; nothing changes in Home Assistant. The label tells you what is possible:

- **Supported · controllable**: Sunflow can measure and control.
- **Supported · read only**: Sunflow measures and plans. Control is
  not available for these devices or not tested yet.
- **Supported · optimizers**: provides module optimizers only.

You will also find here:

- **Connect device directly …** for devices without a Home Assistant
  integration (Modbus TCP).
- **Sunflow integration in Home Assistant**: which PV forecasts go to the Energy dashboard, plus
  address and key for manual setup. See [Sunflow integration](integration.md).
- **MCP server for AI assistants**: see [MCP server](mcp.md).

### 2. Devices

![Devices](../images/en/settings-devices.png)

In the first setup it goes device by device: first you choose which of the found devices Sunflow
should know ("Choice"), then you check each one on a page of its own ("Device 2 of 4") and take it over
with **Take over and continue**; **Skip** leaves it out. Finally, under **Anything missing?**, you add
meters and consumers by hand if needed. If you stop halfway, it goes on at the next open device. Later
**Devices** has an **Overview** with one line per device, a page per device and **Newly found** for
devices not taken over yet; from twelve devices on the submenu groups them by category.

For every device of the chosen integrations Sunflow suggests a profile and shows live values.
Check that they match what your system is doing right now, e.g. whether charging is positive and
discharging negative. Then:

- **Values are correct** (or **Add with changes** after you adjusted something) adds the device
  to Sunflow. Its category (inverter, battery, meter, wallbox, heat, load) is stored at the same
  time.
<details><summary>Example: inverter with battery (Sofar)</summary>

![Sofar with live values, balance and parameters](../images/en/device-sofar.png)

</details>

- **Parameters** add what Sunflow cannot measure: usable capacity (without an own value
  Sunflow measures it itself after some months, if the battery has charge and discharge meters), minimum state of
  charge, maximum charge and discharge power, efficiency, the battery's standby use (BMS and
  converters while idle; without an own value Sunflow learns it once a day from the energy meters); for the wallbox phases and currents;
  for hot water volume and daily demand. Fields marked "custom value" override the profile's
  suggestion; "reset" goes back to it.
- **Assign entities** (expert mode) changes entity, unit, factor or sign of
  a role.

<details><summary>Example: wallbox (go-e) with entity assignment and phase switching</summary>

![go-e with roles, entities and parameters](../images/en/device-wallbox-entities.png)

</details>

- **active** switches a device off without losing its settings, e.g. to switch between
  the evcc loadpoint and the go-e directly.
- **Remove** (below the parameters, for a deactivated device at the bottom of its frame) takes a device
  with all its settings out of Sunflow. If it was the integration's last one, the integration then
  counts as not in use. Devices taken over that Home Assistant no longer reports (deleted, integration
  no longer supported or profile no longer matching) are listed at the very bottom under "Other
  devices taken over" and can be removed there.
- **Custom loads**: devices Sunflow does not detect by itself (switch, power
  levels or target current) are added at the bottom of the page.
- **Optimizers**: if a chosen integration has module optimizers, a card with "use in Sunflow"
  appears under the inverters. See [Optimizers](optimizers.md).

### 3. Device test

For every controllable device with a battery a short test checks that commands arrive and that
the signs are right:

1. Measure the initial state for 20 s (read only).
2. If needed, switch the inverter into its control mode (a single flash write).
3. For 60 s limit or block charging or discharging, or charge or discharge with 500 W – depending on what
   the battery does right now and what it can do (without an adjustable power at full power).
4. Check that the battery follows in the expected direction.
5. Back to self-consumption and the previous mode, then observe for 30 s.

On abort or error Sunflow resets immediately. Pause automations of other systems that write the
same values first. Some batteries can only be tested while they charge or discharge; the test then says so.
Only after a passed test can [control](control.md) be enabled for the device.
Pure PV inverters need no test.

### 4. Balance check

![Balance check](../images/en/settings-site.png)

Define how the devices are connected. For example, a second inverter may be measured by the first
one as "External PV"; then Sunflow does not count its power twice. Under **Measurement sources**
you choose which device provides grid and house consumption. "Automatic" prefers a separate meter at the electricity meter (e.g. Tibber Pulse) over the inverter.
The list shows the current value of every source.

For the **house consumption** you have three options:

- **A device:** the inverter or a meter provides the value. For an inverter you tick which other
  inverters and batteries Sunflow adds because it does not measure them. Sunflow subtracts what it already
  measures as "External PV", so the value is also right while that measurement fails. Only the energy
  balance uses the inverter's counters, where the energy of the failure is missing.
- **Calculated from PV, grid and battery:** Sunflow takes PV plus grid import minus charging power, with
  all inverters. The conversion losses are then part of the house consumption.
- **Your own sensor:** with "Load meter by hand" a meter of its own or a template sensor; it comes first
  on "Automatic".

"Automatic" also calculates when the inverter does not measure another one ("is also measured by" is set
to nobody): its house consumption would be too low by that one's power. The choice applies to live,
history, recording, energy balance and load forecast.

The cross-check compares the measurements with each other and reports whether the balance adds up.

### 5. Optimizers, vehicles, charging, loads

You only need these areas if you have the devices. They are described under [Settings](settings.md).

### 6. Tariff & forecast

![Tariff and forecast](../images/en/settings-sources.png)

- **Import price**: the sensor of your tariff. Sunflow reads the price curve where
  the integration offers it. For pure spot prices a surcharge and VAT are added. See
  [Electricity prices](prices.md).
- **PV forecast**: assign every forecast plane (Solcast, Forecast.Solar) to the
  inverter its modules are connected to. If the same roof exists at several providers, use it
  only once, otherwise it counts twice. With "Measured by" Sunflow learns a plane
  on its own (e.g. shading in the morning).
- **Feed-in tariff**: per inverter, fixed (EEG) or dynamic (direct marketing).

### 7. Planning and display

Battery strategy, charge limit, backup reserve, wear costs and more: see
[Settings → Planning](settings.md#planning) and [How Sunflow plans](planning.md).

### 8. Summary

![Summary](../images/en/settings-summary.png)

The summary lists all devices, the tariff and the forecast, and shows whether anything is missing.
**Complete setup** completes the setup. From now on Sunflow plans in the
background but does not control anything yet; you enable that under [Control](control.md) once
the plan looks right to you.

## Moving data

Under **Analysis → Shadow mode**, "Export data" downloads a ZIP file with the recording,
configuration, control log and current plan. "Import export" merges the recording into another installation; **With configuration** also takes
over the settings, **Recording only** leaves them as they are.
The recording comprises the time slots with plan and measurement, the expectations of the plan and of
PV soiling, and charging sessions imported from evcc; entries for the same moment are replaced by
those from the export. Sunflow learns the PV and load forecast, the battery and the heat pump from it
again right after the import. **With configuration** also brings what is not in the recording: charging
losses and state of charge of the cars, the energy per charge of batteries on switched sockets, and the
counters of the PV strings. Departures, hot water and loads are learned from Home Assistant's history,
which is not part of the export. If the import fails, the recording stays as it was. Keys
(integration, MCP) are never part of the export. For connecting a heat pump the export holds a diagnosis of the devices that
look like heat pumps: their entities with states and setting ranges and their history of the last 7 days – no
other devices of Home Assistant.

When an update changes the structure of the recording, Sunflow first keeps a copy `shadow.v<n>.db` in
the App's data folder (like `config.v<n>.json` for the configuration). It allows going back to the
older version. Sunflow keeps only the copy of the latest update. If no copy can be made (e.g. storage
full), Sunflow converts the recording all the same and says so in the setup summary.
