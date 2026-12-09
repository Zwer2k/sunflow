import { html, nothing } from "../../vendor/lit-all.min.js";
import { locale, t } from "./i18n.js";

const when = new Intl.DateTimeFormat(locale(), { weekday: "short", hour: "2-digit", minute: "2-digit" });
const at = (iso) => when.format(new Date(iso));

/** Snow on the modules now or ahead, as the plan follows it (plan.snow / pv-sun snow). */
export function snowNote(snow) {
  if (!snow) return nothing;
  const until = snow.until
    ? t("Die Planung rechnet bis {time} mit wenig PV.", { time: at(snow.until) })
    : t("Die Planung rechnet bis zum Ende der Prognose mit wenig PV.");
  if (!snow.planes.length) {
    return html`<div class="alert info" role="status">❄ ${t("Schneefall erwartet ab {time}.", { time: at(snow.from) })} ${until}</div>`;
  }
  const how = snow.cause === "measured"
    ? t("Schnee auf {planes} seit {time}: Bei Frost liefern sie fast nichts.", { planes: snow.planes.join(", "), time: at(snow.since) })
    : t("Schnee auf {planes} seit {time} (Schneefall laut Wetter).", { planes: snow.planes.join(", "), time: at(snow.since) });
  return html`<div class="alert info" role="status">❄ ${how} ${until}</div>`;
}
