# Sunflow

**English** · [Deutsch](README.de.md)

**Your house, planned four days ahead.** Sunflow looks at tomorrow's sun, today's electricity
prices and how your household really uses energy – and decides, quarter hour by quarter hour,
when the battery charges, when the car charges, when the water heats up and when the heat pump
runs. On request it carries the plan out itself, with the integrations you already have in
Home Assistant.

![Your property in 3D with live values](docs/images/en/property.png)

## What it does for you

<picture>
  <source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="docs/images/en/day-narrow-dark.svg">
  <source media="(max-width: 640px)" srcset="docs/images/en/day-narrow.svg">
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/en/day-dark.svg">
  <img alt="A day with Sunflow: sun, electricity price and household above, below when the battery, car, hot water and laundry run; nothing comes from the grid after 6:00" src="docs/images/en/day.svg">
</picture>

- ☀️ **Sunny day tomorrow?** The battery leaves room for the PV instead of filling up from the
  grid at night – and still keeps a reserve if the forecast was too optimistic.
- 🌧️ **A grey week ahead?** It charges in the cheap night hours, but only as much as the
  house will need, and within your charge limit.
- 🚗 **Car plugged in?** Sunflow recognizes it by its RFID card, knows when you usually leave
  and charges from PV surplus first, switching between one and three phases.
- 💶 **Dynamic tariff?** Loads move to the cheapest quarter hours; without one, Sunflow can still
  follow the exchange price where it costs you nothing.
- 🔥 **Hot water** heats when power is free or cheap; the **heat pump** keeps the rooms at their
  setpoint with a flow temperature control that learns the house (test).
- 📈 **It learns:** the yield of every roof plane, shading by sun position, a soiled module,
  your consumption, your car and your hot water.
- 🛡️ **Shadow mode first:** for as long as you like, Sunflow only records what it would do,
  so you can compare its plan with reality before handing over control.

| Live | Planning | Control | Analysis |
|---|---|---|---|
| ![Live](docs/images/en/live.png) | ![Planning](docs/images/en/plan.png) | ![Control](docs/images/en/control.png) | ![Analysis](docs/images/en/analysis.png) |

## Features

- **Plans 96 hours ahead** in quarter hours with a mixed-integer optimizer: prices,
  feed-in tariff, PV and load forecast, battery losses, wear and calendar ageing.
- **Four battery strategies**: balanced (lowest cost), absorb as much PV as possible,
  as self-sufficient as possible, or battery use (a buffer for a day above the forecast);
  backup reserve, charge limit and periodic full charges.
- **Several batteries** planned together, e.g. a hybrid inverter and a plug-in storage.
- **EV charging**: vehicle detection by RFID card or selection, targets and deadlines,
  PV surplus charging with 1 ↔ 3 phase switching (go-e), learned arrival and
  consumption, 12 V battery protection, "worth plugging in" hint, several RFID cards per
  vehicle with their own targets.
- **Statistics of the loads** like evcc's (charged energy, solar share, price, cost per month,
  load and vehicle), with a one-time import of evcc's sessions.
- **Heat pump** (test, Rotex HPSU / Daikin Altherma / ECH₂O with RoCon through Daikin Heat Pump Control):
  flow temperature control from the room temperatures, with "fixed" or "weather dependent"
  heating circuit function. Learns the heating curve, the inertia of the house and when the
  compressor shuts down; writes sparingly within a budget, first only learning.
- **Hot water and own loads**: heating rods, switches, power levels and target
  currents; learned hot water demand; one-off loads such as a washing machine at the
  cheapest time.
- **Property in 3D**: house, roofs, PV arrays, trees and devices with their live values;
  shading of every module over the year, and a yield estimate for PV you are only planning;
  rooms in a floor plan and how bright they are, with and without the planned modules.
- **Learns** the PV forecast per roof plane, cloud cover and sun position (shading), spots a
  soiled plane (snow, leaves) against the others, house consumption, car and hot water usage,
  and estimates a car's state of charge between its reports.
- **Electricity prices**: Tibber, Nord Pool, EPEX Spot (aWATTar, smartENERGY …), ENTSO-E,
  Octopus, or the built-in exchange price from Energy-Charts without any account; price
  estimate beyond the published prices; time-variable grid fees (Germany: § 14a EnWG, module 3).
- **Feed-in limit** (e.g. 60 %): the plan keeps room in the battery for the midday peak.
- **Explains itself**: why the plan charges from the grid or holds the battery, what each day would
  have cost without PV or battery, the measured battery capacity, and hints on sensors with gaps.
- **Control with safeguards**: inverters, wallboxes and loads, with watchdog, fallback to
  self-consumption, a control log and a log of every changed setting.
- **Home Assistant integration**: learned PV forecast for the Energy dashboard,
  entities, actions and events for your automations.
- **MCP server** so AI assistants such as Claude Code can explain plan, history and errors.
  It only reads, unless you allow changes to the 3D property; it never controls devices.

## Supported devices (overview)

