# Settings

[Deutsch](../einstellungen.md) · **English**

The settings are split into areas; on first start Sunflow walks through them in order (see
[Installation and setup](installation.md)). Unsaved changes in one area are kept when you switch
to another.

**Search and jump** (magnifier in the menu bar, **Ctrl+K**; on a phone the button above the list)
finds a setting by its name, by other words for it ("battery", "backup", "Tibber", "export
limit"), despite typos, and your devices by name. A result opens the area, scrolls to the setting
and highlights it briefly. More under [User interface](user-interface.md).

**Expert mode** (under "Display" or through "Search and jump") additionally shows entity, unit, factor,
sign, decimals, polling interval and RAM/flash per role. These values are stored as deviations
from the profile. The browser remembers the switch.

## Integrations, devices, device test, balance check

Described in [Installation and setup](installation.md).

## Optimizers

![Optimizers](../images/en/settings-optimizers.png)

Sources, arrangement on the roof and assignment of module optimizers: see [Optimizers](optimizers.md).

## Vehicles

![Vehicles](../images/en/settings-vehicles.png)

What the car is, independent of the wallbox:

- **Name**, **Battery capacity (usable)** and **Charging efficiency**.
- **State of charge**: the sensor from the car's integration. **Estimate between reports** (on by
  default): many cars send their state of charge only now and then, e.g. a Fiat 500e through its
  cloud. In between, Sunflow adds what the wallbox charged into this car since. With every new
  report it compares the estimate with the real value and learns how much of the wallbox's energy
  reaches the battery (first the charging efficiency, then learned, over roughly the last 60 kWh).
  It only learns from reports after at least 1.5 kWh, not at 100 % and not when the car was driven
  in between. Estimated values show with "≈"; the vehicle's card shows the last report, what was
  charged since and what was learned. From charges at different powers (6 or more) Sunflow also tells
  the share lost from the constant draw while charging, and plans with both instead of the set values.
- **Follow without a sensor**: for cars without an integration. When the car stops charging by itself
  at a wallbox Sunflow controls (10 minutes without power although released), it counts as full. From
  there Sunflow counts what is charged. The use per hour away is learned from full to full; after three
  such spans it is subtracted, before that the state of charge is unknown after an hour away and
  counts from empty when plugged in again (the car then charges until full). **Enter
  the state of charge now** sets it by hand. Charge the car fully now and then to keep the figure right.
- **Plugged in / home** (optional, e.g. a `device_tracker`): Sunflow
  learns when the car usually comes home and leaves, and plans it as soon as it is at home.
  Without it, the plug-in times at the wallbox are used.
- **Maximum charging power single-phase** and **three-phase** (optional, e.g. Fiat 500e:
  7.4 kW / 11 kW). Sunflow never asks the wallbox for more current than the car takes, and plans
  with this power.
- **Protect 12 V battery**: with the car's voltage sensor the wallbox
  charges briefly at minimum current when the auxiliary battery drops below the limit (default
  12.2 V, charge for 5 min, then at least 60 min pause). Details in [Supported devices](devices.md).
- **Trips from the calendar**: a calendar of Home Assistant, if you like only events with a text in
  their title. Sunflow charges in time for the event: 30 minutes ahead, with a known distance the
  driving time at 60 km/h; a whole-day event starts at 8:00. How much is needed is written in the event
  ("120 km" there and back, or "80 %") or follows from its location when that contains the name of a
  Home Assistant zone (as the crow flies × 1.3, there and back). Sunflow asks no map service for it.
  The **consumption on the road** turns the distance into charge.

From the state-of-charge history of the last four weeks Sunflow learns how much the car uses per
hour (weekdays and weekends separately, from 14 days of data).

## Charging

![Charging](../images/en/settings-charging.png)

Per wallbox:

