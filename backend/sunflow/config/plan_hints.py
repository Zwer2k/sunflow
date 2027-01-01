"""Floor plans that do not fit their building: hints for the page and for an assistant, not errors.

The page's editor moves the rooms along with the building. A scene given as a whole (by an assistant, in an import)
may leave them behind: then a part of the floor belongs to no room, or rooms reach outside. Places are in the
building's frame as the plans are: [x, z] in metres from its middle.
"""

from collections.abc import Iterator
import itertools
import math
from typing import Any

from sunflow.i18n import number, t

from .site import SAME_CORNER, Building, FloorPlan, PlanRoom, SiteScene

# The page puts a corner this near the outer walls on them, and parts of a building that miss each other by less in one line (MEET in lib/site/rooms.js)
MEET = 0.02
# Less of a floor than this is not worth a word: a share of it, at most so many m²
SLIGHT_SHARE = 0.01
SLIGHT_M2 = 0.5
# Places and corners named at most
MOST_NAMED = 12

Point = tuple[float, float]
# x from, z from, x to, z to
Rectangle = tuple[float, float, float, float]


def _touch(one: Rectangle, other: Rectangle) -> bool:
    """Whether two rectangles have more in common than a corner."""
    across, deep = (min(one[axis + 2], other[axis + 2]) - max(one[axis], other[axis]) for axis in (0, 1))
    return min(across, deep) > -MEET and max(across, deep) > MEET


def floor_parts(building: Building, floor: int) -> list[Rectangle]:
    """What a floor is made of: the house itself and the wings that reach up to it; one standing apart from the house is no part of it."""
    w, d = building.width / 2, building.depth / 2
    wings = []
    # The attic is that of the house alone
    for wing in building.wings if floor != building.floors else []:
        if (wing.floors or building.floors) > floor:
            # Along its side to the right seen from outside: in front that is with x, at the back against it
            start, end = wing.offset - wing.width / 2, wing.offset + wing.width / 2
            wings.append({
                "front": (start, d, end, d + wing.depth), "back": (-end, -d - wing.depth, -start, -d),
                "left": (-w - wing.depth, start, -w, end), "right": (w, -end, w + wing.depth, -start),
            }[wing.side])
    parts: list[Rectangle] = [(-w, -d, w, d)]
    while near := [wing for wing in wings if any(_touch(wing, part) for part in parts)]:
        parts += near
        wings = [wing for wing in wings if wing not in near]
    return parts


def _edges(ring: list[Point]) -> Iterator[tuple[Point, Point]]:
    return zip(ring, [*ring[1:], ring[0]], strict=True)


def _spans(ring: list[Point], x: float) -> list[tuple[float, float]]:
    """Where a line along the depth runs inside an outline."""
    met = sorted(az + (x - ax) * (bz - az) / (bx - ax) for (ax, az), (bx, bz) in _edges(ring) if (ax < x) != (bx < x))
    return list(zip(met[::2], met[1::2], strict=True))


def _misfits(parts: list[Rectangle], rooms: list[list[Point]]) -> dict[str, list[Rectangle]]:
    """What of a floor belongs to no room (open) or to several (double), and what of the rooms lies outside.

    Cut along the depth at every corner; between two cuts the middle stands for all, which gives the right area beside slanted walls too.
    """
    found: dict[str, list[Rectangle]] = {"open": [], "double": [], "outside": []}
    cuts = {x for x0, _, x1, _ in parts for x in (x0, x1)} | {x for room in rooms for x, _ in room}
    for x0, x1 in itertools.pairwise(sorted(cuts)):
        x = (x0 + x1) / 2
        floor = [(z0, z1) for from_, z0, to, z1 in parts if from_ < x < to]
        taken = [span for room in rooms for span in _spans(room, x)]
        for z0, z1 in itertools.pairwise(sorted({z for span in [*floor, *taken] for z in span})):
            z = (z0 + z1) / 2
            within = any(start < z < end for start, end in floor)
            count = sum(start < z < end for start, end in taken)
            kind = "outside" if count and not within else "open" if within and not count else "double" if count > 1 else None
            # What the page puts right by itself
            if kind and min(x1 - x0, z1 - z0) >= MEET:
                found[kind].append((x0, z0, x1, z1))
    return found


def _area(places: list[Rectangle]) -> float:
    return sum((x1 - x0) * (z1 - z0) for x0, z0, x1, z1 in places)


def _corners_outside(room: PlanRoom, parts: list[Rectangle]) -> list[Point]:
    return [(x, z) for x, z in room.points if not any(x0 - MEET <= x <= x1 + MEET and z0 - MEET <= z <= z1 + MEET for x0, z0, x1, z1 in parts)]


