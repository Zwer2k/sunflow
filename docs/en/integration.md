# Sunflow integration in Home Assistant

[Deutsch](../integration.md) · **English**

The integration connects Home Assistant with the Sunflow App. It brings the learned PV forecast
into the Energy dashboard, exposes plan and control as entities and lets automations operate
Sunflow. Calculation and control remain in the App.

The integration needs the Sunflow App; on its own it does nothing.

## Installation

With HACS: search for "Sunflow" in HACS, download it and restart Home Assistant (or
[open it in HACS](https://my.home-assistant.io/redirect/hacs_repository/?owner=Zwer2k&repository=sunflow&category=integration) directly). HACS then offers an update with every new Sunflow
version.

Without HACS: copy the folder `custom_components/sunflow_ems` from the repository to
`/config/custom_components/` and restart Home Assistant.

## Setup

- **Automatic:** the App announces itself to the Supervisor. Home Assistant shows the
  integration as discovered under "Settings → Devices & services"; one click connects it.
  Adding the integration yourself via "Add integration" needs no input either: it takes
  address and key of the running App from the Supervisor. Without a running App it says so
  and asks to install and start the App.
- **Manual** (without the Supervisor, e.g. Home Assistant Container, or for an App on another
  machine): in Sunflow under "Integrations → Sunflow integration in Home Assistant →
  Show credentials …" you find address and key. Enter both when adding the
  integration.

## Devices

| Device | Content |
|---|---|
| Sunflow | plan, control, loads, calendar |
| Sunflow PV-Prognose · Gesamt | forecast of all PV |
| Sunflow PV-Prognose · *system* | one per inverter |
| Sunflow PV-Prognose · *plane* | one per forecast plane (e.g. roof south-east, carport) |
| Sunflow PV-Strings | energy and power per PV string |

Every forecast is a separate integration entry, because the Energy dashboard selects forecasts by
entry. Which kinds exist (total, per inverter, per plane/string) is set in Sunflow under
"Integrations → Sunflow integration in Home Assistant". The integration creates new planes and
systems itself and removes deselected ones; a forecast entry deleted in Home Assistant is not
created again as long as it stays offered.

## Forecast in the Energy dashboard

1. Under "Settings → Dashboards → Energy → Solar panels" edit the solar source.
2. Under "Solar production forecast" choose the matching Sunflow entry: "Gesamt" (total) for a
   single source, the system for one inverter, or the plane for one string.
3. For strings without their own energy meter use the "*string* Energie" sensors of the
   "Sunflow PV-Strings" device as solar source.

The forecast is the one of the chosen source (Solcast, Forecast.Solar) with the learned
correction per plane, hourly over the full horizon of the source. Past hours (including the past
31 days) come from the forecast Sunflow recorded at the time. Each forecast additionally has the
sensors "Prognose heute" (today), "Prognose Rest heute" (rest of today), "Prognose morgen"
(tomorrow) and "Prognose Leistung jetzt" (power now).

## Entities of the "Sunflow" device

| Entity | Meaning |
|---|---|
| Aktion Speicher (battery action) | what the plan is doing with the home battery right now |
| Strompreis jetzt, Günstigstes Fenster, Günstigster Preis (price now, cheapest window, cheapest price) | from the plan's tariff |
| Speicher in einer Stunde (battery in one hour) | planned state of charge |
| Ersparnis des Plans (plan savings) | compared to plain self-consumption, over the plan period |
| PV-Leistung, Hausverbrauch, Netzleistung, Speicherleistung, Ladestand Speicher (PV power, house consumption, grid power, battery power, battery level) | measured now, all devices together, as on the page "Live", every minute. Grid: + import, − feed-in; battery: + charging, − discharging. A sensor appears once its value exists (no battery: no battery sensors); without a measurement for more than three minutes it is "unknown" |
| PV heute, Verbrauch heute, Netzbezug heute, Einspeisung heute, Autarkie heute (PV, consumption, grid import, feed-in, autarky today) | since midnight from the energy counters, as on the page "Live", every five minutes; "unknown" for up to five minutes after a restart of the App |
| Stromkosten heute (electricity costs today) | grid import minus feed-in revenue up to the last full hour; hours without a known price are missing in it (attribute `unpriced_hours`) |
| PV-Überschuss (PV surplus, sensor and binary sensor) | PV minus consumption; on from 300 W, for your own automations |
| Laden aus dem Netz, PV begrenzt (charging from grid, PV limited) | what the plan is doing right now |
| Plan | problem if the plan is older than 30 minutes or failed |
| Plan aktualisiert, Nächste einmalige Last (plan updated, next one-off load) | timestamps |
| *device* Aktion | what Sunflow does with a controllable device (reason, power, phases as attributes) |
| *load* nächster Start, geplante Energie, jetzt eingeplant (next start, planned energy, planned now) | per wallbox, heating rod, own load |
| *load* Strategie, Ziel, Pause (strategy, target, pause) | select (cheapest, PV only, as fast as possible), number (charge level in %, hot water in °C) and switch per wallbox, heating rod, own load; only cars and hot water have a target. As on the page "Control" a change applies until the car is unplugged, without plug detection until midnight (attributes `changed`, `changed_until`, `until_unplugged`). Choosing a strategy also ends the pause. For another duration: action `sunflow_ems.set_consumer` |
| *device* Störung (problem) | per device Sunflow controls or that measures: on when controlling has failed for three minutes (`control`), its values stand still (`frozen`), or a battery, grid or load meter has given no values for five minutes (`no_values`). Attributes: `problem`, `reason` (in words), `since` |
| *appliance* cheapest start, cheap to start now | per "Only measure" device with "Show the cheapest start time" or a remote start: the time (empty when waiting saves nothing or it runs; cost, energy and duration as attributes), and on while a start now is as good as later |
| *appliance* start when cheapest | switch, only with a remote start chosen: on asks for one run at the cheapest time, off drops it; goes off by itself after the start. Attributes: start, end, cost, `problem` |
| Sunflow steuert, *device* steuern (Sunflow controls, control *device*) | main switch and one switch per device |
| Strategie (strategy) | Balanced, Absorb PV, Self-sufficiency, Battery use |
| Neu planen (replan) | button |
| Plan (calendar) | charging, heating, grid charging and curtailment windows, one-off loads |
| Haus (house, thermostat) | room setpoint (18–27 °C, step 0.1 °C), room temperature and mode heat/off; only with rooms or a heat pump. Attributes: plan target, flow target, base and correction, set value written/pending (`setpoint_written`, `setpoint_written_at`, `setpoint_pending`, `setpoint_pending_at`, `setpoint_pending_reason`, `setpoint_held`) and `mode` (`shadow`: mode "learning only", computed, not written; `active`: "learning + control", Sunflow writes); heat/off is "off" or the level chosen last (learning only or learning + control) |
| *heat pump* flow target | flow Sunflow aims at (°C) |
| *heat pump* setpoint | Max T-Vorlauf written last (°C), with "learning only" the value Sunflow would have written; a foreign change is taken over (reason `foreign`). Attributes: `pending` (value waiting), `pending_at` (due at), `pending_reason`, `written_at`, `written_reason`, `held` (why held back: `spacing` minimum spacing, `budget`, `block` room thermostat block, `esp_regulation`) |
| *heat pump* writes today | writes of the set value since midnight (Home Assistant's time zone), what Sunflow would write with "learning only"; history only, no long-term statistics |

The three sensors per heat pump carry the attribute `mode` (`shadow` | `active`) and, with "learning only",
a ghost icon; switching to "learning + control" changes only attribute and icon, not name or entity id. Without a known
value they are "unknown", never 0 – "writes today" after a restart until Sunflow has counted the earlier
writes again and read the time zone. When the heat pump is removed in Sunflow, its sensors go too. For
evaluations over a longer time use the records in Sunflow, not Home Assistant's statistics. The attribute
`shadow` (true/false) of the thermostat "Haus" is deprecated and follows `mode`; new cards and automations
use `mode`.

Sunflow stores setpoint and mode; changes in quick succession (e.g. from an automation) are combined
and the last value is stored. Values outside 18–27 °C are refused by Home Assistant with an error.
Use schedules or automations on this entity for a night setback; to not heat, set the mode to off
rather than a low setpoint.

## Actions

| Action | Purpose |
|---|---|
| `sunflow_ems.set_strategy` | strategy until a time; `default` returns to the configured one |
| `sunflow_ems.set_consumer` | target, strategy or pause of a load for a while; `reset` cancels it |
| `sunflow_ems.plan_load` | schedule a one-off load; responds with start, end and cost |
| `sunflow_ems.cancel_load` | cancel a one-off load |
| `sunflow_ems.replan` | replan immediately |
| `sunflow_ems.get_plan` | answers with the plan from now on per quarter hour (`slots`): `start`, `end`, `price_ct`, `price_estimated`, `feed_in_ct`, `pv_w`, `load_w` (house without planned loads), `consumers` (W per load), `grid_w` (+ import), `battery_w` (+ charging), `soc_pct`, `action` |

## Events

| Event | When |
|---|---|
| `sunflow_ems_plan_updated` | a new plan is available |
| `sunflow_ems_consumer_start` | a load is planned from now on |
| `sunflow_ems_load_start` | a one-off load should start now |
| `sunflow_ems_plug_in_suggested` | a car is at home but not plugged in and would get energy soon (PV surplus or cheap power): worth plugging in. Data: `vehicle`, `wallbox`, `start`, `energy_kwh`, `pv_kwh` |

### Example: the plan as a chart

A template sensor keeps the plan, a chart card such as ApexCharts draws charge level and price from it:

```yaml
template:
  - triggers:
      - trigger: event
        event_type: sunflow_ems_plan_updated
    actions:
      - action: sunflow_ems.get_plan
        response_variable: plan
    sensor:
      - name: Sunflow plan
        state: "{{ plan.updated }}"
        attributes:
          slots: "{{ plan.slots }}"
```

The plan is too large for Home Assistant's recorder: exclude the sensor under `recorder:`.

### Example: plug-in reminder

```yaml
- alias: Plug in the car
  triggers:
    - trigger: event
      event_type: sunflow_ems_plug_in_suggested
  actions:
    - action: notify.mobile_app_phone
      data:
        title: "Plug in {{ trigger.event.data.vehicle }}"
        message: >-
          From {{ as_timestamp(trigger.event.data.start) | timestamp_custom('%H:%M') }}
          {{ trigger.event.data.energy_kwh }} kWh are planned,
          {{ trigger.event.data.pv_kwh }} kWh of it PV surplus.
```

### Example: message when something is wrong

```yaml
- alias: Report a Sunflow problem
  triggers:
    - trigger: state
      entity_id:
        - binary_sensor.sunflow_sofar_problem
        - binary_sensor.sunflow_wallbox_problem
      to: "on"
  actions:
    - action: notify.mobile_app_phone
      data:
        title: "{{ trigger.to_state.name }}"
        message: "{{ trigger.to_state.attributes.reason }}"
```

### Example: washing machine at the cheapest time

```yaml
# Schedule when the ready switch is turned on, done by 18:00
- alias: Schedule washing machine
  triggers:
    - trigger: state
      entity_id: input_boolean.washing_machine_ready
      to: "on"
  actions:
    - action: sunflow_ems.plan_load
      data:
        name: Washing machine
        energy_kwh: 1.2
        power_kw: 2
        finish_by: "{{ today_at('18:00') }}"

# Switch on at the planned start
- alias: Start washing machine
  triggers:
    - trigger: event
      event_type: sunflow_ems_load_start
      event_data:
        name: Washing machine
  actions:
    - action: switch.turn_on
      target:
        entity_id: switch.washing_machine
```

Sunflow looks for a continuous run time in which the energy costs least: planned export first
(then only the feed-in tariff is lost), otherwise the grid price.

## Diagnostics file for problem reports

Settings → Devices & services → Sunflow → ⋮ → "Download diagnostics" gives a file for issues. It holds the
version, the state of plan and control, and per device its profile, the values found and its problems. Names,
addresses, credentials, entity ids and serial numbers are not in it; please still look through it before
publishing.

## Watchdog

If Sunflow controls devices and the App does not respond for ten minutes, the integration hands
the devices back itself: batteries to self-consumption and their previous mode, wallboxes to their own
logic with their previous current and phase mode, own loads off, PV limit removed. A heat pump that Sunflow
switched off heats again. The App keeps the necessary Home Assistant calls ready for this. What does not arrive the
integration repeats, at most hourly. Devices Sunflow
talks to directly (Modbus, HTTP) are out of the integration's reach; wallboxes with a heartbeat then go
back to their own current by themselves. A notice appears under "Repairs" until the App responds again;
after that it continues controlling as before.
