# Changelog

## 0.86.1

### New

**The coming day at a glance:** The overview of the planning page now draws the next 24 hours as one picture: sun and sky, electricity price, household, battery, every controllable consumer in its own row and what is left from the grid. Up to four numbered moments say what matters, e.g. why the battery charges from the grid or that the car charges on sun alone. Hover or tap for the values of each quarter hour, and page on to the end of the plan.

### Fixed

Fronius GEN24: the strings (MPPTs) are measured one by one and can be assigned to the PV arrays. So far
Sunflow offered only "String 1", which was the PV of the whole system. Arrays assigned to it stay with the
whole PV, now called "Whole PV", and keep what was learned; to learn each array separately, choose its string
under the PV forecast. With several inverters on one SolarNet only the whole PV is offered. Optimizers
assigned to "String 1" need their string chosen again.

Inverters without measured strings show their PV as "Whole PV" instead of "String 1".

### Documentation

The start pages of the documentation and the README open with a picture, "A day with Sunflow": what it sees
coming (sun, price, household) and what it makes of it, on one time axis.

## 0.86.0

Stable release with the changes of the Edge versions below.

### Highlights

- **Property – views into the house:** besides walls cut low there are now full walls, the view from above with the size of each room, and the floor plan as a drawing. It shows the measures of rooms, windows and doors on demand and has tools to measure lengths and areas.
- **Property – easier editing:** the property fills the whole screen if you like. Windows, doors, modules and other parts of a building are chosen by a second click, trees can be hidden while you work behind them, and in the floor plan you choose which wall moves, or move it at one room only.
- **Home Assistant – more sensors:** PV, house, grid and battery as measured now, and today's PV, consumption, grid import, feed-in, electricity costs and autarky.
- **Home Assistant – operating and warning:** wallboxes, heating rods and own loads can be set from dashboards and automations (strategy, target, pause). A problem sensor per device tells when controlling it keeps failing or its values stand still. An action answers with the plan, and there is a diagnostics file for problem reports.
- **Appliances:** washing machine, dryer and others show their cheapest start in Home Assistant. With a remote start chosen, Sunflow starts a run you ask for at its cheapest time, never by itself.
- **Hot water:** legionella protection heats the tank to the set temperature in time, at the cheapest hours. It is off until you switch it on.
- **Broken connections:** an inverter, battery or meter whose values stand still for 30 minutes is recognised and left out of planning, control and learning.
- **Consumption forecast:** Sunflow learns how long a deviation of the house consumption lasts, and the plan follows it for the next hours once that proved better.
- **Memory:** the statistics no longer take hundreds of megabytes with several years of recording.

## 0.85.8

### New

Wallboxes, heating rods and own loads can be operated from Home Assistant: strategy, target and pause are
entities for dashboards and automations. A change applies as in the control tab: until the car is unplugged,
otherwise until midnight.

The Sunflow integration offers a diagnostics file for problem reports, without names, addresses, entity ids or
serial numbers.

New action `sunflow_ems.get_plan`: answers with the plan per quarter hour (prices, power, charge level) for own
charts and automations.

The Home Assistant integration reports problems per device: a problem sensor turns on when controlling the
device keeps failing, its values stand still, or a battery or meter gives no values, with the reason in words.
It can be used for notifications.

The Home Assistant integration has sensors for today: PV, consumption, grid import, feed-in, electricity costs
and autarky.

Property: looking into a house shows its walls cut low as before or all at their full height; the view from above tells the size of each room

Property: looking into a house, the toolbar offers the floor plan as a drawing with the measures of the house, on demand also those of rooms, windows and doors, and with tools to measure lengths and areas

### Fixed

The control tab showed the wallbox's own strategy although the recognized car has its own at this wallbox, and
choosing the strategy that looked like the default had no effect. It now shows and compares with the car's.

## 0.85.7

### New

The Home Assistant integration has sensors for what is measured now, all devices together: PV power, house
consumption, grid power (+ import, − feed-in), battery power (+ charging, − discharging) and battery level.
When measuring fails for more than three minutes they, and the PV surplus, become unknown instead of keeping
the last value.

## 0.85.6

### Fixed

Property: looking into a house, the ground outside no longer shows the shadows of things that are hidden there; sun and shadow in the rooms stay

## 0.85.5

### New

Property: a button shows the property in full screen, when viewing and when editing; the editor now uses the whole width of the window

## 0.85.4

### New

Property: a button in the editor hides the trees while you work on what stands behind or below them; the shading calculation still includes them

### Fixed

Property: a click on a small paved area beside a tree, a house or the meter chooses that area; what stood nearby used to take the click

## 0.85.3

### New

Property: single parts of a building can be clicked while editing. The first click chooses the building, a second one on a window, door, light well, roof window, dormer, array of modules or wing marks that part and opens its settings; Esc leads back to the whole building, Del removes the part

Property scene: in the floor plan a wall that runs along several rooms can be moved at one of them only, e.g. the bathroom's part without the bedroom's. Choose it under "Moves" at the wall, or with the tick at the sizes of a room.

## 0.85.2

### New

Appliances that are only measured (washing machine, dryer …) in Home Assistant: a sensor with the cheapest start and a binary sensor while now is a good time.
With a button, script or switch chosen as remote start, Sunflow starts a run you ask for at its cheapest time, on the planning page or with a switch in Home Assistant; never by itself.

While a measured appliance runs, the plan reckons with what it still needs according to its last runs, where that proved better than the usual assumption.

Property scene: when you type a new width or depth of a room, the floor plan marks the wall that moves, names the rooms that change with it, and lets you choose the side. Chosen beforehand is the side whose sizes you typed longest ago or not at all, so what you just took from your building plan stays.

### Fixed

The statistics read the recording month by month: with several years of it they no longer take hundreds of megabytes of memory.

## 0.85.1

### New

Sunflow recognises an inverter, battery or meter whose values stand still because its connection is broken while
the integration goes on showing the last ones. After 30 minutes without any change these values count as
unavailable: Sunflow does not plan, control or learn with them and says so in the live view, the plan and the log.

The consumption forecast for the next hours learns from the recording how long a deviation lasts, from the
consumption now and over the last three hours. It is used once it did better than the fixed rule; Analysis shows both.

Legionella protection for hot water, off until you switch it on per tank: Sunflow heats the tank to the set
temperature (60 °C) after the set number of days (7) at the latest, at the cheapest time before. If the tank was
that hot anyway, the time starts anew.

### Fixed

The consumption forecast no longer learns from hours in which the measured power stood still, also in the past.

## 0.85.0

Stable release with the changes of the Edge versions below.

### Highlights

- **Property – the house from inside:** divide every floor, the basement and the attic into rooms, over a photo or scan of your building plan if you like, with stairs, doors, windows of any shape, light wells and walls of their own thickness. The 3D view looks into each floor.
- **Property – light in the rooms:** see how bright each room is, when the sun comes in and what planned modules, awnings and shutters take from it, for a month and a time of day or over the whole year.
- **Property – live values:** rooms connected to areas of Home Assistant show temperature, humidity, lights, open windows and shutters (display only). The 3D scene can also stand in the live view.
- **Property – modules and yield:** modules can stick out from a facade like a canopy, optimizers are assigned in the editor, the shading counts the sky's light, and the yield per month can be compared per kWp. The sun's path and the moon are drawn.
- **Awnings:** Sunflow can move an awning by sun, wind and rain. It is off by default and has a dry run to try it first.
- **Control says what it does:** the battery and every consumer show what Sunflow does with them, why and since when, and a change takes effect within seconds. Many faults in the control of batteries, wallboxes, evcc, heat pumps and the PV limit are fixed, and devices are handed back more reliably when the control ends or the App stops.
- **Cars:** planning with learned charging losses and departures, trips from a calendar, a guest's car at the wallbox, and a state of charge that can be followed without a sensor.
- **Forecasts:** calendars for days off, home office and absence, single appliances in the consumption forecast with their cheapest start time, and, if you allow it, a better estimate of prices not published yet.
- **Devices:** E3/DC home power stations (measured only so far), more SolarEdge inverters and the go-e Charger V4 over MQTT are recognised. They are not yet confirmed on real devices.
- **Without a battery:** Sunflow records every quarter hour and learns the PV forecast there, too.
- **House consumption:** its source can be chosen in more ways, and it is right with several inverters.

To do with a Fronius GEN24: enter its rated power ("Max. AC power") in the device's settings if Sunflow limits the PV.

