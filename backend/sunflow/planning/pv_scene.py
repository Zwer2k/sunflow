"""The property scene's shading as a stand-in for sun positions never measured.

The correction learned by the sun's position (pv_sun) knows a cell of the sky only once the sun
stood there on a clear hour: learned since autumn, it knows nothing of the high summer sun, and
falls back to the plane's usual factor. The scene knows what shades the modules from every
direction. Here the two are compared on the measurements, in shadow mode: bands of the sky are
kept from the learning, and the hours in them are predicted once with the usual fallback and once
with the scene's shading. Only where the scene is closer may planning use it later.
"""

from datetime import datetime, timedelta, tzinfo
from typing import Any

from .pv_sun import FACTOR_RANGE, MIN_DAYS_TO_PLAN, MIN_FORECAST_WH, PRIOR_WH, Sample, _cell, _hour_fit, fit

# Share of its unshaded power per sun cell, with leaves on the trees and without (config/shading.py: plane_power)
PlaneModel = dict[tuple[int, int], tuple[float, float]]

# Clear hours and levels of the sun's height it takes to compare at all
MIN_CLEAR_HOURS = 30
MIN_LEVELS = 6
MIN_FOLD_HOURS = 10
# A plane taken as new: from a start every so many days, learned again each week of its first days
YOUNG_START_EVERY = timedelta(days=30)
YOUNG_WEEK = timedelta(days=7)
YOUNG_SPAN = timedelta(days=MIN_DAYS_TO_PLAN)


def leaves_on(moment: datetime, latitude: float) -> bool:
    """Whether deciduous trees carry leaves: May to October in the north, November to April in the south."""
    return (moment.month in range(5, 11)) == (latitude >= 0)


def scene_share(model: PlaneModel, sample: Sample, latitude: float) -> float | None:
    """The share of its unshaded power the scene gives the plane at a sample's sun position; None where the scene was not computed."""
    shares = model.get(_cell(sample.elevation, sample.azimuth))
    return None if shares is None else shares[0 if leaves_on(sample.start, latitude) else 1]


def _clamp(factor: float) -> float:
    return min(max(factor, FACTOR_RANGE[0]), FACTOR_RANGE[1])


