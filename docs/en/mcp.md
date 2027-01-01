# MCP server for AI assistants

[Deutsch](../mcp.md) · **English**

Sunflow has a built-in MCP server ([Model Context Protocol](https://modelcontextprotocol.io)).
An AI assistant such as Claude Code can use it to read the data of your Sunflow installation,
e.g. to explain why the plan looks the way it does, why the wallbox did not charge, or where a
forecast was off.

**It only reads unless you allow changes.** No tool can control devices or send anything to Home
Assistant. The SQL query opens the recording read-only and only allows reading statements. An
assistant may change only what you allow under "May change", for now the property (see
[Editing the property](#editing-the-property)).

## Setup

1. In Home Assistant under **Settings → Apps → Sunflow → Configuration → Network** enter a port
   (e.g. `8099`) for "MCP server for AI assistants (read only)" and restart the App. Without a port the server cannot be reached from outside.
2. In Sunflow under **Settings → Integrations**, section "MCP server for AI assistants",
   click **Generate** next to the key. Key and ready-made command are shown **only this
   once**; Sunflow only stores a checksum.
3. Run the command where the assistant runs, e.g.:

   ```bash
   claude mcp add --transport http sunflow http://homeassistant.local:8099/mcp \
     --header "Authorization: Bearer <key>"
   ```

Without a key the server is closed. **Revoke …** invalidates the key immediately;
**New …** replaces it (e.g. if it was lost). The key is only valid for `/mcp`, not for the
rest of Sunflow's interface, and is not part of the data export.

The port is reachable in the home network without encryption (HTTP). Do not expose it to the internet.

## Tools

| Tool | Content |
|---|---|
| `get_status` | version, connection to Home Assistant |
| `get_live` | current power values |
| `get_plan` | current plan with slots, prices, forecasts, loads, warnings |
| `get_control`, `get_control_log` | control and what Sunflow wrote to devices (with errors) |
| `get_settings_log` | changed settings with old and new value (up to 90 days) |
| `get_history` | measured values from Home Assistant's statistics |
| `get_shadow`, `query_shadow_db` | recording planned vs. actual; free SQL query on it |
| `get_energy`, `get_costs`, `get_efficiency` | balances, costs, efficiency |
| `get_data_inventory` | how far back the HA history and past Solcast forecasts go |
| `get_plan_timing` | how long the last plans took, in total and per part, median and maximum |
| `get_learning_sources`, `get_learning_source_quality` | chosen learning sources and how plausible their values are |
| `get_consumer_stats` | statistics of the loads as in evcc: sessions, solar share, price, cost per month, load and vehicle |
| `get_pv_sun` | PV correction by sun position per plane with backtest, soiling in the history, expectation by season with comparison, snow on the modules now or ahead (as planning follows it) and in the weather forecast, direction from Solcast; `horizon`: a proposal for the property scene's horizon from the measurements; `scene`: how well the shading from the 3D scene predicts sun positions without measurements, against the plane's usual factor (shadow mode) |
| `get_appliances` | consumers that are only measured: energy per day, active days, usual hours |
| `get_config`, `get_vehicles`, `get_batteries`, `get_site` | configuration |
| `get_site_scene`, `check_site_scene` | a property as a 3D scene (with `id` when there are several), the buildings' windows and rooms included, with the schema of all settings; check a scene without saving it |
| `get_sources`, `get_tariff_series`, `get_forecast_series`, `get_pv_learning` | prices and PV forecast |
| `get_device_parameters`, `get_device_efficiency`, `get_battery_capacity`, `get_direct_status` | single devices |
| `get_recommendations`, `get_integration_state` | recommendations, data for the integration |
| `get_log` | errors, warnings and notices of the App since the last start, with traceback |
| `get_site_shading` | shading of the PV modules from the 3D scene: per PV array the loss of direct light per module and the share of light by the sun's position, in the cells of `get_pv_sun` to compare with the learned correction |
| `set_site_scene`, `undo_site_scene`, `delete_site_scene` | save a property or add a further one, take a change back, delete a property (only when allowed under "May change") |

## Permissions

Under "May read" you decide per area what the assistant may see: live, plan, prices
and forecasts · history, recording and analysis (with SQL) · configuration and devices · control
and control log · errors and warnings of the App. Version and connection are always readable.
"May change" lists what it may change; at first nothing. A
disabled area is missing from the tool list and refused; some assistants only reload the list on
their next start.

The plan over 96 hours is large. If Claude Code truncates the answer, the environment variable
`MAX_MCP_OUTPUT_TOKENS=50000` helps, or targeted queries via `query_shadow_db`.

## Editing the property

The page **Property** shows house, roofs, PV arrays, fences, trees, paths, street and devices as
a 3D scene. When the devices stand on several plots (house and garden plot, a second building
elsewhere), each has its own scene with a name, its north and, where needed, its own location
for the sun's position. The model also serves the later calculation of yield and shading by the
sun's position, so sizes and orientation should be right. The editor has the important settings
as sliders and switches, all others under "Advanced". An assistant can edit the same scenes over
MCP, e.g. "put a dormer on the back", "split string 2 between garage and carport" or "add a
second property for the garden":

1. `get_site_scene` returns a property (`site`; the first without `id`) and the list of all
   (`scenes` with `id` and name), the **schema** of all settings with description and level
   (`basic`: a control in the editor, `advanced`: only "Advanced"), the forecast planes with
   strings and optimizers (`planes`), each PV array's orientation against its forecast plane
   (`orientations`) and per property which planes and devices already stand there (`placed`).
2. `check_site_scene` checks a changed scene without saving it and names errors with their path
   (`loc`), e.g. `objects.0.building.pv.1.surface`. `hints` names what can be saved but does not
   fit together (see "Rooms").
3. `set_site_scene` saves it (always the whole scene) and answers with the scene as saved
   (`site`) and its `hints`. A scene with a new `id` adds a further property (12 at most). The
   previous version is kept; `undo_site_scene` brings back up to 20 versions, as does the button
   in the editor.
4. `delete_site_scene` deletes a property; `undo_site_scene` with the same `id` brings it back, but without the photos of its building plans.

**Rooms:** the rooms of a floor fill it together, in the wings too. In the editor they move along
when the house or a wing gets larger, smaller or is moved. An assistant that changes these sizes
has to move the rooms' corners too. `hints` tells it what does not fit yet and where: area
without a room (`open`) or in several rooms (`double`), rooms reaching over the outer walls
(`outside`), doors that are not between two rooms (`door`), and plans for a floor that does not
exist (`no_floor`; they are kept).

The **shading** is computed by the browser on the page "Property" from the scene (a button in the
toolbar): from every module rays to the sun for each place it reaches over the year, against
buildings, dormers, fences, walls, other modules, the terrain and trees (with and without leaves).
From that it computes per string what the shade costs electrically: in series the weakest group
of cells holds all back until its bypass diode passes it by; modules with an optimizer are free
of that. `get_site_shading` returns the result; `stale` tells whether the scene was changed since. An
assistant can change the scene but cannot compute the shading anew: that happens when the user
next opens the page.

**Planning before buying:** a PV array with `planned: true` is not there yet. It is drawn
lighter, takes no part in the live values and gets a rough yield estimate with the shading (`kwp`,
`yield_kwh`, without shade `unshaded_kwh`); `get_site_shading` sums what is installed and what is
planned apart. The modules' size and power (`module`), their number, rows, columns and place on
the surface (`count`, `rows`, `columns`, `offset`, `offset_up`) decide the layout. The estimate
scales with the scene's `specific_yield` (kWh per kWp of an optimal array at the place).

**Climate data:** once the user allowed and fetched it, `get_site_scene` carries under `climate`
the data of the place from PVGIS (European Commission, Joint Research Centre): the yield per kWp
of the best and of each PV face, and the horizon. `pvgis` tells whether asking is allowed. Only
the user can allow and fetch it in the interface; an assistant has no tool for it.

For this, tick "Edit the property (3D scene)" under "May change" in **Settings → Integrations →
MCP server**, and "Configuration and devices" under "May read". The scene changes only the
picture and the basis of future yield calculations, no devices, control or planning.

Frame of the scene: sizes in metres; every object has its centre (`x` to the right, `z` towards
the street) and `rotation` clockwise; `north` is the compass direction the back of the plot
faces. PV arrays lie on a surface of their object (`roof_front`, `roof_left`, `facade_back` …),
several per surface; their modules are counted row by row from the lower left and split over
`strings`. With `tilt` above 0 they stand on racks (first row at `offset_up`, further ones `row_spacing` apart) facing `facing` (degrees clockwise from the
object's front), on any roof surface; on a facade or fence they then stand out like a canopy. The
corners of rooms count from the middle of their building, `[x, z]` with `z` to its front.

Everything that can be set is in the schema; the most important parts:

| Part | Content |
|---|---|
| Plot | `width` × `depth` as a rectangle with `borders` per side, or `outline` as corners in order, each with the border to the next corner; `terrain` (an even slope in percent and where it falls to, or free terrain by `points`: places of known height the ground runs smoothly through, and `lines`: height lines `{points: [[x, z], …], height}` for banks and walls of earth, with which it runs straight; `form: "linear"` makes it straight without lines too); `ground` (the cover where no area lies) |
| Location | `latitude`, `longitude` (GPS in degrees, north and east positive) and `altitude` for the sun's position; without them Home Assistant's location applies. `get_site_scene` names the one in force (`location`), Home Assistant's (`home`) and its zones with coordinates (`zones`) |
| `building` | walls, floors (`floor_height`, `wall_height` up to the eaves or `floor_heights` per floor), `basement` (with its height and the thickness of its outer walls; its floor plan is floor -1), `attic` (with its `knee` wall and a level `ceiling`; its floor plan is the floor after the last full one), `roof` (gable, hip, shed, flat with a `parapet`; roofing), `wings` (with their own roof and PV), `roof_parts` (dormers, roof windows, chimneys), `openings` (windows, doors; on wings too; `glass` is the glazed part of a front door or garage door, `well` the light well, sunken courtyard or outside stairs before an opening in the basement, floor -1), `windows` (whether Sunflow gives the other facades windows) and `blank` (facades that stay without), `plans` (floor plan per floor: rooms with name and corners, doors between them, stairs up to the next floor, which gets its opening from them, the thickness of single inner walls, open transitions without a wall), `outer_wall` and `inner_wall` (thickness of the outer and inner walls), `outer_walls` (thickness of single outer walls, such as one against a neighbour's house), `pv` |
| `garage`, `carport`, `fence` | like small buildings; a fence carries modules on its sides as a PV fence; `stands` tells whether a carport is built already or planned like its modules |
| every object | `entity`: a Home Assistant entity whose state its label shows; for an awning a `cover` entity whose position it is drawn out to |
| `plans[].rooms[]` | `area` (the `area_id` of an area of Home Assistant) and `entities` (more entities): what the view into the house shows at the room, display only |
| Yield | `inverter.ac_power_kw` (clipping of the PV arrays of its forecast planes), `pv[].installed` (year) with the property's `degradation` (percent a year); the shading result names `clipped_kwh` and `aged_kwh` per array and `inverters` |
| View | `view`: `azimuth` (where the viewer stands, 180 in front of the plot), `tilt` (0.3 nearly level to 2.2 nearly from above), `zoom`; none: from the front left |
| `balcony`, `awning` | a balcony on a facade (back edge on the wall, `depth` to the front, `height` of its floor, `support` cantilever or posts, `railing` bars, glass, perforated sheet, low wall or none); an awning without posts (on the wall at `height`, `depth` its projection, `tilt`, `extension` 0 rolled in to 1 fully out); both cast shade |
| `tree`, `obstacle` | trees with crown sizes and light transmittance, neighbouring houses and other things casting shade |
| `path` | a path or area: `shape` (rectangle, ellipse, polygon or line along `points`) and `material` (lawn, meadow, soil, bed, bark mulch, gravel, sand, paving, stone slabs, concrete, asphalt, wooden deck, water). With `height` (above the ground around it, negative: a hollow), `slope` and `direction` it shapes the terrain: a raised level, a bank, a dip; `edge` holds it with an embankment or a retaining wall. What stands on it stands at its height; later areas lie on earlier ones |
| `street` | a street with sidewalks and centre line |
| `stairs` | in the garden: steps or a ramp (`form`) between two levels: without `rise` from the ground at its front end to the ground at its back end |
| `battery`, `inverter`, `wallbox`, `grid`, `consumer` | devices, bound to a Sunflow device by `device`; `route` lays their line through points `[x, z]` |
