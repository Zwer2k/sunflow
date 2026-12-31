/** Lengths as building plans give them: written and read the way people do. */
import { locale, t } from "../i18n.js";

/** A number of metres (or centimetres) in the user's way of writing. */
export const metres = (value, digits = 2) => value.toLocaleString(locale(), { minimumFractionDigits: digits, maximumFractionDigits: digits, useGrouping: false });

/** A length as someone types it from a building plan, with comma or point, in metres, centimetres or millimetres: the one that can be meant. */
export function typed(text, unit, min, max) {
  const value = Number.parseFloat(text.trim().replace(",", "."));
  const ways = unit === "cm" ? [1, 100, 0.1] : [1, 0.01, 0.001];
  return value * (ways.find((way) => value * way >= min - 1e-6 && value * way <= max + 1e-6) ?? 1);
}

/** What the size of a window or door is measured of, as a note beside its fields. */
export const sizeNote = (opening) => (["window", "french_door"].includes(opening.type ?? "window")
  ? t("Maße der Öffnung in der Wand, von Laibung zu Laibung. Den Rahmen zieht Sunflow für das Licht selbst ab.")
  : t("Maße der Öffnung in der Wand, von Laibung zu Laibung."));
