import { html, nothing } from "../../vendor/lit-all.min.js";
import { formatSigned, formatValue } from "./format.js";
import { locale, t } from "./i18n.js";

const time = new Intl.DateTimeFormat(locale(), { hour: "2-digit", minute: "2-digit" });
const dayTime = new Intl.DateTimeFormat(locale(), { weekday: "short", hour: "2-digit", minute: "2-digit" });

const ACTIONS = {
  auto: t("Eigenverbrauch"),
  hold: t("Speicher halten"),
  force_charge: t("Laden aus dem Netz"),
  force_discharge: t("Entladen ins Netz"),
  limit_discharge: t("Entladen begrenzt"),
  limit_charge: t("Laden begrenzt"),
  charge: t("Lädt"),
  follow: t("Lädt mit PV-Überschuss"),
  minimum: t("Lädt mit kleinster Leistung"),
  stop: t("Laden gesperrt"),
  release: t("Gerät regelt selbst"),
};
// Heat and other consumers run instead of charging
const RUNNING = { charge: t("Eingeschaltet"), follow: t("Läuft mit PV-Überschuss"), stop: t("Ausgeschaltet") };

/** What an action of the control is called on a device of this category (api.takeover); undefined for anything else. */
export function actionLabel(action, category) {
  return (["heat", "load"].includes(category) ? RUNNING[action] : undefined) ?? ACTIONS[action];
}

/** A time of today, or with its weekday. */
export function when(iso) {
  const date = new Date(iso);
  return (date.toDateString() === new Date().toDateString() ? time : dayTime).format(date);
}

/** What a device is set to, e.g. "Lädt · 4,1 kW · 6 A · 3 Phasen". device: its entry of api.takeover(). */
export function doing({ status, category }) {
  const charging = status.action === "charge";
  return [
    actionLabel(status.action, category),
    status.power_w ? formatValue(status.power_w, "W") : null,
    charging && status.current_a ? `${status.current_a} A` : null,
    charging && status.phases ? (status.phases === 1 ? t("1 Phase") : t("{count} Phasen", { count: status.phases })) : null,
    status.grid_target_w ? t("Netz-Ziel {power}", { power: formatSigned(status.grid_target_w, "W") }) : null,
  ].filter(Boolean).join(" · ");
}

/** The plants whose PV the plan limits right now; takeover: api.takeover(). */
export function renderPvLimits(takeover) {
  const limited = (takeover?.devices ?? []).filter((d) => d.status?.active && d.status.limit_w !== null);
  if (!limited.length) return nothing;
  const plants = limited.map((d) => t("{name} auf {power}", { name: d.name, power: formatValue(d.status.limit_w, "W") })).join(", ");
  return html`<div class="alert info" role="status">${t("PV begrenzt: {plants}. So will es der Plan, z. B. bei negativem Strompreis oder wegen der Einspeisegrenze.", { plants })}</div>`;
}

/** What does not work on a device, and what keeps a value from being written. */
export function renderProblems(status) {
  return html`${status?.error ? html`<span class="small warn-text">⚠ ${t("Fehler: {error} – nächster Versuch in einer Minute", { error: status.error })}</span>` : nothing}
    ${status?.warning ? html`<span class="small warn-text">⚠ ${status.warning}</span>` : nothing}
    ${status?.note ? html`<span class="small muted">${status.note}</span>` : nothing}`;
}

/** Why Sunflow only plans a device: the text and where to change it; null while it controls it. */
function onlyPlanned(takeover, device) {
  if (device.blocked) {
    return { text: t("Nur geplant: {reason}.", { reason: device.blocked }), link: t("Zum Gerät"), to: { view: "setup", step: "devices", item: device.device_id } };
  }
  if (takeover.enabled && device.enabled) return null;
  return {
    text: takeover.enabled ? t("Nur geplant: Sunflow steuert dieses Gerät nicht.") : t("Nur geplant: Die Steuerung ist ausgeschaltet."),
    link: t("Steuerung einschalten"),
    to: { view: "control", step: "takeover" },
  };
}

/**
 * What Sunflow does on a device right now and why, for the card of the device: what is wrong with it stands below,
 * as does the way to the switches while Sunflow only plans it. takeover: api.takeover(), host: the element asking
 * the shell for another page.
 */
export function renderNow(takeover, deviceId, host) {
  const device = takeover?.devices.find((d) => d.device_id === deviceId);
  if (!device) return nothing;
  const plansOnly = onlyPlanned(takeover, device);
  if (plansOnly) {
    return html`<span class="small muted">${plansOnly.text}
      <button class="link inline" @click=${() => host.dispatchEvent(new CustomEvent("sf-navigate", { detail: plansOnly.to, bubbles: true, composed: true }))}>${plansOnly.link}</button></span>`;
  }
  const status = device.status;
  const text = status?.active ? doing(device) : null;
  return html`<span class="small">${t("Jetzt:")} ${text ? html`<strong>${text}</strong> ` : nothing}<span class="muted">${text && status.reason ? "· " : ""}${status?.reason ?? t("beginnt gleich")}${text && status.since
    ? ` · ${t("seit {time}", { time: when(status.since) })}`
    : ""}</span></span>
    ${renderProblems(status)}`;
}
