"""The filters of the advanced module search.

The catalog says at `GET /v1/modules/filters` what it can filter and sort by; Sunflow shows of it what it knows
and has words for. A catalog without that answer takes a text and a range of power only. The names are the catalog's own.

    {"filters": [{"name": "min_w"}, {"name": "manufacturer", "options": [{"value": "ja", "label": "JA Solar", "count": 12}]}],
     "sorts": ["pmax_w", …]}

The search then takes them as parameters (several values of one filter: the parameter repeated; a leading "-" in `sort`
sorts downwards), `q` may be missing where a filter is set, and the answer has `total`, `page` and `pages` beside `results`.
"""

from collections.abc import Iterable
from dataclasses import dataclass
import math
from typing import Any, Literal

from sunflow.i18n import N_, t

MAX_VALUES = 30
MAX_OPTIONS = 1000
MAX_LENGTH = 100
MAX_NUMBER = 1e6


@dataclass(frozen=True)
class Filter:
    """One filter: `number` a limit, `multi` any of several values, `choice` one of `labels`, `flag` on (sent as `sent`)."""

    name: str
    kind: Literal["number", "multi", "choice", "flag"]
    group: str
    label: str
    unit: str = ""
    # The catalog's codes in words; of a multi filter the values without words are shown as they are
    labels: tuple[tuple[str, str], ...] = ()
    sent: str = "1"


POWER, SIZE, CELLS, LOOK, BUILD = N_("Leistung"), N_("Maße und Gewicht"), N_("Zellen"), N_("Aussehen"), N_("Bauart und Belastung")
WARRANTY, CERTIFICATES, SHEET = N_("Temperatur und Garantie"), N_("Prüfungen"), N_("Datenblatt")
COLORS = (("black", N_("schwarz")), ("dark_blue", N_("dunkelblau")), ("blue", N_("blau")), ("white", N_("weiß")), ("silver", N_("silber")), ("transparent", N_("durchsichtig")), ("other", N_("andere")))
TECHNOLOGIES = (("topcon", "TOPCon"), ("back_contact", N_("Rückkontakt (IBC, ABC, HPBC)")), ("hjt", N_("Heterojunction (HJT)")), ("perc", "PERC"), ("mono_other", N_("monokristallin, nicht näher genannt")), ("poly", N_("polykristallin")), ("thin_film", N_("Dünnschicht")), ("other", N_("andere")))
CUTS = (("full", N_("ganze Zellen")), ("half", N_("Halbzellen")), ("third", N_("Drittelzellen")), ("shingled", N_("Schindeln")))

FILTERS = (
    Filter("manufacturer", "multi", N_("Hersteller"), N_("Hersteller")),
    Filter("production", "choice", N_("Hersteller"), N_("Produktion"),
           labels=(("listed", N_("beim Hersteller gelistet")), ("series_listed", N_("nur die Serie gelistet")), ("discontinued", N_("nicht mehr im Programm")))),
    Filter("min_w", "number", POWER, N_("Leistung von"), "W"),
    Filter("max_w", "number", POWER, N_("Leistung bis"), "W"),
    Filter("min_eff", "number", POWER, N_("Wirkungsgrad ab"), "%"),
    Filter("min_len", "number", SIZE, N_("Länge von"), "mm"),
    Filter("max_len", "number", SIZE, N_("Länge bis"), "mm"),
    Filter("min_wid", "number", SIZE, N_("Breite von"), "mm"),
    Filter("max_wid", "number", SIZE, N_("Breite bis"), "mm"),
    Filter("max_thick", "number", SIZE, N_("Dicke bis"), "mm"),
    Filter("max_kg", "number", SIZE, N_("Gewicht bis"), "kg"),
    Filter("technology", "multi", CELLS, N_("Zelltechnik"), labels=TECHNOLOGIES),
    Filter("cut", "multi", CELLS, N_("Zellschnitt"), labels=CUTS),
    Filter("cells", "multi", CELLS, N_("Anzahl der Zellen")),
    Filter("bifacial", "choice", CELLS, N_("Bifazial"), labels=(("yes", N_("ja")), ("no", N_("nein")))),
    Filter("min_bifaciality", "number", CELLS, N_("Bifazialität ab"), "%"),
    Filter("cell_color", "multi", LOOK, N_("Farbe der Zellen"), labels=COLORS),
    Filter("frame_color", "multi", LOOK, N_("Farbe des Rahmens"), labels=COLORS),
    Filter("back_color", "multi", LOOK, N_("Farbe der Rückseite"), labels=COLORS),
    Filter("min_transmission", "number", LOOK, N_("Lichtdurchlässigkeit ab"), "%"),
    Filter("back", "choice", BUILD, N_("Rückseite"), labels=(("glass", N_("Glas-Glas")), ("backsheet", N_("Glas-Folie")))),
    Filter("min_front_pa", "number", BUILD, N_("Drucklast (Schnee) ab"), "Pa"),
    Filter("min_back_pa", "number", BUILD, N_("Soglast (Wind) ab"), "Pa"),
    Filter("vmax", "multi", BUILD, N_("Systemspannung in V")),
    Filter("laminated", "flag", BUILD, N_("Verbundsicherheitsglas")),
    Filter("overhead", "flag", BUILD, N_("über Kopf zugelassen")),
    Filter("fire_a", "flag", BUILD, N_("Brandklasse A")),
    # Of two (negative) coefficients the one nearer to zero is the better: a lower limit
    Filter("min_tc", "number", WARRANTY, N_("Temperaturkoeffizient ab"), "%/K"),
    Filter("min_product_years", "number", WARRANTY, N_("Produktgarantie ab"), N_("Jahre")),
    Filter("min_power_years", "number", WARRANTY, N_("Leistungsgarantie ab"), N_("Jahre")),
    Filter("min_power_end", "number", WARRANTY, N_("Garantierte Leistung am Ende ab"), "%"),
    Filter("max_degradation", "number", WARRANTY, N_("Alterung je Jahr bis"), "%"),
    Filter("min_low_light", "number", WARRANTY, N_("Wirkungsgrad bei schwachem Licht ab"), "%"),
    Filter("cert_salt", "flag", CERTIFICATES, N_("Salznebel")),
    Filter("cert_ammonia", "flag", CERTIFICATES, N_("Ammoniak (Stall)")),
    Filter("cert_sand", "flag", CERTIFICATES, N_("Sand und Staub")),
    Filter("cert_pid", "flag", CERTIFICATES, N_("PID-beständig")),
    Filter("cert_letid", "flag", CERTIFICATES, N_("LeTID-geprüft")),
    Filter("status", "flag", SHEET, N_("nur geprüfte Werte"), sent="ok"),
    Filter("with_link", "flag", SHEET, N_("nur mit Link zum Datenblatt")),
)
BY_NAME = {item.name: item for item in FILTERS}
# What a catalog without the answer about its filters takes
BASIC = ("min_w", "max_w")

