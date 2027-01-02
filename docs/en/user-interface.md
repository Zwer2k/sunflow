# User interface

[Deutsch](../bedienung.md) · **English**

The top bar switches between the six views: **Live**, **Control**, **Planning**, **Analysis**,
**Statistics** and **Settings**. On phones they sit at the bottom with icon and name. A number on "Analysis" shows open
recommendations. On top of these comes **Property**, the 3D scene with its own guide:
[Property](property.md).

Control, Planning, Analysis, Statistics and Settings are divided into **areas**, each a page of its own:

| View | Areas |
|---|---|
| Control | Home battery, each consumer and each heat pump (with its log), priority, log, changed settings |
| Planning | Overview, planned control, controllable consumers, battery, PV & consumption, room heating, costs & prices |
| Analysis | Recommendations, energy balance, electricity costs, review, battery, PV, learning, heat pump, technical |
| Statistics | History, split, consumers & vehicles, charging sessions, heating |

Where the menus stand on tablets and computers is chosen under Settings → Display → **Menu**: the **main
menu** at the top (a bar) or on the left (a column), the **submenu of the areas** at the top or on the left
(a column next to the page). With both at the top there are three ways for the submenu:

- **"at the top, to open"**: it opens below the entry of the view, when pointing at it or clicking it with
  the mouse, otherwise with a tap. The page changes only once an area is chosen. On wide screens the entry
  names the open area.
- **"at the top, as a second row"**: the areas of the open view are always in sight below the main menu, in
  the same frame. A click in the main menu opens the view at once.
- **"at the top, separate above the page"**: the areas are a bar of their own above the page.

With only the submenu at the top the areas are tabs above the page. With both on the left the areas open below the open
view in the column of the main menu. A main menu on the left can be collapsed to icons with the button at
its foot (each browser remembers it); the areas then stand as a column next to the page. The choice
applies to every browser; with "only in this browser" a browser keeps its own. On a phone the main menu
is always at the bottom and the areas a row above the page.

Below that, **"Choose areas, put them together and in order"** sets up the submenu of each view. An area
without a tick is left out of the menu; "Search and jump" and links still open it. "Sunflow controls" is
hidden under "Control" at first, it stands in the settings. Areas can be put on one page: "with the one
above" places an area below the previous one, the arrows change the order, "All on one page" puts all
together (the submenu then disappears). For example the charts of battery, PV & consumption and costs of
"Planning" stand one below the other and show the same period. An entry put together can have a name of
its own. Under "Control" each consumer and each heat pump has an entry; with "all on one page" they stand
side by side instead, in up to three columns depending on the width (1 to 3 can be set), as they do when put together with other
areas. You can also untick the log shown below the controls of the home battery, each
consumer and each heat pump; the area "Log" holds the same entries. This applies to every browser.

"Room heating" (Planning), "Heat pump" (Analysis) and "Heating" (Statistics) only exist once a heat pump is
set up.

The open view and its area are part of the address (e.g. `#/plan/costs`, `#/setup/devices`): a reload stays on the page,
the browser's back button leads to the previous view, and a page can be bookmarked.

At the right of the menu bar (on a PC):

- **What Sunflow is doing**: "Controlling" (green – Sunflow controls devices), "Paused" (amber, the
  reason is in the tooltip), "Preview" (Sunflow controls nothing, the plan only shows what it would
  do) or "Offline" (no connection to Home Assistant). A click opens "Sunflow controls" with the switches. On a phone a coloured
  dot at the "Control" icon shows the same.
