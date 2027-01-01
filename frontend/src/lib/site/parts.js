/**
 * The parts of an object that are chosen on their own in the scene: windows and doors, what sits on a roof, arrays of
 * modules, wings. Each mesh names its part (userData.part): {type: "opening" | "roof" | "array" | "wing", wing, index}, wing
 * being null on the building itself. A window Sunflow placed by itself has no index but its place: {side, near: [offset, bottom]}.
 */

const keyOf = (part) => [part.type, part.wing ?? "", part.index ?? "", ...(part.near ? [part.side, ...part.near] : [])].join("/");

export const samePart = (one, other) => Boolean(one && other) && keyOf(one) === keyOf(other);

/** Names the part all meshes of a group belong to; those that already have one keep it. */
export function belongs(node, part) {
  node.traverse((child) => { child.userData.part ??= part; });
  return node;
}

/** The part of an object a ray met, or null: its walls and its roof are the object itself. */
export function partAt(hit) {
  const { part, parts } = hit?.object.userData ?? {};
  // Frames and bars of all windows are one mesh: up to which corner each goes
  return parts?.find(({ end }) => hit.faceIndex * 3 < end)?.part ?? part ?? null;
}

/** The meshes of a part; a wing's are all in it. */
export function partMeshes(group, part) {
  const found = [];
  group.traverse((child) => {
    const own = child.userData.part;
    if (child.isMesh && own && (samePart(own, part) || (part.type === "wing" && own.wing === part.index))) found.push(child);
  });
  return found;
}

/** The list of an object a part is in: its key and who has it, in a site's object. */
const LISTS = { opening: "openings", roof: "roof_parts", array: "pv", wing: "wings" };
export const partList = (object, part) => (part.type === "wing" || part.wing === null ? object : object.wings?.[part.wing])?.[LISTS[part.type]] ?? [];