# The columns of the hits, each up- and downwards
SORT_KEYS = ("manufacturer", "series", "model", "pmax_w", "efficiency_pct", "size", "weight_kg", "status", "datasheet_date")
# Where there are no columns to click
SORTS = (
    ("manufacturer", N_("Hersteller")),
    ("-pmax_w", N_("höchste Leistung")),
    ("-efficiency_pct", N_("höchster Wirkungsgrad")),
    ("size", N_("kleinste Fläche")),
    ("weight_kg", N_("geringstes Gewicht")),
    ("-datasheet_date", N_("neuestes Datenblatt")),
)


def _options(item: Filter, stated: Any) -> list[dict[str, Any]]:
    words = dict(item.labels)
    if item.kind == "choice":
        return [{"value": value, "label": t(label), "count": None} for value, label in item.labels]
    found = []
    for option in stated[:MAX_OPTIONS] if isinstance(stated, list) else []:
        value = option.get("value") if isinstance(option, dict) else None
        if not isinstance(value, str) or not 0 < len(value) <= MAX_LENGTH:
            continue
        label, count = option.get("label"), option.get("count")
        shown = t(words[value]) if value in words else label[:MAX_LENGTH] if isinstance(label, str) and label else value
        found.append({"value": value, "label": shown, "count": count if type(count) is int else None})
    return found


def offered(answer: dict[str, Any] | None) -> dict[str, Any]:
    """The filters and sorts to show, from the catalog's answer about them (None: it has none)."""
    entries = [{"name": name} for name in BASIC] if answer is None else answer.get("filters")
    stated = {entry["name"]: entry for entry in entries if isinstance(entry, dict) and isinstance(entry.get("name"), str)} if isinstance(entries, list) else {}
    filters = []
    for item in FILTERS:
        if item.name not in stated:
            continue
        options = _options(item, stated[item.name].get("options"))
        if item.kind in ("multi", "choice") and not options:
            continue
        filters.append({"name": item.name, "kind": item.kind, "group": t(item.group), "label": t(item.label), "unit": t(item.unit) if item.unit else "", "options": options})
    known = answer.get("sorts") if answer else None
    sorts = [{"value": value, "label": t(label)} for value, label in SORTS if isinstance(known, list) and value.lstrip("-") in known]
    return {"filters": filters, "sorts": sorts, "sortable": [key for key in SORT_KEYS if isinstance(known, list) and key in known], "needs_text": answer is None}


def _value(item: Filter, text: str) -> str:
    match item.kind:
        case "number":
            number = float(text.replace(",", "."))
            if not math.isfinite(number) or abs(number) > MAX_NUMBER:
                raise ValueError(item.name)
            return f"{number:g}" if abs(number) < 1e5 else str(int(number))
        case "choice" if text not in dict(item.labels):
            raise ValueError(item.name)
        case "flag":
            return item.sent
    if not 0 < len(text) <= MAX_LENGTH or not text.isprintable():
        raise ValueError(item.name)
    return text


def read(query: Iterable[tuple[str, str]]) -> dict[str, str | list[str]]:
    """The filters of a request as the catalog takes them; ValueError where one is unknown or its value unusable."""
    chosen: dict[str, list[str]] = {}
    for name, text in query:
        item = BY_NAME.get(name)
        if item is None:
            raise ValueError(name)
        values = chosen.setdefault(name, [])
        value = _value(item, text)
        if value not in values:
            values.append(value)
        if len(values) > (MAX_VALUES if item.kind == "multi" else 1):
            raise ValueError(name)
    return {name: values if BY_NAME[name].kind == "multi" else values[0] for name, values in chosen.items()}


def sort_key(sort: str) -> str:
    """A sort order Sunflow knows; ValueError for any other."""
    if sort.removeprefix("-") not in SORT_KEYS:
        raise ValueError(sort)
    return sort
