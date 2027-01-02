"""Draw "A day with Sunflow" for the start pages of the documentation (docs/images/day*.svg).

    PYTHONPATH=backend backend/.venv/bin/python tools/day_picture.py

Weather, prices and consumption are an example; the plan comes from Sunflow's own optimizer. Written per
language, for light and dark and for wide and narrow screens. The sentences about the four moments (TEXT,
MOMENTS) describe this plan: read them against the picture after changing the day or the optimizer.
"""

from datetime import UTC, datetime, timedelta
import math
from pathlib import Path

from sunflow.planning.optimizer import BatterySpec, FlexLoad, Settings, SlotInput, optimize

ROOT = Path(__file__).resolve().parent.parent
START = datetime(2027, 4, 14, 0, tzinfo=UTC); Q = timedelta(minutes=15); SLOTS = 96
def curve(points, h):
    for (a, x), (b, y) in zip(points, points[1:]):
        if a <= h <= b:
            s = (h - a) / (b - a); s = s * s * (3 - 2 * s)
            return x + (y - x) * s
    return points[-1][1]
PRICE = [(0, .27), (1.5, .215), (4.5, .205), (6.5, .36), (8, .385), (10, .27), (12.5, .19), (14.5, .195), (17, .33), (19, .43), (20.5, .40), (22.5, .30), (24, .27)]
LOAD = [(0, 260), (5, 250), (6, 700), (7.2, 1500), (9, 500), (11.5, 500), (12.5, 1000), (14, 450), (17, 650), (18.5, 1700), (20, 1000), (22, 600), (24, 260)]
def pv(h, peak):
    rise, fall = 7.0, 19.5
    if not rise < h < fall: return 0.0
    return peak * math.sin(math.pi * (h - rise) / (fall - rise)) ** 1.6
def planned_day():
    """The first of two days, planned by Sunflow's own optimizer: what the picture shows is what the planner does."""
    slots = []
    for i in range(2 * SLOTS):
        h = (i % SLOTS) / 4 + .125; peak = 6600 if i < SLOTS else 3000
        slots.append(SlotInput(start=START + i * Q, pv_w=pv(h, peak), load_w=curve(LOAD, h), price=round(curve(PRICE, h), 3), feed_in=0.08))
    bat = BatterySpec(capacity_wh=10000, soc_wh=1300, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)
    def win(a, b): return [a * 4 <= i < b * 4 for i in range(2 * SLOTS)]
    loads = [
        FlexLoad(name="car", energy_wh=15000, max_power_w=7400, available=win(0, 18), uses_battery=False, restart_wh=50, min_power_w=1380),
        FlexLoad(name="water", energy_wh=4000, max_power_w=2000, available=win(0, 18), uses_battery=False, on_off=True),
        FlexLoad(name="washer", energy_wh=1200, max_power_w=800, available=win(8, 18), on_off=True),
    ]
    plan = optimize(slots, bat, Settings(wear_ct_per_kwh=3.0), loads)
    return [
        dict(pv=s.pv_w, load=s.load_w, price=s.price, dis=s.discharge_w, soc=s.soc_wh / bat.capacity_wh, imp=s.import_w, **s.flex_w)
        for s in plan.slots[:SLOTS]
    ]


