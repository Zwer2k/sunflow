import { t } from "./i18n.js";

// What a device without PV shows, first measured role first: a wallbox also has other roles
const POWERS = [
  ["grid_power", (w) => (w < 0 ? t("Einspeisung") : t("Netzbezug"))],
  ["load_power", () => t("Hausverbrauch")],
  ["battery_power", (w) => (w < 0 ? t("Speicher entlädt") : t("Speicher lädt"))],
  ["charge_power", () => t("Ladeleistung")],
  ["electric_power", () => t("Leistung")],
  ["power", () => t("Leistung")],
];

/** The power a device's tile shows in the balance check: {value (W, null: unknown), label}. */
export function tilePower(device) {
  if (device.capabilities.includes("pv")) return { value: device.pv_output, label: t("PV-Leistung") };
  const values = Object.fromEntries(device.roles.filter((r) => r.entity_id).map((r) => [r.role, r.value]));
  const found = POWERS.find(([role]) => role in values);
  if (!found) return { value: null, label: t("misst keine Leistung") };
  const [role, label] = found;
  const value = values[role];
  // The direction is in the label
  return { value: value === null ? null : Math.abs(value), label: value === null ? t("kein Messwert") : label(value) };
}