Thanks to [wrfz](https://github.com/wrfz) for the fixes for setups without a battery.

## 0.84.32

### New

The source of the house consumption can be chosen in more ways, under Settings → Balance check → Measurement sources: an inverter plus the other inverters and batteries you tick, calculated from PV, grid and battery, or a sensor of your own added right there. Every source shows its current value.

### Fixed

The balance check shows the grid power of meters and the power of wallboxes and consumers instead of an empty PV power.

An inverter that does not measure a second one no longer gives a house consumption that is too low by the second one's power: on "Automatic" Sunflow then calculates it from PV, grid and battery.

## 0.84.31

### New

Property scene: the attic of a house with a pitched roof can be divided into rooms. The plan shows where it is 1 m and 2 m high and counts living space; knee wall and a level ceiling can be set, gable windows, stairs and the 3D view work there, too.

Property scene: light now passes the openings of stairs between floors, down and up, wherever both floors are divided into rooms.

"Light in the rooms" works out the attic, too: light and sun through gable windows, roof windows and dormers. In the 3D view into the attic the sun falls in through them as well.

Property scene: windows in a flat roof now count for the light in the rooms below them, with the sun and the shaft they sit in.

Property scene: rooms can be connected to areas of Home Assistant. The view into the house then shows their temperature and humidity, lights that are on, open windows and shutters. Display only, nothing is switched.

"Light in the rooms" knows shutters: tick "with a shutter" at a window (or at all at once) and set how far they are open, or take their position from Home Assistant. The plans, the list and the calendars show how dark it gets; no shutter is moved.

### Fixed

Property scene: the tables of shade per PV array and per string fit their panel again, the column "Sky" was cut off.

## 0.84.30

### New

Property scene: the light in the rooms and on the windows now includes the basement. The ground, light wells, courtyards, steps and covers take light away, the well's walls throw some back (their colour can be chosen now, white throws back most). Basement rooms without a window no longer count as the darkest room.

Property scene: windows and doors in the basement. Where they lie below the ground they get a light well by themselves; light wells, sunken courtyards and outside stairs can be set freely (size, shape, leaning or planted walls, floor, cover, railing, steps) and show in the scene, the facade and the floor plan.

Property scene: houses can have a basement. "+ BF" in the floor plan adds it, with rooms, doors and stairs up to the ground floor, a height and wall thickness of its own, and parts that are not dug out. It can be looked into like any other floor.

## 0.84.29

### New

Light in the rooms: the plans, the bars and the calendar over the year now use a smooth range of colours instead of four fixed ones, so small differences show, such as the light behind a glass door. The words dark, dim, bright and very bright stay, marked in the legend.

### Documentation

Roadmap: a basement for houses in the property scene is next, with rooms, stairs, windows with light wells and the light in it.

## 0.84.28

### Fixed

Light in the rooms: rooms without a wall between them, such as an open kitchen, no longer change their brightness at
the line where the wall was. Behind a glass door or a passage it is brighter near the door than farther into the room.

### Documentation

The guide to the property is brought up to date: windows and doors, the building plan and looking into the
house have sections of their own, with new pictures of the editor, the floor plan and the light in the rooms.

## 0.84.27

### New

Property: the brightness of the rooms also with the awnings out, and which rooms they take how much light from. Over the year awnings count as rolled in from October to March, for the light on the windows too.

Property: the brightness of the rooms for a month and a time of day, under an overcast or a sunny sky, with the patch of sun and what it throws back. Each room shows over the year when it is bright enough without a lamp.

## 0.84.26

### New

Property: front doors, garage doors and glass doors inside can have glass of any size and place, with ready cuts to start from. It lets light into the rooms and counts in their brightness, hours of sun and the light on the windows.

### Fixed

Property: a door in the floor plan can be turned again, the change was put back at once. The room it opens into and the side of its hinges are now set separately.

## 0.84.25

### New

Property: the place of a window or door can be typed as its distance from the corners of the wall, as building plans give it, in the floor plan and in the facade. The floor plan draws both distances, also while a window is dragged.

Property: every inner wall can have its own thickness, such as 24 cm for a load-bearing one and 7 cm for a light one. Room sizes, doors, stairs, the inside view and the daylight in the rooms follow it.

Property: two rooms can go over into each other without a wall, such as an open kitchen. Click the wall and choose "Open: no wall, two rooms": both keep their name and area, and daylight passes.

### Fixed

Property: windows and doors say what their width and height mean: the opening in the wall, not the pane. Sunflow takes off the frame itself when it works out the light. The distance from the middle is explained there, too.

## 0.84.24

### New

Property: every outer wall can have its own thickness, on wings too. Click an outer wall in the floor plan: a wall against a neighbour's house, for example, mostly has no insulation and is thinner. Room sizes, the view inside and the light in the rooms follow.

### Fixed

Property: "Done" asks what to do with changes that are not saved yet: save, discard or keep editing. Before, the editor closed without a word, the map kept showing the changes, and they were gone after a reload.

Property: the light in the rooms ("Rooms") is worked out from the rooms and walls as they are now. Before, it could use the floor plan from before the last changes until the page was loaded again.

## 0.84.23

### New

Property: a photo, scan or screenshot of your building plan can lie under the floor plan, so you only have to trace the walls. Sunflow asks which side is the front and how large the house is, then you pull the corners of the house onto those in the picture; photos taken at a slant are straightened. One sheet can serve several floors, and a photo taken with the phone shows up on the computer. The picture stays in your Sunflow and is not part of the export.

Property: how bright the rooms are. Under "Shade and light" a new tab shows the rooms of a house on a grey day, side by side without and with the planned modules, names those that get darker, and tells for each room in which month and at which time the sun comes in. A carport or terrace roof counts as planned while all modules on it are, for the windows as well; its new setting "Already built" changes that.

Property: stairs in the floor plan, straight, L-shaped, U-shaped or spiral. A click puts them along the nearest wall, or you draw them from the lowest step on; the number and depth of the steps can be typed from the building plan. The floor above gets its opening by itself, and in the 3D view of a floor the light falls through it.

### Fixed

Property scene, floor plans: rooms stay with a building when it or one of its wings changes its size, side or place. A room that no longer finds a place is named beside "Save", and it is back once the size fits again.

Property scene, floor plans: walls are drawn the way you lead them, without moving the walls already there; doors can be put into outer walls too; the usual wall thicknesses such as 36.5 cm can be entered, and sizes in metres, centimetres or millimetres. A size that does not fit says how much is possible, and what keeps the property from being saved stands beside "Save". The plan no longer flickers on tablets.

Property scene, looking inside: the house is shown whole and lit right, with the shadows of neighbouring buildings and of its own upper floors, and leaving it brings back the view you had. Windows that touch or stand above one another are no longer missing. Snow on carports and garages casts its shadow.

Property scene, windows: keys pressed in a facade move or remove the chosen window, never the building. Windows stay in their wall and can be chosen by keyboard, small ones can be pulled by their middle, and sizes may be typed in metres, centimetres or millimetres. A wing's sides are named by where they look. The light list leaves out windows behind a wing, marks covered ones, and gives a free window 100 % of the sky's light.

Property scene: rooms that do not fill their building or reach outside are pointed out, on the page and to assistants connected by MCP.

## 0.84.22

### New

A guest's car can be chosen at the wallbox ("Another car (guest)"): the wallbox regulates itself until it is unplugged. "Pause" also stops a car Sunflow does not recognize.

A heat pump in "Learning + control" stands among the devices under "Sunflow controls", with what Sunflow does there and a
link to its mode, and counts for the question before control is switched on. Its own page says when Sunflow writes nothing
although "Learning + control" is chosen, and why.

Sunflow measures on how many phases a car charges when that is not entered, so a one-phase car is planned with its real power and ready in time.

### Fixed

An awning Sunflow moved out rolls in when the control is switched off or the App stops, because nobody watches the wind for it any more.

An awning stays protected when its wind or rain sensor fails: the weather entity counts meanwhile, and without any wind value
the awning comes in after a quarter of an hour. One awning that does not answer no longer leaves the others out in a storm, and
one that only opens and closes is no longer taken for moved by hand.

The plan counts on what each battery can do: one that cannot limit its charging is filled by PV above the everyday charge limit, and one that cannot be held is named instead of offering "Hold". The minimum state of charge says where Sunflow writes it into the inverter.

Batteries do what they are told for as long as planned: a Growatt with solax_modbus 2026.12 may charge from the grid again (its
permission was renamed), and a SolarEdge with Home Assistant's own integration keeps a command longer than an hour and falls
back to self-consumption when Sunflow is gone.

A car that is not ready at its time and still plugged in charges on for up to two hours instead of stopping and waiting for the next day.

A car that takes no power although the wallbox lets it is reported after some 12 minutes, also when Sunflow has no way to wake
it: usually a charge limit or departure time set in the car keeps it from charging. Before, the control showed the planned
power for hours.

A change "until the end of charging" also ends when the car left while the wallbox was offline or Sunflow restarted.

The estimated state of charge of a car no longer falls back to its last report when Sunflow or Home Assistant restarts.

A charge limit Sunflow wrote into the car is set back to the car's own after unplugging or when Sunflow stops controlling the wallbox.

"Now", "As fast as possible" and charging below the minimum state of charge give the car full power again whatever the sun
does. When a part of it was planned from the sun, clouds throttled the car or switched it off. What a car's own settings say
("As fast as possible") now ignores the priority limits as the button does.

A car without a departure time (set or learned) is charged at most two days after it was plugged in, and a hot water tank without a learned use within a day. Every new plan moved that time along and saw later charging without its losses, so with a fixed or a dynamic tariff in the dark season the charge could be put off for days while the control said "not now". At nearly the same price Sunflow now charges sooner rather than later.

The control says what is really going on: a device that could not be handed back yet still shows what it last did, with the
error; one that is not controlled no longer keeps an old error, and one of the other Sunflow App says so. A refused switch
says why until you change something again, instead of for a few seconds. The menu bar follows the main switch at once, the
planning page no longer claims to carry out the battery's plan when the battery is not controlled, and the log names every
value written to directly connected devices. The device test says what is missing for a check it cannot make right now, is
green only when it passed, and leads to the setting when a sign is wrong.

An own consumer with an energy demand per day (e.g. a pool pump) gets it once a day. Every new plan asked for the full need again, so it could run all day and draw several times its need. What it already took counts now, without "Ready by" its day ends at midnight, and a consumer without a power measurement counts with its full power while Sunflow has it switched on.

At the same price all day (or for hours) the battery covers the house at once, instead of holding first and changing its mode with every new plan.

A loadpoint of evcc no longer charges with full power from the grid when the plan counts on the sun: evcc got "Now" as soon as
the plan bought 100 W. Now it follows the sun alone, charges with its smallest power plus the sun when the plan buys a part, and
with full power only when the plan buys nearly all. On sun the plan did not expect, evcc starts and stops as other wallboxes do
(a cloud no longer switches it off), and the card says why it charges.

While evcc controls the home battery, Sunflow leaves it alone in every case: also when evcc holds or charges it (Sunflow only
knew "locked"), and when the App stops or the control is switched off. Before, handing the battery back undid evcc's command,
which evcc sends only once.

Loadpoints of evcc 0.316 and later work again: evcc replaced the modes "PV" and "Min+PV" by "Smart" with a separate switch
for charging all the time, so Sunflow could no longer let evcc follow the sun and gave back a mode evcc no longer knows. As
before, a loadpoint gets back what it was set to, also when evcc was updated in the meantime.

The set value of the heat pump no longer follows slow swings of the flow, and at night Sunflow no longer raises it above the heat pump's own limit.

A heat pump that Sunflow switched off heats again in every case: when the App is stopped or killed while the call is still
under way, when the call fails although the block arrived, when the App stops beside the other Sunflow App, and – new –
after ten minutes without an answer from the App (released by the integration's watchdog). The same holds when the
control is switched off and on again while the heat pump does not show its block. Before, such a block could stay on and
was then treated as somebody else's.

Hot water no longer counts as heating when Sunflow learns how far the flow may be lowered.

Heat pump: minutes in which only the heat pump's own values were missing no longer count as time without heating for the heating curve and the house model.

After a higher room setpoint, an absence or a limited night the rooms no longer get warmer than wanted. The setpoint is reached a little later.

While the heat pump limits the flow itself (by T-Vorlauf Tag, or by Max T-Vorlauf below its own heating curve), Sunflow now
lowers the flow from there and goes on learning. Before, it waited for the limit to end: a steep heating curve from mild
weather kept the heat pump at the upper limit of the flow for good once it got cold.

A block of Sunflow's that was not released yet is released again when the App stops or no longer answers, and the integration repeats what does not arrive. The journal no longer names someone else for Sunflow's own switching.

A heat pump too large for the weather is switched off through its block once the rooms are 0.5 K too warm, also while Sunflow is still learning. Before, it kept cycling and Sunflow never began to control it.

A heat pump without a room thermostat block (Elco) is still switched off in warm rooms after its start margin was learned, and a lost write no longer leaves it off.

A heat pump that shows no program, bypass valve or error code (Elco AEROTOP over ebusd) heats validly for Sunflow all the same; before, nothing the control needs was ever learned from it.

Writing to the heat pump:

- An unavailable entity counts as a failed write, and a value the heat pump already has is not written again.
- A value that arrived although no answer came is no longer reported as changed by somebody else.
- With the heat pump's own heating curve, its room setpoint and Max T-Vorlauf are written again when they never arrived.
  Where that curve cannot give the flow target (mild weather), Sunflow no longer writes the same slope until the day's
  budget is gone.
- A lowered upper limit of the set value holds at once, however small the step.
- "Write now" says so when the value did not go through.

Heat pump: a room sensor that shows an impossible temperature (below 5 or above 40 °C, e.g. 0 or 85 °C of a broken sensor)
no longer steers the heating; the page names it. When the outside temperature is missing, the page and the journal say so.
Writes that fail or never arrive show as a warning at the top until one arrives, instead of as written, and a heat pump
Sunflow switched off says so with the reason. A flow you set in the heating curve stays when the heat pump later heats for
more of the day. The coefficient of performance no longer drops when only the electricity meter goes on.

"Now" for hot water heats until the target is reached, also when a price for the usual heating is set.

The setting for the grid import says that it is a target for the plan and does not protect the house connection.

PV that sits at a limit no longer counts as bad weather: the limit stays instead of being lifted and set again, no battery energy goes into the grid meanwhile, and the PV forecast does not learn from it.

The control log also shows what another App of Home Assistant (e.g. Node-RED) or somebody with the same access as Sunflow
changed at a controlled device. Until now these changes counted as Sunflow's own and were left out.

A car that charges on one phase gets the sun planned for it also at a wallbox set to always three phases. It stayed off below
4.1 kW of sun, although this car only needs 1.4 kW.

While the Supervisor does not answer (e.g. because it restarts), Sunflow no longer takes the other Sunflow App for stopped:
stable and Edge could control the same devices for a moment.

"Pause" also holds when there is no plan. Without the battery's values the loads follow the last plan for up to six hours, and a heating rod switched on by hand is no longer switched off every minute when there is no plan.

Limiting the PV leaves enough of it for a battery at another inverter that the plan wants to charge; if the battery does not
take it, the sun is curtailed after five minutes and offered again an hour later. A limit the inverter has of its own is read
before Sunflow sets one, so a device that is silent at that moment no longer loses it. A Fronius GEN24 needs its rated power
("Max. AC power") for this: with the value assumed until now, a smaller or larger inverter was limited wrongly.

A device you remove, disable or set up differently while Sunflow controls it is really given back: if it does not answer at that
moment, Sunflow says so and keeps trying, instead of leaving a battery charging from the grid or a heating rod switched on. A
device given another entity or profile is handed back with its old setup first.

A setting changed while Sunflow learned a battery value (once a day and after every start) is no longer overwritten, e.g. the main switch or a pause.

A grid meter that reports slowly or stands still no longer drives a car up to full power or the PV limit down to zero.

Taking over and giving back works when an answer gets lost or only part of a device is there: the operating mode a battery had
before is remembered although Home Assistant reported no success, the remaining settings are given back when one of them fails,
and a wallbox that offers some switches only with a car plugged in no longer shows an error without one. A Homevolt battery
passes its device test, whose settings only appear one after the other.

A car whose state of charge is unknown is charged instead of staying locked at the wallbox, also with "At once": it counts from empty since it was plugged in, and as full once it takes no more. Without a battery capacity the wallbox regulates itself, except in a pause.

Wallboxes whose maximum current in Home Assistant is lower than Sunflow's value (OCPP, Mennekes Amtron, NRGkick, Lektrico, V2C) are switched on and given back again. An OCPP wallbox gets a new current every 3 minutes at most, and a Wallbox waiting in a queue counts as plugged in.

## 0.84.21

### New

What you change in the control takes effect right away: as soon as the new plan is there (a few seconds) the devices follow it,
instead of with the next full minute. The same goes for a car that is plugged in.

The control page says on the battery and every consumer what Sunflow does with it right now, why and since when, with errors
and warnings beside it. A device Sunflow only plans says so, with a link to the switch or to what is missing. A PV limit in
force is shown at the top. Live marks a pinned consumer with a problem or without control and shows until when it runs.
Heating rods and sockets are called on and off instead of charging, and the log shows the current and power a device was
really set to.

### Fixed

Easee, KEBA and other chargers controlled by action calls start again right after a stop, get each command once instead
of every minute and no longer fill the log. A charger or load that still draws power five minutes after a stop is
stopped again, with a warning on its card.

Phase switching also works for chargers that do not tell how many phases they use (e.g. Easee, cFos, Vestel): Sunflow
remembers what it switched, sets the right current for it, keeps the pause and the daily limit across a restart and
restores the phases when it hands the charger back. A failed switch no longer stops the charging control: the charger
goes on with the phases it has, and Sunflow tries again later.

Commands to a device that Home Assistant shows as unavailable no longer count as carried out: Sunflow says so and
repeats them until they arrive. Giving something back (a battery to self-consumption, a lifted PV limit, a charger's
phases) also works when the day's writes to the device's flash memory are used up. A device that keeps failing is noted
once in the App log instead of every minute.

Two consumers of the same name no longer follow one plan: the second one gets a number in its name. While evcc controls the
home battery, Sunflow no longer shows an action of its own for it and afterwards sets everything anew. The discharge limit of
a partly planned quarter hour no longer changes back and forth between two steps every minute. A command to a car whose
entity is unavailable is tried again the next minute instead of after the command interval.

Handing devices back is complete now, whichever way it happens. The integration's watchdog, which acts when the App
stops answering, also restores a charger's phases, its previous current or evcc mode and a battery's operating mode, and
knows a device from the first minute it is controlled. Own loads (heating rod, socket) are switched off when their
control ends, the App stops or there is no current plan; before, they stayed on. On shutdown all devices are handed back
at once, and the App gets 40 seconds for it instead of being killed after 10, so an unreachable device or an open browser
window no longer keeps the others from it. A device test can always restore the battery, also when the day's writes to
its flash memory are used up.

Devices connected directly (Modbus, HTTP) no longer depend on each other: one that does not answer holds up neither the values
of the others nor the heartbeat a wallbox needs every few seconds. Sunflow writes its values anew when the control of such a
device begins again, after the device was without power, and when a stopped wallbox goes on charging. The heartbeat always ends
when the device is given back, and after half an hour without Home Assistant directly connected devices go back to their own
control instead of going on with the last command.

Limiting the PV no longer touches a limit the inverter had of its own, e.g. the grid operator's 70 %: it is not exceeded
while Sunflow limits and is set again afterwards, and nothing is written as long as the plan does not curtail. Limits
kept in the inverter's flash memory (Huawei, Kostal) are changed only when the need lasts, instead of using up the day's
writes within half an hour. Two inverters share a correction instead of both making the whole of it.

Charging with the sun no longer swings: when the house takes more than planned, the charging power settles at once instead of
going up and down every minute, and a passing cloud no longer switches the car off. Several consumers share the sun by their
priorities: missing or extra sun counts once instead of for each of them, and with too little sun the battery gives way to the
consumers ranked above it before they are switched off. A car planned with full power from the sun follows it as well instead
of buying the difference.

## 0.84.20

### New

Property scene: look into a house with rooms: a floor in 3D with walls cut open towards the viewer, while roof, modules, awnings and trees keep casting their shadows, so the sun falls on the floor as it would at the chosen time.

## 0.84.19

### New

Property scene: floor plans: divide a building's floors into rooms with a click, cut off corners by dragging, place doors, passages and windows, and type exact measures from a building plan; on a phone too.

## 0.84.18

### Fixed

Property scene: the editor's choice lists (e.g. a window's kind) kept showing the value of the window or object chosen before.

## 0.84.17

### New

Property scene: light on the windows: hours of sun, sky and light by month for every window of a building, and what planned modules and awnings take from it, coloured in the scene ("Shade and light" → "Windows").

## 0.84.16

### New

**Charging a car as it really charges**: Sunflow now plans with the charging losses it learned from the car's reports (a share and a constant draw) instead of the set values, and learns where the car takes less power near full, so the charge still ends in time. The state of charge of a car without any sensor can be followed: switch on "Follow without a sensor" under Settings → Vehicles.

**Cars leave with enough charge more often**: Sunflow now plans with the time before which the car has left on at most one day in five, no longer with the mean departure. A calendar can be chosen per car (Settings → Vehicles → "Trips from the calendar"): an event with a distance ("120 km"), a charge ("80 %") or a Home Assistant zone as its place sets the departure and raises the target when needed.

**Moving keeps what Sunflow learned**: an export now also contains the charging losses and state of charge of cars, the energy per charge of batteries on switched sockets and the PV string counters; "Import export" with the configuration takes them over. After every import the forecasts learn from the merged recording at once.

**Prices not published yet can follow the forecast of wind and sun.** Allow it under Settings → Tariff & forecast → Exchange price ("Use the wind and sun forecast for Germany from Open-Meteo"). It is off until you switch it on; Open-Meteo learns only your internet address, not your location. In a look back on 2026 the estimated prices were about 30 % closer to the real ones. Sunflow uses it only while it did better on the last days than the usual price of each hour, and shows both deviations in the planning under "Costs & prices".

Property scene: windows and doors of any shape (rectangle, arch, round, pointed or triangle, slanted, own outline), with casements and panes, dragged in a view of the facade or placed from ready ones; also on wings, and facades can stay without windows.

**Special days in the consumption forecast**: choose calendars of Home Assistant under Settings → Planning → "Special days" and what their events mean: day off, home office or nobody at home. Sunflow learns from past events right away and plans the coming days accordingly. With persons chosen, it also notices when nobody has been at home for a whole day and plans with the consumption of the empty house.

### Fixed

Property scene: the gable wall on the right side of a building was invisible from outside.

## 0.84.15

### New

Property scene: Sunflow can move an awning bound to its cover entity by sun, wind and rain: off by default, a dry run that only tells what it would do, or on (only while Sunflow controls). Wind and rain roll it in first; moved by hand, it is left alone for a few hours.

**Consumers that are only measured** (stove, washing machine, dryer …) now enter the consumption forecast individually, as soon as that predicts the last days better than the house as a whole. For appliances you start yourself, the planning page can show when a typical run costs least within the next 24 hours: switch it on per appliance under Settings → Devices → Own consumers ("Show the cheapest start time"). Sunflow never switches these appliances.

PV learning: a shadow comparison tells whether the property scene would help a new plane in its first 60 days: as if each plane were new (a start every month of its history), each week is predicted from the weeks before with the raw forecast, the learning so far and the scene (get_pv_sun: scene.young).

## 0.84.14

### New

Without a battery Sunflow now also records PV forecast, weather and electricity price per quarter hour beside the measurements, so it learns the PV forecast there too; charging sessions get their price.

Live view: the energy flow can show the property's 3D scene ("Property") with its live values; it is drawn only while chosen and in sight.

Property scene: the rear side of bifacial modules standing free (fence, racks, canopy) is shaded by the scene too: the sun from behind and its half of the sky, per module; the table shows it as "rear side … % shaded".

### Fixed

Property scene: the sun path is drawn lower and "show all" frames it, so the high summer path stays in the picture; the yield per month says "Selection" when only a part of a string is left out.

### Documentation

Correction to 0.84.13: that version records PV, grid, house consumption, strings and consumers per quarter hour without a battery, but does not learn the PV forecast there yet. The review still needs a battery that Sunflow plans; the energy balance and costs come from Home Assistant's statistics and always worked without one.

## 0.84.13

### Fixed

Without a battery Sunflow records the quarter hours again: PV, grid, house consumption, strings and consumers were not recorded at all when no battery was taken over, so learning the PV forecast, the energy balance, costs and review stood still – for example after moving a hybrid inverter to its profile without a battery.

Property scene: an array whose direction differs from its forecast plane while another array of that plane matches (e.g. a canopy on the optimizers of a roof string) gets a note instead of the warning to check north, rotation and pitch.

## 0.84.12

### New

Property scene: a string with present and planned modules has two equal chips in the yield per month, "· present" and "· planned", so either part can be shown alone.

Property scene: the sun's path of the day is drawn as an arc over the plot with a dot each full hour and the sun on it; the moon stands where it really is, with its phase (it used to be a fixed decoration in the corner).

### Fixed

After an inverter is moved to its profile without a battery, the recommendation "No state of charge of the battery" goes away at once instead of staying for two weeks.

A slow or failing Energy-Charts no longer holds up every plan by 20 seconds: its prices are fetched in the background, planning waits at most 5 seconds for the first ones and starts again once they arrive. The prices fetched last are kept over a restart, and the log says when Sunflow makes do with them.

Short dropouts of an inverter or a wallbox are no longer learned as 0 W: minutes without a value do not lower the quarter hour, and up to three hours without any value between two measured yields count as a gap. An inverter that is off at night or under snow still counts as 0 W. Applies to values recorded from now on.

## 0.84.11

### Fixed

The field "Vehicle state of charge" of a wallbox now points to Settings → Vehicles, where every car gets its own sensor, and disappears once vehicles are assigned to the wallbox and no sensor is chosen there.

## 0.84.10

### New

Property scene: the yield per month can be shown per kWp, one line per array, to compare tilts and directions month by month.

## 0.84.9

### New

Planning uses the battery's measured usable capacity instead of the value the device reports, once at least three of the last six measured months agree. A capacity you entered yourself still comes first; Sunflow recommends the measured one when they differ by 5 % or more.

Property scene: a string with present and planned modules gets a second chip in the yield per month, which leaves out only its planned modules.

### Fixed

Property scene: modules hung from a roof's edge can be moved sideways as far as that edge, past the facade's corners.

Property scene: in the yield per month, a PV array without a forecast plane and string is named after its array (e.g. "Gartenhaus · roof front (no string)") instead of "without a string (1)".

## 0.84.8

### New

Property: the optimizer of each module can be chosen in the editor (a device of its plane, planned, or none; all at once too), and a click on a string leaves it out of the yield per month instead of showing it alone.

## 0.84.7

### New

Property: PV arrays on a building's facade can stick out like a canopy (tilt above 0), hanging from the roof's edge or at a set height on the wall; under a shed roof the back facade now reaches up to the high eave.

Learning and planning reckon the sun of a forecast plane at the location of the property its PV arrays stand on, when that property has a location of its own, instead of Home Assistant's.

## 0.84.6

### New

Property: the shading now also reckons the sky's light. Rays over each module's half of the sky tell how much diffuse light buildings, trees, terrain and horizon take; the yearly and monthly yield and the clipping take it off, and the table shows it as "Sky".

## 0.84.5

### Fixed

Analysis no longer shows an inverter efficiency above 100 %: when the inverter's AC and DC counters do not fit together, a note says so instead of a curve.

## 0.84.4

### New

E3/DC home power stations of all models (e.g. S10 E, S10 X, S20 X Pro, Quattroporte) are recognised, both through the HACS integration e3dc_rscp and through Home Assistant's own E3/DC integration: PV, battery and grid, with e3dc_rscp also the energy counters and further inverters. Sunflow only measures them so far and does not plan their battery yet; its control follows once it has been tried on a device. Not yet confirmed on a real power station.

### Fixed

A Sofar hybrid inverter without a battery is recognised as such: Sunflow no longer shows a battery at 0 % that does not exist. For an inverter already taken over with a battery, its page in the settings offers to change it, keeping its history; also the other way round when a battery is added later.

The recommendation about a state of charge that never comes names the real reasons (capacity not set, or no battery connected) instead of blaming the sensor.

## 0.84.3

### New

A go-e Charger V4 that announces itself through Home Assistant's own MQTT integration is recognised and can be controlled: start and stop, charging current and phases. Sunflow recommends the HACS integration goecharger_mqtt for it in the setup and on the device's page, as it can do more. Not yet confirmed on a real charger.

More SolarEdge inverters are recognised. All models without a battery (e.g. SE9K) work through Home Assistant's own SolarEdge Modbus integration and through the HACS integrations of WillCodeForCats and binsentsu: PV power and yield, with a meter also grid and house consumption. Inverters with a battery now also work through the integration of binsentsu, including battery control. Not yet confirmed on real devices.

### Fixed

House load and grid are right with several inverters: the automatic choice takes the inverter that has the meter, and the house load of a SolarEdge inverter with battery no longer leaves out what further inverters feed in.

Sunflow reads the phase mode of a Fronius Wattpilot correctly: until now it always reckoned with three phases, also while the charger was set to one.

## 0.84.2

### Fixed

Property: the 3D view turns, tilts and zooms around the middle of the picture, on a phone around the spot between the two fingers; before, a zoomed view swung around the middle of the plot. Twisting two fingers without moving them is recognised. "Open with this view" (Edit, on a phone under "More") also keeps which part of the plot is shown, not only direction, tilt and zoom.

## 0.84.1

### Fixed

With the areas as a column on the left, the page itself stays in the middle of the window and the column stands at its left edge, as long as there is room; before, both together were centred and the page stood too far right.

## 0.84.0

Stable release with the changes of the Edge versions below.

### Highlights

- **New menus:** Control, Planning, Analysis and Statistics are divided into areas, each a page of its own. Where the menus stand is your choice (top or left, submenu, second row or separate bar), and areas can be hidden, put together on one page, named and ordered (Settings → Display → Menu). "Sunflow controls" moved from the page Control to the settings; a click on the state in the menu bar opens it.
- **Devices and first setup:** an overview with a page per device, and a first setup in five steps that goes through the found devices one at a time.
- **Planning page opens at once** and shows the previous plan while a new one is computed; planning itself is faster in setups where it took long.
- **Without Home Assistant:** Sunflow also starts without one and works with directly connected devices.
- **Property – modules:** an advanced search in the device database with filters and a sortable table, data sheet values (temperature coefficient, NOCT, ageing) in the yield estimate, and the colour of the modules in the form.
- **Property – mounting:** modules on a fence can stick out like a canopy, and modules on a roof may stick out past its edges.
- **Property – yield:** the estimate counts scattered light, so winter months come out higher and summer months somewhat lower; it can be shown per string and month. Click "Recalculate" at the shading once.
- **Heat pumps:** the assumed output no longer holds back a large heat pump; Sunflow learns what it has delivered per range of outside temperature.
- **Setup summary:** no more request to "check the roles" just because a profile has a newer version; it warns only if a value is missing.

Thanks to [wrfz](https://github.com/wrfz) for the new menus, the device pages and the work on the heat pump control.

## 0.83.6

### Fixed

Heat pump: its output no longer limits the control. Sunflow assumed 6 kW (Rotex/Daikin) or 8 kW (Elco) until it had learned more and stopped raising the flow target at 95 % of it – a larger heat pump, e.g. 16 kW, was held back and never showed more. What a heat pump can deliver depends on the weather and is not known; Sunflow now learns only what it has delivered so far, per 3 K of outside temperature, and shows it as such ("highest heat output so far"); mild weeks no longer push out what a cold spell showed. The planning assumes no more than that at each slot's outside temperature and plans the heat pump only once it is learned, after a few hours of steady heating. "Your house" no longer says down to which outside temperature the heat pump holds the setpoint.

While the heating curve has observed nothing yet, it says why: an observation needs six hours in a row with room and outside temperature.

The planning page opens at once: it shows the plan there is while a newer one is computed after a changed setting. Planning itself is several times faster for a battery with a learned charging loss whose priority conditions hold other consumers back.

## 0.83.5

### New

The log below the controls of the home battery, each consumer and each heat pump can be switched off (Settings → Display → **Menu** → "Choose areas, put them together and in order" → Control); the area "Log" holds the same entries.

Settings → Devices has an overview with one line per device, a page per device (with its own address, so a reload stays there) and "Newly found" for devices not taken over yet; the submenu lists the devices and groups them by category from twelve on.

The first setup goes through the devices one at a time: choose which of the found ones Sunflow should know, check and take over each on its own page ("Take over and continue", or skip it), then add meters and consumers by hand if anything is missing. Stopping halfway goes on at the next open device, and a reload during the first setup stays in the open area.

Control can show all consumers and heat pumps side by side on one page again, in one to three columns (Settings → Display → **Menu** → "Choose areas, put them together and in order" → Control → "all on one page").

The menus: with both at the top, the areas of a page open as a submenu below its entry instead of in a second bar. Under Settings → Display → Menu the areas of a page can be hidden, put together on one page, named and ordered, for example all charts of the planning one below the other.

Control, Planning, Analysis and Statistics are divided into areas like the settings, each a page of its own with its own address (e.g. `#/plan/costs`), so a reload stays where you were. Control has an area per consumer and per heat pump with everything about it and its log; search (Ctrl+K) opens the area of what it finds.

Where the menus stand is your choice (Settings → Display → **Menu**): the main menu at the top or on the left, the areas as tabs above the page or as a column on the left. With both on the left the areas open below the page in the main menu. A main menu on the left collapses to icons with the button at its foot. The choice applies to every browser, or with "only in this browser" to one; on a phone the main menu stays at the bottom and the areas are a row above the page.

Hidden explanations can open in a **column on the right** instead of in place (Settings → Display → **Explanations**): it shows the explanation of the ? clicked last and what the open page is about.

The first setup walks through five steps only – integrations, devices, device test, tariff & forecast and the summary – with a bar showing the progress; the summary links the other areas for later. Completing the setup now shows all areas at once, without reloading the page.

With both menus at the top the areas can also stand as a **second row** below the main menu, in one frame with it, or as a separate bar above the page as before (Settings → Display → **Menu** → submenu). The submenu to open stays as the other choice.

"Sunflow controls" (the main switch and one per device) moved from the page "Control" to the settings; it can be shown on the page as well (Settings → Display → Menu). A click on the state in the menu bar opens it.

Sunflow starts without a Home Assistant (no `SUNFLOW_HA_TOKEN`) and works with directly connected devices, without messages about a missing connection. A Home Assistant that is set up but does not answer is still reported.

### Fixed

The bar of areas above the page shows every area: it grows wider than the page's content where the window has room, continues in a next line where it has not, and on a phone has arrows for the areas further along.

The areas "Room heating" (Planning), "Heat pump" (Analysis) and "Heating" (Statistics) are left out of the menus while no heat pump is set up.

With both menus at the top, a mouse click on a main entry opens its submenu and leaves it open; the page changes only once an area is chosen.

The main menu no longer moves sideways when changing between pages, whether or not they have a scrollbar or switches of their own at the right.

Property: the window of the advanced module search stays open on a click beside it; it closes with ✕ or Escape.

## 0.83.4

### New

Property: "Advanced search" opens a window to find modules in the device database by filters such as power, size, weight, cell technology, colours, loads, warranty and tests, sorted and page by page. It shows the filters the database offers; an older one only takes text and power.

Property: the yield estimate uses more of a module's data sheet: temperature coefficient, operating temperature (NOCT) and guaranteed ageing. Modules from the device catalog bring them ("Take the values again" for those chosen earlier), or enter them under "More from the data sheet".

Property: on a computer the hits of the advanced module search stand in a table that sorts by a click on a column; phones keep a list. New filter for whether a module is still in production.

### Fixed

Property: the shading view colours the modules from light yellow to violet and hides their cell grid; the brick red looked like roof tiles.

## 0.83.3

### Fixed

Property: the estimated yield per month knows that much of the light comes scattered from the sky, most of it in winter: flat roofs and those facing north get more in winter and all somewhat less in summer. Click "Recalculate" at the shading once.

## 0.83.2

### New

Property: modules on a fence or privacy screen can stick out at an angle like a canopy, to the front or the back, sloping down away from the fence or rising ("Canopy: tilt" of the PV array).

Property → Shading of the modules: pointing at a month of the estimated yield (or tapping it) shows its value at once.

Property: modules lying flat on a sloped roof may stick out past the eave, the ridge and a little past the verges, and a module too big for its roof no longer disappears; the editor tells by how much they stick out.

## 0.83.1

### New

Property editor: the colour of the modules can be set in the form of each PV array; before, only in the JSON of all settings.

Property → Shading of the modules: the estimated yield per month can be shown for one or several strings; click them at
the chart or in the table of strings. It starts with the sum of all. Compute the shading again once to use it.

### Fixed

The setup summary no longer asks to "check the roles" of a device just because its profile has a newer version: Sunflow
uses the newer one anyway, and the hint could not be confirmed. It now warns only if Home Assistant lacks a value the
newer profile needs, and names it.

## 0.83.0

Stable release with the changes of the Edge versions below.

### Highlights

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

## 0.82.21

### New

**Hints on missing measurements.** If a sensor leaves gaps again and again (at least 10 % of the
last 14 days, on three or more days), Analysis → Recommendations now says so, with what Sunflow
cannot learn because of it: state of charge of battery and car, grid power, house consumption,
PV power per plane and outdoor temperature.

### Fixed

**PV forecast by the sun's position: clear hours are recognised as clear.** Sunflow learns from
hourly values, but plans in quarter hours, in which the sun also stands at positions no hourly value
ever hit. There Sunflow had nothing to compare the forecast with and used the factor for cloudy
weather, even under a clear sky. Planes with a short history were affected most. It now takes the
neighbouring positions.

## 0.82.20

### Fixed

- Settings → Heat pump without a heat pump: instead of settings that have no effect, the page says which heat pumps
  Sunflow supports and leads to the integrations and devices where one is taken over.

## 0.82.19

### Breaking

New flow temperature control for heat pumps. It replaces the former heat pump control.

**What you have to do**

- The former heat pump control is removed: the device "heat pump" (measuring, SG-Ready, setpoint, PV surplus, boost switch, built-in heating rod), comfort band, night setback, reference room, "Plan preheating", the heating season and the season modes of heating rods. A configured heat pump is removed from the configuration on update, with everything referring to it; the previous configuration stays as `config.v4.json`, and the setup summary says so. A heating rod linked to the former heat pump is no longer controlled until you check its strategy and switch it on again under Control (its season modes are gone). Other heating rods with a relay per phase keep running as normal loads.
- Add the heat pump again (Settings → Integrations, then Devices) and enter the rooms under Settings → Heat pump. The room setpoint starts at the former comfort minimum (within 18–27 °C), else at 21 °C.
- The new control starts in mode **Nur Lernen** (learning only): it records and learns and writes nothing to the heat pump until you switch on **Lernen + Regeln**, and only while "Sunflow controls" is on. Switch off other automations that write the same values first. An import with configuration sets every heat pump back to learning only.
- Before the update Sunflow keeps a copy of the recording (`shadow.v<n>.db`), now only the one of the latest update; if it cannot be made, the update goes on and the setup summary says so.

**Supported heat pumps**

- Rotex HPSU / Daikin Altherma / ECH₂O with RoCon controller through the integration Daikin Heat Pump Control (HACS), heating circuit function "fixed" and "weather dependent".
- Draft: Elco AEROTOP SPLIT through ebusd (MQTT), learning only for now.

**What it does**

- Sunflow regulates the room temperature (the weighted mean of your room sensors) to a room setpoint by the flow temperature: a heating curve learned from your house, a correction after the room and the weather forecast. With "fixed" it writes the flow set value, with "weather dependent" it sets the heat pump's own heating curve.
- It protects the compressor from short cycles with distances it measures at your heat pump, keeps to a daily write budget and reports changes made by others. Rooms that are aired or whose sensor stops reporting are left out for a while.
- If the room stays well above its setpoint, Sunflow switches the heat pump off (room thermostat block) and releases it again as soon as it stops controlling (mode off, fault, "Sunflow controls" off, App stopped).
- A house model from the heating curve shows how the planning would preheat with PV or cheap power within a margin around the room setpoint; the battery plan does not count on it yet.
- Where to find it: **Control** (mode, room setpoint, history; writes in the control log), **Planning → Room heating** (margin), **Analysis** (learned heating curve, the house in plain sentences, details of the control), **Statistics → Heating** (heat, electricity, coefficient of performance, solar share and costs per day and month), **Settings → Heat pump** (rooms, limits). In Home Assistant: thermostat "Haus" and sensors per heat pump.
- The data export contains a diagnosis of devices that look like heat pumps, to help support further makes.

Details: [Settings → Heat pump](https://github.com/Zwer2k/sunflow/blob/main/docs/en/settings.md#heat-pump).

## 0.82.18

### New

- Batteries lose a fixed amount while charging, whatever the power. Sunflow now learns it from its records (after a few
  weeks; own value in the device parameters) and charges from the grid in fewer hours at more power instead of for hours
  at low power, if possible with at most a quarter of the capacity per hour. A small PV surplus counts accordingly less.

- Control → "Changed settings" lists every change to the settings and every override with time, old and new value and
  where it came from (interface, Home Assistant action, AI assistant, Sunflow itself). It covers 90 days, is part of the
  data export and readable for AI assistants as `get_settings_log`.

### Fixed

- Analysis: the measured battery capacity no longer counts the battery's standby use as missing capacity. Batteries that
  mostly discharge slowly were shown several percent too small.

- A due full charge ends as soon as the battery is full. Until now Sunflow learned it up to two hours later and held the
  battery full meanwhile, buying grid power for the house.

## 0.82.17

### New

Analysis → Electricity cost: a further curve and tile "without battery" show what each day would have cost with PV alone.

### Fixed

Estimated exchange and dynamic prices beyond the published ones no longer jump: they start at the level of the last published prices and fade to the usual price of each hour (mean of the last 14 days, the exchange price from Energy-Charts used 8).

## 0.82.16

### Fixed

Own consumers: "Controlled by" offers power levels by select, power levels as a number (with the number of levels and the power of each) and stepless power as separate options.

## 0.82.15

### New

Own consumers: the power level can be a number as well as a select, either as levels (0 = off, 1, 2, 3 …, power per level entered by hand) or stepless (the planned power converted linearly to the number's value at full power). Stepped consumers now change their level right away instead of waiting up to 5 minutes when the computed current stayed the same.

## 0.82.14

### New

Groundwork for taking the values of PV modules and batteries from data sheets in a device database.
It is switched off and not visible yet; Sunflow asks no such service.

### Fixed

Own consumers ("Eigene Verbraucher"): next to the save button the form now names what is still missing, for example the power per relay, and errors appear there instead of at the top of the page.

## 0.82.13

### Fixed

Analysis: the cost tiles name their period and show the average per day; the section is called "Stromkosten".

## 0.82.12

### Fixed

After a reboot or firmware update of a Sofar inverter the battery stayed idle and the PV power went to the grid: the passive mode values live in the inverter's RAM and were lost, while Home Assistant still showed them, so Sunflow did not write them again. Sunflow now renews a battery window kept in RAM as often as its profile asks (the Sofar every minute), and writes it again at once when the inverter had left the control mode. These routine renewals stay out of the control log.

## 0.82.11

### New

Vehicles: an overhead while charging and extra wear at full charging power; the plan no longer drops to a few amps between full-power stretches for a fraction of a cent.

### Fixed

Settings: the "?" of a checkbox sits after its text and every field's "?" next to its own label; "Neustart des Ladens" is now "Wiederbeginn nach einer Ladepause" and says that phase switching is no pause.

### Documentation

A German README (README.de.md); both READMEs link to each other at the top.

The README opens with what Sunflow does for you and the 3D property view; the warning moved to just before the installation.

## 0.82.10

### New

Plan: a second click on a legend entry of the PV and consumption chart hides its lines, so the scale fits the remaining ones; a third shows them again.

Plan: the reasons for grid charging and holding, and the planning assumptions below them, are folded; each shows its heading and opens with a click.

## 0.82.9

### New

Vehicles: "Fetch fresh values when plugged in" wakes a car whose cloud rarely reports once after plugging in, while its SoC is older than the plug-in; the vehicle view shows a car as plugged in by the wallbox, even while the car still reports "no".

## 0.82.8

### Fixed

"Now" (as fast as possible) charges at once at full power again; before, a cheaper night tariff some hours later could put the charging off until then.

## 0.82.7

### Fixed

Plan: the reasons for holding the battery no longer say "now" for a time later in the plan; they compare the price of that time with the price of the hours the energy is kept for.

## 0.82.6

### Fixed

Plan: a hold of the battery over a change of the import price is explained per price instead of with a mean of both, which was no price of the tariff (e.g. 27.1 ct between 32.6 and 22.6 ct).

## 0.82.5

### New

Analysis: "Capacity of the batteries (test)" shows, for batteries with charge and discharge counters, the usable capacity month by month, measured from charge and discharge runs over at least 30 % state of charge, with its share of the capacity set (ageing) and the efficiency each way. Shadow mode: planning keeps the capacity set. MCP: `get_battery_capacity`.

Plan: "Why does the battery give less than it could?" explains every time the plan holds the battery or limits its discharge: what comes from the grid instead and at what price, and what the energy is kept for – a consumer that shall not charge from the home battery, dearer hours afterwards, the buffer for a poor day, or the time after the plan. MCP: `holds` in `get_plan`.

**Fixed feed-in limit** (Settings → Planning), for example 60 % of the modules' power by the German solar peak law: the plan feeds in no more than this, counts PV above it as lost when nothing takes it, keeps room in the battery for the midday peak and puts consumers into those hours. The plan view shows what is lost all the same, and the savings compare with a battery that is full before noon. The inverter keeps the limit itself; Sunflow limits nothing. Nothing changes until a limit is entered.

### Fixed

The horizon proposed from the measurements leaves out what the property scene already shades itself (by its computed shading): it holds only what the scene does not explain, such as hills or buildings beyond it. Before, a neighbouring building that stands in the scene was proposed once more as horizon.

## 0.82.4

### Fixed

PV power summed from an inverter's DC side and its battery's power (SolarEdge StorEdge) no longer shows phantom PV while the battery charges from the grid: it counts as zero while the sun is down, and when the parts nearly cancel (issue #4).

## 0.82.3

### New

**Time-variable grid fees (Germany: § 14a EnWG, module 3):** under Settings → Tariff & forecast you can enter your grid operator's standard, high and low tariff with their time windows per quarter. Sunflow adds the difference to the standard tariff (with VAT) to the import price in those windows: in planning, in the price chart and in the costs, for fixed prices and dynamic tariffs alike. With a fixed price the battery and the car can then charge in the low tariff where it pays. Nothing changes until you enter it.

The price chart's caption tells the hours it really covers.

## 0.82.2

### New

Property editor: "Propose the horizon from the measurements" enters the far horizon Sunflow learned: up to which height of the sun in each direction all forecast planes stay dark under a clear sky although the sun stands in front of them. A proposal to check; it needs planes with at least two months of history that know a high sun. MCP: `horizon` in `get_pv_sun`.

The property page reckons strings with modules of different types (for example old and new ones after an extension): a string carries one current, so modules that could carry more are held back, or weaker ones are passed by. The strings table names this loss and the yield estimate takes it off. Each module gets a "current at the working point (Impp)"; unset it is guessed from power and size. Strings of alike modules stay as they were.

### Documentation

The property page says clearly that its yields, savings and payback times are approximations from a simplified model, not promised values: a note under the table of PV arrays, the conditions next to the payback time, and a section "Accuracy" in the guide with the main simplifications.

## 0.82.1

### Fixed

SolarEdge StorEdge (solaredge_modbus and solaredge_modbus_multi): PV generated no longer counts the battery's discharge. The inverter's AC energy meter is no longer used; a plant without a yield meter of its own counts its PV with Sunflow's PV string meters from the integration (issue #4).

## 0.82.0

Stable release with the changes of the Edge versions below.

### Highlights

- **Property page – PV arrays:** racks on flat roofs are laid out as set (first row, modules per row, sideways shift; east-west tents back to back), and their direction now turns the same way in the scene and in the orientation check. Every array takes a row spacing and a gap between the modules in a row, also when lying flat. The strings table shows kWp and yearly yield per string; an array can be marked as someone else's plant that only casts shade.
- **Property page – energy lines:** drag a line to bend it, move the point where lines enter the house, or lay each line to its own place there.
- **Property page – view:** the mouse wheel zooms towards the pointer and more gently, dragging keeps the ground under the mouse, and switching to the editor keeps the zoom.

## 0.81.8

### Fixed

The mouse wheel zooms the property view more gently: by how far the wheel turns (about 6 % a notch instead of 12 %), so touchpads zoom smoothly too.

## 0.81.7

### New

PV arrays lying flat on a roof, facade or fence (tilt 0) take a row spacing too ("Reihenabstand (Mitte zu Mitte)"), and every array a gap between the modules in a row ("Modulabstand in der Reihe", `column_gap`), for example room for a walkway or between racks.

### Fixed

The mouse wheel zooms the property view towards the pointer: the spot under the mouse stays under it, as in map apps.

Switching to the editor and back (or any other change of the scene's size) keeps the scale of the property view instead of fitting the property anew.

## 0.81.6

### Fixed

Racks on a flat roof are laid out like on a sloped one: `offset_up` sets how far the first row stands from the roof's edge the modules face, `columns` the modules per row and `offset` moves them sideways; `rows` counts only rows on the roof. East-west tents are two arrays facing 90 and 270 with their backs meeting. Existing racks on flat roofs may move to these places.

The direction of racks (`facing`) turns clockwise in the scene, as its description and the orientation check say; before, an array facing 90 or 270 was drawn and shaded towards the opposite side. Arrays at 90 or 270 now face the other way in the scene.

## 0.81.5

### Fixed

Property editor: each energy line can be laid to its own place at the house or inverter it goes to: with the device selected, a green square at the end of its line drags it; a double click resets it to the shared connection point.

## 0.81.4

### Fixed

Property editor: the point where energy lines leave or enter an object (for example the house connection) can be dragged; a double click resets it.

Moving the property view by dragging keeps the ground under the pointer in a slanted view too; before, the scene lagged behind the mouse when dragged up or down.

## 0.81.3

### Fixed

Property editor: with an object selected, dragging its energy line lays a new point there and moves it, instead of moving the whole device.

## 0.81.2

### Fixed

Property editor: a click on an energy line selects the object it comes from instead of the lawn below, and the plus between two line points hides when it would sit on a point, so a click on the point no longer adds a new one.

## 0.81.1

### New

Property shading: the strings table shows each string's kWp and yearly yield, also across several arrays; array names include the forecast plane and are numbered where they repeat; a PV array can be marked as someone else's plant, which only casts shade.

## 0.81.0

Stable release with the changes of the Edge versions below.

### Highlights

- **New page "Property":** your property as a 3D scene with live values – buildings, roofs, PV arrays (also on racks), batteries, inverters, wallboxes, trees, fences, balconies and awnings, terrain with heights. It shows the shade on every module over the day and the year and estimates the yield, including clipping, module age, bifacial rear sides, monthly values, self-use, savings and suggested battery and inverter sizes. An assistant can read and edit the scene through MCP once you allow it.
- **Exchange price:** Sunflow can fetch the day-ahead prices of your bidding zone from Energy-Charts itself (off by default), and "grid-friendly by the exchange price" shifts charging and discharging to cheap hours – costs and battery wear always come first.
- **Snow on the modules** is planned with per plane and hour.
- **Better planning:** the planner learns how far real PV days land from the evening's plan, keeps room for sunny days, explains every grid charge ("Why does Sunflow charge from the grid?"), avoids needless charging restarts of vehicles, and plans several seconds faster; Analysis shows how long each plan took.
- **Refreshed interface:** a new menu bar with Sunflow's state at a glance and "Search and jump" (Ctrl+K) across all views; the price chart shows the exchange price.
- **More devices:** SolarEdge optimizers, StorEdge / Home Hub control and battery modules verified on hardware; battery modules of Huawei LUNA2000 in the Live view.

## 0.80.95

### Fixed

Zooming the property page with energy flowing no longer stutters: the dots wait until the view rests, and finding what hides them tests each object's box before its mesh (about 200 ms per zoom step before, a single 70 ms once the view rests now).

## 0.80.94

### Fixed

Deciduous trees: branches fork in four orders of ever finer twigs out to the edge of the crown, so a bare tree in winter keeps its full height and width; leaves are many even, round clumps over the crown instead of a few coarse balls.

## 0.80.93

### Fixed

Property editor: a click on the plot's border (hedge, fence, wall) opens its setting; a thin object the click just missed now wins over a large crown or roof around it.

## 0.80.92

### New

The price chart in the plan view also shows the exchange price of the past hours; the line "Import price with grid signal" is gone, since the grid signal no longer sets the price the plan pays.

## 0.80.91

### New

Property editor: Ctrl (Cmd) while dragging, sizing or turning snaps to a tenth of the grid (2.5 cm, 1.5°); with Ctrl a drag on a chosen object moves it instead of taking it out of the choice.

Property page: a measuring tool. The ruler in the bar below the scene measures between two clicked points (length, horizontal distance, height difference, compass direction); corners of objects snap.

### Fixed

An awning bound to a cover entity is drawn as far out as the cover says when the page opens; before, it stayed at its saved extension until the cover moved.

Fences, walls and other thin objects can be picked in the property editor: a click a few pixels off them, or between the boards of a picket fence, chose the lawn or area below.

## 0.80.90

### Fixed

Grid friendly by the exchange price: costs and battery wear now come first. Sunflow plans the cheapest schedule without the exchange price and only then picks, among the schedules that cost no more, the one that fits the exchange price best. With a fixed tariff it no longer charges from the grid just because the exchange price is low; the weight setting is gone.

Charge limit "except before bad-weather days": free PV may fill the battery above the limit before a dull day. The grid only charges above it when the battery between reserve and limit cannot bridge that day; a battery above the limit at dusk does not charge from the grid that night.

## 0.80.89

### Fixed

Charge limit "except before bad-weather days": a dull day ahead lifts the limit only when its shortfall (consumption minus PV) is more than the battery holds between the reserve and the limit. A large battery keeps the limit, so the grid signal or cheap hours no longer charge it to 100 % before every dull day.

## 0.80.88

### New

On touch screens two fingers turn the property view by twisting and tilt it by sliding up or down together, besides zooming and moving.

## 0.80.87

### New

The yield estimate counts the light the ground throws back by the cover around each PV array (paths, terraces, gravel within about 6 m) instead of the plot's cover alone.

Bifacial modules on racks count their rear side in the yield estimate (at 60 %, as the rows shade the ground below them), not only on a PV fence.

The yield estimate suggests sizes: up to which battery size each further kWh still saves at least 25 € a year, and what other inverter sizes would cut off (with the smallest under 1 %).

### Fixed

Room for more sun: an empty kWh of battery room is now valued after charging losses and battery wear. When charging at night saves nothing at the tariff (for example when only the grid signal triggers it), the plan keeps room for the sunniest of the learned days, so a sunnier day than forecast no longer finds the battery full.

The property scene uses less CPU while energy flows: it works out shadows and what hides the energy dots again only when shapes or the sun can have moved (with live values once a minute), and the page no longer hands it new but equal values with every poll.

## 0.80.86

### New

The yield estimate of the property page takes off what an inverter cuts off at its most AC power (clipping, with the DC/AC ratio) and what the modules' age costs since their year of installation.

The property page's yield estimate shows the yield per month, and the self-use, self-sufficiency and savings a year against the consumption measured over the last year, with and without planned arrays, with a battery size to try and the payback from the plant's cost.

### Fixed

Vehicles: a charging restart now costs an adjustable amount of energy in the plan (2 kWh by default, for example the car heating its battery again). Small price differences, such as those from the grid signal, no longer pause charging; the car keeps charging at its smallest current instead. Set it per car under Settings → Vehicles → Charging.

Chargers switched on and off only: the start cost and the "already running" state now come from the right consumer when several flexible consumers are planned.

## 0.80.85

### New

A property can keep the view its map opens with: "Open with this view" in the editor's view bar keeps direction, tilt and zoom; "Show all" returns to it.

### Documentation

The roadmap's section on the property scene says what is done now (height lines, building heights, racks, balconies) and no longer speaks of a branch.

## 0.80.84

### New

PV arrays on racks can hold several modules one above the other per rack ("Module übereinander je Gestell", e.g. two landscape modules), tilted together as one rack.

### Fixed

Typing a row spacing of 0 (or a negative gap, a module size of 0) in the property editor no longer freezes the browser: the scene keeps sensible least distances while the value is being typed.

## 0.80.83

### Fixed

Modules on racks on a sloping roof no longer vanish when the strip above their distance from the eaves is narrow: the first row is found within the roof's width alone and then moved to its place.

## 0.80.82

### Fixed

The tilt of mounting racks is in the editor for every PV array on a roof (planned or not), and with racks their direction and row spacing; before they were only in the advanced JSON.

## 0.80.81

### Fixed

The property editor names the positions by their direction (left ↔ right, back ↔ front) instead of x and z; the saved scenes and MCP keep x and z.

In the property editor, modules dragged on a roof or carport no longer jump back, and changes to an array show again: writing the distances into their labels had broken the editor's updates. A block stops at the top of its surface instead of sliding off it, and the editor says when not all modules of an array find room.

## 0.80.80

### New

Buildings in the property scene get a wall height up to the eaves (spread over the floors) and, under Advanced, a height per floor; the floor height is in the editor now, and it shows the heights of eaves and ridge. A flat roof gets a parapet (Attika) with height and thickness, which shades modules near its edge; existing flat roofs keep their low edge.

### Fixed

The yield of an optimal plant on the property page shows where its grey value comes from (estimated by the latitude, or from the climate data) instead of looking like a value set.

## 0.80.79

### Fixed

On phones the property scene fills the screen down to the menu at the bottom; its labels keep their places while the view moves instead of swapping and overlapping. The property list in the menu works again (a second update hook of the page had replaced the first).

### Documentation

The translation catalogs are sorted alphabetically, one entry per line, so parallel changes no longer collide at the end of the files; `tools/locales.py` sorts them and settles merge conflicts in them entry by entry.

## 0.80.78

### New

The property scene gets balconies (cantilever or on posts, railing of bars, glass, perforated sheet or a low wall) and awnings (on the wall without posts, projection, tilt, how far out, striped); both cast shade.

In the property editor the labels are off at first (a button in the view bar shows them), and the palette and the settings can be hidden for more room; each browser remembers the choice.

Objects of the property scene can be bound to any Home Assistant entity, whose state their label shows; an awning follows the position of its cover entity. The palette gets a heat pump (a load shaped as an outdoor unit).

In the property scene a click on a label folds it to one small line (remembered by the browser per property; the editor can set it small for good), and the selected object shows its distances to the next object or the plot's edge in all four directions.

The heading "Grundstück" above the property scene is gone; with several properties the menu's tab carries the name of the one shown and opens the list of all.

In the property editor Ctrl (Mac: Cmd) and a click add objects to the choice or take them out; dragging, the arrow keys and Delete act on all chosen objects, a plain click chooses one alone again.

Trees in the property scene get a crown shape (oval, round, cone, column), a number of branches and their spread; the leaves form an even, round crown with tufts, and in winter the branches with twigs stay. Existing trees keep their shape and shade.

### Fixed

Viewing a single property no longer needs a bar above the scene: its edit button floats in the scene's corner, on a narrow scene it sits in the view bar.

## 0.80.77

### New

**Exchange price in the charts:** when the plan uses an exchange price, the plan view shows it in one chart "Prices" with the import price and, grid-friendly by the exchange price, the weighted price; estimated prices are dashed. The weighted price was shown solid even where the exchange price behind it is only estimated. Settings → Tariff & forecast → Exchange price shows a preview and until when the prices are published.

Free terrain gets height lines: drawn point by point in the scene, each holding the ground at its height along it. Two lines give a ramp, three a bank. With lines, or with the new form "linear", the ground runs straight between what is known instead of bending far around each height point. Ground on free terrain shades softly.

## 0.80.76

### New

After dark only some windows of the property scene glow: about half in the evening, fewer from 22:00, single ones at night and more again in the early morning; the same windows each time.

### Fixed

A chosen height point is marked in the scene (yellow) and in the list of height points alike; choosing a row of the list marks the point in the scene, choosing a point in the scene marks and scrolls to its row.

## 0.80.75

### Fixed

An area without a height of its own that reaches over a raised or lowered area is cut along that area's edge, so each part lies on its own level instead of slanting across the step in jagged triangles.

## 0.80.74

### Fixed

Areas and paths of the same cover that overlap (such as lawn over meadow) no longer flicker: the later one in the object list lies a little higher.

The property editor gets a way out of a selected object: "Fertig (Esc)" in a note at the top of the scene and a × in the properties, so free space no longer has to be hit.

On phones the button that ends editing ("Fertig") keeps its word next to the symbol.

## 0.80.73

### Fixed

In the property editor, dragging an object that is not selected moves the view; only the selected object is moved by dragging, and a click still selects.

On phones the top bar of the property page stays on one row: its buttons show only their symbols, the property tabs scroll. When the scene is narrow, the view bar at its bottom keeps turning, fit, plan view, sun and shading in one row; zoom, info lines, grid and help open with "More" (…).

## 0.80.72

### New

Property page: inverters as objects, bound to a device and hung at a mounting height. PV arrays and a battery of the same device send their energy through it, and its label shows what leaves it on the AC side. Every energy line can be laid through points of its own, dragged in the scene, so it follows the real cable instead of taking the short way.

### Documentation

Contributing guide (English and German) and a pull request template: branches, changelog fragments, checks and who merges what.

## 0.80.71

### Fixed

Property page: an area laid on the ground (lawn, meadow, path) that reaches into a raised level or a hollow now follows the ground there; before, a corner in a hollow pulled the whole area down under the ground.

## 0.80.70

### Fixed

Property page: the arrow keys move the selected object the way the key points on the screen, whichever way the view is turned; before, they followed the plot's axes and went the wrong way in most views.

Property page: paths, terraces and other laid areas show over the lawn or meadow they cross instead of flickering under it. A point of an area, a path, the plot or the terrain that was touched last gets a button to remove it, and the Delete key removes it (a double click still works, but needs a mouse). The editor zooms in five times further, to place points to a few centimetres.

### Documentation

Roadmap: balconies and awnings in the property scene, the awning later controllable through Home Assistant.

Roadmap: balconies with different railings, awnings without posts.

Roadmap: nicer trees with adjustable branches and an even crown.

## 0.80.69

### New

Property page: rows of PV modules on racks can be set exactly. `row_spacing` gives the distance from row to row, and the first row stands right at `offset_up` above the eave, so rows standing back to back and facing opposite ways (east-west racks) can be modelled as two arrays; an even number of modules in a row stands either side of its middle, and the racks stand just above the roof.

### Fixed

Property page: on a roof with a pitch below about 11 degrees and an overhang, a strip of the wall showed through the roof along the eave.

## 0.80.68

### New

**Exchange price from Energy-Charts:** without an exchange price entity in Home Assistant, Sunflow can fetch the day-ahead prices of your bidding zone from Energy-Charts (Fraunhofer ISE) itself. Off by default; only you switch it on under Settings → Tariff & forecast → Exchange price. The service learns only the bidding zone (and your internet address); Sunflow asks at most every 30 minutes and names the source with its licence in the plan.

**Grid-friendly by the exchange price:** under Settings → Planning → Grid-friendly, the plan can also charge and discharge by the exchange price, even with a fixed tariff: it charges from the grid where the exchange price is lowest and supplies the house from the battery where it is highest; wallbox and heating rod set to "Cost-optimal" follow it too. A weight (default 100 %) sets how strongly; the costs shown stay those of your real tariff. The plan view shows the weighted price, and the explanation of a grid charge names the surcharge.

Property page: PV modules on racks can stand on any roof slope, not only on flat roofs, each array with its own tilt and direction (for example a flat shed roof with modules facing both ways); `offset_up` sets how far above the eave the first row stands.

### Fixed

Property page: the moving energy dots are drawn on a small canvas of their own instead of drawing the whole 3D scene again for every step, which kept the processor busy while energy flowed. They still hide behind buildings and trees. With that, new scenes move the energy smoothly (30 frames a second) by default again; a scene already saved keeps its setting under Light and display.

## 0.80.67

### New

MCP server: an assistant can read the property scene with the schema of all its settings (`get_site_scene`), check a changed scene (`check_site_scene`) and, once allowed under "May change", save it and take changes back (`set_site_scene`, `undo_site_scene`). Writing is off by default and never reaches devices, control or planning. The property editor can restore up to 20 earlier saved versions. With several properties the tools take the property's id; `delete_site_scene` removes one, restorable by `undo_site_scene`.

New page "Property" (prototype): the property as a 3D scene with the live values. Buildings with gable, hip, shed or flat roofs, garage, carport, fences (wood, picket, metal, chain link, wall, gabion, hedge, planted, PV fence), trees, neighbouring buildings and obstacles, wallbox with the car, battery, grid connection and consumers; energy flowing between them; light, shadows, sky and stars by the real position of the sun; seasons and snow. PV arrays sit on any roof side, facade or fence, several per surface, on racks on flat roofs; strings can be split across surfaces and the number of modules comes from the configuration (optimizers or capacity) or is set by hand. The orientation of each array is compared with the forecast plane. Every setting has a description and a basic or advanced level; the editor shows the basic ones as controls and everything in an advanced JSON view, checked by the backend. Drag with the right mouse button to orbit, with Shift to turn an object; sliders set how bright night and day are. Buildings get wings (L- and T-shaped houses) with their own roof and PV, dormers, roof windows and chimneys that modules keep clear of, windows and doors placed by hand, and roofing and wall materials (tiles, slate, metal, bitumen, green roof, gravel; plaster, brick, wood, concrete). Templates for common buildings and styles for walls and roof make a start quick. Several properties can be kept, each on its tab with its own north and location, for devices spread over more than one plot. The plot takes a free outline with a border per edge and an even slope; a street with sidewalks, winding paths, terraces, ponds and beds join the objects. The editor is new: a palette of symbols to place objects by a click, handles in the scene to size and turn them and to drag the plot's corners, a view from above, a grid, redo, duplicate, and an inspector with folding sections. Every property has its location (GPS) for the sun's position: Home Assistant's, taken from a zone, typed in, or that of the device in hand; the editor shows where the sun stands there and when it rises and sets. The terrain is made of areas: each with its cover (lawn, meadow, soil, bark mulch, gravel, sand, paving and more), its own height and slope, and an embankment or retaining wall at its sides, so raised levels, banks and hollows can be built; objects stand at the height of the ground below them. Areas can be polygons and paths lines, with points to drag in the scene. A button over the scene shows or hides the lines from the labels to their objects; each browser remembers the choice. Free terrain: height points set in the scene (a click sets one, Shift+drag raises it) shape the ground, which passes through them and runs smoothly between; borders, paths, areas and buildings follow it. Stairs and ramps join two levels of the ground by themselves. The page can be hidden from the menu under Settings → Display. Shading of the modules: a button computes from the scene what shades every module for each place the sun reaches over the year (buildings, dormers, fences, walls, other modules, terrain, trees with and without leaves), colours the modules by the direct light they lose, shows a map per PV array beside the correction learned from measurements, and keeps the result for MCP (`get_site_shading`) and later planning. The scene is drawn only when something changes; while energy flows, only the moving dots are drawn over a still picture, at a rate that can be set (smooth, calm, off). The sun's position can be set to any day and time of the year, with a run through the day; shadows, light and the trees' leaves follow, and the modules can show their shade at that moment. Per string the shading tells what the shade costs electrically (three groups of cells with bypass diodes per module, modules in series, optimizers where the string has them): as wired, without any optimizer and with one on every module. A plant can be planned before it is bought: PV arrays marked as planned are drawn lighter and take no part in the live values; the module type, its size and power, the number of modules, rows and their place are set in the editor, and a block of modules is dragged on its surface. With the shading every array gets its kWp and a rough estimate of a year's yield, summed apart for what is installed and what is planned; a bifacial PV fence counts its rear side and the light the ground throws back. The far horizon can be entered per direction, and snow lies only on the arrays of the planes it was found on. For better estimates Sunflow can fetch the climate data of a property's place from PVGIS (European Commission, Joint Research Centre): the yield per kWp of every PV face and the horizon from the terrain model. It asks only after the user allowed it, only on their click, and sends the place rounded to about a kilometre with the faces' tilt and direction; the permission can be withdrawn there or under Settings → Display. A property can be saved as a file and loaded from one, checked before it replaces the scene and undoable. The selected object shows its width and depth beside its edges, and the plot's edges show their length while its outline is edited. Shadow mode: where the shading is computed, Sunflow tests whether the scene predicts sun heights it never measured better than the plane's usual factor, by keeping the lowest and the highest sun out of the learning and predicting them both ways; Analysis shows the result per plane and `get_pv_sun` returns it as `scene`. Planning does not use it yet. The page has its guide in the docs (German and English).

### Fixed

The integration names its categories (energy: solar and batteries, EV charging, energy prices), as HACS asks for; the workflows use action versions running on Node.js 24, and the backend package states its licence the way setuptools 77 and later expect.

## 0.80.66

### New

Snow on the modules is planned with. Sunflow follows it per plane and hour: it falls when the weather reports snow in frost (in its recent history or forecast) or when the planes deliver next to nothing in frost, and it goes with thaw, rain above freezing or when a plane delivers again. Meanwhile planning expects little PV from the covered planes until the expected thaw, and Planning and Analysis show "Snow on … since …" or "Snowfall expected from …". Days with frost in daylight no longer lower the planes' current state, so a few snowy days no longer make Sunflow plan the sunny days after them too low.

### Documentation

Contributor rules: the workflows' branches `bot/version` and `bot/release` are theirs alone, and only the maintainer merges the pull requests "Edge …" and "Sunflow …".

Versions are set by workflows through pull requests: every change brings a changelog fragment in `changelog.d/`, the workflow Edge keeps the pull request "Edge X.Y.Z" up to date, and a stable release is prepared as the pull request "Sunflow X.Y.Z" (the next minor when a feature came since the last stable release).

## 0.80.65

SolarEdge optimizers (solaredgeoptimizers, maintained fork): measuring is verified on hardware – 14 optimizers on the single string of an inverter read over Modbus, their sum matching the PV power, and the correction by sun position learning from them (thanks to gorbi87).

## 0.80.64

SolarEdge StorEdge / Home Hub via solaredge_modbus_multi: control is verified on hardware (charge, hold, auto and limited discharge over 2.5 days, every command accepted; thanks to gorbi87). The devices page notes that the inverter sometimes drops the remote control command by itself (after a Modbus interruption or a status change while charging from the grid); Sunflow sets it again with its next control step.

## 0.80.63

Planning is several seconds faster: the PV forecast of each plane was converted to quarter hours again for every slot of the plan (three times per plane), which took about 4–5 s per plan on a site with three planes. Forecasts, prices and the load are now looked up by bisection with the same result. "Planning time" in the analysis splits the computing into its parts (PV per plane, load forecast, PV correction, buffers, heating, preparing the result).

## 0.80.62

Analysis → "Planning time" shows how long the last plans took, in total and per part: states, electricity prices, PV forecast, weather, histories from Home Assistant, learning, optimization and storing, with what started each plan (quarter hour, a change, a deviation from the plan). A change of the settings waits for the new plan; the longest part shows what it waits for. A plan taking 10 s or more is logged once with its longest part, and once more when plans are fast again. MCP tool `get_plan_timing` returns the same.

## 0.80.61

While a dialog is open (search and jump, confirmations, supported devices, optimizers, battery modules) the page behind it no longer scrolls with the mouse wheel. Lists in dialogs and dropdowns, and the list of areas in the settings, keep the wheel at their ends instead of handing it on to the page.

## 0.80.60

"Search and jump" searches every view, not only the settings: the sections of Live, Control, Planning, Analysis and Statistics are found by their heading or a related word ("log", "costs", "efficiency", "charging sessions"), and a result opens the view at that section and highlights it. The settings' own search box is gone; on a phone a button above the list of areas opens the search. The expert mode moved from below that list to Settings → Display (and stays in the search).

## 0.80.59

Refreshed interface: a new menu bar (translucent while scrolling, on phones a bottom bar with icon and name) shows at a glance what Sunflow is doing: "Controlling", "Paused", "Preview" or "Offline"; a click opens Control. "Search and jump" (Ctrl+K, ⌘K or /) finds views, settings and devices and switches the colour scheme, explanations and expert mode. The open view is part of the address (`#/plan`, `#/setup/devices`): a reload stays on the page, the back button works and pages can be bookmarked. Settings → Display has a colour scheme per browser (like Home Assistant, light, dark). The areas of the settings stay in view while a long page scrolls. Buttons and alerts share one style sheet and answer to hover, press and keyboard focus the same way everywhere.

## 0.80.58

Plan: "Why does Sunflow charge from the grid?" explains every planned grid charge: what a kWh charged costs with losses and wear against grid power later (with the premium of "Battery use"), what the battery covers until the next cheap period, what should be left (reserve and buffer) and what keeps the charge from being larger. The reason is kept when a charge begins. Analysis: new "Review" computes every past day again as it ran, without control and with a perfect forecast (with and without the strategy), at the recorded prices with wear; energy left at the end of a day is valued by the measured next day. It shows what Sunflow saved against a battery without control, what forecast errors cost at most and what the strategy costs on purpose; a day opens the reason of its night charge.

## 0.80.57

SolarEdge battery modules (solaredge_modbus_multi) are verified on hardware for measuring.

## 0.80.56

The planner learns how far the measured PV of whole days lands from the plan made the evening before (last 60 days, from 14 days on). The buffer for a poor day uses the poor day of these days instead of Solcast's p10, and the room for more sun than planned is as large as weighing spilled PV against empty room calls for. A battery no longer fills up at night for a day much worse than the plan usually is, and the plan view says what was learned.

## 0.80.55

Inverters without values per string (e.g. SolarEdge via Modbus) offer their whole PV input as "String 1": optimizers hang on it automatically and can be assigned by hand, a forecast plane can choose it, and the Live view shows its roof view when optimizers hang on it. "Correct by sun position" measures such a string by its PV power, or by the sum of its optimizers when the PV power is made up of several entities (e.g. with the battery's share).

## 0.80.54

SolarEdge optimizers through the maintained fork AndrewTapp/solaredgeoptimizers (SolarEdge One): keys by position, with or without entity prefix and site id; site, inverter and string sums are no optimizers; temperature per optimizer. Strings in the layout name count from 0; a plant with one string takes all its optimizers. An entity gives only one value of a module or optimizer (#6).

## 0.80.53

Costs per day: "without PV and battery" and the savings also without a consumption counter; the house per hour is then calculated from PV, grid and battery counters, as in the energy balance (#5).

## 0.80.52

Battery modules of Huawei LUNA2000 (each pack of a tower, or the tower) and of SolarEdge batteries (solaredge_modbus_multi) in the Live view. Battery module profiles can describe packs: numbered modules that are entities of one device. SolarEdge optimizers through the solaredgeoptimizers integration, placed by their layout name ("1.2.5": string 2, module 5).

## 0.80.51

Releases start with "Highlights since" the last stable release, taken from the tag's message.

## 0.80.50

Battery efficiency in the settings: the conversion value that "take over" sets is shown next to the button; the round trip with the standby draw follows as explanation. The recommendation names the same value and cycles as the settings (one decimal).

## 0.80.49

SolarEdge StorEdge (solaredge_modbus_multi): measuring is verified on hardware (#4).

## 0.80.48

Costs per day and the battery simulation take the price of an hour from the tariff entity's statistics, where they are missing or end from its state history, then from Sunflow's own recording (#5). The last price is carried over gaps of up to 3 hours only; hours without a price are left out and named. Prices in ct/kWh or €/MWh are converted and an exchange price gets surcharges and VAT, as in the plan. The plan's price history continues statistics that ended from the states.

## 0.80.47

Device recognition counts the parts an integration creates below a device: Huawei SUN2000 with LUNA2000 is recognized (its battery values are on the sub-device "Batteries"), and OCPP chargers with several connectors. A second Huawei inverter of a cascade is a device of its own and its values no longer fill roles of the first. Child devices of Home Assistant 2026.11 (ChildDeviceInfo) count for their parent.

## 0.80.46

The stable App's image includes the licence files again (the release build stopped at them); the image is built on every check of main.

## 0.80.45

Statistics: the chart shows energy, solar share and price per day for up to 100 days; the period of 30 days opens per day.

## 0.80.44

Vehicles: commands get the car's device as device_id, so profiles can use the actions of car integrations. Fiat and the other Uconnect brands (hass-uconnect) start charging and are woken through its actions, which also work without its command entities; Audi connect starts and stops charging.

## 0.80.43

Supported devices: every profile names its device, its source (core or HACS integration with repository, direct, by hand) and how far it is tested. A searchable list in the settings shows all supported devices by class with whether the integration is installed and the profile in use, linked from the integrations, devices and vehicles pages. Devices of supported integrations that no profile fits are shown as not recognized, with the reason and a link to a prefilled GitHub form.

## 0.80.42

Vehicles: Fiat, Jeep, Alfa Romeo and the other Uconnect brands, through the hass-uconnect integration (new profile, with the 12 V battery voltage) and through stellantis_vehicles. Only the commands a car has entities for are offered and sent (a Fiat via Uconnect has no charge limit or stop).

## 0.80.41

Vehicle charging: the car's own charge limit caps the plan's target; a minimum SoC charges at once (an unknown SoC counts as empty); phases and smallest current of the car combine with the wallbox; a car that does not start charging is woken (wallbox wake action or the car's wake and start commands, up to six times, then a warning). Commands to the car must be allowed per car and are paced by the vehicle profile; optionally the target is written into the car as its charge limit (off by default).

## 0.80.40

Vehicle standard: cars from integrations with a vehicle profile (Tesla Fleet, Teslemetry, Tessie, Renault, Volvo and 14 HACS integrations) bring SoC, plugged in, range, charge limit, charge power and more by themselves; any entity can be replaced by hand. Commands are described in the profiles but not used yet. Text states of on/off values are matched case-insensitively.

## 0.80.39

- A recognized car without a SoC sensor of its own takes the state of charge its wallbox reports (EEBUS, OCPP with ISO 15118, evcc); before the plan knew none then. The OCPP profile reads the SoC measurand.

## 0.80.38

- The Sunflow EEBUS App answers only Sunflow: Sunflow sends a key of its own, shown when pairing, to be entered in the App's configuration (token). No other App on the Supervisor's network can steer an EEBUS wallbox.
- EEBUS wallboxes in another network segment can be paired with their SKI and IP.

## 0.80.37

- Connecting a device directly: switching from the EEBUS wallbox to another device clears its prefilled address; an address typed in stays.

## 0.80.36

- "Connect a device directly" groups the devices by kind and connection (e.g. "Wallboxes · Modbus TCP", "Wallboxes · EEBUS"); choice lists can show group headings, and the search also finds the group.

## 0.80.35

- EEBUS wallboxes (Elli, Porsche, EVBox Livo, Kontron/Steca …) through the new optional App "Sunflow EEBUS": a Go service on eebus-go that runs in the host network (EEBUS finds devices by mDNS), so Sunflow itself stays in the normal App network. Pair the wallbox under Devices → Connect directly. Profile eebus/wallbox with the car's state of charge when the car reports it. Not verified on hardware yet.
- Direct devices behind a gateway are addressed per device (remote, e.g. an EEBUS SKI); HTTP points name states and treat null as unknown; HTTP steps may DELETE.

## 0.80.34

- THIRD_PARTY_NOTICES.md with the full licence of the bundled Lit library and the sources of device facts (evcc, Home Assistant integrations); the App image ships it.

## 0.80.33

- 11 wallboxes directly over Modbus TCP, registers as in evcc's drivers: ABB Terra AC, Alfen Eve, Webasto Next, Vestel EVC04 (Webasto/Ampure Unite, E.ON vBox), KEBA P30, Bender CC612/613 (Mennekes AMTRON Professional, Webasto Live, Garo, Ensto …), Mennekes AMTRON Xtra/Premium, Phoenix Contact EV-ETH (Wallbe, ESL Walli, E3/DC Easy Connect), Compleo eBox, cFos Power Brain and Amperfied connect. Heartbeats and setpoints only valid for a while are written while Sunflow controls. Not verified on hardware yet.

## 0.80.32

- 15 new wallbox profiles through Home Assistant integrations, following the wallbox standard: Peblar, NRGkick, OpenEVSE, V2C Trydan, Wallbox (cloud), Lektrico (core); Easee (cloud), KEBA P30/P40 (dannerph), Heidelberg Energy Control, Webasto/Ampure Unite and Vestel EVC04, cFos Power Brain, Mennekes AMTRON 4You/4Business, SMA EV Charger, Fronius Wattpilot and any OCPP 1.6 wallbox (HACS). Cloud and stored currents change at most every few minutes. Not verified on hardware yet.

## 0.80.31

- Wallbox standard (design/wallbox.md): the roles, parameters and actions every wallbox profile provides, checked by a test, so a new wallbox needs only a profile. Charge steps also get the planned power as power_w, for chargers set by power instead of current.

## 0.80.30

- Direct connection (Modbus TCP) for chargers: float32/float64 and 64-bit values, text registers, bit masks and named states (e.g. IEC 61851 A-F), coils, and a keepalive that writes a heartbeat or the last setpoint while Sunflow controls the device and stops when it hands it back.
- Profile roles can name the entity domain, for integrations that use the same key on several platforms.

## 0.80.29

- Log lines in the App log start with date and time, as in Home Assistant's own log; uvicorn's lines use the same format.

## 0.80.28

- The App log shows what Sunflow makes do without, once when it fails and once when it works again: weather forecast, learning of consumers, hot water, cars' SoC and departures, price history, exchange price, outdoor temperature for the soiling and snow checks, and directly connected devices that cannot be read.
- An unreadable state file (e.g. the EEPROM write counter cut off by a crash) is logged instead of silently starting empty.

## 0.80.27

- The App log shows more: a start line with version and mode, plan warnings (e.g. price or PV forecast unavailable) once when they come and when they are gone, and when no plan can be made.

## 0.80.26

- Grid and house consumption are handled the same everywhere (live, recording, history, load forecast): measured by the device chosen under the measurement sources, else calculated from PV, grid and battery. Before, the load forecast never learned without a consumption sensor, and the recording left the consumption empty. Live tells whether a value is measured or calculated.
- New "Load meter by hand" under Devices → Meters: any sensor (an extra meter, a template) as house consumption; it comes first.
- Hybrid inverters count their PV power, not their AC output, as PV (SolarEdge, Huawei LUNA2000, Kostal): the AC output also holds what the battery gives or takes, so the battery was counted twice in the balance.
- Grid meters added by hand no longer show up under "Verbraucher".

## 0.80.25

- Assigning roles by hand offers every sensor, after the device's own ones (marked "other device"): e.g. a template sensor for the house consumption (#4).

## 0.80.24

- SolarEdge (solaredge_modbus and solaredge_modbus_multi): the house consumption is calculated from the inverter's AC power and the meter, so the load forecast learns (#4).
- The load forecast learns from a consumption measured as two sensors from their difference, and from the device chosen for the consumption under the measurement sources (before always the battery inverter).
- Battery modules whose capacity sensor shows kWh are listed in Wh (e.g. 4000 instead of 4).

## 0.80.23

- Feed-in by exchange price: under the solar peak law nothing is paid in slots with a negative exchange price (before only when even the import price was negative). Direct marketing pays the exchange price plus the entered premium, at negative prices without premium (before it planned with a fixed rate).
- New optional source "Exchange price" below the feed-in remuneration (e.g. EPEX Spot "Market Price"); an exchange import price is used without surcharges.

## 0.80.22

- EPEX Spot: the "Market Price" sensor is recognized as a net exchange price again (by its attribute `price_per_kwh`), so the surcharges and VAT are added. Before, it was taken as the final price.
- New price sources: Tibber Prices (HACS, action), Green Planet Energy (core, action), Rabot Energy, Ostrom, 1KOMMA5° (both integrations), Energi Data Service and Swiss ElCom tariffs. Prices in CHF/kWh, Rp/kWh, €/MWh and DKK/kWh are accepted.
- Octopus Germany: a dynamic tariff whose quarter-hour prices are missing (API error) is no longer planned with the fixed part only, but with its usual course of the last weeks and a warning. The sensor with the variable grid fee (module 3) is read with today's prices; the grid fee sensor alone is no longer offered as import price.
- A price sensor with only its current value is planned with its usual course over the day when it varies, instead of as constant.

## 0.80.21

- Octopus Germany: dynamic tariffs (e.g. DynamicOctopus) are read from the attribute `rates` with the final price per quarter hour. Before, Sunflow took `timeslots`, which for these tariffs holds only the fixed part, and planned with a constant price far too low (#5).

## 0.80.20

- The live PV deviation fades out after half an hour (half-life), after an hour only under a clear sky: in a broken sky a cloud has mostly passed by then (measured over 33 days). Before, a 20-minute cloud lowered the next hours far too much.
- The live PV is the mean of the last ten minutes instead of five, and counts only from five minutes after a start on.

## 0.80.19

- New profile `solaredge_modbus_multi/storedge` for SolarEdge StorEdge / Home Hub via the HACS integration solaredge_modbus_multi (WillCodeForCats): PV, battery, meter and battery remote control. The command timeout falls back to self consumption; Sunflow renews the command every 10 minutes. Not verified on hardware yet (#4).

## 0.80.18

Battery modules are found with older solax_modbus versions too (module SoC and voltage without the pack prefix)

## 0.80.17

The battery's standby use is learned once a day from its energy counters; an own value still wins

## 0.80.16

Plan the battery's standby use (new parameter, suggested from the counters) and wait for cheaper slots when the SoC slipped one step below the backup reserve

## 0.80.15

Energy balance splits the losses: battery standby use from the SoC change, conversion losses, and the difference between the utility meter and the inverter's meter (not a loss)

## 0.80.14

- Forecast quality: the PV and load tiles under Analysis → Shadow mode now rate the forecasts known in advance over the last 14 days – the plan of the evening before (the first plan from 18:00 is kept for the next day) and the plan from 6 hours before – instead of the plan of the quarter hour itself, which follows the measurement. PV counts only in daylight. New: PV forecast services compared – planes not assigned to an inverter (e.g. Forecast.Solar next to Solcast) are fetched for comparison only, and their raw day-ahead forecast is set against the measurement. Nothing changes in planning or control.

## 0.80.13

- Removing devices and integrations: unticking an integration under Settings → Integrations now removes, after a confirmation, the devices and optimizers taken over from it (before it was only hidden and came back on the next load). An integration counts as in use once something is taken over from it. Deactivated devices get a Remove button, and devices taken over that Home Assistant no longer reports are listed under "Other devices taken over" to be removed.

## 0.80.12

- Optimizers and battery modules now have separate profile formats: profiles/optimizers/ (schema optimizer.schema.json) and profiles/battery_modules/ (schema battery_module.schema.json) instead of the shared profiles/units/. No change in behaviour.

## 0.80.11

- Battery modules: if a battery reports values per module, the Live view shows the number of modules at the battery and a click opens them – now as a tower with state of charge, voltage, current, temperature, cell spread, SOH, cycles and capacity to choose from, marking a state of charge far from the others and reported alarms, protections and faults; and a daily profile of state of charge, current, temperature and cell spread per module. Described by unit profiles like the optimizers; Sofar BTS (solax_modbus) is the first.

## 0.80.10

- Optimizers now come from unit profiles (profiles/units/, schema unit.schema.json) instead of being built in: Huawei and Tigo are described there, further integrations need only a profile. The settings page shows each source's hints from its profile. No change in behaviour.

## 0.80.9

Optimizers: new Daily profile tab with a heatmap per module (relative to the best module, so shading and weak modules stand out), the string's median with min–max band, daily yield per module and the roof at any time of the day.

## 0.80.8

- Plan: previous caption restored.

## 0.80.7

- Plan: clearer caption (measured values up to now, forecast and plan after it).

## 0.80.6

- Control: the consumer's duration selection stands alone (no "changed" chip, no line break); "Overrides apply" at the home battery sits left of its selection.

## 0.80.5

- Control: a consumer's change has its own small duration selection next to "changed", shown once something was changed. At a wallbox a change lasts until charging ends (the car is unplugged) by default instead of until midnight; also from the live view's quick controls.

## 0.80.4

- Control: "Overrides apply" moved from the page header into the home battery and the consumers frame, where it takes effect; the page text says that control switches, priority and a chosen vehicle stay until changed.

## 0.80.3

- The periodic full charge ("full charge every … days") no longer buys grid power at the normal price: if PV is not enough it waits for the next cheap tariff (e.g. night rate) after which a full battery would feed nothing in the next day. The overdue full charge ("from the grid after … days") is unchanged.

## 0.80.2

- Removed the profile `setup` steps, which were never executed: the Sofar passive mode is set as control mode, the passive timeout is not used.

## 0.80.1

- Device test: profiles taking the power in percent (Growatt VPP, Fronius) no longer stop with "Missing value for P_pct"; a forced power is judged against the starting point, so a command that is ignored while the battery discharges no longer shows as "control works, sign wrong". Reported by odin8822.
- Growatt SPH: Sunflow switches the VPP function on when it takes over or tests and restores it on hand-back (it was only shown before). Charging and Auto tested on an SPH 8000TL3 BH-UP with ARK HV by odin8822.

## 0.80.0

### Highlights since 0.79.1

- **Heat pump:** its own settings area. Measured electrically (total, per phase or by meter) with heat output, COP and temperatures. Controlled by SG-Ready (two relays or contact 2 only), a select, a raised setpoint, the reported PV surplus or a boost switch: boosted on PV surplus and cheap hours, blocked in dear ones, with minimum run times and daily limits.
- **The house as a heat store (test):** from the room temperatures (weighted, with a reference room), optionally a heat meter, and a comfort band with night setback, Sunflow learns how the house cools and warms (1R1C model, shown with its quality and the last week). Blocks then only last as long as the reference room stays in the band. "Plan preheating" puts the heat pump into the optimizer with the house as a store: it preheats in sunny or cheap hours and coasts through dear ones.
- **Heating rods by season:** the heat pump's built-in rod is blocked, released or limited through its integration (EMS-ESP, NIBE, HeishaMon …), in the heating season only when needed, in summer also on PV surplus. An own heating rod as a load (also with one relay per phase) can belong to the heat pump.
- **More meters and inverters:** electricity meters with an IR reading head (EDL21/SML), HomeWizard P1, powerfox poweropti, inexogy (Discovergy), and a **grid meter from any sensors**: one signed power, or import and export apart (Tibber cloud, DSMR, Shelly 3EM …). Growatt SPH/MOD (solax_modbus) and Deye micro inverters (Solarman), contributed by odin8822.
- **House pictures adjustable:** which roof face a string sits on, which plant hangs on which inverter place and which figure a load is. Automatic remains the default.
- **Planning:** a car plugged in or a card scanned is planned at once instead of at the next quarter hour.
- **Documentation** reviewed for the release: heat pump, house and built-in rod in settings and devices, the new meters and inverters in the device tables and the README.

### All changes

## 0.79.15

- Growatt SPH/MOD (solax_modbus) and Deye micro inverters (Solarman) are recognised – profiles by odin8822, thank you!
- Grid meter by hand: any sensors as the grid measurement, signed or import and export apart (Tibber cloud, DSMR, Shelly 3EM …).
- Profiles can form a value from two sensors (import minus export), live and in the history.
- A hybrid inverter whose battery sensor reads 0 % counts as an inverter without a battery.
- Forecast planes ending at the same time share one warning; the large-load threshold says it is an hourly average.

## 0.79.14

- House pictures adjustable: Settings → Display chooses which roof face a string sits on, which plant hangs on which inverter place and which figure a load is. Automatic remains the default.

## 0.79.13

- New grid meters: electricity meters with an IR reading head (EDL21/SML), HomeWizard P1, powerfox poweropti and inexogy (Discovergy) are recognised and offered as the grid measurement.

## 0.79.12

- Car plugged in or unplugged or card scanned: Sunflow replans at once instead of at the next quarter hour. Until then a car just plugged in still showed as "away, expected" and was not planned.

## 0.79.11

- Built-in heating rod safer: released when the reference room is below the comfort band (also above the bivalence point, e.g. on a heat pump fault) and without a current plan; after 6 changes a day it is not blocked again, so releases never fail on the write limit; on shutdown the heat pump is handed back with the rod released.
- Plan preheating: warmth above the upper bound no longer counts at the end of the plan (no overheating), the home battery may supply the heat pump, PV surplus for "PV only" and battery charging takes its demand into account; no planned pause without a current room temperature.
- House model: robust against weeks of zero heat, relearned after changed rooms; the block check is cautious without a heat measurement.
- Heating season by outside temperature without its own sensor uses the heat pump's or the learning source's (it otherwise stayed active).
- A release by hand survives editing the heat pump; the night setback must lie below the lower bound.

## 0.79.10

- Plan preheating (test): the heat pump is planned in the optimizer together with batteries and loads, the house is a heat store there. Sunflow preheats in sunny or cheap hours and lets the house cool in dear ones, within the comfort band; control follows the plan ("Preheating by plan", "Pause by plan"). Switched on at the heat pump, with its maximum power; only in the heating season with a reliable house model.
- The "House" section shows the planned room temperature of the next 48 hours.

## 0.79.9

- Heat pump with the house model: in the heating season Sunflow blocks the heat pump only as long as the reference room stays in the comfort band without heating until the block ends (with the night setback); if the house cools faster, the block ends at once. Boosting ends at the upper bound. Used only while the model predicts better than "stays as it is".
- The heating season now also applies to heat pumps and their built-in rod, not only to heating rods as loads.

## 0.79.8

- House: room temperatures (weighted, with a reference room), optionally a heat meter and a comfort band with night setback in the heat pump area.
- From these Sunflow learns a thermal model of the house (1R1C): time constant, cooling, heat loss, heat capacity and sun. Shown with its quality and a chart of the last week (measured and expected); restless sensors are named. Not yet used in planning.
- Heat pump design: comparison with EMHASS, hplib and other heat pump controls.

## 0.79.7

- Built-in heating rod of the heat pump: configured with the heat pump and blocked, released or limited through its integration (block switch like EMS-ESP "auxheateroff", release switch like NIBE, select like HeishaMon or kW steps, maximum power as a number). In the heating season only when needed (below the bivalence point, negative price, 24 h by hand), in summer also on PV surplus. At most one change per hour, as the setting usually lives in flash.
- An own heating rod as a load remains as the second option.

## 0.79.6

- The heating rod now belongs to the heat pump: in the heat pump's configuration a load of kind "Heat" is assigned as its heating rod, with its mode per season. The heat pump's built-in rod is explicitly excluded.
- Modes per season apply only to an assigned heating rod; in summer "PV surplus only" is recommended.
- Heat pump design: background from practice (bivalence point, hot water and legionella, raising the heating curve, § 14a).

## 0.79.5

- Control tab: a heat pump is labelled "Heat pump" (it showed as "Battery") and its states read "Heat pump boosted", "blocked" etc. in the status and the control log; the confirmation names what Sunflow switches on a heat pump.

## 0.79.4

- Heat pump (stage 3): own settings area "Heat pump" (moved out of Custom loads) with measuring, control, the heating rods by season and the heating season.
- Heat pump control, adjustable: SG-Ready with two relays (each optionally normally closed), contact 2 only (when contact 1 is the grid operator's lock), a select (options matched by name), raising a setpoint, reporting the PV surplus in W, or a boost switch. Sunflow recommends normal, boosted, blocked or forced on: boost from a planned surplus (default 1.5 kW) and optionally in the cheapest hours, block only when allowed in the most expensive hours (at most 2 h in one go, 4 h a day), forced on at negative prices if wanted; each state lasts at least 20 min, a boost on surplus ends when the house imports. Normal without a plan, on hand back and through the watchdog. Until it is switched on under Control, Sunflow only shows what it would set.

## 0.79.3

- Heating rod (heat pump stage 2): new own load "Relay per phase (1–3)" – Sunflow switches as many relays as fit into the planned power and rotates daily which comes first.
- Heating rods can follow the season (Settings → Loads → "By season"): by default off in the heating season, where the heat pump heats more efficiently, and automatic in summer; each mode is adjustable. "As fast as possible" by hand works against the season but ends after at most the set hours (default 24 h). The heating season is detected by outside temperature (daily mean below 15 °C on 3 days in a row), by date or from an entity; the plan says "off in the heating season" instead of "paused".

## 0.79.2

- Heat pump (stage 1): new own load "Heat pump – measure". Electrical power in total, per phase (1–3 power or current sensors, current × voltage) or by meter, plus heat output, COP, tank and outside temperature – all optional, with suggestions from the heat pump's Home Assistant device. From two of power, heat and COP Sunflow computes the third; the live view shows heat and COP (≈ when computed) and flags an implausible COP. Sunflow does not switch the heat pump yet; it stays part of the household load forecast. Draft of the next stages (SG-Ready, heating rod): design/waermepumpe.md.

## 0.79.1

- Integration: adding it by hand now explains that it needs the Sunflow App, where to find address and token, and links the installation guide.

## 0.79.0

### Highlights since 0.75.14

- **Several batteries** are planned together (e.g. a hybrid inverter and a plug-in storage), each with its own wear cost, short name and own lines in the plan and live view. New device profiles: Indevolt, Homevolt, Marstek Venus.
- **PV forecast by sun position (test):** learns per roof plane from Solcast's past forecasts how much arrives at each sun elevation and direction (shade map, backtest), follows how the day went so far, and recognises leaves, snow and dirt per plane, with a soiling history and an expectation by season.
- **New view Statistics:** charging sessions and runs of the loads like evcc's statistics (energy, solar share, price per month or year, rings per load and vehicle, session list). Home battery energy counts by what filled it. One-time import of evcc's sessions (API or CSV export).
- **Several RFID cards per vehicle**, each with its own name, target, ready-by time and strategy.
- **Live view:** energy flow as diagram, bars, tiles, house or 3D scene; quick controls for loads right below it; losses shown.
- **Home battery:** new strategy "Battery use" with a buffer for a day above the forecast; room kept for more sun than planned; partial discharge spread evenly over the quarter hour; backup reserve first, with the new option to go below it on a safe forecast during the day's PV phase.
- **Analysis:** "Plan a battery" (payback of a battery one might buy), "Data for learning", plausibility of learning sources, PV per plane, plan from 6 hours before against the measurement.
- **Operation:** explanations and recommendations can be hidden per browser, settings search, light/dark follows Home Assistant, larger touch targets, many fixes in control (failed writes, hand-back, Modbus) and planning.
- **Integration:** "Add integration" connects to the running App without entering address and key.
- **Documentation** reviewed for the release: integration install step and required Home Assistant version (2026.10) in the installation guide, moving data with or without configuration, the fourth strategy, the new batteries in the device tables, battery short name and "charge limit applies".

### All changes

## 0.78.83

- Integration setup: with the Supervisor but no running Sunflow App, the form now says so and asks to install and start the App first; address and token stay possible for an App on another machine.

## 0.78.82

- Integration setup: adding the Sunflow integration via "Add integration" no longer asks for address and key when Home Assistant runs with the Supervisor. It takes them from the running App's announcement. The form is only shown without the Supervisor (e.g. Home Assistant Container) or when no App answers.

## 0.78.81

- Analysis, PV by sun position: the shading map colours each cell against what the plane usually gets under a clear sky instead of against 100 % of the forecast, so shade edges show in graded colours instead of only red and white; the legend shows the steps.

## 0.78.80

- Backup reserve, "Go below it on a safe forecast": only during the day's PV phase and only as far as the same day's pessimistic PV forecast surely fills it back (e.g. large loads in the morning with the battery at the reserve take the battery instead of the grid). Evenings and nights keep the reserve; the hours setting is gone.

## 0.78.79

- Backup reserve: new option "Go below it on a safe forecast". The plan may use part of the reserve, down to a lowest level, as far as the pessimistic PV forecast (p10, with 25 % more consumption) surely fills it back within the set hours. Without a p10 forecast the reserve stays fixed. The plan shows a note while it uses the reserve.

## 0.78.78

- Statistics: the help text no longer mentions evcc and describes how the home battery is counted.

## 0.78.77

- Consumer statistics: energy from the home battery counts by what filled it. Its PV part is sun, its grid part is paid at the price when the battery was charged. A battery filled from the grid at night no longer shows as 100 % sun in the car.
- Statistics chart: the home battery is split into "from sun" and "from grid".

## 0.78.76

- Statistics, with evcc's views: the chart shows energy, solar share or price per month or year; energy stacked by origin, by load or by vehicle (the five largest, the rest as "Other"). New rings show how the energy is shared among the loads and the vehicles.

## 0.78.75

- evcc import: reads the CSV export of newer evcc versions (columns "Startzeit"/"Endzeit", "Ladestand Start/Ende", byte order mark); the state of charge before and after is taken over and shown in the session list (shadow database schema 9). Before, such a file gave "no sessions".
- Statistics: the evcc import is folded into a quiet line at the bottom and only opens on demand.

## 0.78.74

- New view **Statistics**: charging sessions and runs of the loads, modelled on evcc's statistics – charged energy, solar share (PV and home battery), Ø price and cost (grid at the price of its quarter hour, own energy at the feed-in not earned), paid and saved, Ø power while charging; per month (bars by origin), per load, per vehicle, and the list of sessions with vehicle, card and SoC. Built from the recording back to its start; from now on the plugged-in vehicle and card are recorded per quarter hour (shadow database schema 8).
- One-time import of evcc's charging sessions from its address (/api/sessions) or a file (that JSON or the CSV export of evcc's sessions page, German or English), with loadpoints and vehicles matched by name and adjustable; counted only before Sunflow's own recording of the load, never twice. Also in the MCP tool `get_consumer_stats`.

## 0.78.73

- Settings → Charging on a PC: one line per card (number, name, target, ready by, strategy, home battery, remove) with narrower columns; the vehicle's settings without a card sit in the same columns above. Phones keep the stacked layout.

## 0.78.72

- A vehicle can have several RFID cards at a wallbox, each with its own number, name, target SoC, ready-by time, charging strategy and home battery use. The scanned card's settings apply; the vehicle's own ones apply when it is recognized without a card. A card with a name shows its name wherever "Card 3" was shown (Control, recognition). The single card of earlier versions becomes the first card with the settings it charged with (configuration version 4).

## 0.78.71

- Live on a phone: the choice of the energy flow view (diagram, bars, tiles, house, 3D) sits at the far right of the title line "Live" and opens downwards; the weather moves to its own line below.

## 0.78.70

- The switches for explanations and recommendations only appear where there is something to hide: explanations everywhere except Live, recommendations only in Analysis. On a phone they sit at the far right of the line with the view's title (e.g. "Control") instead of in the top bar.
- Control log: old entries are dropped counted back from the newest entry instead of the clock; nothing changes in operation, but the tests no longer fail once their fixed date is more than 14 days past.

## 0.78.69

Review of the whole app, part 4 (interface):

Fixes
- Settings no longer stay an empty first-run wizard when the app or Home Assistant was restarting while the page opened; it tries again by itself.
- Unsaved device parameters are no longer discarded when another setting of the page reloads them.
- Planning: after dragging a chart the next tap is no longer swallowed; "Recalculate" no longer flickers to "Calculating …" on every background refresh; a plan that is not ready yet shows as a note, not as "could not be calculated: still being calculated".
- Analysis: without planned values the state-of-charge chart leaves a gap instead of a line at 0; the energy balance keeps its period switch when a period has no data yet.
- Values just under 1 kW no longer show as "1.000 W".
- An error of one settings area no longer follows to the next; the vehicles page clears its error when loading works again.
- English: the wallbox's recognized card and the chart tooltip are translated; "Not connected to Home Assistant" is shown in the chosen language.
- A dangerous confirmation (delete) starts on "Cancel", so Enter does not delete.

Look
- Light or dark follows Home Assistant's theme, not only the system setting.
- Live: icons no longer overlap the values in the small discs; values fit their discs on a phone; target, plug and clock are drawn icons instead of emoji.
- Settings: the search field is styled like the other inputs; the "supported" chips have their proper size; the MCP key field has room for its buttons.
- Planning: several warnings share one box; consumer cards look like those in Control.
- Clearer heading levels; fine lines between the sections of Analysis; hints are amber, only failures red.
- Larger touch targets on touch screens.

## 0.78.68

Review of the whole app, part 3 (planning and learning):

- The day so far: the last hours are compared with what was expected for those hours, not with the raw forecast. A roof shaded all morning exactly as learned lowered the afternoon by up to 30 %.
- Savings no longer swing within every quarter hour: the running slot counts for what is left of it in the comparison without Sunflow too, as it already did in the plan.
- Level by sun position: a lower level applies only when at least two of the last days were below 90 % of the learned yield. One foggy morning scaled a clean plane down for the whole horizon, and never up.
- Soiling: snow on the other planes no longer makes the clear plane look cleaned and then soiled; a drop ends when the plane is back near its clean share for three days, also without a sudden rise.
- A hole in the published prices (one hour without a value) is bridged as an estimate instead of ending the plan there.
- Learned daily need of a consumer: divided by the time covered, not by the calendar dates touched (up to 9 % too low).
- Recommendations no longer fail when a consumer's daily energy is set to 0.
- The price cache of Tibber and Nord Pool no longer grows by one price list every quarter hour.
- Expectation by season: a day in two soiled periods counts once; regrowth after a cleaning only applies in the weeks after it.

## 0.78.67

Review of the whole app, part 2 (API, recording, integration):

- "Recalculate" in Planning computes the plan the same way as every quarter hour. Before, it put a poorer plan (without live values, sun-position correction and the day so far) in place of the one the control follows, for up to 15 minutes.
- Integration: a one-time load that cannot be placed (time without an offset, a power of a few watts) is refused. Before, it stayed in the list, every later state request failed, the entities went unavailable and the watchdog handed the devices back.
- Integration: the actions `cancel_load` and `set_consumer` escape the id in the address; a crafted id could reach other endpoints of the app.
- Integration: forecast entries are reloaded when the app entry reloads (reauthentication, new address); before, their sensors froze until Home Assistant restarted.
- MCP `query_shadow_db`: a query is stopped after 10 seconds and a single value is limited to 1 MB.
- Recording: a database upgrade interrupted between two steps is finished at the next start instead of failing with "duplicate column".
- Home Assistant connection: subscribing has the same timeout and error handling as every other command.
- Export compresses in a thread instead of blocking control and all requests; import checks the unpacked size.
- Optimizer entries: no lost update when another setting is saved at the same moment.

## 0.78.66

Robustness of the control, found in a review of the whole app:

- A write that failed part way (e.g. the committing button press after the numbers were set, as with a Modbus timeout on the Sofar) is sent again the next minute. Before, the matching numbers looked settled and the inverter kept its old window until the plan changed.
- The control step runs even when planning, sampling or storing a slot fails with an unexpected error; a device whose profile is missing no longer stops the others.
- Partial discharge: while the battery's power is not measured the limit stays at the planned power instead of climbing through the quarter hour; live values older than 3 minutes are not used for control.
- Devices that need a regular refresh (e.g. SolaX remote control) get it once after a restart, even if the entities still show the wanted values.
- A changed power of an action that cannot be read back (Huawei forcible charge) is sent right away, not only at the next refresh.
- A PV limit whose write failed is lifted again when curtailment ends.
- Removing a device hands it back first; a device test is refused while Sunflow controls the device; handing back from the settings can no longer interleave with the control step.
- A damaged write counter file (crash, full disk) no longer blocks every flash write; it is written atomically.
- An own battery that is full stays full while its plug sensor is unavailable for a moment.
- Learning by sun position is tried again 15 minutes after a failure (e.g. Home Assistant not reachable at the start) instead of the next day.

## 0.78.65

- Soiling detection: a plane is only compared with the planes measured on all the days looked at. In the archive the day a new plane's data began (a carport far below its forecast) looked like a step of a roof, which was then listed as soiled for the whole time before.

## 0.78.64

- Soiling detection and the soiling archive compare planes with a long history against their learned yield (by sun position and sky) instead of the raw forecast. Against the raw forecast a clear week in autumn lifted a south-east roof but not a north-west roof; in the archive the north-west roof then looked soiled and the cleaned carport did not.

## 0.78.63

- Analysis → PV by sun position: per plane the direction and tilt entered at Solcast, and whether the measured day curve fits them. If a plane delivers clearly earlier or later along the sun's course than forecast with a clear sky, Sunflow asks whether the direction is right.
- Snowfall ahead: if the hourly weather forecast expects precipitation in frost (from 1 mm) or reports snow, a hint appears under "Expectation by season". Planning does not account for it yet. Both also in the MCP tool `get_pv_sun`.

## 0.78.62

- Soiling detection with three or more planes: a change must also show against each other plane alone on every confirming day. A carport cleared of leaves no longer makes a roof look soiled against the sum of the others.
- Analysis → Shadow mode: the PV and load forecast tiles also show how far the plan from 6 hours before was off (mean deviation per quarter hour and its direction). The plan of the quarter hour itself follows the day so far and is almost always right, which said little. Recorded from this version on (shadow database schema 7).

## 0.78.61

- Partial discharge on the Sofar (passive mode): the quarter hour's planned energy is no longer released at once (battery covering the whole house until it is used up, then the grid taking everything), but spread evenly over the rest of the quarter hour and recalculated every minute. The grid draw stays steady instead of jumping between 0 and the full load; if the house needed less so far, the limit rises for the rest. Cost is unchanged.

## 0.78.60

- Analysis → PV by sun position: "Expectation by season (test)" learns from the soiling archive per plane and month how often and how deeply it was soiled, and after how many days leaves came back after a cleaning; it shows the expected share of the clean yield for the next 7 days. Each day the expectation for tomorrow is recorded (new table `soiling_ahead` in the shadow database) and compared with keeping the current state once measured. Shadow mode only, planning is unchanged.
- Snow on all planes: if in the last days all planes delivered at most half of their learned yield in frost while the brightness source was high, a hint appears. Also in the MCP tool `get_pv_sun` (`season`, `snow`).

## 0.78.59

- Analysis → PV by sun position: new table "Soiling in the history" lists every soiled period found in the whole history (up to two years): one plane clearly below the others (sudden like snow, gradual like leaves, or until a cleaning) and frosty days on which all planes delivered almost nothing (snow on all). With the yield as a share of the clean yield and the lowest outdoor temperature. For analysis only, planning does not use it yet; also in the MCP tool `get_pv_sun`.
- Soiling detection: where only one other plane is there to compare with (e.g. before a third plane was added), the plane whose own share moved more is the one that changed, also when there are more planes today.

## 0.78.58

- Docs: roadmap status brought up to date (sun position correction, soiled planes, vehicle state of charge between reports, plan from 6 hours before); README feature list and quick controls description updated.
- MCP: `get_pv_sun` no longer calls the correction shadow-only (it plans when switched on), `get_pv_learning` mentions the soiling state.

## 0.78.57

- Live quick controls: the mode dropdown buttons and the target buttons have the same width in every row, so they line up; dropdown entries stay on one line (also on a phone), and a long vehicle name ends with "…".

## 0.78.56

- Live quick controls: every load takes one line. When the mode buttons do not fit beside a load's name and controls, all loads show the mode as one button with a dropdown (as on a phone) – measured, so it also applies in the narrower right column on a PC.

## 0.78.55

- Settings → Optimizers: with explanations hidden, the "?" sits behind the headings – each string's next to its name, all source explanations behind "Sources".

## 0.78.54

- With explanations hidden, a settings card's explanations that belong to no field (e.g. below the fields of Own consumers or Connect device directly) also get their "?" behind the card title; a tap opens all of them where they are.

## 0.78.53

- With explanations hidden, settings card titles (e.g. Measurement sources, Own consumers) and group titles (e.g. Protect the 12 V battery) get their "?" behind the title like headings.

## 0.78.52

- With explanations hidden, a heading in a row with buttons (Plan → History and forecast, Battery planner, Analysis cards) gets its "?" behind the heading like the other headings.

## 0.78.51

- Control → Home battery: the collapsed "What does … do?" of the active strategy stays visible when explanations are hidden.

## 0.78.50

- With explanations hidden, an input field's "?" sits behind its label; it opens all of the field's hints below the field as before, without focusing or ticking the field.

## 0.78.49

- Settings → Planning: with explanations hidden, each strategy's "?" sits behind its name; the explanation opens where it was, and the tap does not change the selected strategy.

## 0.78.48

- The "?" of a collapsible explanation ("What does … do?") opens it completely at once.

## 0.78.47

- A hidden explanation that is the paragraph under a heading puts its "?" behind the heading; the text opens below it.

## 0.78.46

- Hidden explanations leave a small "?" in their place; a click shows just that text, another click hides it again (links, buttons and "What does … do?" inside an opened text keep working).

## 0.78.45

- Two switches at the far right of the menu bar, both on by default and remembered per browser: "?" shows or hides the explanations in every view (descriptions below headings and fields, "What does … do?"), the light bulb the recommendations under Analysis and their count on the tab.

## 0.78.44

- Live on a PC: the energy flow (diagram, bars, tiles, house, 3D) with the losses line and view switch on the left (60 %), the quick controls on the right (40 %); today's figures stay below across the width, the weather at the top. Without pinned loads the graphic takes the whole width. Phones unchanged.

## 0.78.43

- Priority limits on the home battery above its everyday charge limit (e.g. 100 % at 98 %) count as met at the charge limit, in the plan and in control; before, such a limit was hardly ever met and the load got no PV at all.
- A limit on a car only holds back while it is plugged in, also when the plan expects it back.
- Limits can be set in 1 % steps (before 5 %).
- Plan: the expected saving shows its parts – electricity, backup heating (if set) and the value of what is left in the battery at the end.

## 0.78.42

- Live: title, subtitle and the time of the values are back (undoes 0.78.41).

## 0.78.41

- Live: no title "Live", subtitle and time of the values any more – the tab says where you are, and the room goes to the energy flow. The weather row stays where it is switched on.

## 0.78.40

- Live on a PC: the diagram, house and 3D graphics take the height the heading, quick controls and today's figures leave (measured, instead of a fixed allowance), so the page no longer scrolls with several pinned loads or on a low screen; at least 160 px.

## 0.78.39

- On a phone pages no longer scroll by an empty 64 px: the room for the bottom bar was added below the screen height instead of within it. The live view now takes exactly the height between the header and the bottom bar, whatever lies above it.

## 0.78.38

- "Battery use" keeps room for at least 70 % of the extra PV up to the optimistic forecast, like "Absorb PV" (before: the PV risk share, 30 % with "balanced"). Its large buffer for a worse day made the night charge fill the battery so far that the planned PV just topped it off, and a sunnier day than planned found it full by noon. On sunny-looking days the plan now charges less at night and keeps a smaller buffer; on dull ones the buffer stays.

## 0.78.37

- Control on a phone: the four home battery strategies fit one row (short names Balanced, PV, Self-suff., Battery; the full name as tooltip).
- Control → loads → target: the knob is a compact "±" button (showing the own value once set) instead of "Value …", and the default's value sits on a second line in its button, so default, presets and knob fit one row.

## 0.78.36

- Live on a phone: the line with losses and view switch, the quick controls and today's figures stay at the bottom above the menu bar while scrolling, as long as they take at most 60 % of the screen; the energy flow passes beneath. The quick controls' menus open upwards when there is no room below.

## 0.78.35

- Live bars: the house shows once, at the "To" bar; the line below the bars keeps the battery's state of charge and what it does.

## 0.78.34

- Live bars: each bar always fills the full width; the battery's state of charge is shown once (in the line below the bars) instead of three times; the legend text no longer grows on a phone (it picked up the diagram's label size).
- Live on a phone: today's figures fit two rows (four narrow tiles per row with short names), and the view switch is one button with the current view's symbol that opens the choice.

## 0.78.33

- Analysis → Shadow mode compares the measured state of charge with what the plan expected 6 hours before (also per battery). Before, the latest plan was shown, which starts from the measured SoC every quarter hour and so always matched. The plan from 6 hours before is recorded from this version on.
- A car reporting 0 % counts as no report (its cloud sends that while it has no value): the last valid one plus what was charged since stays. Learning the car's use per hour takes the highest SoC of each hour, so a short 0 % no longer looks like driving.

## 0.78.32

- Cars that report their state of charge only now and then (e.g. a Fiat 500e through its cloud): between two reports Sunflow adds what the wallbox charged into the car since, for planning, control and the views. At each new report it compares and learns how much of the wallbox's energy reaches the battery (energy-weighted over the last ~60 kWh, kept across restarts). On by default, switchable per vehicle ("Estimate between reports"); estimated values show with "≈", the vehicle's card shows the last report, the energy since and what was learned.

## 0.78.31

- Live quick controls on a phone: the modes (cost-optimal, PV only, now, pause) are one button showing the current mode with a dropdown, so the load's name stays on the same line; the car and target buttons are narrower there. A car that is not plugged in reads "unplugged".

## 0.78.30

- Live bars: losses and measurement difference are always listed (0 W when there is none), so the legend no longer jumps. On a phone they sit on one line with grid import or export: the grid reads "Grid" there (the row says which way) and the losses show by their icon and value.

## 0.78.29

- Soiling per plane also catches leaves gathering bit by bit: after a cleaning was found, the plane's share in its first week is the clean share, and three days below 80 % of it count as soiled (not learned, planned at the lower share). A sudden drop now reads as snow, leaves or the like.

## 0.78.28

- PV learning notices leaves and cleaning per plane: each day a plane's share of its forecast is compared with the other planes, so weather and forecast errors cancel out. A drop of more than 30 % on at least two days counts as soiled – those days are not learned and the plane is planned at its lower share until it recovers; a sudden rise (leaves cleared) drops the soiled days before it from learning. The learned clean state survives leaves coming back all autumn. Shown at the plane under Analysis → Learning. With two planes, the one whose own share moved more is the one that changed.

## 0.78.27

- PV planning follows how the day went so far: the share of the raw forecast measured over the last three hours carries over to the rest of today (half of it after three hours), on top of the short live nowcast. A clear day above the learned correction no longer drops back to it for the afternoon; a dull one is lowered. Those hours also lean less towards the pessimistic forecast. Tomorrow keeps the learned correction.

## 0.78.26

- Analysis: new "PV per plane" – per roof plane the measured strings against Solcast's raw forecast, hourly over the last 3, 7 or 14 days, and ahead the raw forecast with its p10–p90 range and the expectation Sunflow learned. The shares above each chart say how much of the raw forecast came and how much is expected.

## 0.78.25

- Live graphics use far less GPU and CPU: the animations of the diagram, house and 3D views stay paused and a clock moves them on 12 times a second, only while the graphic is in view and the tab is visible – instead of the browser redrawing the whole graphic 60 times a second. The glow on the sparks and the blending of the panel shimmer are gone.
- Live, 3D view: the line into the house carries the house's own consumption, no longer including the car and the heat pump, which have lines of their own.

## 0.78.24

- Default target of a car also when it is not recognized: the vehicle chosen in the app or the only one at this wallbox, with its value under Settings → Charging; otherwise the wallbox's own value, then evcc's limit. It no longer comes from the last plan, which right after "Default" still held the value chosen by hand.
- Live quick controls reload once the plan has been recomputed after a change, so "Default" shows at once instead of after the next refresh.
- The knob shows the default in its centre and as a mark on the arc.

## 0.78.23

- Control and live quick controls: the default target of a car is its value under Settings → Charging (this vehicle at this wallbox), as the plan uses it – before, the wallbox's own empty value was shown, so "Default" had no value and the knob started at 55 %. Without any setting it is the value from evcc.

## 0.78.22

- Settings → Loads: new "Highest target by hand" – Control, the live quick controls and the API reject a higher target. Empty: 60 °C for hot water (risk of scalding above it), 100 % for a car. The knob and the presets end there.
- The knob's "Default" button shows its value; without one set, the target the plan uses (e.g. from evcc).
- Live, quick controls: the vehicle button has a car symbol and shows the choice – "detect" or the chosen vehicle. In Control the "Vehicle" label is a car symbol as well.

## 0.78.21

- Live, quick controls: at a wallbox a button shows the detected vehicle and opens a dropdown to choose another one (or detect automatically); a 🎯 button shows the target (state of charge, or temperature for hot water) and opens a knob to set any value until midnight.
- Control: next to the target presets, "Value …" opens the same knob for any state of charge or temperature.

## 0.78.20

- Live, 3D view: the line from each inverter into the house carries what it really gives – its PV plus what its batteries discharge, less what they charge – and a line from the distribution box into the house shows the consumption in the colour of its main source (battery, PV or grid). At night the battery's flow into the house now shows all the way.

## 0.78.19

- Live, 3D view: the inverters feed a distribution box at the right of the house front, so their flow into the house shows apart from the grid line; the grid comes in at the meter on the left. The inverter of the carport roof hangs on the carport side, the other one nearer the house. Loads that are only measured (washing machine, dryer, stove) now show through the window.
- Live API: measured-only loads as "appliances".

## 0.78.18

- Planning: room for more sun than planned. At the end of each sunny period the battery keeps room for part of the extra PV up to the optimistic forecast (the "PV risk" share, with "Absorb PV" at least 70 %); a kWh above counts what that PV would replace. With cheap power every night the battery then covers the house at night instead of holding and spilling PV the next day. The plan view shows the room under the state of charge.

## 0.78.17

- Settings → Loads: loads added by hand as "not controllable – measure only" (washing machine, dryer, stove …) no longer show up there with planning settings; they stay under Devices.

## 0.78.16

- Live, 3D view: the inverter callouts sit further left, next to the appliances.

## 0.78.15

- Live, 3D view: the e-bike stands in the back (north) corner with its callout above it; the cars are labelled on the south side below the carport.

## 0.78.14

- Live, 3D view: a smaller house door and a wider shop window, so up to four appliances fit side by side. Each inverter's callout lists its PV power and its batteries by name with level and power, the two side by side below the annex with short leaders.

## 0.78.13

- Live, 3D view: up to two cars under the carport, parked with the rear towards the viewer and the level bar on it, the second wallbox on the back post. The heat pump stands beside the grid pole, the e-bike beside the carport. Values of the roof faces and the house sit on them; the other callouts are placed close to their part, so leaders are short and hardly cross.

## 0.78.12

- Live: a "3D" view of the energy flow – an isometric drawing with callouts: up to four roof faces (south, the north side hinted behind the ridge, annex, carport) placed by the name of their forecast plane, up to two inverters with up to two batteries each, grid, wallbox and car, and – only where measured – e-bike, heat pump, hot water tank, washing machine, dryer and stove. Animated flows from the roof faces to their inverter and on to the house.
- Live API: per string the forecast plane, the batteries with their device, and the device id of each load.

## 0.78.11

- Charge battery (loads without an SoC, e.g. an e-bike): new "Needs charging from" power. A full battery left plugged in only draws a top-up for its self-discharge; above "full or unplugged below" but under this power the test charge no longer counts as ready, and a switched-on battery that never draws more counts as full.

## 0.78.10

- Priority limits (Control → Priority → Limits) hold in operation: control checks them at every step against the measured battery, car and tank levels, not only against the forecast the plan was made with. A load whose limit is not reached gets no planned PV or battery power; power planned from the grid may still run, "Immediately" ignores the limits as before.
- A car plugged in but not recognized yet (level unknown) holds back the loads waiting for it – before, hot water could start with the car below its limit right after plugging in.

## 0.78.9

- Control: surplus the forecast missed is used. When power goes to the grid that the plan did not expect, the wallbox and loads with a current or power steps charge from it once it lasts two minutes – in priority order and with their conditions. A load whose battery condition is met (e.g. the car from 50 %) or that ranks above the battery also takes the battery's charging power, so the car charges first. Through a short dip the smallest current is kept for three minutes, so charging no longer starts and stops every minute when plans differ.
- Planning: a clear PV measurement (from 1 kW) lifts a dull forecast up to ten times instead of three, never above what is measured now, and the measurement counts two minutes after a start instead of four.

## 0.78.8

- Plan a battery: instead of one "price optimized" run, each scenario is run as Sunflow does with the strategies picked above the table – Balanced, Absorb PV, Self-sufficiency and Battery use, with their grid charging, surcharges and buffers – next to plain self-consumption.

## 0.78.7

- Plan a battery: the measured row shows the payback of today's battery against no battery at all, from the purchase price entered for its wear.

## 0.78.6

- Live view, tiles: a "Losses" tile with the inverter and battery losses – the average of the last minutes with a consumption meter, else what the balance leaves right now (including reading differences, as in the bars).

## 0.78.5

- Live view: a fourth view "House" shows the site as an animated scene – sun (brighter and turning faster with more PV) or moon and stars at night, clouds from the weather, panels shimmering on the roof, the grid pole, the battery with its level, the hot water tank coloured by temperature, the carport with wallbox and car with its level. Glowing flows run from the inverter to each part, thicker and faster with more power; lights go on in the window when the house draws power. Without motion when the system asks for reduced motion.

## 0.78.4

- Live view, bars: what comes in but is not measured going out shows as a hatched "Losses / reading difference" segment with its value and an explanation, instead of an unlabeled grey rest; more measured out than in shows as "Reading difference" in the "From" bar. The house has its own colour instead of grey.

## 0.78.3

- Live view: the switch between diagram, bars and tiles, the quick controls and today's figures sit together at the bottom of the screen, without the "Today from energy meters" heading (the source shows as tooltip).

## 0.78.2

- Plan a battery: with an existing battery the table starts with "No battery" – the house without any battery – and a column shows per year what today's battery and each scenario save against none. The saving against today is now labelled as such.

## 0.78.1

- Live: the energy flow has three views, switched below it on the right and remembered per browser – the diagram as before, two flat bars "From" and "To", and small tiles per component and load. Bars and tiles leave room for the quick controls.

## 0.78.0

- Analysis → "Plan a battery": scenarios of a battery one might buy – capacity, usable share, power, battery and inverter efficiency, price and cycles – simulated over the measured grid and battery values and the price history of the last 30 days, 90 days or a year, in addition to the existing battery or instead of it. Each as plain self-consumption and price optimized (with prices and consumption known in advance), with import, export, cost, saving against today, per year, cycles per year and payback. "Use the existing battery" adds the existing one with its values to work out other settings in hindsight.

## 0.77.18

- Planning: of the running quarter hour only the rest counts. Planned at 17:28, the 17:15 slot moves two minutes' worth of energy instead of 15 – before, e.g. refilling the backup reserve looked done within minutes.
- Planning chart: the planned state of charge starts at the level measured now and each planned value sits at the end of its slot, so the line no longer jumps between measured and planned.

## 0.77.17

- Backup reserve first: a battery below the reserve (at the start, after an outage, after a change of the setting) is refilled right away – from the grid if charging from the grid is allowed, whatever the price – and never planned below it again. Before, it was only not discharged further and stayed below the reserve as long as grid charging did not pay.
- "Battery use": cost comes second. Grid power in expensive periods counts 10 ct/kWh extra in the plan, so the battery is charged in cheap hours and covers the day even when losses and wear eat up the price advantage (e.g. 72 % round trip and 6 ct wear with 22.6/32.6 ct). The buffer is sized with this extra too.

## 0.77.16

- Devices → parameters: after "reset" the empty field showed the value stored so far (e.g. 10000 W) instead of what applies once saved – the value from the sensors or the profile's default (e.g. 20000 W).

## 0.77.15

- Fix: when Sunflow stopped, handed a battery back or restored it after the device test, a Sofar inverter kept "Passive: Desired Grid Power" at the profile's buffer of -200 W instead of 0. In passive mode the battery then fed 200 W into the grid around the clock, also at night. Releasing now regulates the grid to zero, as the fallback stored in the integration already did.

## 0.77.14

- Today's energy balance is recomputed in the background shortly after Home Assistant compiles its 5 minute statistics (newer it cannot be), so the live view never waits for it.

## 0.77.13

- Faster pages: Sunflow follows Home Assistant's state changes instead of fetching all states again for a request a few seconds after the last one (several MB on large installations). The day's energy balance is kept for a minute; an older one is answered at once and refreshed in the background.
- Live view: reopening it in the same browser tab shows the last values (with their time) at once while fresh ones load.
- Quick controls: a temporary change shows as a small clock (its end as tooltip) instead of "changed until …", so a row no longer wraps on phones.

## 0.77.12

- Quick controls in the live view: a pin on each load under Control puts it below the energy flow as one compact row with power, state of charge, next window and the modes as small buttons (cost-optimal, PV only, now, pause; a change applies until midnight), plus "plugged in now" for a charge battery without a plug sensor. Stored in the configuration, so it applies on every device.

## 0.77.11

- Settings → Planning: numbers are saved like the switches, as soon as you leave the field or press Enter, instead of with a separate "Save and replan" button; a short "Saved" confirms it. An invalid value stays in the field with a message.

## 0.77.10

- Planning view right after a change in the settings or the control tab: it waits for the new plan (at most 20 seconds) instead of showing the plan from before the change for a few seconds.

## 0.77.9

- Fix: the buffer for a day above the forecast now lies above the backup reserve. While the battery was below the reserve, the buffer was measured from the discharge limit instead, so part of it disappeared in the reserve and the battery was charged too little. Its maximum size also counts from the reserve.

## 0.77.8

- Settings: a search box above the list of areas finds a setting by its name, by other words for it (e.g. "Akku", "Notstrom", "Tibber"), despite typos, in German and English, and devices by their name. A result opens the area, scrolls to the setting, opens it if folded and highlights it briefly.

## 0.77.7

- Buffer for a day above the forecast: with a time-of-use or dynamic tariff the battery is charged in cheap hours for a day somewhat above the forecast instead of exactly for the expected one, so it no longer runs empty in the evening whenever consumption is a little higher or the sun weaker. The size comes from how much the daily consumption varies and from the range of the PV forecast (p10); a missing buffer only counts half of what cheap charging saves, so the battery still uses it on such a day and Sunflow never buys expensive power for it. The planning view shows how much should be left before the next cheap period.
- New home battery strategy "Battery use": like "Balanced" with a buffer for about 19 days in 20 instead of 4 in 5. Also available in the integration's strategy select and in `sunflow_ems.set_strategy`.

## 0.77.6

- On/off loads: a load that is switched on goes on at an equal price instead of being stopped and restarted later; before, replanning every 15 minutes could cut a charge at equal night prices into pieces and push the rest into a more expensive tariff.
- Charge battery (e-bike …): starting a charger costs more in planning, so a charge is one block if at all possible – easier on the battery, especially in the cold.

## 0.77.5

- PV by sun position: Sunflow also learns per plane how far the measurement lies towards Solcast's cautious case (p10) when Solcast itself is uncertain (p10 far below the mean, e.g. low stratus in November), and plans with it where this is better in the backtest. The soiling check uses the same expectation, so a grey week is not taken for leaves.
- Planning chart: the PV forecast has a band from p10 to p90, corrected like the forecast.

## 0.77.4

- Charge battery (e-bike …): a charge the plan switches off before the charger is full goes on with the rest of the energy instead of a whole charge, so later plans no longer push it further back. Without an SoC entity the planned time has a 25 % reserve in case a charge takes longer than the learned mean; the charger is switched off anyway once it draws no more power.

## 0.77.3

- Live view: with several batteries each one is drawn as a small battery icon with its fill level next to the battery node in the energy flow diagram, with short name, state of charge and power (↑ charging, ↓ discharging); hovering shows the full name and the planned action. The rows below the diagram are gone, so "Today from energy meters" stays on screen.
- Batteries get a short name (up to 8 characters) under Settings → Devices → Battery; without one the first word of the name is used.

## 0.77.2

- Live view: the rows of several batteries share one grid, so their state of charge bars line up, and each battery takes a single compact line (on phones the planned action moves into the name's tooltip). The view no longer needs to scroll because of them.

## 0.77.1

- Fix: devices whose integration disables its control entities by default (e.g. Homevolt's battery power, Marstek's RS485 control, force mode and power settings) were not offered under Devices. Profiles now match on disabled entities as well; the device card says how many needed entities are disabled, and Sunflow enables exactly those when the device is taken over (the integration reloads briefly afterwards).

## 0.77.0

- New device profiles for plug-in and home storage: `marstek_modbus/venus` (Marstek Venus E/D/A via the marstek_modbus custom integration, RS485 control mode with force mode and charge/discharge power) and `zendure_ha/manager` (Zendure SolarFlow/Hyper/AIO through the official integration's manager device: manual power, store solar, smart). Both are tested against simulated devices or entities, not yet on hardware. A Modbus simulator for the Marstek Venus E is in `tools/sim/marstek.py`.
- Plan: with several batteries the battery power chart shows each battery, measured and planned, in its own colour.
- Analysis: "Plan against actual" also shows each battery's state of charge with its mean deviation; the shadow recording keeps planned and measured values per battery.
- Control: each battery can be held (gives nothing, PV may still charge it) or left to run on its own for the chosen time; "As planned" ends it.

## 0.76.1

- Fix: the Indevolt capacity was taken 1000 times too large (the kWh sensor is already converted to Wh), which also made the state of charge in the plan chart far too high.
- Batteries: only sub-devices of batteries of the same kind are offered as modules, and only those with the module capacity sensor. A plug-in storage no longer lists the hybrid inverter's modules, and the Sofar BDU and PCU devices are no longer counted as modules.
- Wear cost: the inputs stay in line when a label wraps.
- New device profile `homevolt/homevolt` (core integration homevolt, local): state of charge and power; charging and discharging at a set power and holding through the integration's local mode, which is not stored on the device. Tested against a simulated device (`tools/sim/homevolt.py`), not yet on hardware.

## 0.76.0

- Several batteries are planned together, e.g. a hybrid inverter and a plug-in storage. Each battery has its own state of charge, power limits, efficiencies and wear cost; the one whose discharged kWh costs least covers the demand first, and energy is never moved from one battery into the other. Every battery gets its own action: when only one of them should cover the house, the other holds, so the two do not regulate against each other. The everyday charge limit and calendar aging apply to all batteries, the full charge and the backup reserve to the first one.
- Plan: the state of charge chart shows all batteries together and each one (a legend click shows one in kWh); "Planned control now" and the list of planned control name each battery's action.
- Live view: below the battery node every battery has a row with its state of charge, power and current planned action.
- Profiles can declare `coupling: ac` for storage on the house's AC side, which also converts PV power; the Indevolt profile does.
- Live values, history and the Home Assistant integration's state of charge are the sum over all batteries, matching the plan.

## 0.75.38

- Fix: with a second controllable battery (e.g. a plug-in storage next to the hybrid inverter) the measured state of charge in the plan chart added up both batteries and divided by the planned one's capacity, showing values far above 100 %. History, live values and the plan now all use the battery the plan is made for; the plan warns that the other battery runs on its own (planning several batteries is not supported yet).

## 0.75.37

- New device profile `indevolt/indevolt` for Indevolt SolidFlex/PowerFlex storage (core integration indevolt, local): PV, battery, AC output and energy counters; charging and discharging at a set power through the integration's actions, holding and limiting the discharge through the maximum AC output. Tested against a simulated device (`tools/sim/indevolt.py`), not yet on hardware.

## 0.75.36

- Setup → Integrations: integrations Sunflow does not use are hidden by default; "Show unused" lists them. An integration chosen or unchosen in this visit stays visible.

## 0.75.35

- Battery wear is set per battery: under Settings → Devices → Battery each battery has its own wear cost (directly in ct/kWh or from purchase price and rated cycles) and a switch "Include in planning". Switched off, the battery's cycles count as free and it is used even for small price differences. Batteries without their own entry keep the value set so far under Planning, which no longer shows the wear editor.

## 0.75.34

- PV by sun position: the current state of each plane (e.g. autumn leaves that come and go) is taken from the last 3 days, the latest counting most, and checked every 3 hours. Below 90 % of the learned yield planning uses this lower yield and goes back by itself once the plane delivers more. The soiling hint appears once per episode and no longer asks to clean the modules.

## 0.75.33

- Custom loads: new type "not controllable – only measure" for consumers with a power sensor of their own (stove, washing machine, dryer …). Sunflow never switches them; from the hourly values of the last 8 weeks it learns their energy per day, on how many days they run and their usual hour on workdays and at weekends (Analysis → Learning, MCP tool `get_appliances`). Planning does not use this yet.

## 0.75.32

- Leaves, snow or dirt on the modules are recognised: when a plane delivers far less than usual at this sun position for at least 4 days in a row (without a history of its own: less than half of the forecast), a recommendation says since when and how much, and the PV by sun position section shows it. These days are left out of learning by sun position.

## 0.75.31

- PV correction by sun position: planning uses a plane's model only when it was learned from at least 60 days and beats the correction by time of day in the backtest. Before, a plane with only a few days of forecast history (e.g. a new Solcast site) was corrected by sun position as well. Analysis shows per plane whether planning uses it.

## 0.75.30

- Planning: new switch "correct by sun position (test)" under Settings → Planning → PV forecast (off by default). For planes with Solcast history the forecast is then corrected per sun elevation and direction, telling clear from cloudy slots by the forecast itself; other planes keep the correction by time of day. The model is learned once a day in the background and is also shown under Analysis.

## 0.75.29

- Analysis: new section "PV by sun position (test)". Per roof plane, Sunflow learns from Solcast's past forecasts and the long-term statistics of the plane's strings how much of the forecast arrives per sun elevation and direction (clear and cloudy hours separately), shows it as a shading map and backtests it on the last 3 weeks against the raw forecast and the correction by time of day. Runs in shadow mode; planning is unchanged. Also available to the MCP server as `get_pv_sun`.
- Consumers added by hand and vehicles: choosing an entity suggests the name from its Home Assistant device (else the entity's name), as long as the name was not typed.

## 0.75.28

- Plausibility of learning sources: much faster with many sensors (e.g. ten optimizers over 100 days), and computed without blocking the App, so the check no longer runs into a timeout on a Raspberry Pi.

## 0.75.27

- Plausibility of learning sources: optimizers are judged only while the sun is at least 5° above the horizon, so their nights no longer count as outages. Sunflow now computes the sun's position from the location of Home Assistant (groundwork for learning PV by sun position).

## 0.75.26

- Learning sources: a roof plane with module optimizers (found through the plane's strings) takes the mean of their temperatures as module temperature unless a sensor is chosen. Its plausibility is shown as the median over the optimizers.

## 0.75.25

- Learning sources: the temperatures of module optimizers (e.g. Huawei, which are sub-devices of the inverter) are offered as module temperature; only the inverter's and battery's own temperatures stay out.
- Optimizers: the string and installation sums of Tigo RS485 1.1.0 are no longer taken for optimizers.

## 0.75.24

- Filterable choices open upwards when there is not enough room below (e.g. at the bottom of the page or above the tab bar on phones), and their list is no higher than the room there is.
- Learning sources: current values in the list are rounded to two decimals.

## 0.75.23

- Learning sources are checked for plausibility over up to 100 days: values outside the physical range, short spikes, hanging sensors and outages longer than 30 minutes are left out of learning; times Home Assistant did not record do not count. The plausible share is shown below each source (highlighted below 80 %), and the MCP server has `get_learning_sources` and `get_learning_source_quality`.
- Learning sources: module temperatures are offered only for roof planes in use, not for planes set to "do not use" (e.g. a second forecast provider for the same roof).

## 0.75.22

- All choices from lists that come from Home Assistant or the configuration (entities, devices, plants, roof planes, vehicles, price source, weather, learning sources, optimizer strings, device filter of the control log) can now be filtered by typing. Short fixed choices such as language or strategy stay plain dropdowns.

## 0.75.21

- Optimizers: the roof view can also show each module's yield: today and total with Tigo RS485 from version 1.1.0, total with Huawei.

## 0.75.20

- Data inventory: the power and temperature of each module optimizer (Huawei, Tigo) are checked too, with a tile for how far back their history goes. Shading and heat can then be learned module by module.

## 0.75.19

- Settings → Planning: new optional "Learning sources": outdoor temperature and humidity, illuminance or irradiance, precipitation and a module temperature per roof plane. Sensors are suggested by device class or unit (also DIY sensors without a device class); the inverter's and battery's own temperatures are left out. Each choice shows how far back Home Assistant keeps its values. The learned models will use them step by step; nothing changes in the planning yet.

## 0.75.18

- Data inventory: further entities can be checked as well (`entities`, comma separated; also in the MCP tool `get_data_inventory`), e.g. a weather station before using it for learning. Each entity also shows its `state_class`, without which Home Assistant keeps no long-term statistics.

## 0.75.17

- Analysis: new section "Data for learning". It shows how far back Home Assistant keeps the measurements (recorder history and long-term statistics per entity), whether the weather history includes cloud coverage, and how many days of past forecasts Solcast keeps. This is the groundwork for learning from the past instead of collecting for weeks. Also available to the MCP server as `get_data_inventory`.

## 0.75.16

- Sunflow is in the HACS default list: the documentation now installs the integration by searching for "Sunflow" in HACS (with a link that opens it in HACS) instead of adding a custom repository.

## 0.75.15

- Development: with `SUNFLOW_REQUIRE_TOKEN=1` the backend outside the Supervisor refuses a wrong integration token like the App does, so the integration's reauth can be tried out. The App itself is unchanged.

## 0.75.14

- Integration: when the App rejects the token (e.g. after reinstalling it), Home Assistant asks for the current token under Settings → Devices & services. The entry keeps its address and reloads with the new token; before, it had to be removed and added again.

## 0.75.13

- Live: the losses of inverter and battery are shown below the energy flow (average of the last minutes) and as a tile under "Today". They are the balance of PV, grid and battery minus the measured house consumption: conversion losses and the devices' own consumption. Home Assistant's energy dashboard counts them as house consumption, which is why it shows more consumption and more self-sufficiency.

## 0.75.12

- Energy balance: a PV plant measured by the Sofar as external PV (PV ext) is no longer counted twice. The Sofar's yield counter already contains it, so PV generated was too high by that plant's yield (e.g. 7.0 instead of 6.4 kWh today). New profile flag `includes_pv_ext` for yield counters that count the external PV.

## 0.75.11

- The integration carries the Sunflow version (before: its own 0.4.0), so HACS shows the same version as the App; a release checks that both match.
- The repository is checked by the HACS action and hassfest on every push. The documentation describes installing the integration with HACS or by hand.

## 0.75.10

- Planning: the grid import and export chart also shows the battery power, measured and planned (+ charging, − discharging). Measured values come from the battery power sensor's statistics, else from Sunflow's own samples.

## 0.75.9

- Hot water: a tank that warms up again without its own heating (district heating, gas) has another heat source. Sunflow learns the temperature at which it starts, and the temperature forecast no longer falls below it. Before, the forecast assumed the tank kept cooling down until the heating rod was switched on. Planning shows the learned temperature below the chart.
- Planning: with a battery whose discharge limit lives in RAM (Sofar), a planned partial discharge is shown as energy per quarter hour ("up to … per quarter hour, covering peaks in full"). Discharging more than the planned power during a peak, or holding once that energy is used, is no longer reported as a deviation.

## 0.75.8

- Battery: a planned partial discharge now counts as energy for the quarter hour. Short load peaks (cooking, kettle) are covered by the battery in full until that energy is used, then it holds. Before, the fixed limit let part of a peak come from the grid although the plan had energy left for it. Only for inverters that keep the discharge limit in RAM (Sofar passive mode); those that store it in flash (e.g. Huawei) keep the fixed limit, so they are not written every minute.
- After a replan within the quarter hour, the new power applies to the minutes left.

## 0.75.7

- Planning charts: the measured history of 24 h and 48 h has 5 minute resolution (before: 15 minutes) and reaches up to the last full 5 minutes instead of the last full quarter hour; the line between measured and forecast moves with it. Sunflow's own quarter-hour samples and the past price apply to every 5 minute point of their quarter hour.
- A window scrolled back more than 10 days now gets hourly values. Before, it asked Home Assistant for 5 minute statistics it had already purged, and the charts stayed empty.

## 0.75.6

- Planning shows what is carried out: the intro says whether Sunflow controls nothing, everything, or which devices; "Planned control" and every controllable load are marked **carried out** or **plan only**. Before, it always said Sunflow controls nothing yet, also while it did.

## 0.75.5

- Planning: an on/off load (e.g. an e-bike charger) is charged in one piece where it costs the same, instead of being switched on several times within a cheap window. Each switching on counts 1 ct in the plan, so a clearly cheaper or sunnier time still wins.

## 0.75.4

- Planning: loads that can only be switched on and off (a socket without power steps or current, e.g. an e-bike charger) are planned per quarter hour either off or with at least half their power. Before, the plan could spread their energy thinly (e.g. 67 W of a 143 W charger); Control only switches such a load on from half its power, so it was never charged.

## 0.75.3

- Control: a load with a battery of its own (Charge battery) shows whether it is ready to charge and offers **Plugged in now** / **No longer plugged in**, so it is planned without waiting for a test charge.
- Settings → Devices → Custom loads: the Charge battery block can be collapsed like the device cards; collapsed it shows its current state, and the browser remembers the choice.

## 0.75.2

- Custom loads: "Charge battery" is a separate block below the load's name with its own Save and Cancel; Edit and Remove of the load stay next to its name.

## 0.75.1

- Custom loads: **Charge battery** for loads with a battery of their own that are only plugged in at times, such as an e-bike charger on a switchable socket (Settings → Devices → Custom loads). Ready to charge is decided by an optional "plugged in" entity, or by a short test charge after a trigger (e.g. the shed door locked) and a waiting time: if the load draws power, it is planned with PV surplus or cheap power and switched off until then. The energy comes from an optional state-of-charge entity, else from the energy per charge, learned from the last charges. Power below a threshold while charging means full or unplugged and switches it off. Switching only happens while Sunflow controls the load.
- Control: a test charge without a current plan no longer fails.

## 0.75.0

- First release of the "Sunflow" App: it installs a prebuilt image and only gets updates with a release. The current development state remains available as "Sunflow Edge". These notes cover all changes since 0.73.1.
- Planning → State of charge: the hint about learning the car's consumption now says exactly what counts: 14 days on which the SoC was recorded for at least 20 hours.

## 0.74.8

- Planning → Import price: when part of the recording is missing (e.g. because no plan could be computed), the chart joined the prices before and after with a slope. The gap now stays empty; adjoining prices remain vertical steps.

## 0.74.7

- Collapsible cards remember in the browser whether they are open or closed instead of starting collapsed: "Sunflow controls" (Control), "Planned control" (Planning), the device cards under Settings → Devices, the battery cards and "Vehicle detection" (Charging). They are open on the first visit; deactivated devices stay collapsed. Device cards that need attention (not added yet, a value missing, being edited) are always open, as before.

## 0.74.6

- Planning: "Discharge limited" wrongly reported "deviates from the plan" when the house needed less than the limit. The battery then covers everything and the grid stays near 0 – this looks like self-consumption but keeps to the plan. Discharging at most the limit (with 10 % or 100 W tolerance) now counts as planned, also for "Same decision" in shadow mode.
- Planning: the explanation of the planned control names the power for limits, e.g. "Battery discharges at most 982 W; any demand beyond that comes from the grid", instead of "covers the demand only partly". The same for "Charge limited".

## 0.74.5

- Planning → Import price: the chart also shows the past – the price each quarter hour was planned with (from the recording), like the other charts when paging back.
- Planning → Planned control can be collapsed (click the heading). Collapsed, it shows how many sections there are and what comes next.
- Recommendations: "limit 'from home battery … %' costs PV" came back after hiding with every new plan, because the uncovered energy was part of what identifies it. It now only returns when the limit changes. Also steadier: "plan costs … more" (only again at €5 more) and "PV forecast is … % of the measurement" (in steps of 10 %). A recommendation hidden before has to be hidden once more.

## 0.74.4

- Planning → State of charge: for a car that is not plugged in and whose consumption is not learned yet, the expected line was missing. It now continues at the current SoC until the car is plugged in and planned; the note below the chart says so. With learned consumption it drops on the way as before.

## 0.74.3

- Reloading the integration, to be allowed explicitly per device under Settings → Devices → "Reload integration" (off by default). If the device delivers not a single value for that many minutes (default 10), Sunflow reloads its integration entry in Home Assistant – at most every 30 minutes and 6 times a day, never during a device test. Nothing is written to the device. Every reload appears in the control log; the device card shows since when values are missing and when it was last reloaded.
- Control mode: if a controlled inverter is not (or no longer) in its control mode – e.g. because the switch got lost while its integration was disconnected, or because it was changed in its app – Sunflow switches it back and notes this in the log. Before, it stayed in the wrong mode and refused the control values with Modbus errors. A mode remembered as "unknown" when taking over is replaced by the real one, so handing back restores it.

## 0.74.2

- 0.74.1 did not start (missing file); fixed.
- Sunflow only takes over a device once its mode is readable, and never writes back a remembered mode "unknown"/"unavailable" (e.g. after a Home Assistant restart while the inverter delivers no values yet).

## 0.74.1

- Documentation: images of the optimizer view in the Live view (computer and phone, German and English) under "Optimizers" and "User interface".

## 0.74.0

- Two Apps in the repository: **Sunflow** only gets updates with a GitHub release and installs a prebuilt image (faster, no build on the device). **Sunflow Edge** is the development state with an update for every change and builds on the device as before.
- If both Apps run at the same time, neither controls anything: taken-over devices are handed back, Control shows the reason, and the integration stays with the App that announced itself last. As soon as only one runs, it controls again and announces itself to the integration.
- Moving between the Apps: "Import export" asks whether to take over the configuration too. With configuration it replaces the current one; control stays off afterwards until it is switched on.
- For this the App needs read access to the Supervisor info of the other Sunflow App (`hassio_api`).

## 0.73.1

- Dokumentation: Screenshots aus einer echten Installation (Kennungen unkenntlich), auf Deutsch und – für die englische Dokumentation – auf Englisch, dazu Beispiele für Wechselrichter- und Wallbox-Einstellungen. Die englischen Seiten nennen die englischen Beschriftungen der Oberfläche.
- Live: Der Umschalter der Wettervorhersage heißt auf Englisch „Days“ statt „days“.

## 0.73.0

- Sunflow spricht Deutsch und Englisch. Neue Einstellung unter Einstellungen → Anzeige → Sprache: „Wie Home Assistant“ (Standard; Deutsch, wenn Home Assistant auf Deutsch steht, sonst Englisch), „Deutsch“ oder „English“. Sie gilt für die Oberfläche und für Meldungen wie Planhinweise, Empfehlungen, Gerätetest und Steuerungsprotokoll; die Seite lädt nach dem Wechsel neu.
- Zahlen, Uhrzeiten und Eingabefelder folgen der Sprache (1,5 kW bzw. 1.5 kW).
- Einträge im Steuerungsprotokoll und Planhinweise entstehen in der Sprache, die beim Schreiben galt.
- Der Hinweis in der Planung verweist auf „Einstellungen → Planung“ statt auf den alten Namen „Standards“.

## 0.72.2

- Geräte: Rollen und Kenndaten ohne deutsche Bezeichnung erscheinen nicht mehr mit ihrem internen Namen, z. B. bei der go-e „Eingestellter Ladestrom“, „Ladekarte“, „Karte nötig“, „Phasenmodus“ und „Ladestrom ändern höchstens alle“, bei Wechselrichtern „Max. AC-Leistung“; die neuen Kenndaten haben eine kurze Erklärung.

## 0.72.1

- Dokumentation: vollständig auf Deutsch (`docs/`) und Englisch (`docs/en/`) mit Screenshots – Installation und Einrichtung, Bedienung, Steuerung übernehmen, Einstellungen, So plant Sunflow, Fehlersuche; die bisherigen Seiten (Geräte, Strompreise, Optimierer, Integration, MCP) auch auf Englisch. Die README zeigt Funktionen, Screenshots und die Dokumentation in beiden Sprachen.
- Einstellungen → Integrationen: Die Bereiche „Darf lesen“ des MCP-Servers und die Prognosearten brechen um, statt über den Rand hinauszulaufen.
- Einstellungen → Planung: Die Felder von „Alterung bei hohem Ladestand“ überlappten die Notstrom-Reserve; sie stehen jetzt untereinander.
- Einstellungen → Verbraucher: „Hausspeicher darf in diesen Verbraucher entladen“ bricht um, statt über den Rand hinauszulaufen.
- Steuerung → Priorität: Eine Grenze, die sich auf ein deaktiviertes Gerät bezieht, erscheint nicht mehr mit dessen interner Kennung. Sie bleibt gespeichert und gilt wieder, wenn das Gerät aktiviert wird.

## 0.72.0

- Optimierer werden wie andere Geräte eingebunden: Integration unter Einstellungen → Integrationen auswählen (die Karte zeigt die Zahl der Optimierer; Tigo RS485 erscheint jetzt als „Unterstützt · Optimierer“), dann unter Geräte → Wechselrichter bei „Optimierer“ „von Sunflow nutzen“ anhaken. Vorher erscheinen sie weder auf dem Dach noch in der Live-Ansicht. Bereits angeordnete Optimierer bleiben genutzt.

## 0.71.0

- Planung: Die Diagramme lassen sich mit der Maus (oder dem Finger) seitlich ziehen; alle verschieben sich gemeinsam. Losgelassen lädt Sunflow den gemessenen Verlauf des neuen Fensters nach. Die Knöpfe ‹ Jetzt › bleiben; „Jetzt“ springt zurück. Auf dem Handy scrollt senkrechtes Wischen weiter die Seite.

## 0.70.3

- Plan: Der Hinweis zu ausgeklammerten Großverbrauchern war veraltet („z. B. Wallbox … plant Sunflow noch nicht ein“). Wallbox, Heizstab und andere Verbraucher rechnet Sunflow längst aus dem Hausverbrauch heraus und plant sie selbst. Ausgeklammert werden nur noch seltene Spitzen wie Backofen oder Sauna – darauf weist der Plan erst hin, wenn es viele Stunden sind (mehr als 5 und mehr als 2 % des Verlaufs), mit dem Tipp, einen regelmäßigen Großverbraucher als Verbraucher anzulegen.

## 0.70.2

- Plan-Diagramm: Die Leistung von Wallbox und anderen Verbrauchern kommt jetzt bevorzugt aus Sunflows eigenen Minutenwerten. Ist ein Sensor vom Recorder ausgeschlossen, lieferte der Verlauf von Home Assistant seinen letzten gespeicherten Zustand (z. B. 0 W) stundenlang weiter – die Wallbox fehlte dann in der Grafik, obwohl das Auto lud.

## 0.70.1

- Strategien des Hausspeichers: Unter jeder Strategie (Einstellungen → Planung) und unter der gewählten in der Steuerung lässt sich aufklappen, was der Plan damit anders macht. „Möglichst viel PV aufnehmen“ ist genauer beschrieben: Es hält vor sonnigen Tagen Platz frei, kennt aber keine Einspeisebegrenzung.

## 0.70.0

- MCP-Server: Neues Werkzeug `get_log` liest Fehler, Warnungen und Hinweise aus dem Log der App seit dem letzten Start, bei Ausnahmen mit Traceback.
- MCP-Server: Berechtigungen je Bereich unter Einstellungen → Geräte → MCP-Server („Darf lesen“): Live/Plan/Preise, Verlauf/Aufzeichnung (mit SQL), Konfiguration, Steuerung, Fehlerlog. Nicht freigegebene Bereiche fehlen in der Werkzeugliste und werden abgewiesen. Standardmäßig ist alles freigegeben, Schreiben gibt es weiterhin nicht.
- Steuerung: Beim Auto steht die gescannte Karte direkt in der Klammer, z. B. „Fiat 500e (Karte 1)“.
- Steuerung: Der Abschnitt „Sunflow steuert“ ist standardmäßig zugeklappt. Zugeklappt zeigt er, wie viele Geräte gesteuert werden und ob eines einen Fehler oder eine Warnung hat; der Hauptschalter bleibt sichtbar.

## 0.69.1

- Steuerung → Verbraucher: Beim Auto steht die an der Wallbox gewählte Karte (auch wenn sie keinem Fahrzeug zugeordnet ist) und – wenn eingerichtet – die Spannung der 12-V-Batterie, rot unter der eingestellten Schwelle, mit dem Ende einer laufenden Nachladung.

## 0.69.0

- Planung: Alterung bei hohem Ladestand (kalendarische Alterung). Jede kWh über einer Schwelle (Standard 80 %) kostet im Plan je Stunde einen kleinen Betrag (Standard 0,1 ct). Sunflow lädt den Speicher dadurch möglichst kurz vor dem Bedarf – aus dem Netz am Ende des günstigen Fensters statt ab Mitternacht, und lässt ihn nicht unnötig lange voll stehen. Einstellbar und abschaltbar unter Einstellungen → Planung. Standardmäßig an.

## 0.68.3

- MCP-Server: Schlüssel und die Knöpfe „Erzeugen“ / „Neu …“ / „Zurückziehen …“ stehen in einer Zeile.

## 0.68.2

- MCP-Server: Die angezeigte Adresse und der Einrichtungsbefehl nutzen die interne Adresse von Home Assistant (Einstellungen → System → Netzwerk, sonst seine lokale IP) statt der Adresse, über die der Browser HA gerade öffnet – die kann die externe sein, an der der freigegebene Port nicht erreichbar ist.

## 0.68.1

- MCP-Server: Der Schlüssel entsteht erst auf Knopfdruck (Einstellungen → Geräte → „Schlüssel erzeugen“) und wird nur einmal angezeigt; Sunflow speichert nur eine Prüfsumme. Er lässt sich zurückziehen (Server geschlossen) oder durch einen neuen ersetzen. Der Schlüssel aus 0.68.0 wird gelöscht.

## 0.68.0

- MCP-Server: Ein KI-Assistent (z. B. Claude Code) kann über `/mcp` Plan, Verlauf, Aufzeichnung, Steuerungsprotokoll, Preise, Prognosen und Konfiguration lesen – nur lesend, mit eigenem Schlüssel, der für nichts anderes gilt. Von außen erreichbar erst, wenn in der App unter „Konfiguration → Netzwerk“ ein Port eingetragen ist. Zugangsdaten und Einrichtungsbefehl stehen unter Einstellungen → Geräte. Anleitung in `docs/mcp.md`.

## 0.67.0

- Autos: Mit einem Anwesenheitssensor (Einstellungen → Fahrzeuge, „Angesteckt / zuhause“, z. B. ein device_tracker) lernt Sunflow je Auto, wann es nach Hause kommt und wegfährt – das gilt dann statt der Steckzeiten an der Wallbox. Ist das Auto zu Hause, aber nicht angesteckt, plant Sunflow es ab sofort ein (ohne Pflicht, nur mit PV-Überschuss oder günstigem Strom).
- Hinweis „Einstecken lohnt sich“: Bekommt ein Auto, das zu Hause, aber nicht angesteckt ist, in den nächsten sechs Stunden mindestens 1 kWh, zeigen Plan und Steuerung einen Hinweis mit Startzeit und Anteil PV-Überschuss. Die Integration (0.4.0) löst dazu einmal das Ereignis `sunflow_ems_plug_in_suggested` aus – Beispiel für eine Push-Nachricht in `docs/integration.md`.

## 0.66.1

- Autos unterwegs: Der Bedarf eines Autos, das nur erwartet wird, ist keine Pflicht mehr. Sunflow plant es in Viertelstunden ein, die günstiger als der mittlere Preis im Plan sind, oder mit PV-Überschuss – erzwingt aber kein teures Netzladen. Bisher konnte eine kurze gelernte Standzeit (z. B. Ankunft 13:33, Abfahrt 15:48) volle 11 kW aus dem Netz einplanen. Steckt das Auto an, gilt wieder der volle Bedarf bis zur Abfahrt.

## 0.66.0

- Plan: bis zu 96 statt 48 Stunden voraus. Bei Zeittarifen und festem Preis über den ganzen Zeitraum; bei dynamischen Tarifen schätzt Sunflow die noch nicht veröffentlichten Preise je Uhrzeit aus dem Preisverlauf der letzten zwei Wochen (sonst wiederholt es die letzten 24 bekannten Stunden). Geschätzte Preise sind im Plan gestrichelt und markiert. Geschätzt wird nur so weit, wie die PV-Prognose reicht. Ein Auto ohne Abfahrtszeit wird weiterhin innerhalb von 48 Stunden geladen.

## 0.65.0

- Strompreise: Tibber (Core-Integration, über die Aktion `tibber.get_prices`), Nord Pool (Core-Integration, über `nordpool.get_prices_for_date`) und ENTSO-e (HACS) werden mit ihrem Preisverlauf gelesen. EPEX Spot (HACS) deckt aWATTar, smartENERGY, Energy-Charts, SMARD u. a. ab; dessen Sensor „Market Price“ wird als Börsenpreis erkannt.
- Für reine Börsenpreise gibt es unter Tarif & Prognose einen Aufschlag (ct/kWh) und die Mehrwertsteuer; ohne Aufschlag warnt der Plan. Übersicht in `docs/strompreise.md`.

## 0.64.1

- Ladestand-Diagramm: Die %-Achse endet bei 100 %. Nur wenn ein Wert darüber liegt (z. B. Warmwasser heißer als sein Ziel), reicht sie weiter, und 100 % ist als Linie eingezeichnet.

## 0.64.0

- Sensoren ohne Statistik (ohne `state_class`, z. B. der Ladestand-Sensor eines Autos per MQTT): Sunflow nimmt ihre gespeicherten Zustände aus dem Verlauf von Home Assistant (so lange, wie der Recorder sie behält) und bildet daraus zeitgewichtete Mittel je Stunde bzw. Viertelstunde. Das gilt für das Lernen (Autoverbrauch, Warmwasser, Abzug steuerbarer Verbraucher vom Hausverbrauch) und für die gemessenen Linien im Plan-Diagramm. Damit lernt Sunflow sofort aus der vorhandenen Historie, statt erst Wochen zu sammeln. Stunden, in denen der Sensor weniger als die Hälfte der Zeit einen Wert hatte, zählen nicht.

## 0.63.1

- Plan-Diagramm: Gemessene PV-Erzeugung fehlte seit 0.61.1 (nur die letzte Anlage wurde abgefragt), und der Wallbox-Verbrauch war nur stückweise zu sehen (das Auto zählte beim Auffüllen aus Sunflows eigenen Werten als weiterer Verbraucher). Beides ist behoben.

## 0.63.0

- Autos: Sunflow lernt je Auto, wie viel Ladestand es je Stunde verbraucht (getrennt nach Werktag und Wochenende), aus dem Verlauf seines Ladestand-Sensors der letzten vier Wochen – aus der Statistik von Home Assistant, sonst aus Sunflows eigenen Messwerten. Damit nichts verfälscht wird, zählen nur Tage, an denen der Sensor mindestens 20 Stunden Werte hat; gelernt wird erst ab 14 solchen Tagen, ein eigenes Wochenend-Profil erst ab 4 Wochenendtagen, und Sprünge über 25 % in einer Stunde gelten als Messfehler.
- Wallbox: Die übliche Ankunftszeit wird gelernt (ab 5 Aufenthalten je Tagestyp, aus vier Wochen statt zwei). Ist das einzige Auto einer Wallbox unterwegs, plant Sunflow es mit gelerntem Verbrauch und Ankunft schon jetzt ein: ab der Ankunft, mit dem Ladestand, mit dem es üblicherweise zurückkommt. Bei mehreren Autos an einer Wallbox wird nicht geraten. Das Ladestand-Diagramm zeigt den erwarteten Verlauf unterwegs und darunter, wie weit das Lernen je Auto ist.

## 0.62.0

- Warmwasser: Sunflow lernt, wann und wie viel Warmwasser verbraucht wird – je Stunde, getrennt nach Werktag und Wochenende, aus Speichertemperatur und Heizleistung der letzten vier Wochen (ab einer Woche Daten). Der gelernte Tagesbedarf ersetzt die pauschalen 10 K pro Tag; ohne eingestellte Bereitzeit plant Sunflow den Speicher bis zur gewohnten Hauptverbrauchszeit heiß (z. B. vor dem Duschen am Morgen, mindestens drei Stunden voraus). Die erwartete Temperatur im Ladestand-Diagramm fällt zu den gelernten Zeiten statt gleichmäßig.

## 0.61.1

- Ladestand-Diagramm: eine Linie je Auto statt je Wallbox – mit dem Verlauf seines eigenen Ladestand-Sensors, auch wenn es unterwegs ist; bei mehreren Autos jedes für sich. Der erwartete Verlauf erscheint beim Auto, das gerade an der Wallbox erkannt ist.
- Ladegrenze, Notstromreserve und Entladegrenze erscheinen nur noch, wenn der Hausspeicher allein angezeigt wird; die Ziele von Auto und Warmwasser ebenso nur bei ihnen.

## 0.61.0

- Plan: Das Diagramm „Ladestand“ zeigt neben dem Hausspeicher auch Autos (Ladestand) und Warmwasserspeicher (Temperatur), gemessen und erwartet. Standardmäßig alle in % – beim Warmwasser 0 % bei 15 °C bis 100 % beim Ziel. Ein Klick auf einen Eintrag der Legende zeigt nur diesen in seiner Einheit (Speicher und Auto in kWh, Warmwasser in °C) mit seinem Ziel; erneuter Klick zeigt wieder alle in %.
- Der erwartete Verlauf kommt aus der geplanten Leistung (beim Warmwasser abzüglich der täglichen Abkühlung). Gemessen wird aus der Statistik von Home Assistant; fehlt sie (z. B. ein MQTT-Sensor des Autos ohne Statistik), aus Sunflows eigenen Minutenwerten, die ab jetzt auch die Ladestände speichern.

## 0.60.0

- Neues Profil für ältere go-e Charger mit der lokalen HTTP-API v1 (Integration „goecharger“ aus HACS): Laden erlauben/sperren und Ladestrom als temporärer Strom (`amx`, ohne Flash-Schreiben, wie evcc bei API v1) über die Aktion `goecharger.set_max_current`; den Höchststrom übernimmt Sunflow aus der Wallbox. Diese Wallboxen schalten keine Phasen – die Phasen des Anschlusses stehen in den Kenndaten.
- Profile: Textzustände (z. B. „charging“) können als an/aus gelesen werden (`on_states`).

## 0.59.0

- go-e: Sunflow setzt den Ladestrom jetzt als „Requested current“ (`amp`), wie evcc es bei aktuellen go-e tut. Den temporären Strom `amx` übernimmt die Firmware 56.x nicht – darum blieb die Wallbox bisher beim eingestellten Strom (z. B. 6 A), egal was der Plan wollte. Weil die go-e den Wert behält, ändert Sunflow ihn höchstens alle 3 Minuten (Kenndaten, „current_interval_min“) und stellt den vorher eingestellten Strom wieder her, sobald die Wallbox selbst regelt oder zurückgegeben wird.

## 0.58.1

- go-e: Der Ladestrom geht jetzt über die Aktion „set_config_key“ der go-e-Integration an die Wallbox statt über ein direktes `mqtt.publish`. Bisher kam er nicht an: Die Wallbox blieb beim gespeicherten Strom (z. B. 6 A), egal was Sunflow vorgab – darum lud der Fiat langsamer als geplant.

## 0.58.0

- Plan-Diagramm: Der Verbrauch von Wallbox und anderen steuerbaren Verbrauchern erscheint auch dann als eigene Kurve, wenn Home Assistant für ihren Leistungssensor keine Statistik führt (z. B. im Recorder ausgeschlossen). Sunflow nimmt dafür seine eigenen Minutenwerte; bisher zählte deren Verbrauch dann zum Hausverbrauch. Auch die Verbrauchsprognose zieht ihn ab, statt nächtliches Autoladen als Hausverbrauch zu lernen. Die Leistung wird jetzt je Verbraucher gespeichert; ältere Viertelstunden ordnen die Summe dem einen Verbraucher ohne Statistik zu.
- Wallbox: Sunflow prüft, ob der vorgegebene Ladestrom ankommt (go-e: „Maximum allowed current“). Erlaubt die Wallbox nach zwei Minuten weniger, zeigen Steuerung und Protokoll eine Warnung. Filter „nur Fehler und Warnungen“ im Protokoll.
- Wallbox: Bei unbekanntem Fahrzeug („Wallbox regelt selbst“) entsteht nicht mehr jede Minute ein Protokolleintrag.

## 0.57.0

- Wallbox: Der höchste Ladestrom der go-e kommt jetzt aus ihrem eingestellten Maximalstrom (`ama`, z. B. 32 A bei 22 kW) statt fest 16 A; damit lädt sie auch einphasig mit mehr als 3,7 kW. Ein in den Kenndaten gespeicherter Wert gilt weiter.
- Fahrzeuge: höchste Ladeleistung einphasig und dreiphasig (z. B. Fiat 500e: 7,4 kW / 11 kW). Sunflow gibt der Wallbox nicht mehr Strom vor, als das Auto auf den jeweiligen Phasen nimmt, und plant mit der Leistung des Autos statt der Wallbox.

## 0.56.1

- Wallbox: Laden, das der Plan aus dem Netz vorsieht (z. B. nachts bei günstigem Preis), hält jetzt die geplante Leistung. Bisher wurde es wie PV-Überschussladen behandelt („folgt dem PV-Überschuss“): die Phasen wurden nur nach PV-Regeln umgeschaltet, so blieb die go-e z. B. einphasig bei höchstens 3,7 kW statt der geplanten 4,8 kW; ein evcc-Ladepunkt wartete im PV-Modus. Jetzt wählt Sunflow die Phasen sofort nach der geplanten Leistung.
- Steuerung und Protokoll zeigen die Leistung, die der Strom auf den aktuellen Phasen tatsächlich ergibt, statt der geplanten.

## 0.56.0

- Protokoll (Steuerung → Protokoll): Schreibfehler, die Home Assistant meldet (z. B. eine Modbus-Exception des Wechselrichters), erscheinen jetzt mit der Fehlermeldung. Ein Fehler, der jede Minute wiederkommt, steht nur einmal da – erneut erst, nachdem das Gerät zwischendurch wieder in Ordnung war. Neuer Filter „nur Fehler“.
- Lehnt der Wechselrichter die Werte ab und steht er nicht im Steuermodus (z. B. in seiner App auf „Self Use“ umgestellt), nennt die Fehlermeldung den Modus, auf dem er steht.

## 0.55.2

- Verständlichere Meldungen ohne Verbindung zu Home Assistant: Das Log sagt „Home Assistant not connected (restarting?) – planning again once it is back“ statt einer Warnung, Fehler nennen „Not connected to Home Assistant“.

## 0.55.1

- Keine Warnung „Replan failed: Not connected“ mehr, wenn während eines Neustarts von Home Assistant eine Einstellung gespeichert oder der Plan geöffnet wird. Sunflow plant dann neu, sobald die Verbindung wieder steht, statt die Änderung bis zur nächsten Viertelstunde liegen zu lassen.

## 0.55.0

- Fahrzeuge: 12-V-Batterie schützen. Mit dem Spannungssensor des Autos (Einstellungen → Fahrzeuge) überwacht Sunflow die Bordnetzbatterie, solange das Auto an der Wallbox steckt. Unter der Grenze (Vorgabe 12,2 V) lädt die Wallbox 5 min mit kleinster Leistung und einphasig, danach frühestens nach 60 min wieder – alles einstellbar. Hilft bei Autos wie dem Fiat 500e, die ihre 12-V-Batterie entladen, wenn sie lange angesteckt sind, ohne zu laden. Die Spannung erscheint bei den Live-Werten des Fahrzeugs, der Grund in Steuerung und Protokoll.

## 0.54.0

- Optimierer: Trenner zwischen Reihen und zwischen Plätzen deuten an, dass Module abseits liegen (z. B. zwei Reihen auf einem anderen Dachstück). Im Editor „+ Trenner“ zwischen zwei Reihen bzw. das schmale „+“ zwischen zwei Plätzen (gilt für alle Reihen); die Dach- und Live-Ansicht zeigen sie als gestrichelte Linie mit Abstand.

## 0.53.3

- Optimierer: Ein quer gelegtes Modul schiebt nur die Module seiner eigenen Reihe zur Seite; die anderen Reihen behalten ihre Abstände (bisher wurde die ganze Spalte breiter).

## 0.53.2

- Optimierer: Einzelne Module lassen sich quer legen (Editor: Modul antippen → „quer legen“, zurück mit „hochkant stellen“). Spalten und Reihen passen sich dem breitesten Modul an; Dach- und Live-Ansicht zeigen sie ebenso.

## 0.53.1

- Optimierer: Lange Namen (z. B. Huawei-Seriennummern) brechen im Modul auf zwei Zeilen um statt abgeschnitten zu werden. Im Editor steht unter dem Dach der volle Name des ausgewählten Moduls.

## 0.53.0

- Planung: Der Verbrauch der nächsten Stunde richtet sich nach dem, was das Haus gerade braucht (Mittel der letzten Minuten, ohne steuerbare Verbraucher). Die erste Viertelstunde beginnt beim gemessenen Wert, die Abweichung zur Prognose halbiert sich alle 30 Minuten – wie es die PV-Prognose schon mit der gemessenen PV tut, nur schneller abklingend.
- Planung: Alle Grafiken zeigen denselben Zeitraum. Kostenverlauf und Bezugspreis folgen jetzt auch dem gewählten Fenster (24 h, 48 h, 7 Tage, verschoben) statt eigener Zeiträume.

## 0.52.0

- Optimierer: In der Live-Ansicht öffnet ein Klick auf einen PV-String (Zahl am Kreis = Anzahl Optimierer) seine Module, angeordnet wie auf dem Dach, mit aktueller Leistung und je nach Quelle Spannung, Strom, Temperatur und PWM. Die Werte lassen sich einzeln ein- und ausblenden.
- Einstellungen → Optimierer (neu): gefundene Optimierer von Huawei (Integration Huawei Solar) und Tigo (Integration Tigo RS485), Zuordnung zu den Strings – automatisch (Huawei: der String in Betrieb; Tigo: Label „A1“ = String A, Modul 1) oder von Hand – und ein Editor für die Anordnung auf dem Dach (ziehen oder antippen).

## 0.51.0

- Einstellungen → Anzeige (neu): Das Wetter in der Live-Ansicht lässt sich für Handy und für Tablet/Computer getrennt ausblenden. Ist es überall aus, wird die Wettervorhersage dafür nicht mehr abgefragt.
- Live: Netz, PV/Speicher und Haus rücken im Energiefluss enger zusammen. Das Diagramm ist schmaler und wird bei gleicher Breite (Handy) höher und größer dargestellt.

## 0.50.3

- Einstellungen auf dem Handy: Pfeile am Rand der Bereichszeile zeigen, dass es links bzw. rechts weitere Bereiche gibt. Antippen scrollt weiter.

## 0.50.2

- Einstellungen auf dem Handy: Die Bereiche sind wieder auswählbar. Nach abgeschlossener Einrichtung (ohne Schrittnummern) waren alle Einträge außer dem aktuellen leer und damit unsichtbar. Jetzt stehen alle Namen in einer seitlich scrollbaren Zeile, der gewählte Bereich wird ins Bild geholt.

## 0.50.1

- Empfehlung „… läuft mit etwa … W statt … W“ entfällt für Geräte mit Leistungsstufen (z. B. Heizstab): Der gemessene Mittelwert mischt die Stufen und die Ein-/Aus-Phasen und ist keine Leistung, die man einstellen sollte. Die Stufen selbst legen die Leistung fest.

## 0.50.0

- Steuerung → Protokoll: jeder Schaltbefehl, den Sunflow an gesteuerte Geräte schickt – Zeit, Aktion, Leistung, Grund und die geschriebenen Werte (bei Fehlern mit Ursache), dazu Übernahme und Rückgabe.
- Ändert sich an einem gesteuerten Gerät ein Stellwert (Auswahl, Schalter, Zahl), ohne dass Sunflow ihn geschrieben hat, steht das ebenfalls im Protokoll – mit dem, was Home Assistant über den Auslöser weiß: ein Benutzer (oder ein Programm mit dessen Zugangstoken, z. B. evcc), eine bestimmte Automation bzw. ein Skript, oder das Gerät/seine Integration selbst (eigene Regelung des Geräts oder ein System, das direkt aufs Gerät schreibt). Geprüft wird jede Minute; Filter nach Gerät, Zeitraum (bis 14 Tage) und „nur fremde Änderungen“.
- Das Protokoll (`control_log.jsonl`, 14 Tage) ist im Datenexport enthalten.

## 0.49.4

- Planung: Weicht die PV 3 Minuten lang deutlich vom Plan ab, wird neu geplant (bisher 5 Minuten, und frühestens 5 statt jetzt 3 Minuten nach dem letzten Plan). Die Seite holt den Plan jede Minute statt alle 2 Minuten – mehr Sonne als vorhergesagt zeigt sich damit nach etwa 4 statt bis zu 12 Minuten in der Prognose.
- „Tatsächlich: Speicher lädt … aus dem Netz“: Ob aus dem Netz oder aus PV, entscheidet jetzt auch das Mittel der letzten Minuten (bisher eine einzelne Messung). Direkt nach einem Neustart gibt es erst nach 3 Messungen ein Urteil. Bei einer Abweichung stehen die gemittelten Werte von Netz und Speicher dabei.

## 0.49.3

- Planung → „Tatsächlich: … weicht vom Plan ab“: beurteilt jetzt das Mittel der letzten 5 Minuten statt einer einzelnen Messung. Eine Messung verbindet Zähler, die zu verschiedenen Zeitpunkten gelesen werden (Netz alle paar Sekunden, Wechselrichter etwa alle halbe Minute), und fängt Lastsprünge ab, die der Wechselrichter gerade ausregelt – das sah oft nach Laden aus dem Netz aus, das es nicht gab.

## 0.49.2

- PV-Prognose für Home Assistant: Auch die vergangenen 31 Tage werden geliefert – aus der Prognose, die Sunflow damals je Fläche aufgezeichnet hat, mit der gelernten Korrektur (ähnlich wie Solcast seine Vergangenheit liefert). Wochen- und Monatsansicht im Energie-Dashboard zeigen damit Prognose und Ertrag auch für zurückliegende Tage.

## 0.49.1

- PV-Prognose für Home Assistant: Der letzte Tag, den die Quelle nur anreißt (Solcast reicht bis kurz nach Mitternacht des 7. Tages), wird nicht mehr geliefert – er erschien im Energie-Dashboard als Tag ohne Sonne.
- Liefert die Quelle die schon vergangenen Stunden von heute nicht mehr, kommen sie aus der Prognose, die Sunflow damals aufgezeichnet hat (mit der gelernten Korrektur). So hat der heutige Tag im Energie-Dashboard eine durchgehende Prognose.

## 0.49.0

- Integrationen → Sunflow-Integration: wählbar, welche PV-Prognosen Home Assistant bekommt – gesamt, je Wechselrichter, je Fläche/String (Standard: alle). Abgewählte verschwinden in Home Assistant samt Gerät beim nächsten Abgleich (bis zu 15 Minuten), wieder angewählte kommen zurück. Eine in Home Assistant gelöschte, aber weiter angebotene Prognose bleibt gelöscht (Integration 0.3.1).

## 0.48.2

- Die Integration heißt jetzt `sunflow_ems` (Integration 0.3.0). Unter `sunflow` gibt es bereits eine fremde Integration, deren Icon Home Assistant anzeigte. Mit der neuen Domain erscheint überall das Sunflow-Icon der App. Aktionen und Ereignisse heißen entsprechend `sunflow_ems.plan_load`, `sunflow_ems_load_start` usw.
- Umstellung: Die alte Integration „Sunflow“ unter „Einstellungen → Geräte & Dienste“ löschen, in HACS aktualisieren und Home Assistant neu starten; den Ordner `custom_components/sunflow` entfernen, falls er bleibt. Danach die Integration neu einrichten (sie wird wieder automatisch gefunden).

## 0.48.1

- Vorrang „erst ab Hausspeicher …%“: Sunflow prüft den Ladestand jetzt am Ende der Viertelstunde statt am Anfang. In der Viertelstunde, in der der Speicher die Schwelle erreicht, bekommt der Verbraucher (z. B. der Heizstab) den restlichen Überschuss. Vorher wurde dieser Rest eingespeist – besonders sichtbar, wenn die Schwelle gleich der Ladegrenze im Alltag ist.

## 0.48.0

Sunflow-Integration für Home Assistant (Integration 0.2.0, siehe docs/integration.md):

- Einrichtung automatisch über den Supervisor oder von Hand mit Adresse und Schlüssel (in Sunflow unter „Integrationen“).
- Gelernte PV-Prognose fürs Energie-Dashboard, je Fläche, je Anlage und gesamt als eigene Geräte, mit Prognose heute, Rest heute, morgen und Leistung jetzt.
- Energiezähler je PV-String (aus der minütlich gemessenen Leistung), damit Strings auch ohne eigenen Zähler eine Solarquelle haben.
- Gerät „Sunflow“: Aktion des Speichers, Preis, günstigstes Fenster, Speicher in einer Stunde, Ersparnis, PV-Überschuss, Planstatus, Aktion je gesteuertem Gerät, nächster Start und geplante Energie je Verbraucher; Hauptschalter, Schalter je Gerät, Strategie, „Neu planen“; Kalender mit den Fenstern des Plans.
- Aktionen: Strategie setzen, Verbraucher-Planung ändern, einmalige Last einplanen (günstigste zusammenhängende Startzeit, z. B. Waschmaschine) und abbrechen, neu planen. Ereignisse für neuen Plan, Verbraucherstart und fällige einmalige Last.
- Watchdog: Antwortet die App zehn Minuten nicht, während sie steuert, gibt die Integration die Geräte zurück und meldet das unter „Reparaturen“.

## 0.47.2

- Phasenumschaltung: „Hochschalten nach“ und „Herunterschalten nach“ sind mindestens 1 Minute, der „Mindestabstand zwischen Umschaltungen“ mindestens 5 Minuten, „Höchstens Umschaltungen pro Tag“ mindestens 1. Kleinere Werte werden beim Speichern abgelehnt, früher gespeicherte wirken wie die Untergrenze.
- Kenndaten: Werte außerhalb des erlaubten Bereichs eines Geräts werden beim Speichern mit Hinweis auf den Bereich abgelehnt statt übernommen.

## 0.47.1

- Planung → Steuerbare Verbraucher: Eine Wallbox mit zugeordnetem Fahrzeug zeigt Ladestand und Ziel des erkannten Fahrzeugs und dessen Namen auch, wenn es gerade nicht angesteckt ist (eingeplant wird es erst angesteckt). Vorher fehlte der Ladestand bei Wallboxen ohne eigenen Ladestand (go-e).

## 0.47.0

Phasenumschaltung der Wallbox (go-e):

- Kenndaten der Wallbox → „Phasenumschaltung“: automatisch, immer 3 Phasen oder immer 1 Phase. Automatisch lädt das Auto schon bei wenig PV-Überschuss auf 1 Phase (ab ≈ 1,4 kW) und schaltet bei genug Sonne auf 3 Phasen.
- Einstellbar: „Auf 3 Phasen ab“ (Standard 4,5 kW) und „Auf 1 Phase unter“ (4,0 kW) als Hysterese, Verzögerung fürs Hoch- (5 min) und Herunterschalten (2 min), Mindestabstand zwischen Umschaltungen (15 min) und höchstens 12 Umschaltungen am Tag.
- Strategie: Bei geplanter fester Leistung (z. B. günstiges Netzladen) wählt Sunflow die Phasen sofort. Beim PV-Überschuss entscheidet das Mittel der letzten Minuten, und hochgeschaltet wird nur, wenn der Plan auch für die nächste Viertelstunde genug Überschuss erwartet – kurze Sonnenlücken schalten nicht.
- Die Steuerung zeigt die aktuelle Phasenzahl. Beim Zurückgeben bekommt die Wallbox ihren vorherigen Phasenmodus wieder.
- evcc-Ladepunkte schalten im PV-Modus weiterhin selbst um.

## 0.46.3

- Einstellungen → Fahrzeuge zeigte nach dem Öffnen bis zu 30 Sekunden „Lade …“: Die Fahrzeuge werden jetzt sofort geladen, danach alle 30 Sekunden aktualisiert.

## 0.46.2

- Wallboxen mit zugeordneten Fahrzeugen zeigen in den Übersichten das erkannte Fahrzeug und dessen Ladestand aus dem Fahrzeug-Sensor: im Live-Energiefluss am Wallbox-Knoten (z. B. „Fiat 500e 62 %“) und in der Steuerung. Das gilt auch für Wallboxen, die selbst keinen Ladestand kennen (go-e). In der Steuerung ist der Wert jetzt aktuell statt aus dem letzten Plan; ein erkanntes Fahrzeug erscheint dort auch, bevor der Plan es kennt.

## 0.46.1

- Einstellungen → Fahrzeuge: Die Karte zeigt wie bei den Geräten die aktuellen Werte der Fahrzeug-Sensoren – zugeklappt in einer Zeile, aufgeklappt als Kacheln: Ladestand (mit Stand der Messung), Energie im Akku und ob das Auto angesteckt bzw. zuhause ist. Die Werte aktualisieren sich alle 30 Sekunden.

## 0.46.0

- Planung → Vorgaben → „Ladegrenze gilt“: „immer“ (wie bisher) oder „außer vor Schlechtwetter-Tagen“. Sagt die PV-Prognose für morgen bzw. die nächsten Tage (einstellbar 1–5) weniger Ertrag als den erwarteten Tagesverbrauch voraus, setzt Sunflow die Ladegrenze aus und lässt den Speicher mit der PV vorher voll laden. Der Plan nennt den betreffenden Tag. Gezählt werden nur Tage, die die Prognose ganz abdeckt; der heutige Tag zählt nicht.

## 0.45.0

Einstellungen neu geordnet:

- Nach der Ersteinrichtung zeigen die Einstellungen benannte Bereiche statt nummerierter Schritte: Geräte (mit ihren Kenndaten in der Gerätekarte), Fahrzeuge, Laden, Verbraucher, Tarif und weitere. Die Ersteinrichtung führt weiter Schritt für Schritt durch. Hinweise und Empfehlungen verweisen auf die Bereiche.
- Fahrzeuge enthalten nur noch, was das Auto ist (Akku, Sensoren). Unter „Laden“ steht pro Wallbox, welches Fahrzeug mit welcher Karte und welchem Ziel lädt, zusammen mit der Fahrzeugerkennung; beides wird gemeinsam gespeichert.
- Die Konfiguration wird beim ersten Start automatisch auf das neue Format (Version 3) umgestellt; Einstellungen bleiben erhalten.

Eigene Verbraucher:

- Neben Ein/Aus-Schaltern (Shelly, Steckdose) gibt es Verbraucher in Leistungsstufen (z. B. ESPHome-Heizstab mit Auswahl, die Leistung wird aus den Optionsnamen gelesen) und mit Ziel-Stromstärke, jeweils mit oder ohne Leistungs- und Verbrauchsmessung.
- Ein Heizstab im Speicher wird als Wärme nach Temperatur und Volumen geplant wie der evcc-Heizstab. Der Tagesverbrauch wird auch allein aus einem Energiezähler gelernt.

Wechselrichter:

- Neue Profile, aus den Entitäten der Integrationen gebaut und gegen nachgebildete Geräte getestet, noch nicht an echter Hardware:
  - SolaX Gen4/5 (solax_modbus, Remote Control Mode 1)
  - Huawei SUN2000 mit LUNA2000 (huawei_solar, braucht den Installateur-Zugang), Huawei ohne Speicher jetzt mit Abregelung
  - SolarEdge StorEdge (solaredge_modbus)
  - Fronius GEN24 (fronius mit Modbus-Steuerung)
  - GoodWe ET/EH (goodwe)
  - Kostal Plenticore (kostal_plenticore)
  - Victron ESS direkt per Modbus TCP am GX-Gerät
- Speicher ohne Leistungsfenster werden über Aktionen gesteuert (Automatik, Halten, Laden/Entladen erzwingen, Laden/Entladen begrenzen). Geplant wird nur, was das Gerät kann: ohne erzwungenes Laden z. B. kein Laden aus dem Netz. Eine fehlende Aktion ersetzt Sunflow durch die nächstliegende und zeigt das in der Steuerung an. Befehle, die das Gerät nach einiger Zeit vergisst, werden regelmäßig erneuert; im Flash gespeicherte Werte nur bei Änderung.
- PV-Abregelung: Ist eine Anlage zur Steuerung freigegeben und kann sie abregeln, darf der Plan ihre PV drosseln, wenn Einspeisen kostet (negative Vergütung, über der netzdienlichen Grenze). Die Steuerung führt das Limit minütlich anhand der gemessenen Einspeisung nach und hebt es ohne Abregelung, beim Zurückgeben und beim Beenden der App wieder auf. Die Planung zeigt die abgeregelte PV.
- Solarspitzengesetz: Zu negativen Preisen gilt die Einspeisung als unvergütet.
- Geräte ohne Home-Assistant-Integration lassen sich unter „Integrationen“ direkt anbinden (Modbus TCP, vorbereitet auch HTTP/JSON). Sie erscheinen danach wie jedes andere Gerät mit Live-Werten, Kenndaten, Gerätetest und Steuerung.

## 0.44.1

- Planung → PV-Erzeugung: Per Häkchen lässt sich die unkorrigierte Prognose der gewählten Quelle (Solcast, Forecast.Solar oder beide) als dünne Linie einblenden – in der Vergangenheit, wie der Schattenbetrieb sie aufgezeichnet hat, im Planzeitraum und danach. So ist sichtbar, wie weit die gelernte Korrektur und die Kurzfristprognose von der Rohprognose abweichen. Die Auswahl wird im Browser gemerkt; der Legendeneintrag hebt die Linie hervor.

## 0.44.0

Planung → Verlauf und Prognose:

- 24 h, 48 h und 7 Tage wählen die Breite des Zeitfensters (ein Drittel Vergangenheit, zwei Drittel Zukunft; Standard 48 h).
- Mit ‹ und › springt das Fenster um eine halbe Breite in die Vergangenheit (bis 31 Tage) oder Zukunft (bis 7 Tage), „Jetzt“ springt zurück.
- Hinter dem Planende (der Plan reicht so weit wie die Strompreise, höchstens 48 h) zeigt das PV-Diagramm die längere Solcast-Prognose, mit der gelernten Korrektur.

## 0.43.1

- PV-Prognose: Der Sicherheitsabschlag von „Unsichere PV-Prognose“ (Richtung pessimistische Prognose) wirkt nicht mehr dort, wo gerade gemessen wird – in den nächsten Stunden im Maß der Kurzfristprognose – und bei klarem Himmel laut Wetter nur noch zu einem Viertel. Vorher plante Sunflow z. B. bei wolkenlosem Himmel mittags weniger PV, als schon vormittags gemessen wurde.
- Die Kurzfristprognose startet erst mit vier Minutenwerten (nach einem Neustart der App war einer zu zufällig).

## 0.43.0

Planung reagiert schneller auf die tatsächlichen Werte:

- Kurzfristprognose: Weicht die gemessene PV gerade von der Prognose ab (Mittel der letzten Minuten), wird das auf die nächsten Stunden übertragen – jetzt voll, nach einer Stunde zur Hälfte, danach immer weniger. Mehr Sonne als vorhergesagt fließt so sofort in den Plan ein (z. B. Auto oder Heizstab früher), weniger ebenso.
- Neuberechnung bei Abweichung: Liegen PV (mehr als 800 W bzw. 30 %), Verbrauch (mehr als 1,5 kW) oder Ladestand (mehr als 5 % der Kapazität) fünf Minuten lang in dieselbe Richtung neben dem Plan, rechnet Sunflow sofort neu statt bis zur nächsten Viertelstunde zu warten – höchstens alle 5 Minuten. Kurze Wolken lösen nichts aus.
- Gelernt wird weiter aus der unveränderten Prognose; die Kurzfristkorrektur verfälscht das Lernen nicht.

## 0.42.0

- Netz-Zielwert („Einspeise-Puffer“) wird jetzt nach Plan gesetzt: Ein negativer Puffer (z. B. −200 W) gilt nur in Viertelstunden, in denen der Plan ohnehin mehr einspeist (PV-Überschuss). Bei wenig PV, beim Halten, bei Autarkie und ohne aktuellen Plan regelt der Wechselrichter auf 0 W – so geht kein gespeicherter Strom ins Netz, der später teurer zurückgekauft wird. Ein positiver Wert (bewusst leichter Bezug) gilt immer.
- „Sunflow steuert“ zeigt beim Speicher das aktuelle Netz-Ziel.

## 0.41.8

- Kenndaten → Sofar: Der Netz-Zielwert („Passive Desired Grid Power“, bisher „Einspeise-Puffer“ und nur im Expertenmodus) ist jetzt immer sichtbar, mit Erklärung. Vorgabe −200 W.

## 0.41.7

- Fahrzeuge: Jedes Fahrzeug und die Erkennung je Wallbox erscheinen kompakt und klappen sich wie die übrigen Karten auf; aufgeklappt sind die Felder gleich bearbeitbar (Speichern, Abbrechen, Entfernen).

## 0.41.6

- Kenndaten: Die Geräte erscheinen kompakt mit den wichtigsten Werten und lassen sich aufklappen wie unter Geräte. Offen bleiben Geräte mit ungespeicherten Änderungen oder einer fehlenden Pflichtangabe (Speicherkapazität, Volumen des Warmwasserspeichers).

## 0.41.5

- Kenndaten und Geräte: Die Gruppen-Überschriften (Wechselrichter, Speicher, Wallboxen …) sind deutlicher. Kann die Kategorie nicht vom Server geladen werden, ordnet die Oberfläche die Geräte selbst nach ihren Fähigkeiten ein, statt alles unter „Verbraucher“ zu zeigen.

## 0.41.4

- Rückfragen (Steuerung einschalten, Gerät entfernen oder deaktivieren, Wechselrichter zurücksetzen, PV neu lernen, Fahrzeug entfernen) erscheinen als eigener Sunflow-Dialog statt als Browser-Meldung.

## 0.41.3

- Steuerung → „Sunflow steuert“: Der Zustand jedes Geräts steht direkt unter seinem Namen und ist besser lesbar; der Hinweis zu anderen Steuerungen erscheint bei Ladepunkten nur noch, wenn Sunflow sie tatsächlich steuert.

## 0.41.2

- Steuerung: Der Hinweis bei Ladepunkten nennt allgemein „an anderer Stelle gesteuert“ statt evcc.

## 0.41.1

- Steuerung → „Sunflow steuert“: Ist ein Gerät eingeschaltet, der Hauptschalter aber aus, steht das jetzt dabei (vorher nur „nicht gesteuert“). Wer ein Gerät einschaltet, während der Hauptschalter aus ist, schaltet ihn nach Rückfrage gleich mit ein. Eine Minute nach dem Einschalten aktualisiert sich die Anzeige von selbst mit dem, was Sunflow geschrieben hat.

## 0.41.0

- Die Kategorie eines Geräts (Wechselrichter, Speicher, Zähler, Wallbox, Wärme, Verbraucher) wird beim Übernehmen festgehalten und überall verwendet: Geräte und Kenndaten sind danach gegliedert, Steuerung und „Sunflow steuert“ zeigen sie bei jedem Gerät.
- evcc-Ladepunkte: Unter Kenndaten lässt sich die Art festlegen (Wallbox oder Wärme). Ohne Angabe gilt wie bisher die Einheit des Ladestands (°C = Wärme); sie wird jetzt beim Übernehmen gespeichert, so dass ein gerade nicht lesbarer Sensor die Einordnung nicht mehr ändert.
- Deaktivierte Geräte erscheinen in Kenndaten, Gerätetest, Bilanzprüfung und Prognose nicht mehr.

## 0.40.0

- Einstellungen → Geräte → Speicher: Jeder Wechselrichter mit Speicher hat eine eigene Speicher-Karte mit Ladestand, Leistung, Kapazität und seinen Modulen (z. B. 4× BTS mit der jeweiligen Kapazität). Die Module werden automatisch zugeordnet (Untergeräte des Wechselrichters in Home Assistant) oder lassen sich von Hand zuordnen, auch Module, die in Home Assistant an einem anderen Wechselrichter hängen. Die vorgeschlagene Kapazität ergibt sich aus den zugeordneten Modulen.

## 0.39.0

- Einstellungen → Geräte: Geräte lassen sich mit „aktiv“ ausschalten. Ein deaktiviertes Gerät behält alle Einstellungen, wird aber weder geplant, gemessen noch gesteuert – z. B. um zwischen der Wallbox über evcc und direkt am go-e zu wechseln. Stand es unter Sunflow-Steuerung, wird es vorher zurückgegeben.
- Die Geräteseite ist nach Kategorien gegliedert (Wechselrichter, Speicher, Zähler, Wallboxen und Fahrzeuge, Wärme, Verbraucher). Übernommene Geräte erscheinen kompakt mit den wichtigsten Live-Werten und lassen sich bei Bedarf aufklappen; Geräte, die noch etwas brauchen, sind offen.

## 0.38.0

- go-e: Der Ladestrom wird als vorübergehender Strom („amx“) per MQTT gesetzt, wie evcc es macht – er landet nicht im Flash der Wallbox. Das Thema ist „go-eCharger/<Seriennummer>“ (Standard der Integration). Beim Zurückgeben gilt wieder der gespeicherte Strom.
- In Viertelstunden, in denen nur ein Teil der Ladeleistung (aus PV) geplant ist, folgt der Strom jede Minute dem tatsächlichen PV-Überschuss: mehr PV als vorhergesagt geht ins Auto, weniger wird abgezogen, ebenso Netzbezug. Reicht es nicht für den Mindeststrom, wird das Laden gesperrt (mit Hysterese, damit es nicht ständig schaltet).

## 0.37.0

Mehrere Fahrzeuge an einer Wallbox:

- Unter Geräte gibt es den Bereich „Fahrzeuge“: Name, Akku, Ladestand-Sensor (z. B. MQTT des Autos), optional „angesteckt/zuhause“-Sensor, Karte an der Wallbox, Ziel-Ladestand, „fertig bis“, und an welchen Wallboxen es lädt. Eine Karte gehört je Wallbox zu höchstens einem Fahrzeug.
- Erkennung des angesteckten Fahrzeugs, je Wallbox einzeln abschaltbar und in dieser Reihenfolge: gescannte Karte, Auswahl unter Steuerung (gilt bis zum Abstecken), Sensor des Fahrzeugs, einziges zugeordnetes Fahrzeug. Sunflow plant dann mit Ladestand, Akku und Zielen dieses Fahrzeugs.
- Ist eine Karte nötig und das Fahrzeug über Sensor oder Auswahl sicher erkannt, startet Sunflow den Ladevorgang selbst mit der Karte des Fahrzeugs (je Wallbox abschaltbar). „Einziges Fahrzeug“ allein genügt dafür nicht.
- Fremde Karte oder nichts erkannt: Sunflow hält sich raus, die Wallbox regelt selbst.

## 0.36.0

Steuerung von Ladepunkten (abschaltbar, standardmäßig aus):

- Wallbox und Heizstab lassen sich wahlweise über evcc oder direkt steuern. Neues Geräteprofil für den go-e Charger über die Integration „go-eCharger (MQTT)“.
- Den Ladestand des Fahrzeugs wählt man beim go-e frei aus (z. B. ein MQTT-Sensor des Autos), unter Geräte direkt bei der Wallbox.
- Unter „Steuerung → Sunflow steuert“ erscheinen auch die Ladepunkte mit eigenem Schalter. In den geplanten Viertelstunden wird geladen, sonst gesperrt; ohne aktuellen Plan oder beim Beenden der App regelt das Gerät wieder selbst.
- go-e: Ladestrom aus der geplanten Leistung (Phasen, 6–16 A einstellbar). Der Strom wird im Flash der Wallbox gespeichert und deshalb erst ab 2 A Unterschied geändert, höchstens 20-mal am Tag.
- evcc: „Schnell“ bei voller geplanter Leistung, „PV“ bei weniger (evcc folgt dem Überschuss), „Aus“ sonst; beim Zurückgeben gilt wieder der vorherige Modus.

## 0.35.0

Steuerung des Hausspeichers (abschaltbar, standardmäßig aus):

- Unter „Steuerung“ gibt es „Sunflow steuert“ mit Hauptschalter und einem Schalter je Speicher. Erst wenn beide an sind und der Gerätetest bestanden ist, setzt Sunflow den Plan am Wechselrichter um; das Einschalten muss bestätigt werden.
- Jede Minute wird die Aktion der laufenden Viertelstunde übertragen (beim Sofar das Fenster im Passiv-Modus). Geschrieben wird nur, wenn der Wechselrichter andere Werte zeigt – nach einem Neustart des Wechselrichters stehen sie so spätestens nach einer Minute wieder.
- Beim ersten Einschalten wird der Betriebsmodus einmal umgestellt (beim Sofar „Passive Mode“, EEPROM-Schutz bleibt aktiv). Ausschalten stellt Eigenverbrauch und den vorherigen Modus wieder her; der vorherige Modus wird in einer Datei gemerkt und übersteht einen Neustart der App.
- Absicherung: Ohne aktuellen Plan (älter als 30 Minuten) oder beim Beenden der App wird auf Eigenverbrauch gestellt. Steuert evcc gerade selbst den Hausspeicher (Halten/Laden), pausiert Sunflow.
- Die Planung unterscheidet jetzt, ob eine Abweichung vom Plan von einer anderen Steuerung kommt oder trotz Sunflow-Steuerung auftritt.

## 0.34.0

- PV-Lernen: Unter Analyse → Lernen gibt es je Dachfläche „Neu lernen ab heute“. Ältere Messwerte dieser Fläche (z. B. mit Laub bedeckt, vor einem Baumschnitt oder Modultausch) zählen dann nicht mehr; bis genug neue Tage da sind, gilt für sie die Korrektur der ganzen Anlage.
- PV-Lernen: Neuere Tage zählen mehr (Halbwertszeit 30 Tage). Die Korrektur folgt dadurch Verschmutzung, Laub und dem Lauf der Jahreszeit, statt alle 120 Tage gleich zu gewichten.

## 0.33.5

- PV-Lernen: Die Korrektur der Prognose kann jetzt bis auf 10 % statt nur 30 % sinken. Eine im Winter stark verschattete Fläche (z. B. der Carport mit etwa 20 % der Solcast-Prognose) wurde sonst dauerhaft zu hoch eingeplant.

## 0.33.4

- Planung: Bei gewählter Skalierung steigt eine Linie bis zum oberen Rand, wenn der Wert darüber liegt, und wird dort abgeschnitten; oberhalb wird nichts gezeichnet.

## 0.33.3

- Planung: Bei gewählter Skalierung werden Werte über dem gewählten Maximum nicht gezeichnet; die Linie setzt dort aus. Beim Darüberfahren erscheint weiterhin der tatsächliche Wert.

## 0.33.2

- Planung: Bei gewählter Skalierung laufen Spitzen darüber als waagerechte Linie am oberen Rand entlang, statt zu verschwinden. Ein erneuter Klick auf eine Zahl der Achse stellt die ganze Höhe wieder her.

## 0.33.1

Empfehlung „Wirkungsgrad Speicher“ springt nicht mehr:

- Die Tagesbilanzen für die Aufteilung in Umwandlungsverlust und Eigenverbrauch beginnen immer um Mitternacht (UTC). Vorher verschoben sich alle Tagesfenster mit jeder Stunde des gleitenden 90-Tage-Zeitraums, und der Wert änderte sich stündlich deutlich.
- Einzelne Ausreißertage (z. B. ein Sprung im Ladestand durch Kalibrierung) werden erkannt und fließen nicht ein.
- Empfohlen wird nur noch der Wert ohne Eigenverbrauch. Vorher wechselte die Empfehlung zum Gesamtwert mit Eigenverbrauch, wenn die Aufteilung gerade nicht möglich war – mehrere Prozentpunkte Unterschied.
- Der Vorschlag ist auf halbe Prozent gerundet.

## 0.33.0

- Planung: In „PV-Erzeugung und Hausverbrauch“ und „Netzbezug und Einspeisung“ skaliert ein Klick auf eine Zahl der senkrechten Achse das Diagramm bis zu diesem Wert; Leistungsspitzen darüber werden abgeschnitten, damit der Rest lesbar bleibt. „↺ ganze Höhe“ oben rechts stellt die automatische Skalierung wieder her.

## 0.32.11

- Der Schutz der Home-Assistant-Datenbank löst seltener aus: Ein einzelner „unknown_error“ sperrt nicht mehr alle Abfragen, sondern Sunflow fragt zuerst den Recorder, ob er wirklich hinterherhängt. Nur dann – oder wenn eine Abfrage 60 s ohne Antwort bleibt – wird pausiert, jetzt für 2 statt 5 Minuten.
- Die Meldung „Abfragen pausiert“ nennt die verbleibende Zeit und den Auslöser.

## 0.32.10

- Planung: Antwortet die Datenbank von Home Assistant nicht, wird der Plan trotzdem angezeigt. Vorher meldete die Seite „Plan konnte nicht berechnet werden“, obwohl nur der gemessene Verlauf für die Diagramme fehlte. Jetzt erscheint ein Hinweis beim Verlauf, der zuletzt geladene bleibt stehen.

## 0.32.9

- Live: Die Tageskennzahlen verschwinden nicht mehr, wenn die Datenbank von Home Assistant nicht antwortet. Die zuletzt geladenen Werte bleiben stehen, mit dem Hinweis „nicht aktuell“; ohne frühere Werte erscheint der Grund.

## 0.32.8

- Live: „Aktuelle Energieflüsse“ und „Stand …“ linksbündig.

## 0.32.7

- Live: „Aktuelle Energieflüsse“ und „Stand …“ rechtsbündig, ohne Einzug vor „Stand“.

## 0.32.6

- Live: „Stand …“ ohne vorangestellten Punkt und etwas heller.

## 0.32.5

- Live: „Aktuelle Energieflüsse · Stand …“ bricht neben dem Wetter höchstens in zwei Zeilen um statt Wort für Wort.

## 0.32.4

- Live: Die Wetteranzeige ist kompakter und bleibt auf breiten Bildschirmen rechts neben dem Titel; die Vorhersage wird dafür schmaler und lässt sich weiterhin wischen oder per Pfeil blättern.

## 0.32.3

- Live: Pfeile links und rechts an der Wettervorhersage blättern weiter; sie erscheinen nur, wenn in die Richtung noch Stunden oder Tage verborgen sind.

## 0.32.2

- Live: Die Wettervorhersage scrollt ohne sichtbaren Scrollbalken.

## 0.32.1

- Live: Durch die Wettervorhersage lässt sich wischen (am PC mit gedrückter Maustaste ziehen): bis zu 48 Stunden bzw. 16 Tage, so weit die Wetter-Entität sie liefert.

## 0.32.0

- Live: Die Wetteranzeige lässt sich zwischen Stunden und Tagen umschalten. Die Tagesansicht zeigt bis zu 7 Tage mit Höchst- und Tiefsttemperatur (Regenmenge beim Darüberfahren). Die Auswahl wird im Browser gemerkt; liefert die Wetter-Entität keine Tagesvorhersage, bleibt es bei den Stunden.

## 0.31.2

- Die Änderungen aus 0.31.0 und 0.31.1 (Schonung der Home-Assistant-Datenbank, kein Protokoll pro Anfrage) waren mit 0.30.7 versehentlich zurückgenommen worden und sind wieder enthalten.
- Einstellungen: Das Prozentfeld der Notstrom-Reserve war auf Häkchengröße geschrumpft und ließ sich nicht bedienen.
- Einstellungen: Die Notstrom-Reserve steht jetzt nach „Spätestens nach … aus dem Netz“.

## 0.31.1

- Keine Protokollzeile mehr pro Anfrage der Oberfläche (die Live-Ansicht fragt alle 5 Sekunden ab); das Protokoll der App bleibt klein und zeigt nur noch Hinweise und Fehler.

## 0.31.0

Schonung der Home-Assistant-Datenbank:

- Vor Abfragen von Statistik und Verlauf prüft Sunflow, ob die Datenbank von Home Assistant hinterherkommt (Warteschlange, Recorder läuft). Ist sie ausgelastet oder antwortet sie nicht (Zeitüberschreitung, „unknown_error“), pausiert Sunflow alle Datenbankabfragen für 5 Minuten, statt weitere hinterherzuschicken.
- Verläufe für die Planung (Hausverbrauch, Verbraucher, letzte Vollladung) werden höchstens einmal pro Stunde abgefragt, gelernte Gewohnheiten (Abfahrtszeit, Verbrauch eigener Geräte) alle 6 Stunden. Bei einem Fehler rechnet Sunflow mit den zuletzt bekannten Werten weiter.
- Eine fehlgeschlagene Neuplanung wird mit wachsendem Abstand wiederholt: 5, 10, 20, höchstens 30 Minuten.

## 0.30.6

- Schattenbetrieb: Schlägt die Neuplanung fehl, wird trotzdem weiter gemessen. Vorher fehlten dann alle Messwerte, bis wieder ein Plan gelang.
- Eine fehlgeschlagene Neuplanung wird nach 5 Minuten wiederholt statt jede Minute; Home Assistant wird bei einem Problem nicht mehr minütlich mit allen Abfragen belastet.
- Planung: Ist die Neuberechnung fehlgeschlagen, sagt eine Warnung, von wann der angezeigte Plan stammt und warum es keinen neueren gibt.

## 0.30.5

- Planung: Schlägt in Home Assistant eine einzelne Abfrage fehl (z. B. die PV-Prognose einer Fläche, der Verlauf des Hausverbrauchs oder eines Verbrauchers, die Statistik zur letzten Vollladung), wird der Plan trotzdem berechnet. Eine Warnung nennt, welche Quelle fehlte und mit welcher Fehlermeldung. Vorher brach der Plan mit „unknown_error: Unknown error“ ohne Hinweis auf die Ursache ab.

## 0.30.4

- Planung: Der eingeblendete Gesamtverbrauch lässt sich über seinen Legendeneintrag hervorheben wie die anderen Linien; ein- und ausgeblendet wird nur über das Häkchen.

## 0.30.3

- Planung: Im Diagramm „PV-Erzeugung und Hausverbrauch“ lässt sich zusätzlich der Gesamtverbrauch einblenden (Hausverbrauch mit steuerbaren Verbrauchern, gemessen und geplant). Die Auswahl wird im Browser gemerkt.

## 0.30.2

- Planung: Die gemessene Linie „Hausverbrauch“ enthält die steuerbaren Verbraucher (Wallbox, Heizstab, E-Bike) nicht mehr doppelt – sie haben eigene Linien, und die Prognose rechnet ebenfalls ohne sie.
- Analyse → Schattenbetrieb: Die Lastprognose wird mit dem gemessenen Verbrauch ohne steuerbare Verbraucher verglichen; vorher ließ ein Ladevorgang die Prognose zu niedrig aussehen.

## 0.30.1

- Analyse → Wirkungsgrade: Tage mit wenig Energie (im Herbst und Winter häufig) bleiben nicht mehr leer, sondern werden mit den folgenden Tagen zu einem Wert zusammengefasst. Die Linien reichen dadurch wieder bis an die letzten Tage.
- Diagramme: Einzelne Werte ohne Nachbarn werden als Punkt gezeichnet statt unsichtbar zu bleiben.

## 0.30.0

- Notstrom-Reserve gilt jetzt in jeder Strategie (Ausgewogen, PV aufnehmen, Autarkie): eigener Schalter mit Prozentwert unter Einstellungen → Planung. Im Alltag wird der Speicher nie unter die Reserve geplant; sie bleibt dem Notstrom bei Stromausfall vorbehalten.
- Die Strategie „Notstrom sicherstellen“ entfällt. Bestehende Einstellungen werden automatisch umgestellt (Strategie „Ausgewogen“, Reserve eingeschaltet mit dem bisherigen Wert); das Original bleibt als `config.v1.json` erhalten.

## 0.29.1

- Einstellungen: „Netzdienlich“ erklärt genauer, wie die Grenzen wirken (weiches Ziel, keine Abregelung, kein Ersatz für die Begrenzung im Wechselrichter).

## 0.29.0

- Datenmigration zwischen Versionen: Die Konfiguration wird bei einem Update schrittweise auf den neuen Stand gebracht; das Original bleibt als `config.v<n>.json` erhalten.
- Nach einem Downgrade startet Sunflow auch mit einer Konfiguration der neueren Version: Werte, die die ältere Version nicht kennt, nehmen den Standardwert an (Hinweis im Log).
- Die Schattendaten-Datenbank hat eine Schema-Version und wird ebenfalls schrittweise aktualisiert. Exporte älterer und neuerer Versionen lassen sich importieren.

## 0.28.2

- Analyse: Das Diagramm „Kosten pro Tag“ hat eine Legende.

## 0.28.1

- Planung: Jeder steuerbare Verbraucher hat im Diagramm „PV-Erzeugung und Hausverbrauch“ eine eigene Farbe (gemessen und geplant), passend zur Karte unter „Steuerbare Verbraucher“.
- Ein Klick auf einen Legendeneintrag hebt dessen Linien hervor und blendet die anderen ab; ein zweiter Klick zeigt wieder alle.

## 0.28.0

- PV-Prognose lernt je Dachfläche: Unter Einstellungen → Tarif & Prognose lässt sich jeder Prognose-Fläche zuordnen, von welchen PV-Strings sie gemessen wird. Sunflow lernt dann die Abweichung jeder Fläche einzeln (z. B. Verschattung am Vormittag) und korrigiert die Planung flächengenau. Anzeige unter Analyse → Lernen.

## 0.27.1

- Energy values entered in kWh keep three decimals: small daily needs such as 0,04 kWh
  were shown as 0 and could be overwritten with 0 when saving again

## 0.27.0

- Analyse → "Kosten pro Tag" (30/90 days): net electricity cost per day (import minus
  feed-in) next to what it would have cost without PV and battery, from the energy
  counters and the price history of the tariff entity; totals for net cost, savings
  and feed-in revenue
- Planung → "Kostenverlauf": accumulated electricity cost over the plan with Sunflow
  against plain self-consumption

## 0.26.0

- Grid friendly option (Standards), combinable with every strategy: export and import
  above set powers cost 20 ct/kWh extra in the plan. The battery then charges in the
  midday PV peak instead of filling up in the morning, and large consumers run one
  after another instead of together, as long as that costs little

## 0.25.0

- New battery strategy "Autarkie": as little grid import as possible instead of the
  lowest cost. Every imported kWh counts far above price differences, no grid
  charging, the battery covers demand right away, loads go to the PV surplus.
  Selectable in Standards and Steuerung

## 0.24.0

- Own consumers with a power sensor learn their use from the last 10 days: daily
  energy (mean) and running power (90th percentile while on). Without a set daily
  energy the plan uses the learned one; when the settings differ by more than 30 %, a
  recommendation offers the measured values. The consumer list shows them

## 0.23.1

- "Hausverbrauch pro Tag" is a start value: it scales the load forecast only while less
  than 7 days of consumption history exist; afterwards the measured hourly means count
  (and from 14 days the learned model). Standards shows a suggestion from the history
  (base load without large loads) to take over. The recommendation to change the daily
  consumption is dropped

## 0.23.0

- Learned departure of the car: from the last 14 days of the loadpoint's "connected"
  history, the typical unplug time per workday/weekend (median of stays of at least
  2 h, from 3 sessions on) becomes the deadline when the car is plugged in without an
  evcc plan or a "ready by" time. Planung marks it as "übliche Abfahrt, gelernt"

## 0.22.0

- PV forecast uncertainty: the plan can lean towards the pessimistic forecast (Solcast
  p10). Standards → "Unsichere PV-Prognose": expected value, balanced (default, 30 %
  of the way to p10) or cautious (70 %). Forecast.Solar planes take the relative
  range of Solcast in the same interval instead of counting as 0 in p10. The learned
  PV correction applies to both values

## 0.21.0

- Learned load forecast: shadow mode now stores the forecast outside temperature per
  slot. From 14 days of such data a regression model learns the base load per hour,
  the weekend difference and the heating (and cooling) share of the temperature;
  recent days weigh more. The plan uses it once it beats the hourly average on held
  out days. Analyse → "Lernen" shows its state and accuracy

## 0.20.1

- Shadow mode records the power of the controllable consumers; the load recommendation
  compares the forecast with the measured base load without them (a heating rod below
  the large-load threshold no longer counts as household consumption). It appears once
  three days of such data exist

## 0.20.0

- Recommendations (Analyse, count as badge on the menu): Sunflow checks settings, plan,
  shadow mode and energy counters and suggests changes, where possible with one click:
  battery efficiency from the counters, missing daily energy or heating price, priority
  limits that keep PV from hot water, plan more expensive than self-consumption, base
  load forecast off by more than 10 % (large loads left out), implausible hot water
  demand, PV learning off or no weather entity with cloud coverage. Dismissed
  recommendations return when their numbers change

## 0.19.5

- Entity assignment: German names for all roles (PV strings, energy counters, plan
  values); values rounding to zero show as "0 W" instead of "−0 W"

## 0.19.4

- Sofar battery and PV power in 10 W steps: the live value is the sum of the per input
  values (0.01 kW) instead of the totals (0.1 kW); statistics keep using the totals
- Units as before: W below 1 kW, kW above with two decimals (never finer than the
  source entity resolves)

## 0.19.3

- Powers in W are always shown without decimals (e.g. Tibber Pulse "75 W" instead
  of "75,00 W"); kW keeps the entity's precision

## 0.19.2

- Live: weather on the right in the title line (wraps below on narrow screens)

## 0.19.1

- Live and Steuerung show powers like their source entity in Home Assistant: in the
  entity's unit (W or kW) with its display precision (the user's setting, else the
  integration's). Values coming from a coarse entity (e.g. Sofar battery power total
  in 0.1 kW steps) therefore look exactly like in the integration

## 0.19.0

- Live: weather strip below the title with the current condition, temperature and
  cloud coverage and the next 8 hours (symbol, temperature, cloud coverage;
  precipitation as tooltip), from the weather entity chosen in Standards. The forecast
  is cached for 10 minutes

## 0.18.1

- Weather choice: shows the provider ("Home (Open-Meteo)") and checks the cloud
  coverage in the hourly forecast that Sunflow uses. Open-Meteo was wrongly marked
  "ohne Bewölkungsangabe" because its current state has no cloud coverage

## 0.18.0

- PV forecast learns from this site: shadow mode now also stores the uncorrected
  forecast and the forecast cloud coverage of a weather entity (e.g. met.no). From
  forecast vs. measurement, correction factors are learned per hour and cloud class
  (clear, mixed, overcast), cautiously with little data, and applied to the plan
- Standards: switch "PV-Prognose an die Anlage anpassen" and choice of the weather
  entity; Analyse: learned factors and mean deviation before/after; Planung: hint
  how much the forecast was adapted

## 0.17.2

- Fix "401: Unauthorized" after a while inside Home Assistant: the Supervisor expires
  the Ingress session when HA's panel is in the background. Sunflow now renews it
  through HA's connection in the surrounding page and repeats the request, and renews
  it right away when the tab comes back after more than 5 minutes. If renewing is not
  possible, a clear message asks to reload

## 0.17.1

- Battery care: "Spätestens nach … Tagen aus dem Netz". When the battery was not full
  for that long (e.g. in winter), the full charge is planned from the grid by the end of
  the cheapest price window of the next 24 h, also when grid charging is otherwise off;
  PV available before is still used first

## 0.17.0

- Battery care (Standards): everyday charge limit (e.g. 90 %) and a full charge every
  N days for balancing and calibration. The last full charge is read from the SoC
  statistics; when due, the limit is lifted and the full charge is aimed at the end of
  the PV surplus of that day (soft target, no forced grid charging). At the limit the
  plan limits charging instead of self-consumption. The limit appears in the SoC chart
- Weekdays in plan hints in German ("Mo 16:30" instead of "Mon 16:30")

## 0.16.0

- Standards: battery wear either directly in ct/kWh or calculated from purchase price,
  rated cycles, capacity, depth of discharge and remaining capacity at end of life
  (price / (cycles x mean capacity x depth of discharge)); the inputs are kept

## 0.15.3

- Planung: the measured lines (SoC, PV, consumption, grid import and export) reach up
  to "now": the latest live reading closes the gap left by Home Assistant's statistics,
  which lag up to a quarter of an hour. The view refreshes every 2 minutes

## 0.15.2

- Planung: below "Geplante Steuerung jetzt" the tile shows what the battery really does
  ("lädt 2,9 kW aus dem Netz"); when that differs from the plan, a hint says that
  another control is active (Sunflow only plans so far)
- Live: no "0 W + 0 W" in the PV node when the string row is shown

## 0.15.1

- Planning no longer stops with "Ladestand nicht lesbar" when the SoC sensor is
  briefly "unknown" right after an app start: the last valid value from the Home
  Assistant history (up to 6 h old) is used; a hint appears only when it is older
  than 30 minutes
- Live: details inside the circles ("kein Auto", "ausgeglichen", sums) shrink to fit
  instead of overlapping the circle

## 0.15.0

- Live: PV and battery stay in the diagram at 0 W (inverters reporting "unavailable"
  at night count as 0 W)
- Live: PV per string as a row of small nodes flowing into the PV total (Sofar: power
  per MPPT; Huawei: voltage x current per string; DC values)

## 0.14.2

- Own consumers can be edited after adding them ("Bearbeiten": name, switch, power
  sensor, power, daily energy) and removed directly in the list; planning settings
  stay unchanged. Adding or editing them replans right away

## 0.14.1

- Short "unknown"/"unavailable" phases of sensors (e.g. single failed Modbus reads of
  the Sofar SoC, every ~20 minutes) are bridged with the last valid value for up to
  15 minutes, so the plan no longer fails with "Ladestand nicht lesbar"
- Live: the battery stays in the diagram when only its SoC is missing; consumers
  always fit into the diagram (it grows without a battery row); today's figures sit
  at the bottom of the screen
- PC: main menu centred

## 0.14.0

- Analyse: new chart "Wirkungsgrade" (30 days, 90 days, 1 year) with one value per
  day for every battery (round trip incl. standby, corrected by the SoC change) and
  every inverter with AC and DC counters (e.g. Huawei); energy-weighted average in the
  legend. Days with little energy or gaps in the statistics stay empty
- Charts support an axis not starting at zero and label long ranges with dates

## 0.13.0

- New parameter "Wirkungsgrad Wechselrichter" (per direction, default 96,5 %). Grid
  charging and discharging to the house pass the inverter's AC/DC conversion, PV
  charging on the DC side of a hybrid inverter does not, so the plan now tells PV
  charging and grid charging apart
- "Wirkungsgrad Speicher" now means the battery at its terminals (cells and DC/DC),
  exactly what the battery energy counters measure; the suggestion from the counters
  can be taken over as is. Check the value after the update: a value entered as
  overall round trip before now counts the inverter twice

## 0.12.1

- Fix: the "Expertenmodus" switch text was cut off when the step list needed much
  room; the step column has a fixed width and its styles no longer leak into the
  main menu

## 0.12.0

- Main menu with icons: on the PC at the top with icon and text, stays in view while
  scrolling; on phones a fixed icon bar at the bottom (names as tooltip and for
  screen readers)

## 0.11.4

- Expertenmodus only for technical details: battery efficiency, vehicle charging
  efficiency and daily hot water demand are always visible in Kenndaten. Manual entity
  assignment ("Entitäten zuordnen"), role table, sub-devices, the grid offset and the
  device test's service calls stay in expert mode; the assignment is offered anyway
  when a required value was not found

## 0.11.3

- "Expertenmodus" switch in its own row below the setup steps, always visible on
  phones (was at the end of the scrolling step row)

## 0.11.2

- Charts: value labels sit on their grid lines inside the plot, so there is no empty
  margin on the left; all charts keep a common time axis
- Phone: outer margins halved (8 px)

## 0.11.1

- Inside Home Assistant (Ingress panel) the own logo and name are hidden: HA's toolbar
  already shows them. A lost connection is then shown as a hint below the tabs
- Phone: smaller tabs so all five fit better

## 0.11.0

- Fix: the Forecast.Solar forecast was one hour late. Its watt_hours_period is the
  energy of the interval ending at the timestamp; Home Assistant's hourly aggregation
  files it under the following hour. Sunflow now reads the raw series and spreads each
  interval onto its 30 minute grid (independent of daylight saving time)
- Battery efficiency: with at least 7 days of energy counters, the losses are split
  into conversion (per kWh, used for planning) and the battery's constant standby
  draw (BMS, DC/DC converters), shown in W
- Phone layout: no frame around the content, compact header and step row, charts sized
  to the screen with readable labels, larger text in the Live diagram
- "Expertenmodus" moved from the header to the end of the setup steps and is
  remembered in the browser

## 0.10.2

- "Selbstverbrauch wiederherstellen": the device test stores a marker in /data from
  its first write until the restore succeeded. If the app crashed, the connection to
  Home Assistant was lost or the restore failed, every view shows a hint with a button
  that sets self-consumption and the previous operating mode again (after
  confirmation; nothing is written automatically)

## 0.10.1

- Kenndaten: devices can be removed ("Entfernen", with confirmation); overrides,
  priority entry, limits and measurement choice referring to them are cleaned up
- Wording: "Steuerbare Verbraucher" instead of "Ladepunkte" in Planung; the finished
  setup points to Live, Steuerung and Planung; German decimals for plane capacity and
  minimum SoC

## 0.10.0

Robustness and safety
- Commands to Home Assistant time out after 60 s; a malformed message no longer stops
  the connection reader; a dead connection is detected and re-established; caches are
  refreshed after a reconnect. Before, one unanswered command could block the whole UI
- The background runner never stops on unexpected errors, retries a failed replan on
  the next minute and replans after every settings change
- Runner, samples and /plan use the shared snapshot cache; without a plan yet, all
  tabs wait for one shared computation instead of each computing one
- As a Home Assistant App the API only answers the Ingress proxy (health excepted)
- The action and setup endpoints only show service calls; real writes remain
  exclusively in the confirmed device test
- config.json is written with fsync and keeps config.json.bak; fields of newer versions
  survive; a broken file gives a clear message; NaN/Infinity are rejected
- Shadow database access is serialized; unreadable imports give a clear error

Planning
- New actions "Entladen begrenzt" and "Laden begrenzt": partial discharges were
  shown as "Speicher halten", which would have left the planned discharge unused
- Calmer export: no feed-in before the battery is full when that costs nothing
- Priority limits no longer block the battery for the whole horizon when a car cannot
  reach its level (e.g. unplugged before); planning with limits takes ~1 s instead of
  up to 11 s
- Fair comparison "ohne Sunflow": optional loads (Nur PV, or with an alternative heat
  source) only use PV surplus there; costs include energy covered by the alternative
- Warning when the hot water tank has no cost of its usual heating
- Without grid charging / battery export, limits apply to the surplus over the house load
- Load forecast scales each calendar day to the daily consumption

## 0.9.2

- Priority limits can refer to the hot water tank (in °C), e.g. wallbox only from
  55 °C hot water, home battery only from 60 °C hot water and 80 % car
- Setup opens even when Home Assistant is unreachable, with "Erneut versuchen"
- Fixed: a failed fixed-price save lost the typed price and "Weiter" moved on;
  renaming a forecast plane could be overwritten by a quick assignment; typed numbers
  in Standards were reverted when changing the strategy; the device step could fail
  to render after changing a role; older previews could overwrite newer ones
- Analyse: period switch keeps the selected period, errors are shown, import is a
  keyboard reachable button with progress
- Steuerung: cards fit phone width, unknown power shows "–", errors are kept
- Dark mode: text on filled buttons and step dots has sufficient contrast
- Wizard timers pause in hidden tabs like the views

## 0.9.1

- New icon: the sun with three energy flows to storage, house and car. Used for the
  app, the integration (local brand folder, no brands repository entry needed) and
  the header of the UI

## 0.9.0

- New profile: Tibber Pulse via the tibber_local integration (grid power 16.7.0,
  meter readings 1.8.0 / 2.8.0)
- Messquellen (setup step "Bilanzprüfung"): choose which device measures the grid and
  the house consumption. "Automatisch" prefers a dedicated meter over the inverter.
  Applies to Live, history, energy balance and shadow mode. Before, grid counters of
  several devices would have been added up in the energy balance

## 0.8.0

- The home battery can have priority limits too: ranked below a vehicle, it only
  charges from PV once the car reached the set level (grid charging stays possible)
- Settings: "Weiter", "Zurück", the step list and leaving the tab save unsaved
  edits of the current step (Geräte, Kenndaten, fixed price, Standards). Invalid
  values keep you on the step with an error message

## 0.7.7

- Much less load on Home Assistant: registries (devices, entities, integrations) are
  cached for 2 minutes and all states for 4 seconds, shared by all requests. Before,
  every poll of every open tab fetched several MB from Home Assistant (every 5 s in Live)
- Views stop polling while the browser tab is hidden and never overlap requests;
  requests time out after 60 s instead of hanging

## 0.7.6

- Priority limits pointing to a lower entry are no longer deleted when reordering:
  they are hidden, not used, and apply again once the entry moves up

## 0.7.5

- Priority limits only refer to higher entries: the top entry has none, the second
  can wait for the first, and so on. Reordering drops limits that would point to a
  lower entry

## 0.7.4

- Steuerung → Priorität: buttons in the limits form ("Übernehmen", "Abbrechen") were
  cut off to the width of the arrow buttons

## 0.7.3

- Planung: the price chart uses the same time axis as the charts above (history
  plus plan) and marks "now"; all charts share the same left margin so the time
  axes line up

## 0.7.2

- Fix: planning failed with an internal error as soon as a priority limit on the
  home battery was set (since 0.6.0)
- Server errors show the HTTP status instead of a JSON parse error

## 0.7.1

- Battery efficiency suggestion counts as reliable only from 10 full cycles (was 2);
  the counter based estimate looks back 90 days instead of 30

## 0.7.0

- Energy counters (kWh) are used where available: Sofar PV, consumption, import,
  export, battery charge/discharge; Huawei AC yield and DC input. Grid counters of
  the HA energy dashboard (utility meter) take precedence over inverter counters
- Live "Heute" and the new Analyse section "Energiebilanz" (today, 7 days, 30 days)
  come from the counters: autarky, self-consumption, battery in/out, inverter
  efficiency (AC/DC). Integrated power means remain the fallback
- Battery efficiency suggestion uses the charge/discharge counters of the last 30 days

## 0.6.0

- Priority limits: a consumer in the priority list can wait until the home battery
  and/or a vehicle reached a level (e.g. hot water only from 80 % home battery and
  90 % car). Until then it gets no PV or battery energy and only runs on grid power
  if its target requires it. A vehicle only holds others back while it is plugged in
  and charging; a limit above its target counts as met at the target. "Sofort"
  ignores the limits

## 0.5.4

- Steuerung: consumers offer Kostenoptimal, Nur PV, Sofort and Pause; the default from
  the settings is marked "Standard". Before, a device set to "Nur PV" by default could
  not be switched to cost optimal

## 0.5.3

- Hot water and daily consumers are planned for every day of the horizon: after the
  first need, each further 24 h window gets its own daily need. Before, a tank heated
  on the first day got no PV surplus on the second day although energy was exported
- New advanced heater parameter "Energiebedarf pro Tag" (default: tank cools by 10 K
  per day, about 3.5 kWh for 300 l)

## 0.5.2

- Live view fits the window without scrolling: the flow diagram scales to the
  available height, title and today's tiles are more compact
- More compact layout everywhere: smaller header, spacing and headings, flatter charts

## 0.5.1

- Ladestand chart shows the limits: full capacity, discharge limit (min SoC)
  and the backup reserve while the backup strategy is active

## 0.5.0

- New tab layout: Live | Steuerung | Planung | Analyse | Einstellungen
- Steuerung: switch the battery strategy and each consumer (Standard, Nur PV,
  Sofort, Pause) or its target with one click, for today, 4 hours or until
  further notice; the plan is recomputed right away
- Priorities: order consumers and the home battery; consumers below the battery
  only get surplus the battery cannot take
- Defaults for strategy, wear, grid charging, backup reserve and consumption moved
  to the new setup step "Standards"
- Analyse holds the shadow mode comparison and data export/import
- Planung shows the last computed plan instantly instead of recomputing on open

## 0.4.3

- evcc loadpoints are recognized when Home Assistant runs in German: the evcc
  integration names them "Ladepunkt …" instead of "Loadpoint …"

## 0.4.2

- Live view adapts to the configuration: components that are not configured are
  hidden with their lines (no PV, no battery, no grid measurement)
- Several batteries are shown as one node (summed power, capacity-weighted SoC)
  with the single values below
- Grid and house consumption come from any device that measures them

## 0.4.1

- Plans fill the battery first and export afterwards (export early only paid off if
  the PV forecast held; a small risk premium now prefers late export)
- Export is limited to the current PV: a fixed feed-in tariff does not pay for
  stored grid energy. This also removes a slow solver case with cheap night prices
- Solver stops at 0.1 % from the optimum and keeps the best plan on its time limit

## 0.4.0

- New "Live" tab: animated power flows between PV, grid, battery (with SoC ring),
  house and consumers (wallbox, hot water, own consumers), refreshed every 5 s
- Today: PV, consumption, grid import, export, autarky and self-consumption

## 0.3.6

- Battery efficiency is now the round trip (charge + discharge), as usually stated;
  the planner splits it evenly. Stored values are read as round trip (default 90 %)
- The history estimate shows and applies the round-trip value

## 0.3.5

- Shadow mode classifies what the battery did from the grid meter and battery power;
  coarse DC PV readings caused false "Entladen ins Netz" entries (also for old data)
- The data export contains the current plan (plan.json) for analysis

## 0.3.4

- Clearer wording for whether the home battery may discharge into a consumer

## 0.3.3

- Chart axes: round steps (1, 2 or 5 x 10^n, up to six intervals), no decimals for
  whole numbers and values from 10 on

## 0.3.2

- Searchable entity choice (type to filter by name or entity id, keyboard support)
  for own consumers and for adjusting role mappings

## 0.3.1

- Dropdowns no longer close right after opening (selects were wrapped in labels)

## 0.3.0

- Planning strategy per loadpoint and consumer: cost-optimal, PV surplus only or
  as fast as possible; own target, daily ready-by time, home battery allowed or not
- Alternative heat source (district heating, gas) for hot water: electric heating
  only when cheaper than the alternative
- Own consumers (Shelly, ESPHome, any switch) with daily energy need, planned like
  loadpoints; their measured power is separated from the base load

## 0.2.6

- Calmer plans: when several schedules cost the same (e.g. full battery, PV surplus
  split between export and the heater), the smooth one is chosen instead of a zigzag

## 0.2.5

- Shadow mode: deviation is shown as actual relative to the forecast
  (e.g. "−40 % ggü. Prognose" when less was produced than forecast)

## 0.2.4

- Chart y-axis labels are no longer cut off on the left

## 0.2.3

- PV forecast chart in the setup wizard: one color per forecast plane (stacked),
  legend with provider, plane, plant and energy

## 0.2.2

- Forecast.Solar planes without a specific device name get numbered names
- Each forecast plane shows today's forecast to tell planes apart
- Forecast planes can be renamed in the setup wizard

## 0.2.1

- Fix "Connection lost" on larger installations: websocket messages above 4 MB
  (states, registries) are now accepted
- Log why the connection to Home Assistant closes

## 0.2.0

- Installable as Home Assistant App (code is fetched from GitHub at build time)
- Setup wizard, overview with forecasts, planning and shadow mode
- Data export for analysis on another machine

## 0.1.0

- Initial project structure