THEMES = {
    "light": dict(bg="#ffffff", card="#f5f7fa", line="#d8dee4", text="#1b1f24", muted="#59636e", pv="#eb6834", grid="#2a78d6", bat="#1baf7a",
        water="#eda100", car="#6250d6", wash="#e87ba4", house="#8c959f", badge="#1b1f24", on_badge="#ffffff", guide="#1b1f24",
        sky=["#20305c", "#33497f", "#f6b58a", "#cfe6fb", "#bfe0fb", "#cfe6fb", "#f3a684", "#3a477f", "#20305c"], sun="#f59e0b", soft=.16, lane="#eef4fc"),
    "dark": dict(bg="#0f1419", card="#171c22", line="#2d3640", text="#e6edf3", muted="#9ba7b4", pv="#f0804d", grid="#4c9be8", bat="#2fb983",
        water="#e0a21b", car="#9085e9", wash="#e0709a", house="#7d8792", badge="#e6edf3", on_badge="#0f1419", guide="#e6edf3",
        sky=["#0b1020", "#131c38", "#6b4130", "#1d3a57", "#21466b", "#1d3a57", "#6a3b30", "#161d3a", "#0b1020"], sun="#ffc44d", soft=.24, lane="#141e28"),
}
SKY_AT = [0, .2, .3, .42, .54, .68, .81, .9, 1]
TEXT = {
    "de": dict(
        title="Ein Tag mit Sunflow", sub="Oben, was Sunflow kommen sieht. Unten, was es daraus macht.",
        sees="Sunflow sieht voraus", does="… und macht das Beste daraus",
        sun="Sonne", sun2="Prognose je Dachfläche", price="Strompreis", price2="je Viertelstunde", house="Haushalt", house2="gelernt",
        bat="Speicher", bat2="Ladestand", car="Auto", car2="bis 18 Uhr geladen", water="Warmwasser", water2="bis 18 Uhr warm", wash="Waschmaschine", wash2="bis 18 Uhr fertig",
        grid="Netzbezug", grid2="was übrig bleibt", ct="ct", solar="nur Sonne", none="Ab 6 Uhr nichts mehr aus dem Netz", hour="{h} Uhr",
        cards=[("Nur das Nötige", ["Billiger Strom, aber bald", "Sonne: Der Speicher lädt", "nur, was bis dahin fehlt."]),
               ("Teurer Morgen", ["Alle stehen auf und Strom", "wird teuer: Das Haus lebt", "aus dem Speicher."]),
               ("Sonne satt", ["Auto, Wasser und Wäsche", "nehmen die Sonne, und der", "Speicher wird auch voll."]),
               ("Teurer Abend", ["Kochen, Licht, Fernsehen:", "Die Sonne vom Mittag", "reicht bis in die Nacht."])],
        foot=["Plant bis 4 Tage voraus", "Lernt dein Haus kennen", "Läuft in Home Assistant", "Steuert nur auf Wunsch"],
        note="Beispieltag, mit dem Planer von Sunflow berechnet."),
    "en": dict(
        title="A day with Sunflow", sub="Above, what Sunflow sees coming. Below, what it makes of it.",
        sees="Sunflow looks ahead", does="… and makes the most of it",
        sun="Sun", sun2="forecast per roof", price="Electricity price", price2="per quarter of an hour", house="Household", house2="learned",
        bat="Battery", bat2="state of charge", car="Car", car2="charged by 18:00", water="Hot water", water2="hot by 18:00", wash="Laundry", wash2="done by 18:00",
        grid="From the grid", grid2="what is left", ct="ct", solar="all solar", none="Nothing from the grid after 6:00", hour="{h}:00",
        cards=[("Just enough", ["Cheap power, but soon", "sun: the battery charges", "only what is missing."]),
               ("Pricey morning", ["Everyone gets up, power", "gets expensive: the house", "runs on the battery."]),
               ("Plenty of sun", ["Car, water and laundry", "take the sun, and the", "battery fills up as well."]),
               ("Pricey evening", ["Cooking, lights, TV:", "the midday sun lasts", "into the night."])],
        foot=["Plans up to 4 days ahead", "Learns your home", "Runs in Home Assistant", "Controls on request"],
        note="Example day, computed with Sunflow's planner."),
}
ICONS = {  # 24 grid, outlines
    "sun": '<circle class="f" cx="12" cy="12" r="4"/><path d="M12 2.5V5M12 19v2.5M2.5 12H5M19 12h2.5M5.3 5.3l1.8 1.8M16.9 16.9l1.8 1.8M5.3 18.7l1.8-1.8M16.9 7.1l1.8-1.8"/>',
    "price": '<circle class="f" cx="12" cy="12" r="8.5"/><path d="M15.5 8.6a4.6 4.6 0 1 0 0 6.8M6.8 10.8h6M6.8 13.2h6"/>',
    "house": '<path class="f" d="M4 11.5 12 4.5l8 7V20H4z"/><path d="M10 20v-5.5h4V20"/>',
    "bat": '<rect class="f" x="6" y="6" width="12" height="14.5" rx="2"/><path d="M10 3.5h4M12.7 9.5 10 13.5h4l-2.7 4"/>',
    "car": '<path class="f" d="M3.5 16.5v-4l2-1 1.8-4.2h9.4l1.8 4.2 2 1v4z"/><path d="M5.5 11.5h13"/><circle class="b" cx="7.5" cy="16.8" r="1.9"/><circle class="b" cx="16.5" cy="16.8" r="1.9"/>',
    "water": '<path class="f" d="M12 3.5c3.6 4.4 5.8 7.2 5.8 10.4a5.8 5.8 0 0 1-11.6 0C6.2 10.700 8.400 7.900 12 3.500z"/><path d="M9.300 14.300a2.800 2.800 0 0 0 2.700 2.700"/>',
    "wash": '<rect class="f" x="4.5" y="3.5" width="15" height="17" rx="2"/><circle cx="12" cy="13.500" r="4.200"/><path d="M7.500 6.800h2M15 6.800h1.500M8.600 13.300c1.200-1 2.200-1 3.400 0s2.200 1 3.400 0"/>',
    "grid": '<path class="f" d="M9 21 12 4l3 17"/><path d="M6.500 8.500h11M8 13h8M9.700 17h4.600M6.500 8.500v2M17.500 8.500v2"/>',
}
DAY = planned_day()
MOMENTS = (4.5, 7.25, 11.25, 19.25)
def r(v): return f"{v:.1f}".rstrip("0").rstrip(".")
def blocks(key, least=50):
    """Runs of slots in which the consumer draws."""
    runs, start = [], None
    for i in range(97):
        on = i < 96 and DAY[i][key] > least
        if on and start is None: start = i
        if not on and start is not None: runs.append((start, i)); start = None
    return runs
