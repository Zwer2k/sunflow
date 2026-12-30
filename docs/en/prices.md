# Electricity prices

[Deutsch](../strompreise.md) · **English**

Sunflow plans with the import price of every quarter hour. Choose the source under Settings →
Tariff & forecast; all sensors with a unit per kWh are offered.

| Provider / source | Integration in Home Assistant | How Sunflow reads the prices | Price |
|---|---|---|---|
| Tibber | Tibber (Core) | action `tibber.get_prices` for the home of the price sensor | final price incl. taxes |
| Nord Pool | Nord Pool (Core) | action `nordpool.get_prices_for_date` for today and tomorrow, area of the sensor | net spot price |
| Nord Pool | nordpool (HACS) | attributes `raw_today` / `raw_tomorrow` | as configured in the integration |
| aWATTar, smartENERGY, Energy-Charts, SMARD, ENTSO-E, Tibber, Energyforecast | EPEX Spot (HACS) | attribute `data` | sensor "Total Price": final price; "Market Price": net spot price |
| ENTSO-E | ENTSO-e (HACS) | attribute `prices` | as configured in the integration |
| Octopus (dynamic tariffs) | Octopus Germany (HACS) | attribute `rates` (price per quarter hour, today and tomorrow once published); while it is missing, the usual course of the last weeks with a warning | final price |
| Octopus (Go, Heat, Intelligent Go, fixed price) | Octopus Germany (HACS) | attribute `timeslots`, for a fixed price the current value | final price |
| Octopus with variable grid fee (module 3) | Octopus Germany (HACS), sensor "… with Variable Grid Fee" | attribute `price_combinations` (today) | final price |
| Tibber | Tibber Prices (HACS) | action `tibber_prices.get_price` | final price incl. taxes |
| Green Planet Energy | Green Planet Energy (Core) | action `green_planet_energy.get_prices` (24 hours at most) | final price |
| Rabot Energy | Rabot Energy (HACS) | attribute `prices` | final price |
| Ostrom | Ostrom (HACS, oliverwehrens) | attribute `prices` (per hour) | final price |
| 1KOMMA5° | 1KOMMA5° (HACS, BirknerAlex or mrebbert) | attribute `forecast` | final price with grid fee and VAT |
| Swiss tariffs (ElCom) | ElCom Tariffs (HACS) | attributes `raw_today` / `raw_tomorrow` in CHF | final price |
| Energi Data Service | Energi Data Service (HACS) | attributes `raw_today` / `raw_tomorrow` | as configured in the integration |
| others | any price sensor | current value only; if it usually varies over the day, its course of the last weeks | otherwise assumed constant |

Prices in CHF/kWh or Rp/kWh are planned like €/kWh or ct/kWh; the display stays in €. Then also
enter the feed-in rate and wear costs in Rappen.

A pure spot price (Nord Pool Core, EPEX Spot "Market Price") lacks grid fees, levies, the
supplier's fee and VAT. Enter a surcharge in ct/kWh and the VAT for it; Sunflow then calculates
(spot price + surcharge) × (1 + VAT). With EPEX Spot it is easier to choose the "Total Price"
sensor right away and configure the surcharges in the integration.

Prices Sunflow fetches through an action are cached for 15 minutes. Exchanges publish tomorrow's
prices around noon; until then Sunflow plans with what is known.

## Time-variable grid fees (Germany: § 14a EnWG, module 3)

With a controllable consumer (wallbox, heat pump, battery) registered and module 3 chosen, the
grid fee depends on the time of day: the grid operator names a standard, a high and a low tariff
and their time windows, per quarter. Under Settings → Tariff & forecast → "Enter a time-variable
grid fee" you enter the three prices from your grid operator's price sheet (mostly net, plus the
VAT; 0 % for gross prices) and the time windows with start, end, tariff and the quarters they
hold in. A window may reach past midnight.

Your import price holds the standard tariff. In a time window Sunflow adds the difference:
(high or low tariff − standard tariff) × (1 + VAT). That holds for fixed prices and dynamic
tariffs alike, in planning, in the price chart and in the costs. A fixed price thus gets cheap and
dear hours, and Sunflow charges battery and car in the low tariff where it pays after losses and
wear. "In force since" names the first day; earlier days are costed without it (hours whose price
Sunflow recorded itself count as they were planned).