Inverters and batteries: Sofar HYD-KTL, SolaX Gen4/5, Growatt SPH/MOD, Huawei SUN2000
(with and without LUNA2000), SolarEdge StorEdge, Fronius GEN24 Plus, GoodWe ET/EH/BT, Kostal
Plenticore, Victron ESS (Modbus TCP), E3/DC (measuring only), Deye micro inverters. Plug-in and home storage: Indevolt,
Homevolt, Marstek Venus, Zendure. Meters: Tibber Pulse, IR reading heads (EDL21/SML),
HomeWizard P1, powerfox, inexogy, or any sensors. Wallboxes: evcc loadpoints, go-e Charger
(API v1 and v2), any OCPP 1.6 or EEBUS wallbox, and models of
ABB Terra AC, Alfen, Amperfied, Bender-based wallboxes, cFos, Compleo, Easee, Fronius Wattpilot,
Heidelberg, KEBA, Lektrico, Mennekes, NRGkick, OpenEVSE, Peblar, Phoenix Contact, SMA, V2C Trydan,
Vestel, Wallbox Pulsar and Webasto.
Cars: Audi, BYD, Cupra / SEAT, Fiat / Jeep / Alfa Romeo, Ford, Kia / Hyundai, Mercedes-Benz,
Polestar, Renault / Dacia, Škoda, smart, Stellantis, Tesla, Volkswagen, Volvo, Zeekr. Heat pumps:
Rotex HPSU / Daikin Altherma / ECH₂O with RoCon, Elco AEROTOP SPLIT (draft). Optimizers: Huawei,
SolarEdge, Tigo. Plus generic switches, power levels and target currents. Not every profile has been
tried on a real device yet: the test status of each is in [Supported devices](docs/en/devices.md).

## Documentation

| | Deutsch | English |
|---|---|---|
| Overview | [Dokumentation](docs/README.md) | [Documentation](docs/en/README.md) |
| Installation and setup | [Installation und Einrichtung](docs/installation.md) | [Installation and setup](docs/en/installation.md) |
| User interface | [Bedienung](docs/bedienung.md) | [User interface](docs/en/user-interface.md) |
| Handing over control | [Steuerung übernehmen](docs/steuerung.md) | [Handing over control](docs/en/control.md) |
| Settings | [Einstellungen](docs/einstellungen.md) | [Settings](docs/en/settings.md) |
| How Sunflow plans | [So plant Sunflow](docs/planung.md) | [How Sunflow plans](docs/en/planning.md) |
| Supported devices | [Unterstützte Geräte](docs/geraete.md) | [Supported devices](docs/en/devices.md) |
| Electricity prices | [Strompreise](docs/strompreise.md) | [Electricity prices](docs/en/prices.md) |
| Optimizers | [Optimierer](docs/optimierer.md) | [Optimizers](docs/en/optimizers.md) |
| Property | [Grundstück](docs/grundstueck.md) | [Property](docs/en/property.md) |
| Home Assistant integration | [Sunflow-Integration](docs/integration.md) | [Sunflow integration](docs/en/integration.md) |
| MCP server | [MCP-Server](docs/mcp.md) | [MCP server](docs/en/mcp.md) |
| Troubleshooting | [Fehlersuche](docs/fehlersuche.md) | [Troubleshooting](docs/en/troubleshooting.md) |

The user interface is available in German and English and follows the language of Home Assistant.

## Before you install

> [!WARNING]
> **Private project, use at your own risk.** Sunflow is developed privately in spare time
> and is not affiliated with Home Assistant or the device manufacturers. It writes to
> inverters, batteries and wallboxes; errors in Sunflow or in its settings can damage
> devices. Warranty and liability are excluded as set out in the [license](LICENSE).

## Installation as Home Assistant App

1. Settings → Apps → App store → ⋮ → Repositories → add `https://github.com/Zwer2k/sunflow`
2. Install "Sunflow"
3. Start it and open the Sunflow panel; set up devices in the wizard

The Home Assistant integration (optional: Energy dashboard forecast, entities, actions)
is installed with HACS: search for "Sunflow" in HACS → download → restart Home Assistant. It
needs the App: on its own it does nothing.

