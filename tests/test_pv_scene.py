"""Tests for the property scene's shading as a stand-in for sun positions never measured."""

from datetime import UTC, datetime, timedelta

import pytest
from sunflow.config.shading import SiteShading, plane_power
from sunflow.planning.pv_scene import compare, leaves_on, young
from sunflow.planning.pv_sun import Sample

# Shade below 20 degrees takes 70 percent; above the plane is free
SHADED_BELOW = 20


def _share(elevation: float) -> float:
    return 0.3 if elevation < SHADED_BELOW else 1.0


def _samples() -> list[Sample]:
    """Clear hours over the sky: the plane delivers 90 percent of the forecast, less in the shade low down."""
    start = datetime(2026, 1, 1, tzinfo=UTC)
    samples = []
    for day in range(40):
        for step, elevation in enumerate(range(7, 62, 5)):
            for azimuth in (125, 175, 225):
                forecast = 400.0 + 20 * step
                samples.append(Sample(
                    start=start + timedelta(days=day, hours=step), forecast_wh=forecast, actual_wh=forecast * 0.9 * _share(elevation),
                    elevation=float(elevation), azimuth=float(azimuth), clear=True,
                ))
    return samples


def _model(share: object) -> dict[tuple[int, int], tuple[float, float]]:
    return {(e, a): (share(e * 5 + 2.5), share(e * 5 + 2.5)) for e in range(13) for a in range(36)}


def test_true_scene_beats_the_fallback_where_nothing_was_measured() -> None:
    """A scene that knows the shade predicts the sun heights kept from the learning far better than the plane's usual factor."""
    result = compare(_samples(), _model(_share), 50.0)

    assert result is not None
    low = next(fold for fold in result["folds"] if fold["part"] == "low")
    # Learned only above the shade, the fallback expects the full yield down there
    assert low["fallback"] > 150
    assert low["scene"] < 15
    assert result["scene"] < result["fallback"] / 3


def test_scene_without_the_shade_is_no_better() -> None:
    """A scene that misses what shades the plane gains nothing: the comparison tells."""
    result = compare(_samples(), _model(lambda elevation: 1.0), 50.0)

    assert result is not None
    assert result["scene"] > 0.8 * result["fallback"]


def test_too_little_to_compare() -> None:
    """A few clear hours or a narrow band of the sky give no verdict."""
    assert compare(_samples()[:20], _model(_share), 50.0) is None
    assert compare([s for s in _samples() if s.elevation < 25], _model(_share), 50.0) is None


@pytest.mark.parametrize(
    ("month", "latitude", "leaves"),
    [
        pytest.param(7, 50.0, True, id="summer-north"),
        pytest.param(1, 50.0, False, id="winter-north"),
        pytest.param(1, -35.0, True, id="summer-south"),
        pytest.param(7, -35.0, False, id="winter-south"),
    ],
)
def test_leaves_by_season_and_hemisphere(month: int, latitude: float, leaves: bool) -> None:
    """Deciduous trees carry leaves from May to October in the north, the other half of the year in the south."""
    assert leaves_on(datetime(2026, month, 15, tzinfo=UTC), latitude) is leaves


def test_shading_keeps_clipping_and_ageing() -> None:
    """The shading result keeps what inverters cut off and what age costs."""
    array = {"object": "house", "index": 0, "plane": "p", "modules": 1, "leaf_on": [[100]], "leaf_off": [[100]], "lost": [0],
             "kwp": 0.4, "yield_kwh": 350, "clipped_kwh": 12, "aged_kwh": 20}
    inverter = {"object": "inv", "device": "sofar", "ac_kw": 0.3, "dc_kwp": 0.4, "clipped_kwh": 12, "clipped_pct": 3.1}
    shading = SiteShading.model_validate({"key": "k", "computed": "2026-12-10T12:00:00+01:00", "cells": [[2, 13]], "arrays": [array], "inverters": [inverter]})

    assert (shading.arrays[0].clipped_kwh, shading.inverters[0].clipped_pct) == (12, 3.1)


def test_plane_power_from_the_strings_and_from_the_light() -> None:
    """A plane's power per sun cell comes from its strings as wired, by their modules; without strings from the light on its modules."""
    base = {"key": "k", "computed": "2026-12-10T12:00:00+01:00", "cells": [[2, 13], [5, 18]]}
    array = {"object": "house", "index": 0, "plane": "p", "modules": 2, "leaf_on": [[40, 100], [0, -1]], "leaf_off": [[80, 100], [60, -1]], "lost": [10, 20]}
    string = {"plane": "p", "optimizers": 0, "lost_light": 5, "lost_wired": 10, "lost_series": 10, "lost_optimized": 6}
    wired = SiteShading.model_validate(base | {"arrays": [array], "strings": [
        string | {"string": "inv:1", "modules": 3, "leaf_on": [30, 100], "leaf_off": [60, 100]},
        string | {"string": "inv:2", "modules": 1, "leaf_on": [70, 100], "leaf_off": [100, 100]},
    ]})
    light = SiteShading.model_validate(base | {"arrays": [array]})

    assert plane_power([wired], "p") == {(2, 13): (pytest.approx(0.4), pytest.approx(0.7)), (5, 18): (1.0, 1.0)}
    # Two modules by their light: the sun behind one of them brings it nothing
    assert plane_power([light], "p") == {(2, 13): (pytest.approx(0.2), pytest.approx(0.7)), (5, 18): (0.5, 0.5)}
    assert plane_power([wired, light], "other") is None


def _months() -> list[Sample]:
    """Three months of clear hours: the scene's shade low down, the sun climbing through the sky week by week."""
    start = datetime(2026, 3, 1, tzinfo=UTC)
    samples = []
    for day in range(90):
        # The sun's highest point climbs: the first weeks never see the high cells
        top = 22 + day // 3
        for step, elevation in enumerate(range(7, top, 5)):
            for azimuth in (125, 175, 225):
                forecast = 400.0 + 20 * step
                samples.append(Sample(
                    start=start + timedelta(days=day, hours=step), forecast_wh=forecast, actual_wh=forecast * 0.9 * _share(elevation),
                    elevation=float(elevation), azimuth=float(azimuth), clear=True,
                ))
    return samples


def test_a_new_plane_is_predicted_better_with_a_true_scene() -> None:
    """Taken as new, a plane's first weeks come closer with a scene that knows the shade than with the raw forecast or the learning alone."""
    result = young(_months(), _model(_share), 50.0, UTC)

    assert result is not None
    assert result["starts"] >= 1
    assert result["scene"] < result["raw"] / 3
    assert result["scene"] < result["by_sun"]
    # The first week has nothing learned: the scene is all there is
    first = result["weeks"][0]
    assert first["by_sun"] == first["raw"]
    assert first["scene"] < first["raw"]


def test_no_full_span_no_verdict() -> None:
    """A history shorter than the 60 days of a new plane gives nothing."""
    assert young(_months()[:300], _model(_share), 50.0, UTC) is None
