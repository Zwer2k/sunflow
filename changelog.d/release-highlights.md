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