Do not enter it when your provider already reckons the time windows into its price, such as the
Octopus sensor "… with Variable Grid Fee". The grid fee reduction of module 1 is a fixed amount a
year and does not change the price per kWh.

## Beyond the published prices

Sunflow plans up to 96 hours ahead, but dynamic tariffs only know today and – from around noon –
tomorrow. For the hours after that Sunflow estimates the price: per time of day the average of the
price sensor over the last two weeks (from seven days of history), otherwise the last 24 known
hours repeated. Estimated prices are dashed in the plan and marked as "estimated";
they only shape the end of the plan and are replaced as soon as the real prices arrive. Prices
are only estimated as far as all PV forecasts reach, so that missing PV yield does not distort
the plan. Time-of-use tariffs and fixed prices are known anyway and cover the whole period.

## Feed-in by exchange price

Set the feed-in remuneration per inverter under Settings → Tariff & forecast:

| Model | Remuneration per quarter hour |
|---|---|
| Fixed EEG rate | the entered rate |
| Solar peak law | the entered rate, nothing at a negative exchange price |
| Direct marketing | exchange price plus the entered premium (e.g. market premium minus the marketer's fee); at a negative exchange price the exchange price without premium |

Both models need the net exchange price. If the import price is an exchange price itself (Nord
Pool Core, EPEX Spot "Market Price"), Sunflow takes it without surcharges. Otherwise choose an
source in the section "Exchange price" under Tariff & forecast, e.g. the "Market Price" sensor of EPEX
Spot. Without an exchange price Sunflow only sees negative prices in a negative import price, and
direct marketing uses the premium as a fixed rate.

### Estimating prices from wind and sun

Plenty of wind and sun make electricity cheap. Under Settings → Tariff & forecast → Exchange price, "Use
the wind and sun forecast for Germany from Open-Meteo" lets Sunflow estimate the prices not published
yet from them instead of from the usual price of each hour. This applies to dynamic import prices with
a price preview and to the exchange price.

- This is a request to the internet and starts off. About every 3 hours Sunflow asks
  [Open-Meteo](https://open-meteo.com/) (CC BY 4.0, free for private use) for eleven fixed places in
  Germany. The service learns your connection's internet address, not your location.
- From the prices of the last two weeks Sunflow learns how they follow wind and sun, and checks it on
  the last five days. If the usual course did better there, it stays in use. Both deviations are shown
  in the planning under "Costs & prices".
- Looking back on 2026 (DE-LU, with the forecasts made at the time) the estimate was off by 2.6 instead
  of 3.5 ct/kWh on average on the first day, and by 3.4 instead of 4.9 ct/kWh on the third. In Austria,
  Switzerland and the Netherlands the gain is smaller, in France smallest.

### Exchange price from Energy-Charts

Without an exchange price in Home Assistant Sunflow can fetch it itself from
[Energy-Charts](https://www.energy-charts.info) (Fraunhofer ISE): under Settings → Tariff &
forecast → Exchange price tick "Fetch from Energy-Charts" and choose the bidding zone (Germany:
DE-LU). This is a request to the internet; it starts off, and only you switch it on. The service
learns the bidding zone and your connection's internet address, nothing else. Sunflow asks at most
every 30 minutes for the day-ahead prices (quarter hours) from the last week until tomorrow; the week
estimates the prices not published yet. If the service fails, Sunflow keeps planning with the prices
fetched last as long as they last, also after a restart. Planning does not wait for a slow service: while
prices are still missing it goes on without them after 5 seconds and plans again once they arrive.

An exchange price entity in Home Assistant takes precedence. The plan names the source with its
licence (for DE-LU: CC BY 4.0, Bundesnetzagentur | SMARD.de).

Prices are published until the end of the day, after about 13:00 until the end of the next one.
Beyond that, up to the end of the plan (96 h), Sunflow estimates them from the usual course of each
hour. The section "Exchange price" shows them as a preview and until when they are published; when
the plan uses the exchange price, the plan view shows it in the chart "Prices" with the import price.
Estimated prices are dashed.
