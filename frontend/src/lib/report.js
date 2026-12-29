import { t } from "./i18n.js";

const ISSUES = "https://github.com/Zwer2k/sunflow/issues/new";

/**
 * Link to the "device missing" issue form, filled in with what Sunflow knows.
 * Only integration, manufacturer, model and profile facts: no device names, serials or VINs.
 */
export function reportUrl({ integration = "", manufacturer = "", model = "", details = "" } = {}) {
  const device = [manufacturer, model].filter(Boolean).join(" ");
  const params = new URLSearchParams({
    template: "device.yml",
    title: `${t("Gerät fehlt")}: ${[integration, device].filter(Boolean).join(" – ")}`,
    integration,
    device,
    details,
  });
  return `${ISSUES}?${params}`;
}

/** Why a device of a supported integration is not recognized, as text. */
export function mismatchText(device) {
  const m = device.mismatch;
  if (!m) return "";
  const name = m.name ?? m.profile;
  const reasons = (m.conditions ?? []).map((c) => ({
    model: t("Modell {model} gehört nicht zu „{name}“", { model: device.model ?? "–", name }),
    manufacturer: t("Hersteller {manufacturer} gehört nicht zu „{name}“", { manufacturer: device.manufacturer ?? "–", name }),
    battery: t("„{name}“ erwartet einen Speicher", { name }),
    no_battery: t("„{name}“ gilt nur ohne Speicher", { name }),
    excluded: t("„{name}“ gilt nicht für diese Ausführung", { name }),
  })[c] ?? c);
  if (m.missing_keys?.length) {
    reasons.push(t("für „{name}“ fehlen Entitäten: {keys} (vielleicht in Home Assistant deaktiviert)", { name, keys: m.missing_keys.join(", ") }));
  }
  return reasons.join("; ");
}
