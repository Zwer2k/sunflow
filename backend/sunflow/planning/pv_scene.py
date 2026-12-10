"""The property scene's shading as a stand-in for sun positions never measured.

The correction learned by the sun's position (pv_sun) knows a cell of the sky only once the sun
stood there on a clear hour: learned since autumn, it knows nothing of the high summer sun, and
falls back to the plane's usual factor. The scene knows what shades the modules from every
direction. Here the two are compared on the measurements, in shadow mode: bands of the sky are
kept from the learning, and the hours in them are predicted once with the usual fallback and once
with the scene's shading. Only where the scene is closer may planning use it later.
"""

from datetime import datetime
from typing import Any

from .pv_sun import FACTOR_RANGE, MIN_FORECAST_WH, PRIOR_WH, Sample, _cell, fit

# Share of its unshaded power per sun cell, with leaves on the trees and without (config/shading.py: plane_power)
PlaneModel = dict[tuple[int, int], tuple[float, float]]

# Clear hours and levels of the sun's height it takes to compare at all
MIN_CLEAR_HOURS = 30
MIN_LEVELS = 6
MIN_FOLD_HOURS = 10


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
        # What the plane delivers of the forecast where the scene says it is unshaded: from the hours measured
        scale = _clamp(
            (sum(s.actual_wh for s in known) + PRIOR_WH * usual)
            / (sum(s.forecast_wh * (scene_share(model, s, latitude) or 0.0) for s in known) + PRIOR_WH)
        )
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
