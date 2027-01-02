/** What the picture of the coming hours tells about a plan: when what runs, with which power, and its moments. */
import { formatValue } from "./format.js";
import { locale, t } from "./i18n.js";

/** Slots the picture shows at once: 24 hours. */
export const DAY_SLOTS = 96;
// Below this a slot counts as off (W)
const ON_W = 50;
// A run is from the sun alone if grid and battery deliver less than this share of it meanwhile
const SUN_ONLY = 0.02;
// A moment has to be worth this much (€), and there are at most this many
const WORTH = 0.05;
const MOMENTS = 4;
// From this much (€/kWh) on a price is told as cheaper
const CHEAPER_BY = 0.005;

const time = new Intl.DateTimeFormat(locale(), { hour: "2-digit", minute: "2-digit" });
const ct = (euro) => formatValue(euro * 100, "ct");
const sum = (values) => values.reduce((total, value) => total + value, 0);

/** The sum of a power over slots in Wh. */
const energy = (slots, power) => sum(slots.map(power)) / 4;

/** The price a power meets on average; null without any. */
function meanPrice(slots, power) {
  const total = sum(slots.map(power));
  return total > 0 ? sum(slots.map((slot) => power(slot) * slot.price)) / total : null;
}

/** Runs of slots with a power, as [first, last + 1]; pauses up to `gap` slots belong to a run. */
export function runs(slots, power, gap = 0) {
  const found = [];
  slots.forEach((slot, i) => {
    if (power(slot) < ON_W) return;
    const last = found.at(-1);
    if (last && i - last[1] <= gap) last[1] = i + 1;
    else found.push([i, i + 1]);
  });
  return found;
}

/** When a consumer runs, how much it gets and whether from the sun alone. */
export function consumerRuns(slots, name) {
  const power = (slot) => slot.flex_w?.[name] ?? 0;
  return runs(slots, power).map(([from, to]) => {
    const part = slots.slice(from, to);
    const wh = energy(part, power);
    return { from, to, wh, solar: energy(part, (slot) => slot.import_w + slot.discharge_w) <= wh * SUN_ONLY };
  });
}

/** When the sun is down, as [ms, ms]: by the place of the home, without one by the PV of the plan. */
export function nightTimes(plan) {
  if (plan.nights) return plan.nights.map(([start, end]) => [Date.parse(start), Date.parse(end)]);
  const dark = plan.slots.some((slot) => slot.pv_w > 0) ? runs(plan.slots, (slot) => (slot.pv_w > 0 ? 0 : ON_W)) : [];
  return dark.map(([from, to]) => [Date.parse(plan.slots[from].start), Date.parse(plan.slots[to - 1].end)]);
}

const VERBS = {
  vehicle: [(name) => t("{name} lädt nur mit Sonne", { name }), (name) => t("{name} lädt günstig", { name }), (name) => t("{name} lädt", { name })],
  heater: [(name) => t("{name} heizt nur mit Sonne", { name }), (name) => t("{name} heizt günstig", { name }), (name) => t("{name} heizt", { name })],
  load: [(name) => t("{name} läuft nur mit Sonne", { name }), (name) => t("{name} läuft günstig", { name }), (name) => t("{name} läuft", { name })],
};

/** The most valuable of several moments, or none. */
const best = (moments) => moments.sort((a, b) => b.worth - a.worth).slice(0, 1);

/**
 * The moments of a day worth telling, at most four in the order of time: {from, to, title, text}, from and to
 * as slots of the plan. Chosen by what each is worth in euros.
 */
