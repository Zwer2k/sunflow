import { api } from "./api.js";
import { decimal, t } from "./i18n.js";

let state = null;

/** Whether the device catalog is switched on, may be asked and where it is: {enabled, allowed, url, default_url, available}; loaded once per page. */
export function catalogState() {
  state ??= api.deviceCatalog().catch((err) => {
    state = null;
    throw err;
  });
  return state;
}

/** Change the hidden switch, the permission or the address; everything asking for the state later gets the new one. */
export async function changeCatalog(changes) {
  const { enabled, allowed, url } = await catalogState();
  const changed = await api.setDeviceCatalog({ enabled, allowed, url, ...changes });
  state = Promise.resolve(changed);
  return changed;
}

const number = (value, digits) => decimal(String(Number(value.toFixed(digits))));

const SUMMARY = {
  module: (hit) => [
    hit.pmax_w && `${number(hit.pmax_w, 0)} Wp`,
    hit.width_mm && hit.length_mm && `${number(hit.width_mm / 1000, 2)} × ${number(hit.length_mm / 1000, 2)} m`,
  ],
  storage: (hit) => [
    hit.usable_capacity_kwh ? t("{kwh} kWh nutzbar", { kwh: number(hit.usable_capacity_kwh, 1) })
      : hit.nominal_capacity_kwh && `${number(hit.nominal_capacity_kwh, 1)} kWh`,
  ],
};

/** What tells a device from its neighbours in a list of hits, in words; extra: more of it, before the data sheet's date. */
export function hitDetails(kind, hit, extra = []) {
  return [...SUMMARY[kind](hit), ...extra, hit.datasheet_date && t("Datenblatt {date}", { date: hit.datasheet_date }), !hit.checked && t("ungeprüft")].filter(Boolean).join(" · ");
}

/** The efficiency and weight of a module in a list of hits. */
export function moduleExtras(hit) {
  return [hit.efficiency_pct && `${number(hit.efficiency_pct, 1)} %`, hit.weight_kg && `${number(hit.weight_kg, 1)} kg`];
}
