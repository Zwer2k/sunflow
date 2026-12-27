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