- **Search and jump** (magnifier, **Ctrl+K** or **⌘K**, or **/** outside of input fields): finds
  views, the sections of every view (e.g. "Log" in Control, "Cost over time" in Planning, "Efficiencies"
  in Analysis, "Sessions" in Statistics), areas of the settings, single settings and
  devices – also with typos and related words – and jumps there; the section is highlighted
  briefly. The colour scheme, the explanations and the expert mode can be switched from here
  too. Arrow keys choose, Enter opens, Esc closes.

Two switches hide in every view what you no longer need; each browser remembers its choice, both
start switched on. They only appear where there is something to hide (explanations everywhere
except Live, recommendations only in Analysis): on a PC at the far right of the menu bar, on a
phone at the far right of the line with the view's title (e.g. "Control"):

- **?** – explanations (descriptions below headings and fields, "What does … do?"). A small ? stays
  in their place and shows or hides just that text on a click; for a paragraph under a heading the
  ? sits behind the heading and the text below it, also when buttons share the heading's row
  (for example "History and forecast"); card titles in the settings count as headings and
  stand for all of the card's explanations that belong to no field. Collapsible ones ("What does … do?") open
  completely on the ?; for the strategies it sits behind the strategy's name, for input fields
  behind their label (the text stays below the field). The collapsed explanation of the active
  strategy under "Control → Home battery" always stays visible.
- **Light bulb** – recommendations under "Analysis" and their number on "Analysis".

Under Settings → Display → **Explanations** you choose where a hidden text goes: in its place (as
above) or into a **column on the right**. It then shows the explanation of the ? clicked last and,
below it, what the open page is about. From about 1280 pixels width the column always stands next to
the page; narrower it slides in on a click, on a phone as a sheet from the bottom. Explanations with
buttons or links of their own always open in place.

Light or dark follows Home Assistant's theme (chosen in the profile, or switching with the sun);
opened on its own in a browser it follows the device's setting.

## Live

![Live](../images/en/live.png)

The energy flow shows what is flowing right now: PV (top, with one circle per string), grid,
home battery, house and the controllable loads such as wallbox and hot water. Animated lines show
where energy is going.

Below the energy flow on the right you choose the view; each browser remembers its own. On a phone
this is one button with the current view's symbol at the far right of the "Live" title line, which
opens the choice. On a phone the line below the energy flow (losses), the
quick controls and today's figures stay at the bottom above the menu bar while scrolling, as long
as they take at most 60 % of the screen:

- **Diagram**: the large graphic with strings and animated lines.
- **Bars**: two flat bars, "From" (PV, battery, grid import) and "To" (house, loads, battery,
  export), each across the full width with the values below; the battery's state of charge and
  whether it charges are in the line below. Fits next to the quick controls.
- **Tiles**: one small tile per component and load with power, state and level; also shows more
  than four loads.
- **House**: the site as an animated picture – sun (brighter and faster with more PV) or moon and
  stars, clouds from the weather, panels on the roof, grid pole, battery with its level, hot water
  tank in its temperature colour, carport with wallbox and car. Glowing flows run from the inverter
  to each part, thicker and faster with more power. "Reduce motion" in the system stops the motion.
- **3D**: the site as a spatial drawing with callouts like a brochure. Up to four roof faces (house
  roof south, the north side hinted behind the ridge, annex, carport), up to two inverters with up
  to two batteries each below them, grid connection, up to two cars with their wallbox under the
  carport. Strings go onto the roof by
  their forecast plane: a plane named e.g. "North…" or "Carport" lands there, the others in order.
  E-bike (in the back north corner), heat pump, hot water tank, washing machine, dryer and stove only appear when set up as
  loads with a power measurement (recognized by name); the appliances in the house show through
  the big window.
- **Property**: the property's 3D scene (page "Property") with its live values, in your saved view.
  It is the heaviest of the views, but only while it is chosen and in sight; "Motion of the energy:
  calm" for the property eases weak devices.

- **House** shows consumption without the controllable loads; "total" below includes them.
- **Battery** shows power, direction and state of charge; the ring is the state of charge. If the
  battery reports values per module, the number of modules is shown at the circle and a click opens them:
  - **Now**: the modules as a tower, each filled by its state of charge. Which values appear (state
    of charge, voltage, current, temperature, cell spread, SOH, cycles, capacity) can be toggled.
    A state of charge 10 percentage points or more away from the modules' mean is marked, as are
    reported alarms, protections and faults.
  - **Daily profile**: state of charge, current, temperature (warmest sensor) and cell spread per
    module over a day. Drifting states of charge show an imbalance, a growing cell spread a weak
    cell or missing balancing.

  Which batteries report values per module is described by the battery module profiles (see
  [Devices](devices.md)); today Sofar BTS, Huawei LUNA2000 (per pack) and SolarEdge batteries. Values an integration does not have
  are simply left out.
- **Wallbox** shows charging power and the state of charge of the detected car.
- **PV strings**: the number at the circle is the number of optimizers. A click opens the module
  optimizers of the string with their current values (see [Optimizers](optimizers.md)).

  <details><summary>Example: optimizers of a Huawei string</summary>

  ![Optimizers in the Live view](../images/en/live-optimizers.png)

  </details>
- **Weather**: current conditions and forecast, switchable between **Hours** and **Days**;
  swipe or use the arrows. It can be hidden under [Settings → Display](settings.md#display).
- **Quick controls** (on a PC to the right of the energy flow, which takes 60 % of the width on the left; on a phone below it): one row per load you pinned under Control, with
  power, state of charge and charging window (start of the next one, end of the current one), and the modes as small buttons: € Cost-optimal,
  PV PV only, ⚡ Now, ⏸ Pause. Each load takes one line; if the buttons do not fit for one of
  them (e.g. on a phone), one button per load shows the current mode and opens the choice. These buttons have the same
  width in every row, as do the target buttons; the entries of a choice stay on one line. A change applies until midnight.
  A ⚠ shows an error or a warning of the control (text on hover, in full under Control), "planned only" a device
  Sunflow does not control. For "Charge battery" without a plug
  sensor, 🔌 switches "plugged in now". At the wallbox a button with a car symbol shows the choice – "detect" or the chosen vehicle – and
  opens the list; 🎯 shows the target (state of charge or
  temperature) and opens a knob for any value up to the
  [highest target by hand](settings.md#loads), "Default" (with its value) undoes the change. Without pinned loads
  the block is not shown.
- **Today** sums up the energy meters: PV generated, consumed, grid import, exported,
  inverter/battery losses, self-sufficiency and self-consumption. Where an inverter has no yield
  meter of its own (or one that also counts the battery's discharge, as with SolarEdge StorEdge),
  Sunflow takes its own PV string meters from the integration for PV generated.
- **Inverter/battery losses** (below the energy flow, average of the last minutes): the balance
  of PV, grid and battery minus the measured house consumption, i.e. conversion losses and the
  devices' own consumption. Under **Today** the value also contains the battery's standby use
  (from the SoC) and no meter difference; that has a tile of its own beside it. Home Assistant's energy dashboard counts them as house consumption,
  so it shows more consumption and more self-sufficiency than Sunflow. Only with a consumption
  counter or measurement.

<img src="../images/en/live-mobile.png" alt="Live on a phone" width="300">

## Control

![Control](../images/en/control.png)

Changes to the plan. Strategy, target and battery mode are temporary; afterwards the defaults
from the settings apply again. For the home battery, **Overrides apply** sets for how long: until
midnight, 4 hours or until further notice. A consumer shows a small selection of its own at the top of
its frame once something was changed. At a wallbox a change first lasts **until charging ends**,
i.e. until the car is unplugged, otherwise until midnight. The switches under "Sunflow
controls", the priority and a chosen vehicle (until it is unplugged) stay until you change them.
Sunflow replans immediately after every change and carries the new plan out right away; while it
calculates, "Planning …" stands beside the heading.

On the battery and the loads the line **"Now: …"** shows what Sunflow does with the device, why and since
when, with errors and warnings below it. **"Planned only"** means that Sunflow does not control the device,
because control is off or the device still lacks something; the link beside it leads to the right place.
When a device could not be handed back yet after switching off, "Not handed back yet" stands below it with what
it still does.
While the plan limits the PV (e.g. at a negative price), that is shown at the very top.

- **Heat pump**: what it does now, mode (Off, Learning only, Learning + control), room setpoint and the
  history of rooms and flow; its writes are in the log (see [Settings](settings.md#heat-pump)).
- **Sunflow controls** (under Settings → Sunflow controls, on request also here): main switch and one switch per device, with each
  device's state. Details in [Handing over control](control.md).
- **Home battery**: strategy for the period (Balanced, Absorb PV, Self-sufficiency, Battery use;
  short on a phone: Balanced, PV, Self-suff., Battery).
  "What does … do?" expands the explanation of the strategy.
- **Loads**: per wallbox, hot water tank or own load the mode (Cost-optimal, PV only, Now,
  Pause) and the target (state of charge or
  temperature): default, a preset or any value via "±" with the knob (drag, mouse wheel,
  arrow keys or −/+, then "Apply"). For the wallbox you choose the vehicle or let it be detected; the scanned card is
  shown in brackets, e.g. "Fiat 500e (Card 1)". With a sensor set up you also see the voltage of
  the car's 12 V battery. Below it says what the plan intends, or why nothing is planned.
  The **pin** at the top right puts the load's modes on Live as quick controls; for all browsers
  and devices.
- **Priority**: if PV surplus is not enough for everyone, the top entry gets it
  first. With **Limits** a load waits until storages ranked higher reach a level,
  e.g. hot water only above 90 % home battery. Until then it gets no PV or battery power, only grid
  power where the plan provides it. Control checks the limits at every step against the measured
  values, not only the forecast. Limits go in 1 % steps. A limit on the home battery above its
  charge limit (e.g. 100 % at 98 %) counts as met once it reaches the charge limit – otherwise it
  would hardly ever be met. A car only holds back while plugged in, not on the way or only
  expected. A car plugged in but not recognized yet (level unknown) holds waiting loads back.
- **A guest at the wallbox:** choose "Another car (guest)" in the car selection. The wallbox then
  regulates itself until the car is unplugged; "Pause" stops this car as well.
- **Log**: what Sunflow wrote to devices, with reason and errors, and changes made by
  others with their trigger. Filters by device, period, "only external changes" and "only errors
  and warnings".
- **Changed settings**: when which setting or override was changed, with the old and the new value
  ([more](control.md#changed-settings)).

<img src="../images/en/control-mobile.png" alt="Control on a phone" width="300">

## Planning

![Planning](../images/en/plan.png)

Left of "now" are measured values, right of it forecast and plan.

- **Header**: planned action now (and what actually happens), expected savings compared to plain
  self-consumption – split into electricity, backup heating (if set) and the value of what is left
  in the battery beyond self-consumption at the end of the plan –, expected electricity cost and
  expected state of charge at the end of the plan. **Recalculate** replans immediately.
- **The next 24 hours** as a picture: sun, electricity price and household, below them the state of
  charge, every controllable load in its own row and the grid import. Up to four numbered moments
  name what matters most in the plan. "sun alone" only appears where practically nothing comes from
  grid or battery meanwhile. Hover or tap for the values of a quarter hour; the arrows page on to the
  end of the plan. All of it is forecast and plan, not measurement; "Preview" means that Sunflow does
  not control any device yet.
- **Notices** in yellow, e.g. when a PV forecast does not reach as far as the plan.
- **Planned control**: the sections of the plan with their action
  (self-consumption, hold battery, charge from grid, limited discharge …) and state of charge
  from → to.
- **Controllable loads**: target, deadline and what is planned per load,
  or why not.
- **Room heating** (with a heat pump): the planned room temperature within the margin around the room
  setpoint and the heat pump's power draw, planned and without planning; marked "would preheat" (always, for
  now), otherwise why it is not planned (see [Planning](planning.md#room-heating)).
- **Why does Sunflow charge from the grid?** Below the state of charge chart, for each planned grid
  charge:
  - what a kWh charged this way costs with losses and wear, and what grid power costs until the next
    cheap period (with "Battery use" including its premium);
  - what the battery covers in the house until then and what the sun recharges;
  - what should be left at the end: discharge limit or backup reserve, and the buffer;
  - what keeps the charge from being larger: charging power, a full battery, room for more sun –
    or that charging more would cost more than it saves.
- **Why does the battery give less than it could?** Below that, for each time the plan holds the
  battery or limits its discharge: what comes from the grid instead, at what price, and what the
  energy is kept for:
  - a consumer (such as the car) shall not charge from the home battery;
  - dearer hours afterwards, which the battery then covers until it is at its discharge limit;
  - the buffer for a day with less sun or more consumption than expected;
  - the time after the end of the plan;
  - or that it makes no difference: the battery does not last anyway and the price stays the same.

  An empty battery that has nothing to give is not listed there, nor short pauses at the same price.

  The reasons are folded, each entry shows its heading; a click shows the explanation. Folded as
  well below them are the **planning assumptions**: what was learned from PV, buffer, room for more
  sun and the learned use of car and hot water.
- **History and forecast**: charts for state of charge, PV production and
  house consumption, grid import and export, cost over time and import price.
  - Period 24 h, 48 h or 7 days; page with ‹ ›, **Now** jumps back.
  - Dragging sideways with mouse or finger moves all charts together.
  - Clicking a number on the power axis zooms to it; clicking again shows everything.
  - In the chart of PV production and house consumption, clicking a legend entry highlights its
    lines, a second click hides them so the scale fits the rest, a third shows them again.
  - Clicking an entry in the legend of the state-of-charge chart shows only that one in its unit
    (kWh or °C) with its target.
  - Dashed lines are forecast or plan, solid lines are measured. Estimated prices beyond the
    published ones are dashed as well.
  - Checkboxes show the uncorrected forecast of the source (Solcast, Forecast.Solar) and total
    consumption including controllable loads.

## Analysis

![Analysis](../images/en/analysis.png)

How well do forecasts and decisions match reality?

- **Heat pump** (with the learned values): the learned heating curve with its start values, the house in
  sentences and the details of the control (see [Settings](settings.md#heat-pump)).
- **Recommendations**: hints where a setting does not fit the measurements, e.g.
  a hot water demand set too high, or a measured battery efficiency. **Open** goes to the
  setting, **Hide** hides the hint.
  If a measured value is missing regularly in the last 14 days (at least 10 % of the time, on three
  or more days), it is listed here too, with what Sunflow cannot learn because of it: state of
  charge of battery and car, grid power, house consumption, PV power per plane (in daylight only)
  and outdoor temperature. Times when Sunflow itself was not running do not count.
- **Energy balance**: self-sufficiency, self-consumption, PV, consumption, grid,
  battery and efficiency for today, 7 or 30 days, from the devices' energy meters. With the
  split of the losses:
  - **Left in the battery**: content at the end minus at the start, from the SoC.
  - **Battery standby use**: charged but neither discharged nor stored, i.e. what the modules'
    BMS and converters draw themselves. While Sunflow holds a reserve, this is recharged from the
    grid again and again.
  - **Conversion losses**: conversion and idle use of the inverters.
  - **Meter difference**: when the grid comes from the energy dashboard (usually the utility
    meter) and the consumption from the inverter, whose grid meter measures something else, the
    difference is not a loss. Positive means the utility meter counts more import.

  The SoC comes in 1 % steps, the meters often in 0.1 kWh; over a day or longer the split is
  reliable, over a few hours it is not.
- **Electricity cost**: net cost (import minus export) compared to "without battery"
  (PV only) and "without PV and battery", and the savings, over 30 or 90 days. "Without battery" is
  calculated per hour from the counters: what the battery gave would come from the grid, what it took
  would be fed in or not bought. When it charges for the next day, a single day can look cheaper
  without it. The tiles show the sum over the period with the
  average per day below it, the chart every day on its own.
  The price of each hour comes from the tariff entity's statistics; where they are missing or end,
  from its state history and then from Sunflow's own recording. Hours without a price are left out
  of the costs and named below them.
- **Review**: every past day computed again with what was measured – as it ran, **without control**
  (the battery only follows surplus and demand, above the same backup reserve) and **with a perfect
  forecast** (the optimizer knows the day's PV and consumption). Costs are grid import minus feed-in
  plus the battery's wear, as the plan weighs them. What is left in the battery at the end of the day
  counts what it saves on the measured next day; so a day is computed only once its next day is
  recorded too (a few every hour, the last 30 days).
  - **Without control**: what Sunflow saved or cost against a battery without control.
  - **Forecast and deviations**: actual minus the perfect forecast with your strategy – at most this
    much a perfect forecast would have saved.
  - **Strategy**: the perfect forecast with your strategy minus the perfect forecast by cost alone –
    what the strategy costs on purpose (e.g. the premium of "Battery use").

  A click on a day shows the reason for its grid charge as planned when the charge began, and what
  the perfect forecast would have charged. The losses are the configured efficiencies; if the real
  battery loses more or less, that is part of the difference too.
- **Plan a battery**: works out with your measured grid and battery values and the price history
  of the last 30 days, 90 days or a year what a battery would have saved. Per scenario you enter
  capacity, usable share, charge and discharge power, battery and inverter efficiency, purchase
  price and cycles (giving the wear) and whether it works **in addition** to the existing battery
  or **instead** of it. **Use the existing battery** adds your battery with its values, so you can
  work out other settings (grid charging, wear, power) in hindsight. Each scenario is calculated
  as plain self-consumption without control and run as Sunflow does with the strategies you pick
  above the table (Balanced, Absorb PV, Self-sufficiency, Battery use; each browser remembers the
  choice). The strategies know prices and consumption in advance – an upper bound no planning
  reaches. Wear is not part of the electricity cost; a strategy with more cycles per year wears
  the battery more. The table shows import, export, electricity cost, saving
  against today, scaled to a year (without seasons), cycles per year and, with a price, the
  payback. With an existing battery, **No battery** at the top is the house without any battery;
  the column "vs. no battery per year" shows what your battery today and each scenario save
  against none – a negative value means the losses cost more than the battery brings. With a
  purchase price entered for your battery's wear, "Measured" shows its payback against no battery. With hourly
  values the saving is a little too high, as import and export within an
  hour net out. Sunflow controls nothing here.
- **Efficiencies**: battery and inverter over 30 days, 90 days or a year. If, by its counters, an
  inverter delivers more AC than DC went in on average, the counters do not fit together: a note
  takes the place of a curve above 100 %.
- **Capacity of the batteries (test)**: for batteries with charge and discharge counters the usable
  capacity per month, from runs over at least 30 % state of charge. Charging counts the energy
  before the losses, discharging after them; the mean of both is the capacity, whatever the
  efficiency. The battery's standby use is taken out, or it would look smaller where it discharges
  slowly. Beside it the share of the capacity set (ageing) and the efficiency each way.
  Once a day Sunflow evaluates the last year. When at least three of the last six measured months
  agree within 10 %, planning uses their median instead of what the device reports. If it is
  implausibly far from the reported value (below 70 % or above 115 %), the reported one applies. A
  capacity entered in the parameters always comes first; when it is off by 5 % or more, a
  recommendation appears.
- **Learning**: how much of the PV forecast actually arrives (overall, per cloud cover,
  per hour, per plane) and how far the house consumption model is. Per roof plane, "Relearn from
  today" resets learning, e.g. after trimming a tree. Sunflow notices snow, leaves and cleaning itself
  against the other planes and shows it at the plane (see [Planning](planning.md#learning)).
- **PV per plane**: per roof plane the measured strings against Solcast's raw forecast, hourly over
  the last 3, 7 or 14 days, and to the right the raw forecast with its range (p10 to p90) and what
  Sunflow expects from what it learned. Above it the share: how much of the raw forecast was
  measured and how much Sunflow expects for the next days. Depending on the
  [PV risk](settings.md#planning) planning is a little more cautious still.
- **PV by sun position (test)**: learns per roof plane from Solcast's past forecasts and the measured
  strings how much of the forecast arrives per sun elevation and direction, separately for clear
  and cloudy hours. It also learns how far towards p10 the measurement lies when the forecast is
  uncertain (p10 far below the mean, e.g. with low stratus); planning uses this only where it is
  better in the backtest. The shading map shows orange where less arrives than usual for this plane under a clear sky (shade), blue where more. The
  backtest learns without the last 3 weeks and compares the deviation per hour on them with the raw
  forecast and the correction by time of day. Planning uses it only once switched on under
  Settings → Planning, and only for planes with at least 60 days and a better backtest.
  If a plane delivers far less than usual at this sun position for several days in a row (without
  a history of its own: less than half of the forecast), a hint points to leaves, snow or dirt;
  Sunflow does not learn from these days. If a plane with a model delivered less than 90 % of the
  learned yield on at least two of the last days (e.g. autumn leaves), Sunflow plans with this lower yield and goes
  back by itself as soon as it delivers more (checked every 3 hours). Days with frost in daylight
  do not count for it: snow and rime are no soiling, and snow is planned with on its own (see
  Planning). "Relearn from today" also
  drops the history by sun position, so use it after trimming a tree or replacing modules, not
  after cleaning.
  Once the shading from the 3D scene is computed for the plane, the tile **Property model for sun
  positions never measured** shows whether the scene predicts sun positions without measurements
  better than the plane's usual factor (shadow mode, see
  [Property](property.md#comparison-with-the-measurements)).
  **Soiling in the history** lists what Sunflow finds in the whole history (up to two years):
  periods in which one plane delivered clearly less than the others (suddenly as with snow,
  gradually as with leaves, or until a cleaning), and days on which all planes delivered almost
  nothing in frost (snow on all of them). With the yield meanwhile as a share of the clean yield and
  the lowest outdoor temperature (when chosen under learning sources). For analysis only: planning
  does not use the list; Sunflow is to learn from it later when leaves or snow are to be expected.
  **Expectation by season (test)** learns from it per plane and month on which part of the days it
  was soiled and how much it delivered then, and after how many days leaves came back after a
  cleaning. From that follows the expected share of the clean yield for the next 7 days. Each day
  Sunflow keeps what it expects for tomorrow and, once measured, compares it with today's approach
  (keeping the current state): "Comparison" shows the mean deviation of both from 7 days on.
  Planning does not use it yet. With snow on the modules or snowfall forecast, the same note as in
  Planning is shown there.
  Per plane it also shows what is entered at Solcast (direction as a compass point, tilt) and
  whether the measured day curve fits: if the plane delivers clearly earlier or later along the
  sun's course than forecast with a clear sky (from 15°), Sunflow asks whether the direction is
  right. Shade in the morning or evening shifts the value as well.
- **Data for learning**: how far back Home Assistant keeps what Sunflow can learn from: history at
  full resolution (the recorder's retention), long-term statistics, weather with or without cloud
  coverage, and Solcast's past forecasts. Below, per measurement, since when it is there and how
  often it changes, also per optimizer (power and temperature per module). Checked at most hourly; **Check again** asks right away.
- **Planning time**: how long the last plans took (up to 200 plans, since the last start), in total
  and per part: states, electricity prices, PV forecast, weather, histories from Home Assistant,
  learning, optimization. After a change of the settings the view waits up to 20 s for the new
  plan; the longest part shows what for. A plan taking 10 s or more is logged once with its longest
  part, and once more when plans are fast again.
- **Shadow mode**: every 15 minutes Sunflow records what it would do and what
  actually happened. The chart compares the actual state of charge with the one the plan expected
  **6 hours before** (every new plan starts from the measured state of charge, so the latest one
  would almost always match the measurement). Values exist from 0.78.33 on. The table lists the
  sections where the decision differed. **Export data** and **Import export** are here.
- **PV and load forecast** (tiles, last 14 days): rated is what was known in advance, not the plan
  of the quarter hour itself, which already follows the day so far and would almost always be right.
  The large value is the forecast of the **evening before**: Sunflow keeps the first plan from 18:00
  on for the whole next day, as decisions like charging from the grid at the cheap tariff rest on it.
  Below are the mean deviation per quarter hour (and whether the forecast was too high or too low on
  average) for the evening before and for the plan from **6 hours before**. PV counts only in
  daylight so nights do not shrink the error; the load forecast is compared without controllable
  loads. Values of the evening before exist from 0.80.14 on.
- **PV forecast services compared**: each service's raw forecast (before learning) of the evening
  before against the measured PV of all planes. Planes of a service not assigned to an inverter
  (e.g. Forecast.Solar next to Solcast) are fetched for this but not planned with. This shows which
  service hits better for you.

## Statistics

Charging sessions and runs of the loads, modelled on evcc's statistics. Sunflow builds them from
its recording (per quarter hour), back to its beginning. A charging session at a wallbox lasts from
plugging in to unplugging, pauses included; the recognized vehicle and card are recorded from
0.78.74 on. Before that, and for the other loads, a run ends after an hour without power.

- **Period** (30 days, 12 months, this year, last year, total) and filters by load and vehicle.
- **Charged**, number of sessions, **solar share**, **Ø price** and **cost**: grid import at the
  price of its quarter hour, PV at the feed-in not earned (as evcc counts). Energy from the home
  battery counts by what filled it: its PV part as sun, its grid part as paid at the price when the
  battery was charged. A battery filled from the grid at night brings no sun into the car. **Paid**
  is the grid import plus the battery's grid part, **saved** the difference to all
  from the grid; both only from Sunflow's own recording. **Ø power** counts only the time power
  flowed, not waiting while plugged in.
- **Chart as in evcc**: energy, solar share or price per day (up to 100 days, by itself for "30 days"), month or year; the energy stacked by
  origin (sun, home battery from sun, home battery from grid, grid), by load or by vehicle (the five largest, the rest as "Other").
- **Share of the energy** as rings per load and per vehicle, tables per load and per vehicle, and
  the list of sessions with vehicle, card and state of charge before/after.
- **Heating** (with a heat pump): per day and month the heat (room heating, hot water, defrosting), the
  electricity, the **coefficient of performance** (heat ÷ electricity over all times both are known, defrosting and
  starts included; also per room heating and hot water), solar share, cost and saving as for the charging sessions
  (the heat pump gets its share of the PV surplus by its power), compressor starts and writes. Sunflow takes
  the electricity as Daikin Heat Pump Control does: a measurement of your own chosen in the heat pump's setup
  under "Advanced" at "Electric power", else the inverter power of the UART device (estimated, without fan,
  pump and controller, so a little low). It is recorded from this update on; earlier days show heat only.
- **Take over data from evcc …** (folded at the very bottom): once, from evcc's address (Sunflow reads `/api/sessions`) or a
  file (that answer as JSON, or the CSV export of evcc's sessions page, German or English, also
  with the state of charge before/after). The
  preview shows count and period and matches loadpoints and vehicles by name; this can be
  changed. Taken over sessions only count before Sunflow's own recording of the load, and
  sessions taken over twice are recognized. From evcc Sunflow only knows the total cost, not the
  grid part paid. **Remove taken over** deletes them again (e.g. to take them over with another
  matching).

