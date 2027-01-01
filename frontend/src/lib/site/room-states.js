/**
 * What Home Assistant tells of a room: of the area it is connected to and of the entities chosen for it. A chosen entity
 * stands for all of its kind from the area, so a wrong sensor is replaced by choosing the right one.
 */
import { locale, t } from "../i18n.js";

const SILENT = new Set(["unavailable", "unknown", "", null, undefined]);
const tells = (state) => Boolean(state) && !SILENT.has(state.state);

/** An entity's state as a label shows it: a position, a number with its unit, on or off, open or closed. */
export function entityValue(state) {
  if (state.position !== null && state.position !== undefined) return `${Math.round(state.position)} %`;
  const value = state.state;
  if (SILENT.has(value)) return "–";
  const number = Number(value);
  if (Number.isFinite(number)) return `${number.toLocaleString(locale(), { maximumFractionDigits: 1 })}${state.unit ? ` ${state.unit}` : ""}`;
  const words = { on: t("an"), off: t("aus"), open: t("offen"), closed: t("zu"), opening: t("fährt aus"), closing: t("fährt ein"), home: t("zu Hause"), not_home: t("weg") };
  return words[value] ?? value;
}

const areaOf = (room, areas) => (room.area ? (areas ?? []).find((area) => area.area_id === room.area) : null);

/** The entities whose states a room needs. */
export function entitiesOf(room, areas) {
  const area = areaOf(room, areas);
  return [...new Set([...(room.entities ?? []), ...(area ? [area.temperature, area.humidity, ...area.entities.map((entity) => entity.entity_id)].filter(Boolean) : [])])];
}

/** The entities of all rooms of a property. */
export const roomEntities = (site, areas) => (site?.objects ?? []).flatMap((object) => object.plans ?? []).flatMap((plan) => plan.rooms ?? []).flatMap((room) => entitiesOf(room, areas));

/**
 * What a room shows, each part null or empty where nothing tells it: {temperature, humidity: a state, lights, covers, windows, others: states,
 * unsure: whether the area has several thermometers and none of them is chosen}.
 */
export function roomStates(room, areas, states) {
  const area = areaOf(room, areas);
  const chosen = (room.entities ?? []).map((id) => states?.[id]).filter(Boolean);
  const own = (kind) => chosen.filter((state) => state.kind === kind);
  const all = (kind) => (own(kind).length ? own(kind) : (area?.entities ?? []).filter((entity) => entity.kind === kind).map((entity) => states?.[entity.entity_id]).filter(Boolean));
  const named = (kind) => (own(kind).length || !area?.[kind] ? null : states?.[area[kind]]);
  /** The one sensor of its kind: the chosen one, the area's own in Home Assistant, or the only one there is. */
  const one = (kind) => {
    const state = named(kind) ?? (all(kind).length === 1 || own(kind).length ? all(kind)[0] : null);
    return tells(state) ? state : null;
  };
  const heating = all("climate").find((state) => state.temperature !== null && state.temperature !== undefined);
  const temperature = one("temperature") ?? (heating ? { ...heating, state: String(heating.temperature), unit: heating.temperature_unit ?? "°", position: null } : null);
  return {
    temperature, humidity: one("humidity"), lights: all("light").filter(tells), covers: all("cover").filter(tells), windows: all("window").filter(tells),
    others: own("other"), unsure: !temperature && !named("temperature") && all("temperature").length > 1,
  };
}

/** How far down the shutters of each room are by what Home Assistant tells: {"floor/room": 0 to 1}, several in a room on average; only rooms with any. */
export function shuttersNow(object, areas, states) {
  return Object.fromEntries((object.plans ?? []).flatMap(({ floor, rooms }) => rooms.flatMap((room) => {
    const down = roomStates(room, areas, states).covers.map(({ state, position }) => 1 - (position ?? (state === "closed" ? 0 : 100)) / 100);
    return down.length ? [[`${floor}/${room.id}`, down.reduce((sum, value) => sum + value, 0) / down.length]] : [];
  })));
}

/** Whether a light is on in a room. */
export const isLit = ({ lights }) => lights.some(({ state }) => state === "on");

const degrees = (state) => `${Number(state.state).toLocaleString(locale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 })} ${state.unit ?? "°C"}`;

/** What a room shows in a few words each: {text, first: whether it is there where room is short, warn: whether it asks for a look}. Only what differs from a quiet room: lights on, windows open, covers not all the way up. */
export function roomWords({ temperature, humidity, lights, covers, windows, others }) {
  const on = lights.filter(({ state }) => state === "on").length;
  const open = windows.filter(({ state }) => ["on", "open", "opening", "closing"].includes(state)).length;
  const isDown = ({ state, position }) => (position === null || position === undefined ? state === "closed" : position < 100);
  const down = covers.filter(isDown);
  const shares = down.map(({ state, position }) => position ?? (state === "closed" ? 0 : 100));
  const share = Math.round(shares.reduce((sum, value) => sum + value, 0) / (shares.length || 1));
  const climate = [temperature && degrees(temperature), humidity && `${Math.round(Number(humidity.state))} %`].filter(Boolean).join(" · ");
  return [
    climate && { text: climate, first: true },
    on && { text: on > 1 ? t("{count} Lichter an", { count: on }) : t("Licht an") },
    open && { text: open > 1 ? t("{count} Fenster/Türen offen", { count: open }) : t("Fenster/Tür offen"), first: true, warn: true },
    down.length && { text: share > 0 ? t("Rollladen {share} % offen", { share }) : t("Rollladen zu") },
    ...others.map((state) => ({ text: `${state.name}: ${entityValue(state)}` })),
  ].filter(Boolean);
}

const plain = (name) => name.trim().toLocaleLowerCase();

/** The areas rooms could be connected to by their names: [[room, area]], each area once and none that a room of the building has already. */
export function matching(rooms, areas, object) {
  const taken = new Set((object.plans ?? []).flatMap((plan) => plan.rooms ?? []).map((room) => room.area).filter(Boolean));
  return rooms.flatMap((room) => {
    const area = !room.area && !room.undug && room.name && (areas ?? []).find((entry) => plain(entry.name) === plain(room.name) && !taken.has(entry.area_id));
    if (!area) return [];
    taken.add(area.area_id);
    return [[room, area]];
  });
}