- **Which vehicles** may charge here.
- Per vehicle **Target SoC**, **Ready by (daily)**, **Charging** (Cost-optimal, PV surplus only or
  As fast as possible) and whether the **home battery may discharge into the car** (when off, the
  car charges from PV surplus or the grid only). These apply when the car is recognized without a
  card (sensor, selection under Control, the only vehicle). Without "Ready by" the learned departure
  applies; if none is learned, Sunflow charges at most two days after the car was plugged in ("PV
  surplus only" waits for the sun).
- **Cards** (wallboxes with RFID): a vehicle can have several cards, each with its own number,
  name and values as above. When a card is scanned its values apply, e.g. a card "Holiday" with
  100 % by 7:00 and a card "Everyday" with 80 %. Its name is shown wherever "Card 3" would be. A
  number belongs to at most one card at a wallbox. When Sunflow recognizes the car without a card
  and releases the wallbox, it uses the vehicle's first card for that.
- **Vehicle detection**: in which order Sunflow detects the plugged-in
  car (card at the wallbox, selection under Control, the vehicle's sensor) and whether the wallbox
  releases charging without a card.

## Heat pump

**Where things are:** the heat pump shows where Sunflow shows the other devices too. Explanations are help
texts: the "?" in the menu bar shows all of them, the "?" after a heading or a field only that one; the
browser remembers open or closed.

- **Control → Heat pump:** one sentence says what is happening now (e.g. "Hot water running – room control
  paused."), what Sunflow wrote or would write and, while the set value is not at the flow target yet, what
  it waits for; next to it **mode**, **room setpoint**, room temperature, outside temperature and flow. Below,
  per heat pump, the **history**: the last 6 hours, 24 hours or 3 days as 5 minute means. Above the room
  temperature, the single rooms and the room setpoint – the answer to "does it run well?". Below flow, return,
  flow target and the set value in the heat pump (Max T-Vorlauf; with "weather dependent" its flow setpoint; a
  dot per write; with "Nur Lernen" dashed what Sunflow would have written). The flow's scale follows the
  heating circuit; hot water and defrosting go beyond it and are marked as bands, as are block, fast changes
  and compressor runs. Every write is in the **log** of Control.
- **Planning → Room heating:** the **margin** (preheat up to, lower down to) and the switch "House model in
  the planning".
- **Analysis → Heat pump:**
  - **Learned:** first the heating curve as a chart (flow over outside, start curve dashed, the observed hours
    as dots) with handles to drag and the sentence from how many hours and in which weather it was learned,
    with "Begin learning anew"; collapsed below, start values and details (inertia, share of heating, "Room
    lately", start values with the preview). Then **Your house**: what the house model says, in sentences –
    how much colder the house gets without heating at 0 °C outside in 12 hours, how long 1 K warmer takes at
    5 °C outside with the heat pump's highest output so far and how much heat people, appliances and sun bring
    on average. The chart below shows the room of the next 24 hours if the heating stayed off or ran at the
    highest output so far – that shows how sluggish the house is. The highest output so far is what the heat
    pump has delivered at that outside temperature, not what it can; Sunflow keeps it per 3 K of outside
    temperature, for up to a year.
  - **Details of the control**, to look up when something is unclear: **How far Sunflow lowers** (a scale of
    how far the flow may be above the set value: the normal swing, how far Sunflow lowers, what the heat pump
    already ran through without stopping and where it stops, with the flow now; below, when and with what
    Sunflow restarts it after a stop, and the table of the learned values), **control chain** (how the set
    value comes about; a click on a block shows its details), **plant** (where the heat flows now), **writing
    and protection** (budget, pending value, latest writes, counts per day), **compressor stops** and
    **values of the house** (the house model with origin and test).
- **Statistics → Heating:** see [User interface](user-interface.md#statistics).
- **Settings → Heat pump:** only what is set up once: rooms, fast change, house, presence, the limits of
  the set value and the deadband ("write less often"). While neither a heat pump nor a room is set up, it only says which heat pumps Sunflow
  supports and where to take them over.

**Mode** (at the top with the room setpoint), three levels:

- **Off:** Sunflow does not control, does not learn and records no measurements of the heat pump (saves
  space, e.g. in summer). What it learned (heating curve, house model, behaviour of the heat pump, correction) is kept; afterwards
  Sunflow goes on learning with the older data.
- **Learning only** (default): Sunflow records, learns and shows what it would write, but writes nothing to
  the heat pump.
- **Learning + control:** Sunflow writes the set value (stored in the heat pump's EEPROM, within the budget)
  and the room thermostat block to the heat pump – with heating circuit function "fixed" as Max T-Vorlauf, with
  "weather dependent" through the heat pump's heating curve (see below). It writes only while the main
  switch under Settings → **Sunflow controls** is on and no second Sunflow App runs; otherwise it pauses,
  and the heat pump's page and the log say why. An import with configuration sets every heat pump to
  learning only.

The thermostat "Haus" in Home Assistant knows only heat/off: off there is **Off**, heat there returns to the
level that applied last (learning only or learning + control). **Learning + control** is switched on only in
Sunflow, with a confirmation, and only when the heat pump is compatible and reachable, values are there, the
heating circuit function is "fixed" or "weather dependent"; switch off other controllers writing these
values first. When switched on, Sunflow takes over set value and block as the heat pump has them (a block
set by someone else stays someone else's). The slow part of the correction starts at 0: the flow target is
heating curve plus room difference from the first minute, whatever the heat pump was set to before; when the
heating circuit function changes, Sunflow takes the heat pump over anew. When it
differs from the set value by more than the deadband (the measured swing of the flow or a larger one you set), Sunflow writes it as soon
as the rules allow; every write is in
the journal with its reason. A write that fails is taken back (journal) and tried again after the minimum
spacing, each further failure twice as late (at most after an hour); a try without an answer counts in the
budget, as the value may have been stored. About a minute
after a write Sunflow checks that the heat pump took the value over: if it does not show it, Sunflow goes on
from the value shown; if the effective flow setpoint stays below it while heating, the heat pump limits it
itself (e.g. flow temperature day) – then set the upper limit of the set value to that value at most (both a
warning in the journal). After **Off** Sunflow takes over again as when switched on. **Switching back**
resets nothing: what was written last stays. Only if Sunflow had switched the heat pump off itself does it
release it (block released, or the flow target written) – also in mode off, with a fault, with "Sunflow
controls" off, when the App stops and when the heat pump is removed. If the App no longer responds, the Sunflow
integration releases it after ten minutes ([more](integration.md#watchdog)).

**Heating circuit function "weather dependent":** the heat pump works out its flow setpoint itself from its
heating curve and its outside temperature. Sunflow sets that curve so that its flow setpoint is the set value:
Raumsoll 1 = room setpoint (written when taking over and when the room setpoint changes), the slope ("Heizkurve")
so that the set value comes out at its outside temperature (written where Max T-Vorlauf would be written with
"fixed"), Max T-Vorlauf at the upper limit of the set value (when taking over and when the upper limit changes).
Between two writes the heat pump follows the weather itself, even if Sunflow stops. Sunflow regulates only in
operating mode **heating**: in automatic 1/2 the heat pump switches between Raumsoll 1–3 and setback, in setback
and absent/holiday other room setpoints apply – there Sunflow writes nothing. Above its heating limit the heat
pump switches the heating circuit off; Sunflow shows that and does not change the heating limit. While the
heating curve adaptation is on, the heat pump may change the curve itself (a hint; Sunflow reports such a
change as a foreign writer). All three values count in the same budget.

**Room setpoint:** the room temperature Sunflow is to keep (18–27 °C, step 0.1 K) and the mode; the same as
the thermostat "Haus" in Home Assistant. Next to it the room temperature (weighted mean of the rooms; a
room does not count while its sensor is unavailable or its device has not reported for more than 2 hours –
another reading of the same device counts as well, e.g. the humidity, as some integrations do not report an
unchanged temperature again – or while it shows less than 5 °C or more than 40 °C, which only a broken sensor
or a substitute value does). A room back from "unavailable" with its old value counts only from its first real
report (more than 5 minutes later, or another value): when e.g. Zigbee2MQTT restarts, it sends the last value it kept, not a
measurement. Rooms that do not count this way are left out of the heating curve, the house model and the
history as well, as when airing.

**Margin (preheat up to / lower down to):** how far the planning may depart from the room setpoint, each
0–3 K (start: preheat up to +1.0 K, lower down to 0 K). With PV surplus or cheap electricity Sunflow may heat
the house up to setpoint + preheat and let it fall to setpoint − lower when electricity is dear; every
departure costs something in the planning (0.05 € per kelvin and hour), so without a saving it stays at the
room setpoint. Stored with the room setpoint; a change replans at once. For now the planning only shows how
Sunflow would preheat, also with **Lernen + Regeln** (learning + control; see [Planning](planning.md#room-heating)):
the controller still works towards the room setpoint, not the plan target, and the battery and consumer plan
does not count on preheating the heat pump does not do. Set only in Sunflow, not in the thermostat "Haus".

**Fast change (airing, cooking …):** when a room changes by at least 0.8 K within 20 minutes – down as
when airing or up as when cooking – it does not count for the room temperature for now. The room temperature
Sunflow controls by does not jump then: what the missing room alone changes fades over about an hour. The thresholds are in kelvin, whether a sensor reports in steps of 0.1, 0.3 or 0.5 K; a single step
or slow cooling triggers nothing. The change is over once the room moves by at most 0.5 K for 30 minutes
(the fast part of the recovery is over), at the latest after 2 hours. Then the room counts again with what
it is still below or above: after airing, walls and furniture often lack heat for hours, which the heating
is to replace. All five values can be set with the rooms. Rooms with a fast change and the changes of the
last 24 hours are shown.

**Presence (recorded only):** people, cooking, bathing and sun through the windows warm the house as well; on
a day with visitors easily a quarter of the heating. Sunflow therefore records every 5 minutes how many persons
are at home, how many guests and how much each PV string delivers (as a measure of the sun). In the settings
under "Presence" you choose the persons from Home Assistant that count (without a choice all of them); which
devices make a person present is set in Home Assistant under Settings → People. Home Assistant does not know
guests: an entity with their number can be chosen for that, e.g. a number helper. Nothing is controlled with
it yet; whether it goes into the learning is decided after some weeks of data.

**Heat pump:** per device connection and compatibility, program, activity, strategy (HK function),
bypass valve, flow, return, effective flow setpoint and Max T-Vorlauf, an active room thermostat block or
a fault clearly highlighted, and whether the heat pump heats validly – otherwise why not (e.g. hot water,
after-run, bypass valve). Below it the **flow target** = heating curve + correction.

**Heating curve:** the flow that holds the room at its setpoint, depending on the outside temperature. Sunflow
learns it every hour from every recorded hour – the room need not be at its setpoint for that: from the
measured flow (averaged over time; hot water, defrost and pauses count as "no flow") and the drift of the room
follows which flow would have held it. Sunflow also learns the **inertia** of the house (hours the room needs
per kelvin of flow). The knowledge is kept **per range of the outside temperature** (3 K wide): a measurement
displaces only older ones of its own range. What was learned in frost stays through mild weeks and the other
way round. Ranges without measurements follow their neighbours and the **start values** – a straight line flow
= room setpoint + (slope × (room setpoint − outside) + shift) ÷ share of the time spent heating that counts like
24 hours; shown is from how many
hours and at which outside temperatures it was learned. Learning begins with the first measurement under this control, or with "Begin learning anew"; what was
recorded before does not count. The first observations come after six hours.

Under **Learned** a chart shows the curve over the outside temperature, the start curve, the observed hours and
a **handle** per range: when it gets too cold or too warm in some weather, drag the handle there up or down
(also with the arrow keys) and apply it. A point you set replaces what its range knew, acts at once and counts
until new measurements of that range replace it (it counts like 24 measured hours). The flow you set stays even
when the heat pump later heats for more of the day. "Remove my points" takes
them back, "Begin learning anew" drops everything learned with the points; the recording stays. The tile "Room
lately" tells how the room drifted over the last 12 hours and how far the flow was above or below what holds it.

The **start values of the heating curve** are under Analysis → Heat pump → Learned, below the chart; the slope within the heat pump's range
(HPSU 0–2.55). The block "Heating curve" of the control chain (Details of the control) shows the current numbers. While none are set, Sunflow reads
the slope once from the heat pump (HPSU: "Heizkurve") and keeps it; the shift is then 0 (the HPSU has none).
Without a value from the heat pump the start value of the **heating surface type** applies (underfloor 0.6,
mixed 1.0, radiators 1.4). "Read again from the heat pump" fetches the slope anew, "Take over learned" makes
the learned line the start. When the curve learns something the slow part of the correction had already made
up for, it moves from there into the curve (the flow target does not jump); the rest and every change of yours
act at once. A higher room setpoint raises the flow at once.

**Outside temperature for the control:** the measured outside temperature (mean of 15 minutes) plus the change
the hourly forecast of the weather entity expects – 3, 2 or 1 hour ahead depending on the heating surface type
(underfloor, mixed, radiators), at most ±5 K. So Sunflow heats up earlier before a cold snap and takes back
earlier before mild air. The forecast is read every 30 minutes; without a forecast only the measured value
counts. The block "Outside" of the control chain shows both.

**Preview:** Once the house model is usable, a chart below the start values shows how the room would develop
with the heating curve – for 1 to 7 days, with the current curve and with the start values just entered (not
saved yet), with the room setpoint and when the room reaches it. It is computed with the **house model** (see
below); on the left the measured room temperature and the model of the last 48 hours for comparison, with the
accuracy in the test. The heat comes from the flow the curve asks for, through the measured transfer water →
house; outside from the weather forecast. Only the straight line of the heating curve (slope and shift) is
computed, without the correction, sun and airing. The preview changes nothing; only "Save" sets the start
values. Without a usable house model there is no preview.

**House model:** The house model is the heating curve in values of the house: one heat store (the house
including the screed or radiators), its heat loss to the outside and the gains (people, devices, sun on
average). Only one quantity is measured: how much heat per kelvin of flow above the room goes into the house
(**transfer**, from the heat of the heat pump or an own heat meter while heating). Everything else follows from
the heating curve: **heat loss** = transfer × slope, **gains** = − transfer × shift, **heat storage** = transfer ×
inertia, **time constant** = heat storage ÷ heat loss. So heating curve and house model cannot contradict each
other, and every number can be traced. Without a heat measurement there is no house model.

The model computes the room with the measured heat in 5 minute steps (no heat for the house during hot water
and defrosting). It shows the values with where they come from, whether they are **plausible** (within
physically possible ranges, the transfer measured reliably from at least 24 hours of heating), the **test** and
the last 7 days measured and modelled (restarted from the measured room temperature every 24 hours). In the test
Sunflow predicts the last 24 hours with the values that applied 24 hours ago and compares with "temperature
stays". It is computed anew every hour. The planning uses the model as the setting **House model in the
planning** says:

- **Automatic** (default): once the model is plausible and does better than "temperature stays" in the test.
- **Always:** once the model is plausible.
- **Off:** never.

When the planning does not use the model it does not preheat; the plan target is the room setpoint. One store
does not show that with underfloor heating a change of the flow reaches the room only after hours; if the test
shows that, a learned delay is added later.

**Correction:** makes up for what the heating curve misses. The difference between the room temperature (mean
of 15 minutes) and the setpoint acts at once (gain, 1–6 K of flow per kelvin depending on the house), and a
slow part removes what stays (at most ± 6 K). Both strengths follow from the learned inertia of the house, at
first from the heating surface type: the room is to approach its setpoint within a sixth of the inertia (6 to
24 hours). When the room is too warm, the flow target falls from 0.2 K above the setpoint down to the lower
limit of the set value at 0.5 K. The rooms reach a new setpoint within hours; what is still missing meanwhile does not count for the slow part. It rests while Sunflow cannot or shall not heat (block, fault,
program not heating, mode off, device not reachable, no room counts) – not during hot water, defrost or pauses
of the compressor. It is the same for both heating circuit functions. In mode "learning only" the correction
has no effect back and may run to its limit.

**Set value and protection (with "learning only": would write):** From the flow target Sunflow computes the set value (Max
T-Vorlauf, or the flow setpoint of the heat pump's heating curve) it would write and the room thermostat block – shown as "would write", none of it goes to the
heat pump. The set value stays within the **limits of the set value**, which can be set per heat pump
(at least/at most; at most is also the highest flow for the screed or heating surfaces). Empty, the
start value of the heating surface type applies (underfloor 25–40 °C, mixed 25–50 °C, radiators
30–55 °C); the entity's range always narrows it further, with "weather dependent" also what the heat pump's
heating curve gives at the outside temperature now. When the flow
target reaches a limit or the protection keeps the set value above the flow target, the slow part of the
correction does not move further in that direction. The heat pump's output is no limit: what it can deliver
depends on the weather and is not known.

**Write less often (deadband):** every write wears the heat pump's memory (EEPROM). Sunflow writes the flow
target only when it differs from the written value by more than the deadband. Without a setting that is the
measured swing of the flow (a smaller change does not show in the flow). Under Settings → Heat pump a larger
deadband can be chosen per heat pump (up to 5 K): fewer writes, the flow then lies further from the target. Each
value shows what it would have caused over the last 14 days: writes per day (on average and at most), how far
the flow was at most from the target, and about how far the room is off its setpoint before Sunflow writes
(deadband ÷ gain of the correction). The numbers are recomputed from the recorded flow target; protection steps
and, with "weather dependent", following the heating curve come on top, so the real count is somewhat higher.
The deadband holds for every normal write, also when lowering; protection steps (restart, tracking) write
without it.

**Protection against shutdowns:** a heat pump stops the compressor when the flow lies too far above the
setpoint. When Sunflow lowers the set value too far, it causes that itself. How far "too far" is, is not in the
device profile: Sunflow measures it at your plant.

- It remembers the distance between flow and set value the compressor **ran through** several times, and
  lowers the set value only **in steps** within that distance. When the flow falls, the next step follows.
- When the flow rises beyond the allowed distance, Sunflow raises the set value (**tracking**). Between
  lowering and tracking there is always room for the normal swing of the flow, so the set value does not
  oscillate.
- While the room is not below its setpoint – a stop does no harm then – Sunflow **probes** a little further.
  When the heat pump stops once while it does, Sunflow knows the limit ("Stopped at") and stays below it from
  then on.
- When the compressor is **off** although the rooms need heat – whatever the reason –, Sunflow raises the set
  value until it runs again (**restart**): at once when it lowered the set value itself shortly before, else
  after the time the heat pump takes for its own restarts (at most 5 minutes).
- After a start Sunflow waits 10 minutes. During hot water and defrosting it writes nothing; it writes the
  flow target only in valid heating (not in the after-run of hot water or defrosting and not before the bypass
  valve has been closed for 10 minutes).

While nothing is measured yet (about an hour of steady running), Sunflow writes no set value ("still learning"; only the room thermostat block already follows the rooms) –
even when "Lernen + Regeln" is already switched on; afterwards it starts by itself. What is measured does not
age by the calendar; only new observations replace it. The section **Learned** shows the values (swing, ran
through, stopped at, allowed distance, start margin, wait before the restart) and the table **Compressor
stops** with the kind and distance of each stop. When the set value differs from the flow target, the block
**Protection** of the control chain shows why it waits and until when (e.g. "waits until 09:05 (no valid
heating: after-run of defrosting)"); a click shows the tile "Set value → flow target" with all reasons.

When the room is too warm, Sunflow lowers first (see Correction). Only when the room is 0.5 K above the
setpoint, the flow target is at the lower limit and the set value cannot go lower (lower limit or allowed distance
reached, or the compressor is off) does Sunflow switch the heat pump off: by the room thermostat block, or –
for a heat pump without a block and with a fixed flow – by the lowest set value, if that is low enough for it
to stay off for sure. It is released at 0.2 K above the setpoint – each state for at least 20 minutes. A room thermostat block Sunflow did not set (by hand, an automation,
another controller) is not released by Sunflow: it is shown prominently in the heat pump section and noted
in the journal, and Sunflow controls again only once it is released. The heat pump's lowest and highest output
so far are learned from the recording as well; they are shown, the highest only bounds the planning. The table **Writes per day**
counts for the last 7 days the writes (normal, restart, tracking, block on/off) and the compressor stops in
heating – to
compare with the budget of 48 normal writes and 24 for restart and tracking per day. The **minimum
spacing** between two writes of the set value already applies with "learning only" (from the device profile, for the
HPSU 5 minutes, for protection steps – restart and tracking – 2 minutes): the first change after a calm
spell goes out at once, further changes within that time are only kept, and once it has passed Sunflow
writes the latest value if it still differs (a normal value by more than the deadband, a protection step with any
raise). A waiting value is shown as "pending … would be written at …". The **budget** applies with "learning only"
as well (from the device profile, for the HPSU 48 writes per day, plus 24 only for protection steps, at
most 6 in any hour; the day follows Home Assistant's time zone): Sunflow counts virtually from the
recorded writes, the counter of real EEPROM writes stays untouched; writing for real, the real writes in
that counter count. When the daily budget is used up, a
normal value waits ("pending … waits: daily budget used up") until the next day; protection steps go on
from the emergency quota. When that is used up too or the hourly limit is reached, a protection step waits
as well (warning in the journal). The journal notes each kind of exhaustion
once a day. The tile **Budget today** (with "learning only" counting what Sunflow would write) shows the day's use, the emergency quota left and the
last hour. The button **Write now** skips the spacing for the pending value (not the budget); if the value does
not go through, that is shown below it and in the journal. It is not
offered with "learning only". The room thermostat block counts neither against the
budget nor for the spacing: the HPSU does not store this input in its EEPROM; its minimum duration
prevents cycling.

**Foreign writers:** When Max T-Vorlauf (with "weather dependent" also the heating curve or Raumsoll 1) changes at the heat pump without Sunflow having written it
(automation, script, the integration's dashboard, by hand), Sunflow reports it as a warning in the journal – once while
such changes follow each other; further ones it only counts. It counts as over only 24 hours after the
last change (journal entry); until then the setup summary names the heat pump as well. Sunflow assumes the
new value from then on (with "learning only" also for the writes it would make) and waits for the minimum spacing before
writing again itself; foreign changes do not count against its budget.

**House:** room temperatures (one or more sensors, optionally weighted, e.g. by area) and
optionally the heat into the house (e.g. the heating's heat meter, otherwise the heat pump's heat).
The **heating surface type** (underfloor heating, mixed, radiators; default underfloor) sets the start
value of the heating curve (while no start values are set and the heat pump provides none), the start value
of the inertia of the house (100, 60 or 30 hours per kelvin) and how far the control looks ahead in the
weather forecast (3, 2 or 1 hour); the measured data are kept.
The **outside temperature** can be chosen: automatic (own sensor under learning sources, else the heat
pump's sensor), the heat pump's outside temperature sensor, the sensor of its outdoor unit (HPSU: TA2)
or only the own sensor. When the chosen sensor gives nothing any more, the page says so at the top and the journal
too: Sunflow then computes no flow target and leaves the set value as it is. From the hourly values of the last four weeks Sunflow learns a simple thermal
model of the house. Hours in which the heat pump made hot water or defrosted are left out – their heat
did not go into the house. The hourly values first come from Home Assistant's hourly means; once the
heat pump's recording holds at least 7 days of valid heating (at least 1 hour each), from its 5 minute
values – then without hours with hot water, defrost, after-run or fast changes. The switch happens only when
the model from them is not worse; after that it stays. The source in use is shown under "Learned":

| Learned | Meaning |
|---|---|
| Time constant | hours until two thirds of the difference to outside are gone |
| Cooling at 0 °C outside | kelvin per hour lost at 20 °C inside without heating and sun |
| Heat loss | heating power per kelvin of difference (only with heat measurement) |
| Heat storage | heat for 1 K warmer in the whole house (only with heat measurement) |
| Sun | warming in full sun (with brightness under learning sources) |

Sunflow holds back the last two days and computes them anew from the measurement each day; the
model counts as reliable only when it beats "the temperature stays the same" there and its values
are plausible (from 7 days). A chart shows the last week measured and expected by the model. Rooms
whose temperature jumps far more than the others' (sun, radiator, window at the sensor) are named.

## Loads

![Loads](../images/en/settings-consumers.png)

Defaults for wallboxes without assigned vehicles, hot water and own loads:

- **Planning**: Cost-optimal (PV surplus or cheap hours), PV surplus only (never from the grid
  or the home battery) or As fast as possible (now at full power).
- **Target**: state of charge or temperature; empty takes the value from evcc. An active
  evcc charging plan takes precedence.
- **Highest target by hand**: the target can be chosen up to this value in Control and Live,
  also with the knob; Sunflow rejects higher values. Empty: 60 °C for hot water (above it there
  is a risk of scalding at the tap), 100 % for a car.
- **Car not ready in time:** if it was plugged in at least two hours before and is still there at that
  time, it charges on as fast as possible for up to two hours; then the next day's time applies.
  "PV surplus only" keeps to the sun.
- **Ready by (daily)**: empty means by the end of the plan, or within 24 h; for own loads with an
  energy demand per day by midnight.
- **Power from the home battery**: whether the battery may discharge
  into this load.
- **Alternative heat source (district heating, gas …)** (hot water): price per kWh of heat from
  district heating, gas or similar. Sunflow only heats electrically when that is cheaper.
  Exception: "Now" on the control page heats anyway until the target is reached.
- **Legionella protection** (hot water, off until you switch it on): heats the tank to the set temperature after
  the set number of days at the latest (usual: 60 °C, every 7 days). Once the time falls into the plan, Sunflow
  puts the run into the cheapest contiguous hours before it, with PV surplus if possible, otherwise from the grid –
  also with "PV surplus only" and with an alternative heat source. The measured temperature counts: if the tank was
  that hot anyway, the time starts anew. After switching it on the first run comes within a day. Sunflow has to
  control the device, and its thermostat or the limit in evcc must allow the temperature; if it is not reached, the
  plan shows a warning. Only the place of the sensor is measured, and pipes are not heated through. Above 60 °C
  there is a risk of scalding at the tap: switch it on only with a mixing valve.

Sunflow learns when and how much hot water is used (per hour, weekdays and weekends separately,
from one week of data) and, without a set ready time, heats up before the usual main usage time.
If the tank regularly warms up without its own heating rod (district heating, gas), Sunflow learns
the temperature at which that heat source starts; the temperature forecast does not fall below it.

## Tariff & forecast

![Tariff and forecast](../images/en/settings-sources.png)

Import price, PV forecast per plane and feed-in tariff per inverter. See
[Installation and setup](installation.md#6-tariff--forecast) and
[Electricity prices](prices.md).

## Planning

![Planning](../images/en/settings-standards.png)

How Sunflow plans the home battery. Background in [How Sunflow plans](planning.md).

| Setting | Meaning |
|---|---|
| Home battery strategy (default) | Balanced, Absorb as much PV as possible, As self-sufficient as possible or Battery use. "What does … do?" expands the explanation. |
| Everyday charge limit | Sunflow only charges above it for a due full charge. 100 % = no limit. Batteries that cannot limit their charging are named below it: there it only applies to charging from the grid. |
| Charge limit applies | "always" or "except before bad-weather days": if the preview (tomorrow up to 5 days) has a day with less PV than consumption, free PV may fill the battery above the limit. The grid only charges above it when that day lacks more than the battery holds between reserve and limit. Above the limit at dusk already, it does not charge from the grid that night. |
| Full charge every … days | To balance and calibrate the cells, preferably with PV; if it is not enough, in the next cheap tariff after which nothing would be fed in the next day. Empty = never on purpose. |
| From the grid at the latest after … days | If the battery has not been full for that long (e.g. in winter), Sunflow fills it from the grid at the cheapest time. |
| Aging at high SoC | Every kWh above the threshold (default 80 %) costs a small amount per hour (default 0.1 ct). Sunflow then charges as late as possible before the demand. Can be switched off. |
| Backup reserve | Applies in every strategy: in everyday use Sunflow never plans the battery below this level. If it is below, Sunflow refills it first, from the grid if allowed, whatever the price; just one percentage point below (e.g. by the battery's standby use) it waits for cheaper hours. **Go below it on a safe forecast**: during the day's PV phase down to the lowest level, as far as the pessimistic PV forecast (p10) surely brings the battery back to the reserve on the same day (e.g. large loads in the morning without grid import right away). Consumption counts 25 % above the forecast; the lowest level defaults to 10 %. |
| Home consumption per day (initial value) | Used while less than 7 days of history exist. |
| Exclude large loads from | Hours with higher house consumption (e.g. oven, sauna) are left out of the load forecast. Controllable loads are subtracted anyway. |
| Battery short name | Per battery under Devices → Battery, up to 8 characters; shown with several batteries in Live and Plan. Without one: the first word of the name. |
| Battery wear cost | Per battery under Devices → Battery: directly in ct/kWh, or calculated from purchase price, cycles, depth of discharge and remaining capacity; plus the switch "Include in planning". Prevents cycling for tiny gains. |
| Charge from grid | "allowed when it pays off". |
| PV forecast | "adapt to the system (learn from measurements)": learns from measurements per hour and cloud cover; details under Analysis. |
| Correct by sun position (test) | For planes with Solcast history: a correction per sun elevation and direction, learned from up to two years (once a day); recognises shading that moves with the seasons. Replaces the correction by time of day for planes whose model was learned from at least 60 days and is better in the backtest. Backtest and shading map under Analysis. |
| Fixed feed-in limit | The plant feeds no more than this into the grid, e.g. 60 % of the modules' power by the German solar peak law (new plants without a control box). The inverter keeps the limit itself, Sunflow limits nothing here. PV above it is lost when nothing uses or stores it: Sunflow keeps room in the battery for it, puts consumers into those hours and reckons only with the feed-in up to the limit. The plan shows what is lost all the same. Empty: none. |
| Grid-friendly | Avoid export and import peaks above the set limits where it costs little. A soft goal, not a hard limit. Optionally also **charge and discharge by the exchange price**, even with a fixed tariff; costs and wear come first, the exchange price only picks among equally cheap plans (see [Planning](planning.md#by-the-exchange-price)). |
| Uncertain PV forecast | "Cautious" plans more with the bad case of the forecast (Solcast p10). |
| Weather for cloud cover | Weather entity used for learning per cloud cover. |

All changes apply immediately, numbers once you leave the field or press Enter. Sunflow then replans; "Saved" confirms it briefly.

**Learning sources** (optional): additional sensors make the learned forecasts more precise. None
is required. Sunflow suggests sensors by their device class or unit; the inverter's and battery's
own temperatures are left out. Below each choice you see how far back Home Assistant keeps its
values. Sensors without a `state_class` have no long-term statistics, only the recorder history.

Each chosen source is checked for plausibility (up to 100 days). Learning leaves out values outside
the physically possible range, short spikes away from the neighbouring values and values that stay
the same implausibly long (a hanging sensor); outages up to 30 minutes are bridged, longer ones stay
gaps. Times Home Assistant itself did not record (recognised by the grid power) do not count, nor, for
optimizers, the time with the sun below 5° (they sleep without light). The
plausible share is shown below the choice and highlighted below 80 %. Nothing changes in Home
Assistant.

| Source | Used for |
|---|---|
| Outdoor temperature | Measured in the shade; heating share of the house consumption and module temperature. Without it: the weather entity's temperature. |
| Outdoor humidity | With the temperature: dew and frost on the modules. |
| Illuminance or irradiance | How bright it really was (lx or W/m²); tells clouds from shading, also retroactively. |
| Precipitation | Detecting snow on the modules. |
| Module temperature per roof plane | Warm modules yield less. If the plane has optimizers (assigned through its strings) and nothing is chosen, Sunflow takes the mean of their temperatures; otherwise estimated from outdoor temperature and irradiance. |

**Special days** (optional): calendars and persons of Home Assistant that tell when the consumption
is different. For each calendar you choose what its events mean and, if you like, a text their title
must contain: a family calendar can have several rows, e.g. "Home office" and "Vacation". Below it
you see how many days Sunflow found.

| Meaning | Effect |
|---|---|
| day off | Counts like a weekend: public holidays (integration *Holiday*), school holidays, days off at home. |
| working day, all others off | For the calendar of the integration *Workday*, which contains the working days. |
| Home office | A learned daytime consumption of its own. |
| nobody at home | Consumption of the empty house. If presence says somebody is still there, the absence starts in 6 hours at the earliest. |

Events with a time count for a day when they cover at least 4 hours of it.

Under **Presence** you choose persons. With all of them away for a whole day, Sunflow plans the next
24 hours with the empty house until somebody returns. Only the number of chosen persons at home is
recorded, from the day you choose them.

## Display

![Display](../images/en/settings-display.png)

- **Weather in the Live view**: can be hidden separately for phones and for tablets/computers. If
  it is off everywhere, Sunflow does not fetch the weather forecast for it.
- **Page "Property"**: show or hide the page with the property as a 3D scene in the menu. Hidden,
  the scene stays saved.
- **Climate data from PVGIS**: allows Sunflow to ask the PVGIS service of the European Commission
  for the yield estimate on the page "Property". Sent are the property's location, rounded to
  about a kilometre, and the tilt and direction of every PV face, and only on a click there. Off
  at first; without the tick Sunflow asks nothing.
- **Language**: "Same as Home Assistant" (default: German if Home Assistant is set to German, English
  otherwise), "Deutsch" or "English". Applies to the interface and to messages such as plan notices
  and recommendations. The page reloads afterwards.
- **Menu**: main menu at the top (default) or on the left, submenu of the areas on the left (default) or at
  the top (to open, as a second row in the frame of the main menu, or separate above the page), for tablets and computers (see [User interface](user-interface.md)); on a phone the main menu is
  at the bottom. Applies to every browser; with "only in this browser" this browser keeps a choice of its own.
  Below that: hide areas, put them together on one page and in order (for every browser).
- **Explanations**: "Show in the text", "Hide – a ? shows them in place" or "Hide – a ? shows them in a
  column on the right" (see [User interface](user-interface.md)). Applies to this browser only.
- **Colour scheme**: "Same as Home Assistant" (default: light or dark like Home Assistant's theme,
  without Home Assistant like the device), "Light" or "Dark". Applies to this browser only.
- **House pictures in the live view**: where the "House" and "3D" views show strings, inverters and
  consumers. The default everywhere is "Automatic": strings go to the roof faces by the names of
  their forecast planes ("North", "Carport" …), consumers are recognized by kind and name (heat
  pump, hot water, washing machine …). You can choose instead the roof face per string (or "do not
  show"), which plant hangs on which of the two inverter places and the figure per consumer (or
  "only in the home consumption").

## Summary

Lists devices, tariff and forecast and marks what is still missing (see
[Installation and setup](installation.md#8-summary)).
