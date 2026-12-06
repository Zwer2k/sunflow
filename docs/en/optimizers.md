# Optimizers

[Deutsch](../optimierer.md) · **English**

Sunflow shows module optimizers the way the modules sit on the roof: in the Live view a click on
a PV string (the number at the circle = number of optimizers) opens its modules with their
current values. Which values appear (power, voltage and current at module input and output,
temperature, PWM, yield today and total) can be toggled there; the browser remembers the choice. Lighter modules deliver
less than the best one of the string.

![Optimizers of a Huawei string in the Live view](../images/en/live-optimizers.png)

The top line shows count, total and range of the power. The modules sit as arranged under
[Settings → Optimizers](#settings--optimizers); a gap separates parts of the roof (here two
modules lying sideways at the bottom). "Edit assignment and layout …" leads there.

<img src="../images/en/live-optimizers-mobile.png" alt="Optimizers on a phone" width="300">

### Daily profile

The **Daily profile** tab shows the modules' power over a day; ‹ › or the date field go to earlier
days. The values come from Home Assistant's statistics: in 5-minute steps for the last 10 days,
hourly before that.

- **Chart**: the median of all modules as a line; the band reaches from the weakest to the
  strongest module. A wide band means the modules deliver different amounts.
- **Heatmap**: one row per module in roof order, time of day to the right. **relative** colours by
  the share of the best module at the same time. Clouds hit all modules alike and so drop out;
  what remains is down to the module: shading moves as a light patch diagonally through the rows,
  a weak or dirty module is lighter all day. The scale is stretched at the top so that 80–90 %
  already stand out. **Watts** colours by power. Where parts of the roof are set apart by
  separators, Sunflow compares only within one part, as other orientations would otherwise look
  like shading.
- On the right: each module's daily yield in kWh and its deviation from the median.
- Moving over the heatmap shows the values and highlights the module in the chart; tapping sets
  the time for the roof below. The slider shows the roof at any time of the day.

## Sources

| Manufacturer | Integration | Values | Assignment to the string |
|---|---|---|---|
| Huawei (SUN2000-…-P) | [Huawei Solar](https://github.com/wlcrs/huawei_solar) | power, input and output voltage/current, temperature, total yield | Optimizers are sub-devices of the inverter. With only one string in operation automatically; otherwise choose in the settings (the integration does not pass on the string). |
| SolarEdge | [SolarEdge Optimizers](https://github.com/AndrewTapp/solaredgeoptimizers) (maintained fork, also for SolarEdge One; reads the monitoring portal with your login, about every 15 min). The original by ProudElm matches as well but can no longer log in to SolarEdge One | power, module and optimizer voltage, current, temperature (SolarEdge One), total yield | By the name in the portal layout: "Optimizer 1.0.5" = inverter 1, string 0 (the portal counts from 0, so the first string), module 5. With only one string on the inverter all hang on it. The inverter is suggested (the only one without optimizers of its own) or chosen. Without new data the integration reports 0 W. |
| Tigo TS4 | [Tigo RS485](https://github.com/Zwer2k/ha-tigo-rs485) | power, input/output voltage, current, temperature, PWM, yield today and total (from version 1.1.0) | By the label from the Tigo integration: "A1" = string A (string 1 of the inverter), module 1. The inverter is suggested (the only one without optimizers of its own) or chosen. |

## Adding optimizers

As with inverters and wallboxes you decide what Sunflow uses:

1. **Settings → Integrations:** select the integration. Its card shows how many optimizers it
   has; an optimizer-only integration such as Tigo RS485 appears as "Supported · optimizers".
2. **Settings → Devices:** under the inverters there is an "Optimizers" card per integration
   with "use in Sunflow". Only then do the modules appear on the
   roof and in the Live view. When deselected they disappear again; assigned places stay stored.

Anyone who had arranged optimizers on the roof before Sunflow 0.72 keeps their integration as used.

## Settings → Optimizers

- **Sources**: how many optimizers are used per integration; for Tigo the inverter they
  are connected to.
- **Roof per string:** drag modules onto free places, or tap a module and then the place (phone);
  dropped on another module, the two swap. A selected module can be turned sideways ("lay sideways" /
  "set upright"). "Restore suggestion" resets string and places.
- **Separators:** "+ Separator" between two rows, or the narrow "+" between two places (applies to
  all rows), sets the following modules apart, e.g. another part of the roof.
- **Assignment:** string and name per optimizer; "automatic" follows the suggestion.

If the inverter reports no values per string (e.g. SolarEdge via Modbus), its whole PV input
counts as "String 1": optimizers hang on it and a forecast plane can choose it. For "Correct by
sun position" it is measured by its PV power or, when that is made up of several entities (e.g.
with the battery's share), by the sum of its optimizers. The Live view shows it only when
optimizers or a plane hang on it.