def _is_on(place: Point, ring: list[Point]) -> bool:
    """Whether a place lies on an outline."""
    (x, z), nearest = place, math.inf
    for (ax, az), (bx, bz) in _edges(ring):
        # What was stored may have a corner twice
        at = min(max(((x - ax) * (bx - ax) + (z - az) * (bz - az)) / max(math.dist((ax, az), (bx, bz)) ** 2, 1e-12), 0), 1)
        nearest = min(nearest, math.dist(place, (ax + at * (bx - ax), az + at * (bz - az))))
    return nearest <= SAME_CORNER


def _rounded(values: tuple[float, ...]) -> list[float]:
    return [round(value, 3) for value in values]


def _hints(building: Building, plan: FloorPlan) -> Iterator[dict[str, Any]]:
    in_attic = plan.floor == building.floors and building.has_attic()
    floor = t("Untergeschoss") if plan.floor < 0 else t("Erdgeschoss") if plan.floor == 0 else t("Dachgeschoss") if in_attic else t("{number}. Obergeschoss", number=plan.floor)
    if plan.floor < 0 and building.basement is None:
        yield {"kind": "no_floor", "message": t("Das Gebäude hat keinen Keller. Sein Grundriss bleibt erhalten, wird aber nicht gezeigt."), "floors": building.floors}
        return
    if plan.floor >= building.floors and not in_attic:
        message = t("{floor}: So hoch ist das Gebäude nicht. Der Grundriss bleibt erhalten, wird aber nicht gezeigt.", floor=floor)
        yield {"kind": "no_floor", "message": message, "floors": building.floors}
        return
    parts = floor_parts(building, plan.floor)
    whole = _area(_misfits(parts, [])["open"])
    slight = min(SLIGHT_SHARE * whole, SLIGHT_M2)
    found = _misfits(parts, [room.points for room in plan.rooms])

    def numbers(places: list[Rectangle]) -> dict[str, Any]:
        largest = sorted(places, key=lambda place: -_area([place]))[:MOST_NAMED]
        return {"area_m2": round(_area(places), 2), "floor_m2": round(whole, 2), "places": [_rounded(place) for place in largest], "parts": [_rounded(part) for part in parts]}

    if (area := _area(found["open"])) > slight:
        yield {"kind": "open", "message": t("{floor}: {area} m² gehören zu keinem Raum.", floor=floor, area=number(area)), **numbers(found["open"])}
    if (area := _area(found["double"])) > slight:
        yield {"kind": "double", "message": t("{floor}: {area} m² gehören zu mehreren Räumen zugleich.", floor=floor, area=number(area)), **numbers(found["double"])}
    corners = [{"room": room.id, "at": _rounded(corner)} for room in plan.rooms for corner in _corners_outside(room, parts)]
    names = [
        room.name or t("Raum {number}", number=index + 1) for index, room in enumerate(plan.rooms)
        if _corners_outside(room, parts) or _area(_misfits(parts, [room.points])["outside"]) > slight
    ]
    if names:
        message = t("{floor}: Nicht ganz innerhalb der Außenwände: {rooms}.", floor=floor, rooms=", ".join(names))
        yield {"kind": "outside", "message": message, **numbers(found["outside"]), "corners": corners[:MOST_NAMED]}
    if doors := [index for index, door in enumerate(plan.doors) if sum(_is_on(door.at, room.points) for room in plan.rooms) < 2]:
        yield {"kind": "door", "message": t("{floor}: Türen, die nicht zwischen zwei Räumen stehen: {count}.", floor=floor, count=len(doors)), "doors": doors}
    if walls := [index for index, wall in enumerate(plan.walls) if sum(_is_on(wall.at, room.points) for room in plan.rooms) < 2]:
        yield {"kind": "wall", "message": t("{floor}: Wandstärken, zu denen es keine Wand zwischen zwei Räumen gibt: {count}.", floor=floor, count=len(walls)), "walls": walls}
    if places := [_rounded(at) for at in plan.unwalled if sum(_is_on(at, room.points) for room in plan.rooms) < 2]:
        yield {"kind": "unwalled", "message": t("{floor}: Offene Übergänge, die nicht zwischen zwei Räumen liegen: {count}.", floor=floor, count=len(places)), "places": places}


def plan_hints(scene: SiteScene) -> list[dict[str, Any]]:
    """What does not fit in a scene's floor plans: where (loc as in an error), a sentence about it, and the numbers to put it right."""
    hints = [
        {"loc": ["objects", at, obj.kind, "plans", index], **hint}
        for at, obj in enumerate(scene.objects) if isinstance(obj, Building)
        for index, plan in enumerate(obj.plans) if plan.rooms
        for hint in _hints(obj, plan)
    ]
    message = t("Das Gebäude hat keinen Keller. Seine Kellerfenster und Kellertüren werden nicht gezeigt.")
    hints += [
        {"loc": ["objects", at, obj.kind, "openings"], "kind": "no_floor", "message": message, "floors": obj.floors}
        for at, obj in enumerate(scene.objects) if isinstance(obj, Building) and obj.basement is None
        if any(opening.floor < 0 for part in [obj, *obj.wings] for opening in part.openings)
    ]
    return hints
