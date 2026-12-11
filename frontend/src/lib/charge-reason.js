import { html, nothing } from "../../vendor/lit-all.min.js";
import { formatValue } from "./format.js";
import { locale, t } from "./i18n.js";
import { STRATEGIES } from "./strategies.js";

const time = new Intl.DateTimeFormat(locale(), { hour: "2-digit", minute: "2-digit" });
const day = new Intl.DateTimeFormat(locale(), { weekday: "short" });
const at = (iso) => `${day.format(new Date(iso))} ${time.format(new Date(iso))}`;
const ct = (euro) => formatValue(euro * 100, "ct");
const signed = (euro) => (euro > 0 ? "+" : "") + ct(euro);

/**
 * Why the plan charges from the grid (one entry of plan.charges or of a reviewed day): price against
 * later, what the battery covers until the next cheap period, what stays at its end, what keeps it from more.
 */
export function chargeReason(reason, strategy) {
  const withLosses = reason.price / reason.round_trip;
  const kept = Math.max(reason.end_wh - reason.floor_wh, 0);
  const limit = {
    power: t("Mehr geht in der günstigen Zeit nicht: Die Ladeleistung ist ausgeschöpft."),
    full: t("Mehr passt nicht: Der Speicher ist danach voll."),
    headroom: reason.headroom_at
      ? t("Nicht mehr, damit um {time} noch Platz für mehr Sonne als geplant bleibt (höchstens {max} im Speicher).", {
          time: at(reason.headroom_at),
          max: formatValue(reason.headroom_max_wh, "Wh"),
        })
      : nothing,
  }[reason.limited_by] ?? t("Mehr zu laden würde mehr kosten, als es später spart.");
  return html`<div class="charge-reason">
    <div><strong>${t("Netzladung {from}–{to}: {energy} für {price}", {
      from: at(reason.start),
      to: time.format(new Date(reason.end)),
      energy: formatValue(reason.grid_wh, "Wh"),
      price: ct(reason.price),
    })}</strong></div>
    <div class="small muted">${reason.wear > 0
      ? t("Eine so geladene kWh kostet mit Verlusten {charged}, mit Verschleiß des Speichers {total}.", {
          charged: ct(withLosses),
          total: ct(withLosses + reason.wear),
        })
      : t("Eine so geladene kWh kostet mit Verlusten {charged}.", { charged: ct(withLosses) })}
    ${t("Netzstrom kostet bis {until} im Mittel {dear}.", {
      until: reason.open_end ? t("zum Planende") : at(reason.until),
      dear: ct(reason.dear_price),
    })}${reason.premium > 0
      ? " " + t("„{strategy}“ rechnet {premium} dazu, damit der Tag aus dem Speicher kommt.", {
          strategy: STRATEGIES[strategy]?.label ?? strategy,
          premium: ct(reason.premium),
        })
      : nothing}</div>
    <div class="small muted">${t("Bis dahin deckt der Speicher {house} im Haus, die Sonne lädt {pv} nach (erwartet: {pv_total} PV, {load} Verbrauch).", {
      house: formatValue(reason.house_wh, "Wh"),
      pv: formatValue(reason.pv_charge_wh, "Wh"),
      pv_total: formatValue(reason.pv_wh, "Wh"),
      load: formatValue(reason.load_wh, "Wh"),
    })}
    ${t("Am Ende sollen noch {end} übrig sein: {floor} Entladegrenze bzw. Notstromreserve, darüber {kept}.", {
      end: formatValue(reason.end_wh, "Wh"),
      floor: formatValue(reason.floor_wh, "Wh"),
      kept: formatValue(kept, "Wh"),
    })}${reason.buffer_wh > 0
      ? " " + t("Davon ist {buffer} Puffer für einen Tag mit weniger Sonne oder mehr Verbrauch als erwartet.", { buffer: formatValue(Math.min(reason.buffer_wh, kept), "Wh") })
      : nothing}</div>
    ${reason.signal || reason.dear_signal
      ? html`<div class="small muted">${t("Netzdienlich nach Börsenpreis rechnet die Planung beim Laden {now} und bis dahin im Mittel {later} zum Preis (nicht in den angezeigten Kosten).", {
          now: signed(reason.signal),
          later: signed(reason.dear_signal),
        })}</div>`
      : nothing}
    <div class="small muted">${limit}</div>
  </div>`;
}