def compare(samples: list[Sample], model: PlaneModel, latitude: float) -> dict[str, Any] | None:
    """How well the scene's shading stands in for sun heights never measured, against the usual fallback.

    Twice a third of the sun's heights is kept from the learning, the lowest (where shade is
    longest) and the highest. The clear hours in it are predicted from the rest: with the learned
    correction's fallback, and with the scene's share of light scaled to what the plane delivered
    where it was measured. Mean absolute errors in Wh per hour; None with too little to compare.
    """
    clear = [s for s in samples if s.clear and s.forecast_wh >= MIN_FORECAST_WH and scene_share(model, s, latitude) is not None]
    levels = sorted({_cell(s.elevation, s.azimuth)[0] for s in clear})
    if len(clear) < MIN_CLEAR_HOURS or len(levels) < MIN_LEVELS:
        return None
    third = -(-len(levels) // 3)
    folds = []
    for part, held in (("low", set(levels[:third])), ("high", set(levels[-third:]))):
        test = [s for s in clear if _cell(s.elevation, s.azimuth)[0] in held]
        train = [s for s in samples if _cell(s.elevation, s.azimuth)[0] not in held]
        known = [s for s in train if s.clear and s.forecast_wh >= MIN_FORECAST_WH and scene_share(model, s, latitude) is not None]
        if len(test) < MIN_FOLD_HOURS or not known:
            continue
        learned = fit(train)
        usual = learned.by_class.get(True, learned.overall)
        scale = _scale(known, model, latitude, usual)
        fallback = sum(abs(s.forecast_wh * learned.factor(s.elevation, s.azimuth, True) - s.actual_wh) for s in test)
        scene = sum(abs(s.forecast_wh * _clamp(scale * (scene_share(model, s, latitude) or 0.0)) - s.actual_wh) for s in test)
        folds.append({"part": part, "hours": len(test), "fallback": fallback, "scene": scene, "measured": sum(s.actual_wh for s in test)})
    hours = sum(fold["hours"] for fold in folds)
    if not hours:
        return None
    return {
        "hours": hours,
        "fallback": round(sum(fold["fallback"] for fold in folds) / hours, 1),
        "scene": round(sum(fold["scene"] for fold in folds) / hours, 1),
        "measured_mean": round(sum(fold["measured"] for fold in folds) / hours, 1),
        "folds": [
            {"part": fold["part"], "hours": fold["hours"], "fallback": round(fold["fallback"] / fold["hours"], 1), "scene": round(fold["scene"] / fold["hours"], 1)}
            for fold in folds
        ],
    }


def _scale(known: list[Sample], model: PlaneModel, latitude: float, usual: float) -> float:
    """What the plane delivers of the forecast where the scene says it is unshaded: from the hours measured, else the usual factor."""
    return _clamp(
        (sum(s.actual_wh for s in known) + PRIOR_WH * usual)
        / (sum(s.forecast_wh * (scene_share(model, s, latitude) or 0.0) for s in known) + PRIOR_WH)
    )


def young(samples: list[Sample], model: PlaneModel, latitude: float, tz: tzinfo) -> dict[str, Any] | None:
    """How a plane would have been predicted in its first days, had it been new: with the scene and without.

    From a start every month of the history, the plane counts as new: each week of its first 60 days
    is predicted from the weeks before only, as the raw forecast, by the hour of day and by the sun's
    position as learned so far, by the scene's shading (scaled by what was measured so far), and by
    both (the learning where it measured the sun's cell, else the scene). Mean absolute errors in Wh
    per hour, also per week; None without a full span to look at.
    """
    if not samples:
        return None
    first, last = min(s.start for s in samples), max(s.start for s in samples)
    local = lambda moment: moment.astimezone(tz)  # noqa: E731
    names = ("raw", "by_hour", "by_sun", "scene", "both")
    weeks: list[dict[str, float]] = []
    starts = 0
    measured = 0.0
    start = first
    while start + YOUNG_SPAN <= last:
        starts += 1
        span = [s for s in samples if start <= s.start < start + YOUNG_SPAN]
        week = 0
        while (begin := start + week * YOUNG_WEEK) < start + YOUNG_SPAN:
            train = [s for s in span if s.start < begin]
            test = [s for s in span if begin <= s.start < begin + YOUNG_WEEK and s.forecast_wh >= MIN_FORECAST_WH]
            sun = fit(train)
            hours = _hour_fit(train, local)
            usual = sun.by_class.get(True, sun.overall) if train else 1.0
            known = [s for s in train if s.clear and s.forecast_wh >= MIN_FORECAST_WH and scene_share(model, s, latitude) is not None]
            scale = _scale(known, model, latitude, usual)

            def by_scene(s: Sample, sun: Any = sun, scale: float = scale) -> float:
                share = scene_share(model, s, latitude)
                return sun.factor(s.elevation, s.azimuth, s.clear) if share is None else _clamp(scale * share)

            def by_both(s: Sample, sun: Any = sun, by_scene: Any = by_scene) -> float:
                seen = (s.clear, *_cell(s.elevation, s.azimuth)) in sun.measured
                return sun.factor(s.elevation, s.azimuth, s.clear) if seen else by_scene(s)

            predict = {
                "raw": lambda s: 1.0,
                "by_hour": lambda s, hours=hours: hours.get((s.clear, local(s.start).hour), 1.0),
                "by_sun": lambda s, sun=sun: sun.factor(s.elevation, s.azimuth, s.clear),
                "scene": by_scene,
                "both": by_both,
            }
            while len(weeks) <= week:
                weeks.append(dict.fromkeys(("hours", *names), 0.0))
            sums = weeks[week]
            sums["hours"] += len(test)
            for name in names:
                sums[name] += sum(abs(s.forecast_wh * predict[name](s) - s.actual_wh) for s in test)
            measured += sum(s.actual_wh for s in test)
            week += 1
        start += YOUNG_START_EVERY
    hours = sum(w["hours"] for w in weeks)
    if not hours:
        return None
    return {
        "starts": starts,
        "hours": int(hours),
        **{name: round(sum(w[name] for w in weeks) / hours, 1) for name in names},
        "measured_mean": round(measured / hours, 1),
        "weeks": [
            {"week": at + 1, "hours": int(w["hours"]), **{name: round(w[name] / w["hours"], 1) for name in names}}
            for at, w in enumerate(weeks)
            if w["hours"]
        ],
    }