export function moments(plan, first, count = DAY_SLOTS) {
  const { slots } = plan;
  const end = Math.min(first + count, slots.length);
  const shown = slots.slice(first, end);
  if (!shown.length) return [];
  const usual = sum(shown.map((slot) => slot.price)) / shown.length;
  const feedIn = sum(shown.map((slot) => slot.feed_in ?? 0)) / shown.length;
  const span = (from, to) => ({ from: time.format(new Date(slots[from].start)), to: time.format(new Date(slots[to - 1].end)) });
  const visible = ([from, to]) => from < end && to > first;
  const part = ([from, to]) => slots.slice(from, to);
  const indexes = (reason) => {
    const start = Date.parse(reason.start);
    const stop = Date.parse(reason.end);
    const from = slots.findIndex((slot) => Date.parse(slot.end) > start);
    const to = slots.findLastIndex((slot) => Date.parse(slot.start) < stop) + 1;
    return [from, to];
  };

  const charges = (plan.charges ?? []).map((reason) => ({ reason, range: indexes(reason) })).filter(({ range }) => visible(range)).map(({ reason, range }) => {
    const saves = reason.dear_price - reason.price;
    const values = { ...span(...range), price: ct(reason.price), dear: ct(reason.dear_price), energy: formatValue(reason.grid_wh, "Wh") };
    return {
      range, worth: (reason.grid_wh / 1000) * Math.max(saves, CHEAPER_BY), title: t("Speicher lädt aus dem Netz"),
      text: saves > CHEAPER_BY ? t("{from}–{to}: {price} statt später {dear}.", values) : t("{from}–{to}: {energy} für {price}.", values),
    };
  });

  const holds = (plan.holds ?? []).filter((reason) => ["dearer", "buffer"].includes(reason.kind)).map((reason) => ({ reason, range: indexes(reason) })).filter(({ range }) => visible(range)).map(({ reason, range }) => {
    const values = { ...span(...range), price: ct(reason.price), later: ct(reason.later_price) };
    const dearer = reason.kind === "dearer";
    return {
      range, worth: (reason.kept_wh / 1000) * (dearer ? reason.later_price - reason.price : CHEAPER_BY), title: t("Speicher hält zurück"),
      text: dearer ? t("{from}–{to}: Später ersetzt er Netzstrom für {later} statt jetzt für {price}.", values) : t("{from}–{to}: Die Energie bleibt als Puffer für weniger Sonne.", values),
    };
  });

  const consumers = (plan.flex ?? []).flatMap((consumer) => best(consumerRuns(slots, consumer.name).filter(({ from, to }) => visible([from, to])).map(({ from, to, wh, solar }) => {
    const power = (slot) => slot.flex_w?.[consumer.name] ?? 0;
    const slice = part([from, to]);
    const price = meanPrice(slice, power);
    const values = { ...span(from, to), energy: formatValue(wh, "Wh"), price: ct(price), usual: ct(usual) };
    const cheap = !solar && price < usual - CHEAPER_BY && energy(slice, (slot) => slot.import_w) >= wh / 2;
    const [sunny, low, plain] = VERBS[consumer.kind] ?? VERBS.load;
    return {
      range: [from, to],
      worth: (wh / 1000) * Math.max(solar ? usual - feedIn : usual - price, CHEAPER_BY),
      title: (solar ? sunny : cheap ? low : plain)(consumer.name),
      text: cheap ? t("{from}–{to}: {energy}, Netzstrom für {price} statt im Mittel {usual}.", values) : t("{from}–{to}: {energy}.", values),
    };
  })));

  const capacity = plan.battery?.capacity_wh;
  const sunCharge = (slot) => Math.max(slot.charge_w - slot.import_w, 0);
  const filling = !capacity ? [] : best(runs(slots, sunCharge, 2).filter(visible).map((range) => ({
    range, worth: (energy(part(range), sunCharge) / 1000) * Math.max(usual - feedIn, 0) / 2, title: t("Sonne lädt den Speicher"),
    text: t("{from}–{to}: bis {soc}.", { ...span(...range), soc: formatValue((slots[range[1] - 1].soc_wh / capacity) * 100, "%") }),
  })));

  const discharge = (slot) => slot.discharge_w;
  const living = !capacity ? [] : runs(slots, discharge, 2).filter(visible).map((range) => {
    const price = meanPrice(part(range), discharge);
    return {
      range, worth: (energy(part(range), discharge) / 1000) * (price - feedIn), title: t("Strom aus dem Speicher"),
      text: t("{from}–{to}: {energy}. Netzstrom kostet dann im Mittel {price}.", { ...span(...range), energy: formatValue(energy(part(range), discharge), "Wh"), price: ct(price) }),
    };
  }).sort((a, b) => b.worth - a.worth).slice(0, 2);

  return [...charges, ...holds, ...consumers, ...filling, ...living]
    .filter((moment) => moment.worth >= WORTH)
    .sort((a, b) => b.worth - a.worth).slice(0, MOMENTS)
    .map(({ range: [from, to], title, text }) => ({ from, to, title, text }))
    .sort((a, b) => a.from - b.from || a.to - b.to);
}

/** Places for marks at wanted places (ascending), each at least `apart` from the next and within the edges. */
export function spread(wanted, apart, low, high) {
  const places = [];
  for (const place of wanted) places.push(Math.max(place, (places.at(-1) ?? -Infinity) + apart, low));
  for (let i = places.length - 1, limit = high; i >= 0; i -= 1, limit = places[i + 1] - apart) places[i] = Math.min(places[i], limit);
  return places;
}