[![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Zwer2k&repository=sunflow&category=integration)

Step-by-step guide: [Installation and setup](docs/en/installation.md).

The repository offers two Apps. Run only one of them; the other stands aside
(no control, no announcement to the integration) while both are started.

| App | Folder | Updates | Image |
|---|---|---|---|
| Sunflow | `sunflow_app/` | GitHub releases | prebuilt on ghcr.io by `.github/workflows/release.yml` |
| Sunflow Edge | `sunflow_app_edge/` | every merged pull request "Edge X.Y.Z" | built on the device from `main` |

Moving between them: "Export data" in the old App, "Import export" with
"With configuration" in the new one (Analysis → Shadow mode). Control stays off
after the move until it is switched on again.

## Releasing

`main` is changed by pull requests only, and nobody edits a version by hand. Every pull request
brings a changelog fragment `changelog.d/<name>.<kind>.md` (kind `feature`, `fix`, `breaking` or
`docs`, see [changelog.d/README.md](changelog.d/README.md)), so branches never conflict on versions.

- **Sunflow Edge:** after every merge the workflow `edge.yml` keeps the pull request "Edge X.Y.Z"
  up to date (patch + 1, changelog section from the fragments). Merging it offers the update.
- **Sunflow:** write the highlights to `changelog.d/release-highlights.md`, merge "Edge …", then run
  the workflow `release.yml` by hand. It builds the images for amd64 and aarch64 and opens the pull
  request "Sunflow X.Y.Z": the next minor if a feature or breaking change came since the last stable
  release, else the current Edge version. Merging it sets the version in `sunflow_app/config.yaml`
  (only now does Home Assistant offer the update); `publish.yml` then sets the annotated tag and
  creates the GitHub release with the highlights and all changelog sections since the previous
  release. The image packages on ghcr.io have to be public once (package settings on GitHub), or
  Home Assistant cannot pull them.

How to contribute (branches, pull requests, checks, who merges what): [CONTRIBUTING.md](CONTRIBUTING.md).

Repository settings this needs: Actions may create pull requests (Settings → Actions → General →
"Allow GitHub Actions to create and approve pull requests", workflow permissions "Read and write").

## Repository layout

| Path | Content |
|---|---|
| `sunflow_app/` | Home Assistant App (config, Dockerfile) |
| `backend/` | Python backend: HA client, optimizer, forecasting, API |
| `frontend/` | Web UI: setup wizard, plan view (served by the backend / Ingress) |
| `custom_components/sunflow_ems/` | Thin integration (HACS): entities, actions, watchdog |
| `profiles/` | Manufacturer profiles mapping roles/actions to HA entities |
| `schema/` | JSON schemas for profiles and configuration |
| `tests/` | Tests |
| `docs/` | User documentation in German (`docs/`) and English (`docs/en/`), screenshots in `docs/images/` |

The same repository is added both to the App store (`repository.yaml`) and to
HACS (`hacs.json`).

### Backend (`backend/sunflow/`)

| Package | Content |
|---|---|
| `api/` | HTTP API, one router per area (devices, setup, sources, plan, control, …); `app.py` builds the app |
| `config/` | Configuration model (`models.py`) and its storage with migrations (`store.py`) |
| `devices/` | Profiles, discovery, entity roles, writing to devices, device test, site view |
| `planning/` | Forecast sources, load and PV learning, vehicles, the optimizer and the plan |
| `control/` | Carrying out the plan on batteries and loadpoints |
| `shadow/` | Background loop and the recorded plan vs. measurement |
| `analysis/` | Energy balance, costs, efficiency, history, recommendations |
| `ha/` | Home Assistant websocket client |

### Frontend (`frontend/src/`)

| Folder | Content |
|---|---|
| `app.js` | Shell: navigation, setup and settings |
| `views/` | Live, plan, control, analysis |
| `settings/` | Settings areas |
| `components/` | Charts, energy flows, dialog, entity picker |
| `lib/` | API client, formatting, polling |

Profiles are grouped by kind of device (`profiles/inverters/`, `meters/`,
`loadpoints/`, `loads/`); a profile is identified by its `profile` field, not
its path.

Module optimizers have profiles of their own in `profiles/optimizers/` (schema
`schema/optimizer.schema.json`), battery modules in `profiles/battery_modules/`
(schema `schema/battery_module.schema.json`). Each names the integration, how its
devices are recognised and the unique_id key of each value; values an integration
does not have are simply left out.

## Development

The backend runs as a plain process during development and connects to a
Home Assistant instance with a long-lived access token:

```bash
cd backend
# In the HA devcontainer the HA venv is active and uv only accepts system interpreters
env -u VIRTUAL_ENV uv venv --python /home/vscode/.local/bin/python3.14 .venv
env -u VIRTUAL_ENV uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/python -m sunflow
```

Settings are read from the environment or from `backend/.env` (git-ignored):

```
# without it Sunflow runs without Home Assistant, with directly connected devices only
SUNFLOW_HA_TOKEN=<long-lived access token>
# optional
SUNFLOW_HA_URL=http://localhost:8123
SUNFLOW_PORT=8099
# refuse a wrong integration token like the App (to test the integration's reauth)
SUNFLOW_REQUIRE_TOKEN=1
```

Inside the App it uses the Supervisor proxy and `SUPERVISOR_TOKEN` instead.

## License

Copyright 2026 Zwer2k. Licensed under the [Apache License 2.0](LICENSE).
The bundled Lit library (`frontend/vendor/`) is © Google LLC under the BSD-3-Clause license.
Licences of works of others and the sources of device facts: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Thanks

Sunflow gets better through the people who contribute. Many thanks to

- [wrfz](https://github.com/wrfz) for the heat pump control, from the design to the code, and for the
  integration [Daikin Heat Pump Control](https://github.com/wrfz/daikin-heat-pump-control)
- [gorbi87](https://github.com/gorbi87) for thorough reports on SolarEdge, Octopus Germany and
  PV arrays on flat roofs
- [odin8822](https://github.com/odin8822) for the Growatt and Deye profiles, tried on a real system

and to the authors of the Home Assistant integrations Sunflow builds on. You want to help too?
Device reports are as welcome as code: [CONTRIBUTING.md](CONTRIBUTING.md).