def solar(s0, s1):
    """The home draws nothing from the grid or the battery in these slots."""
    return all(DAY[i]["imp"] < 20 and DAY[i]["dis"] < 20 for i in range(s0, s1))

def draw(lang, theme, narrow=False):
    """Wide for a page, narrow (labels above their rows, cards below each other) for a phone."""
    c, t, o = THEMES[theme], TEXT[lang], []
    a = o.append
    W, PAD = (640, 26) if narrow else (1200, 40)
    GUT, RIGHT = (PAD, W - PAD) if narrow else (292, W - PAD)
    small, normal = (19, 23) if narrow else (16, 21)
    def X(h): return GUT + (RIGHT - GUT) * h / 24
    def area(values, top, height, peak, closed=True):
        pts = [(X(i / 4 + .125), top + height - height * min(v / peak, 1)) for i, v in enumerate(values)]
        pts = [(X(0), pts[0][1]), *pts, (X(24), pts[-1][1])]
        d = "M" + "L".join(f"{r(x)} {r(y)}" for x, y in pts)
        return d + (f"L{r(X(24))} {r(top + height)}L{r(X(0))} {r(top + height)}Z" if closed else "")
    def text(x, y, s, size=20, fill="text", weight=400, anchor="start", halo=None):
        edge = f' stroke="{halo}" stroke-width="5" stroke-linejoin="round" paint-order="stroke"' if halo else ""
        a(f'<text x="{r(x)}" y="{r(y)}" font-size="{size}" font-weight="{weight}" fill="{c.get(fill, fill)}" text-anchor="{anchor}"{edge}>{s}</text>')
    def icon(key, x, y, colour, size=34):
        q = chr(34)
        shape = ICONS[key].replace(f"class={q}f{q}", f"fill={q}{c[colour]}{q} fill-opacity={q}.18{q}").replace(f"class={q}b{q}", f"fill={q}{c['bg']}{q}")
        a(f'<g transform="translate({r(x)} {r(y)}) scale({size / 24:.3f})" fill="none" stroke="{c[colour]}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{shape}</g>')
    def row(key, colour, y, height):
        """The label of a row that would start at y; returns where the row starts."""
        if narrow:
            icon(key, PAD, y, colour, 32)
            a(f'<text x="{PAD + 42}" y="{r(y + 23)}" font-size="{normal}" font-weight="600" fill="{c["text"]}">{t[key]}<tspan dx="10" font-size="{small}" font-weight="400" fill="{c["muted"]}">{t[key + "2"]}</tspan></text>')
            return y + 42
        m = y + height / 2
        icon(key, PAD, m - 18, colour); text(PAD + 46, m - 1, t[key], normal, weight=600); text(PAD + 46, m + 19, t[key + "2"], small, "muted")
        return y
    def number(x, y, k, size=16):
        a(f'<circle cx="{r(x)}" cy="{r(y)}" r="{size}" fill="{c["badge"]}" stroke="{c["bg"]}" stroke-width="3"/>'); text(x, y + size * .41, str(k + 1), size + 3, "on_badge", 700, "middle")
    labels = []
    y = 34
    a(f'<g transform="translate({PAD} {y}) scale(.25)"><use href="#logo"/></g>')
    text(PAD + 80, y + 31, t["title"], 36 if narrow else 38, weight=700)
    if narrow:
        for n, part in enumerate(t["sub"].split(". ")): text(PAD, y + 96 + n * 28, part.rstrip(".") + ".", 21, "muted")
        y += 148
    else:
        text(PAD + 80, y + 62, t["sub"], 21, "muted"); y += 92
    text(PAD, y + 20, t["sees"], normal + 1, "text", 700)
    # The sky of the day with the PV forecast as its hill
    sky_h = 168
    sky = row("sun", "pv", y + 34, sky_h)
    a(f'<clipPath id="sky"><rect x="{GUT}" y="{r(sky)}" width="{RIGHT - GUT}" height="{sky_h}" rx="14"/></clipPath><g clip-path="url(#sky)"><rect x="{GUT}" y="{r(sky)}" width="{RIGHT - GUT}" height="{sky_h}" fill="url(#skyfill)"/>')
    for sx, sy, sr in ((.8, 40, 1.6), (1.9, 84, 1.2), (2.7, 34, 1.3), (3.9, 64, 1.7), (5.1, 42, 1.1), (1.3, 122, 1.2), (3.2, 108, 1.3), (21.6, 40, 1.4), (22.4, 82, 1.3), (23.3, 46, 1.7), (22.9, 120, 1.1)):
        a(f'<circle cx="{r(X(sx))}" cy="{r(sky + sy)}" r="{sr}" fill="#fff" opacity=".75"/>')
    peak = max(s["pv"] for s in DAY) * 1.72; pv = [s["pv"] for s in DAY]
    daylight = "L".join(f"{r(X(i / 4 + .125))} {r(sky + sky_h - sky_h * v / peak)}" for i, v in enumerate(pv) if v > 0)
    a(f'<path d="{area(pv, sky, sky_h, peak)}" fill="url(#pvfill)"/><path d="M{daylight}" fill="none" stroke="{c["pv"]}" stroke-width="3" stroke-linecap="round"/>')
    noon, high = X(13.25), sky + 36
    a(f'<g stroke="{c["sun"]}" stroke-width="3" stroke-linecap="round">' + "".join(f'<path d="M{r(noon)} {r(high - 18)}v-6" transform="rotate({k * 45} {r(noon)} {r(high)})"/>' for k in range(8)) + f'</g><circle cx="{r(noon)}" cy="{r(high)}" r="12.5" fill="{c["sun"]}"/></g>')
    # Price
    ph = 80
    py = row("price", "grid", sky + sky_h + 14, ph)
    low, top = min(s["price"] for s in DAY), max(s["price"] for s in DAY)
    def share(h): return (DAY[int(h * 4)]["price"] - low) / (top - low)
    def bar(v): return 12 + (ph - 36) * v
    step, gap = .25, .5 if narrow else .8
    for k in range(round(24 / step)):
        n = round(step * 4); v = sum(share(k * step + q / 4) for q in range(n)) / n
        a(f'<rect x="{r(X(k * step) + gap)}" y="{r(py + ph - bar(v))}" width="{r((RIGHT - GUT) / 24 * step - 2 * gap)}" height="{r(bar(v))}" rx="1.5" fill="{c["grid"]}" opacity="{.28 + .72 * v:.2f}"/>')
    for h in (4.25, 13, 19):
        labels.append((X(h if h > 5 else 3.6), py + ph - bar(share(h)) - 8, f'{round(DAY[int(h * 4)]["price"] * 100)} {t["ct"]}', "middle", c["bg"]))
    # Household
    hh = 48
    hy = row("house", "house", py + ph + 16, hh); load = [s["load"] for s in DAY]
    a(f'<path d="{area(load, hy, hh, 1800)}" fill="{c["house"]}" fill-opacity=".28"/><path d="{area(load, hy, hh, 1800, False)}" fill="none" stroke="{c["house"]}" stroke-width="2.5"/>')
    my = hy + hh + 24
    a(f'<path d="M{PAD} {r(my)}H{RIGHT}" stroke="{c["line"]}" stroke-width="2"/>')
    text(PAD, my + 36, t["does"], normal + 1, "text", 700)
    # Battery
    bh, soc = 96, [s["soc"] for s in DAY]
    by = row("bat", "bat", my + 52, bh)
    a(f'<rect x="{GUT}" y="{r(by)}" width="{RIGHT - GUT}" height="{bh}" rx="12" fill="{c["bat"]}" fill-opacity=".09"/>')
    a(f'<clipPath id="bat"><rect x="{GUT}" y="{r(by)}" width="{RIGHT - GUT}" height="{bh}" rx="12"/></clipPath><g clip-path="url(#bat)"><path d="{area(soc, by, bh, 1.08)}" fill="{c["bat"]}" fill-opacity=".42"/><path d="{area(soc, by, bh, 1.08, False)}" fill="none" stroke="{c["bat"]}" stroke-width="3.5"/></g>')
    def level(h): return by + bh - bh * soc[int(h * 4)] / 1.08
    labels.append((X(5.2), level(5) - 10, f"{round(soc[19] * 100)} %", "middle", None))
    labels.append((X(8.05), level(8) - 12, f"{round(min(soc[28:36]) * 100)} %", "middle", None))
    labels.append((X(16.9), by + 34, "100 %", "middle", None))
    labels.append((X(23.7), level(23.7) + 26, f"{round(soc[95] * 100)} %", "end", None))
    # Consumers: when they run and with what
    ly, lh, rows = by + bh + 14, 40, []
    for key, colour in (("car", "car"), ("water", "water"), ("washer", "wash")):
        ly = row(colour, colour, ly, lh)
        rows.append((ly, lh))
        a(f'<rect x="{GUT}" y="{r(ly)}" width="{RIGHT - GUT}" height="{lh}" rx="10" fill="{c["card"]}"/>')
        for s0, s1 in blocks(key):
            kwh = sum(DAY[i][key] for i in range(s0, s1)) / 4000
            amount = f"{kwh:.1f}".removesuffix(".0")
            a(f'<rect x="{r(X(s0 / 4))}" y="{r(ly + 4)}" width="{r(X(s1 / 4) - X(s0 / 4))}" height="{lh - 8}" rx="8" fill="{c[colour]}"/>')
            labels.append((X(s1 / 4) + 12, ly + 26, f'{amount.replace(".", ",") if lang == "de" else amount} kWh' + (f', {t["solar"]}' if solar(s0, s1) else ""), "start", c["card"]))
        ly += lh + 10
    # What is left from the grid
    gh = 42
    gy = row("grid", "grid", ly, gh)
    a(f'<rect x="{GUT}" y="{r(gy)}" width="{RIGHT - GUT}" height="{gh}" rx="10" fill="{c["grid"]}" fill-opacity=".08"/><clipPath id="grid"><rect x="{GUT}" y="{r(gy)}" width="{RIGHT - GUT}" height="{gh}" rx="10"/></clipPath><g clip-path="url(#grid)">')
    most = max(s["imp"] for s in DAY)
    for i, s in enumerate(DAY):
        if s["imp"] > 20: a(f'<rect x="{r(X(i / 4))}" y="{r(gy + gh - (gh - 4) * (s["imp"] / most) ** .6)}" width="{r((RIGHT - GUT) / 96 + .4)}" height="{gh}" fill="{c["grid"]}"/>')
    a("</g>"); labels.append((X(7.7), gy + 27, t["none"], "start", c["lane"]))
    for h in range(0, 25, 3):
        text(X(h), gy + gh + 24, str(h), small, "muted", 400, "start" if h == 0 else "end" if h == 24 else "middle")
    for h in MOMENTS:
        spans = ((sky, sky_h), (py, ph), (hy, hh), (by, bh), *rows, (gy, gh)) if narrow else ((sky, gy + gh - sky),)
        a(f'<path d="{"".join(f"M{r(X(h))} {r(top_y)}v{r(height)}" for top_y, height in spans)}" stroke="{c["guide"]}" stroke-width="1.5" stroke-dasharray="2 6" stroke-linecap="round" opacity=".55"/>')
    for x, ty, s, anchor, halo in labels: text(x, ty, s, 17, "text", 600, anchor, halo)
    for k, h in enumerate(MOMENTS): number(X(h), sky, k)
    # The moments in words, then what makes Sunflow Sunflow
    columns = 1 if narrow else 4
    cy, cw = gy + gh + 50, (W - 2 * PAD - (columns - 1) * 16) / columns
    ch = 92 if narrow else 132
    for k, (title, lines) in enumerate(t["cards"]):
        cx, top_y = PAD + (k % columns) * (cw + 16), cy + (k // columns) * (ch + 12)
        a(f'<rect x="{r(cx)}" y="{r(top_y)}" width="{r(cw)}" height="{ch}" rx="14" fill="{c["card"]}" stroke="{c["line"]}"/>')
        number(cx + 30, top_y + 29, k, 15); text(cx + 54, top_y + 36, title, normal - 1, weight=700)
        if narrow:
            words, lines = " ".join(lines).split(), [""]
            for w in words:
                if len(lines[-1]) + len(w) > 50: lines.append("")
                lines[-1] = f"{lines[-1]} {w}".strip()
            for n, line in enumerate(lines): text(cx + 54, top_y + 61 + n * 21, line, 17.5, "muted")
        else:
            for n, line in enumerate(lines): text(cx + 16, top_y + 66 + n * 23, line, 16.5, "muted")
    fy = cy + -(-4 // columns) * (ch + 12) + 8
    columns = 2 if narrow else 4; fw = (W - 2 * PAD - (columns - 1) * 16) / columns
    for k, s in enumerate(t["foot"]):
        x, ty = PAD + (k % columns) * (fw + 16), fy + (k // columns) * 34
        a(f'<path d="M{r(x + 4)} {r(ty + 17)}l6 6 11-12" fill="none" stroke="{c["bat"]}" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"/>'); text(x + 32, ty + 24, s, 17, weight=600)
    ny = fy + (4 // columns) * 34 + 26
    text(PAD, ny, t["note"], 15, "muted")
    H = round(ny + 24)
    logo = (ROOT / "brand/sunflow.svg").read_text(); logo = logo[logo.index(">") + 1:logo.rindex("</svg>")]
    defs, mark = logo[:logo.index("</defs>")], logo[logo.index("</defs>") + 7:]
    stops = "".join(f'<stop offset="{p}" stop-color="{s}"/>' for p, s in zip(SKY_AT, c["sky"]))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="{t["title"]}" font-family="system-ui,-apple-system,Segoe UI,Roboto,Helvetica Neue,Arial,sans-serif">'
        f'{defs}<g id="logo">{mark}</g><linearGradient id="skyfill">{stops}</linearGradient><linearGradient id="pvfill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["sun"]}" stop-opacity=".95"/><stop offset="1" stop-color="{c["pv"]}" stop-opacity=".55"/></linearGradient></defs>'
        f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="22" fill="{c["bg"]}" stroke="{c["line"]}" stroke-width="2"/>{"".join(o)}</svg>\n')


def main():
    for lang, folder in (("de", "docs/images"), ("en", "docs/images/en")):
        for theme, ending in (("light", ""), ("dark", "-dark")):
            for narrow, width in ((False, ""), (True, "-narrow")):
                (ROOT / folder / f"day{width}{ending}.svg").write_text(draw(lang, theme, narrow))


if __name__ == "__main__":
    main()
