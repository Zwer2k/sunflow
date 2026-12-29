"""Tests for the PV correction by the sun's position."""

from datetime import UTC, datetime, timedelta
import math

import pytest
from sunflow.planning.pv_sun import backtest, fit, is_clear, samples_from
from sunflow.planning.sun import sun_position

LAT, LON = 51.3, 9.5
START = datetime(2025, 9, 1, tzinfo=UTC)


def _shaded(elevation: float, azimuth: float) -> bool:
    """A tree in the south-east: shade only when the sun is low there (winter mornings)."""
    return elevation < 20 and 120 <= azimuth <= 160


def _history(days: int) -> tuple[dict[datetime, float], dict[datetime, float]]:
    forecast, measured = {}, {}
    for hour in range(days * 24):
        start = START + timedelta(hours=hour)
        elevation, azimuth = sun_position(start + timedelta(minutes=30), LAT, LON)
        if elevation <= 0:
            continue
        clear_sky = 2000 * math.sin(math.radians(elevation))
        forecast[start] = clear_sky
        measured[start] = clear_sky * (0.3 if _shaded(elevation, azimuth) else 0.95)
    return forecast, measured


def test_learns_shade_by_sun_position_not_by_hour() -> None:
    """The shaded cells get a low factor, the rest stays near the overall one; the hour model cannot tell seasons apart."""
    forecast, measured = _history(200)
    samples = samples_from(forecast, measured, LAT, LON)

    correction = fit(samples)

    assert correction.factor(12, 140, clear=True) == pytest.approx(0.3, abs=0.12)
    assert correction.factor(40, 180, clear=True) == pytest.approx(0.95, abs=0.05)
    result = backtest(samples, UTC)
    assert result is not None
    # The last weeks lie in March: the hour model carries the winter shade into hours the sun is already
    # higher in, and does worse than no correction; the sun model does not
    assert result["by_sun"] < result["raw"] < result["by_hour"]


def test_hours_without_measurement_or_sun_are_left_out() -> None:
    """Only hours with forecast, measurement and the sun above the horizon count."""
    night = START.replace(hour=0)
    noon = START.replace(hour=11)
    samples = samples_from({night: 0.0, noon: 1500.0, noon + timedelta(hours=1): 1400.0}, {night: 0.0, noon: 1200.0}, LAT, LON)

    assert [s.start for s in samples] == [noon]


def test_factor_for_a_slot_ahead() -> None:
    """A clear winter morning in the shade gets the shade factor, a cloudy one the cloudy factor, night none."""
    forecast, measured = _history(200)
    correction = fit(samples_from(forecast, measured, LAT, LON))
    morning = datetime(2026, 12, 15, 8, 45, tzinfo=UTC)
    elevation, azimuth = sun_position(morning, LAT, LON)
    clear_sky = 2000 * math.sin(math.radians(elevation))

    assert _shaded(elevation, azimuth)
    assert correction.factor_at(morning, clear_sky, LAT, LON) == pytest.approx(0.3, abs=0.12)
    assert correction.factor_at(morning, clear_sky / 4, LAT, LON) == correction.factor(elevation, azimuth, clear=False)
    assert correction.factor_at(datetime(2026, 12, 15, 22, tzinfo=UTC), 0.0, LAT, LON) == 1.0


@pytest.mark.parametrize("minutes", [pytest.param(m, id=f"quarter-{m}") for m in (0, 15, 30, 45)])
@pytest.mark.parametrize("days_ahead", [pytest.param(0, id="today"), pytest.param(3, id="in-three-days")])
def test_clear_quarter_hours_between_the_hourly_samples_are_clear(minutes: int, days_ahead: int) -> None:
    """The sun passes cells no hourly sample ever hit; a clear sky there is still told from a dull one."""
    forecast, measured = _history(200)
    correction = fit(samples_from(forecast, measured, LAT, LON))
    day = START + timedelta(days=200 + days_ahead)
    positions = [sun_position(day + timedelta(hours=hour, minutes=minutes), LAT, LON) for hour in range(8, 16)]

    assert all(is_clear(2000 * math.sin(math.radians(e)), e, a, correction.top) for e, a in positions)
    assert not any(is_clear(600 * math.sin(math.radians(e)), e, a, correction.top) for e, a in positions)


@pytest.mark.parametrize(
    ("days", "by_sun", "plannable"),
    [
        pytest.param(595, 131.0, True, id="long-and-better"),
        pytest.param(10, 131.0, False, id="too-short"),
        pytest.param(595, 200.0, False, id="not-better"),
    ],
)
def test_planning_uses_a_plane_only_when_proven(days: int, by_sun: float, plannable: bool) -> None:
    """Enough history and better than the correction by time of day in the backtest."""
    from sunflow.planning.pv_sun import PlaneSun, SunCorrection

    plane = PlaneSun(
        key="solcast:x", name="Süd-Ost", source="solcast",
        correction=SunCorrection(days=days, hours=days * 10),
        backtest={"raw": 270.0, "by_hour": 176.0, "by_sun": by_sun},
    )

    assert plane.plannable is plannable


def test_leaves_on_the_modules_are_recognised() -> None:
    """The last days far below the plane's own history: soiled since the first of them, left out of learning."""
    from datetime import date

    from sunflow.planning.pv_sun import daily_ratios, fit, soiled_run

    forecast, measured = _history(200)
    leaves_from = START + timedelta(days=192)
    measured = {hour: value * (0.3 if hour >= leaves_from else 1.0) for hour, value in measured.items()}
    samples = samples_from(forecast, measured, LAT, LON)
    reference = fit([s for s in samples if s.start < START + timedelta(days=170)])

    run = soiled_run(daily_ratios([s for s in samples if s.start >= START + timedelta(days=170)], reference, UTC), 0.7)

    assert run is not None
    assert run["since"] == leaves_from.date().isoformat()
    assert run["ratio"] == pytest.approx(0.3, abs=0.05)
    # Clean days give no hint
    assert soiled_run(daily_ratios([s for s in samples if s.start < leaves_from], reference, UTC), 0.7) is None
    assert date.fromisoformat(run["since"]) == leaves_from.date()


def test_soiling_recommendation() -> None:
    """With a history the text compares with it, without it with the forecast."""
    from sunflow.analysis.recommendations import pv_soiling
    from sunflow.planning.pv_sun import PlaneSun

    planes = [
        PlaneSun(key="solcast:c", name="Carport", source="solcast", soiling={"since": "2026-10-26", "days": 9, "ratio": 0.3}),
        PlaneSun(key="solcast:s", name="Süd-Ost", source="solcast"),
    ]

    found = pv_soiling(planes)

    assert [r.id for r in found] == ["pv_soiling:solcast:c"]
    assert "30 %" in found[0].title
    assert "Prognose" in found[0].title


@pytest.mark.parametrize(
    ("ratios", "expected"),
    [
        pytest.param([1.0, 0.98, 1.02, 0.95], 1.0, id="clean"),
        pytest.param([1.0, 1.0, 0.4, 0.35, 0.3], 0.33, id="leaves-since-three-days"),
        # The wind blew the leaves away yesterday: the latest days count most
        pytest.param([0.3, 0.3, 0.3, 1.0, 1.0], 1.0, id="blown-away"),
        # A single dull day is weather, not soiling
        pytest.param([1.0, 1.0, 1.0, 1.0, 0.3], 1.0, id="one-foggy-day"),
        pytest.param([1.0, 1.0, 1.0, 0.65, 1.0], 1.0, id="one-day-under-forecast"),
    ],
)
def test_current_level_follows_the_last_days(ratios: list[float], expected: float) -> None:
    """Weighted towards the latest days; clean is 1 so planning keeps the learned yield."""
    from datetime import date

    from sunflow.planning.pv_sun import current_level

    today = date(2026, 11, 5)
    days = [(today - timedelta(days=len(ratios) - 1 - i), r) for i, r in enumerate(ratios)]

    assert current_level(days, today) == pytest.approx(expected, abs=0.05)


def test_planning_uses_the_current_level() -> None:
    """The factor for a slot ahead is the learned one times the current state."""
    forecast, measured = _history(200)
    correction = fit(samples_from(forecast, measured, LAT, LON))
    noon = datetime(2026, 6, 21, 11, 20, tzinfo=UTC)
    clean = correction.factor_at(noon, 1800, LAT, LON)

    correction.level = 0.4

    assert correction.factor_at(noon, 1800, LAT, LON) == pytest.approx(clean * 0.4)


def test_uncertain_forecasts_lean_towards_p10() -> None:
    """On grey days Solcast's p50 is far too high while p10 is close: the weight learns how far to trust p50."""
    from sunflow.planning.pv_sun import backtest, fit_spread, spread_class

    forecast, measured, forecast10 = {}, {}, {}
    for hour in range(200 * 24):
        start = START + timedelta(hours=hour)
        elevation, _ = sun_position(start + timedelta(minutes=30), LAT, LON)
        if elevation <= 0:
            continue
        p50 = 2000 * math.sin(math.radians(elevation))
        # Two grey days in five
        day_grey = start.date().toordinal() % 5 < 2
        forecast[start] = p50
        forecast10[start] = p50 * (0.15 if day_grey else 0.8)
        measured[start] = p50 * (0.2 if day_grey else 0.95)
    samples = samples_from(forecast, measured, LAT, LON, forecast10)

    correction = fit(samples)
    weights = fit_spread(samples, correction)

    assert spread_class(1000, 150) == 0 and spread_class(1000, 800) == 2
    assert weights[0] < 0.2
    result = backtest(samples, UTC)
    assert result is not None
    assert result["by_spread"] < result["by_sun"]


@pytest.mark.parametrize(
    ("measured_peak", "expected"),
    [
        pytest.param(180.0, 0.0, id="as forecast"),
        pytest.param(230.0, 38.0, id="delivers later: faces further west than entered"),
    ],
)
def test_sun_shift(measured_peak: float, expected: float) -> None:
    """Forecast for a south plane; a plane that really faces south-west delivers further along the sun's course."""
    from sunflow.planning.pv_sun import Sample, sun_shift

    def power(azimuth: float, peak: float) -> float:
        return max(1000 * math.cos(math.radians(azimuth - peak)), 0.0)

    samples = [
        Sample(
            start=datetime(2026, 6, 1, tzinfo=UTC) + timedelta(hours=i), forecast_wh=power(azimuth, 180.0),
            actual_wh=power(azimuth, measured_peak), elevation=40.0, azimuth=azimuth, clear=True,
        )
        for i, azimuth in enumerate(a for _ in range(30) for a in range(100, 270, 20))
    ]
    assert sun_shift(samples) == pytest.approx(expected, abs=0.5)
    assert sun_shift(samples[:50]) is None


@pytest.mark.parametrize(
    ("attributes", "expected"),
    [
        pytest.param({"resource_id": "ab-cd", "azimuth": 45, "tilt": 30}, {"azimuth": 315.0, "tilt": 30.0}, id="north-west"),
        pytest.param({"resource_id": "ab-cd", "azimuth": -135}, {"azimuth": 135.0}, id="south-east without tilt"),
        pytest.param({"resource_id": "other", "azimuth": 45}, None, id="another site"),
        pytest.param({"resource_id": "ab-cd"}, None, id="older integration without direction"),
    ],
)
def test_site_orientation(attributes: dict[str, object], expected: dict[str, float] | None) -> None:
    """Solcast counts from north with west positive; shown as a compass direction."""
    from types import SimpleNamespace

    from sunflow.planning.pv_sun import site_orientation

    snapshot = SimpleNamespace(states={"sensor.roof": {"attributes": attributes}})
    assert site_orientation(snapshot, "ab-cd") == expected


def test_learned_expectation_only_for_planes_with_a_long_history() -> None:
    """A plane learned from many days is expected at its factor for the sun's position; others at the raw forecast."""
    from sunflow.config.site import Places
    from sunflow.planning.pv_sun import PlaneSun, SunCorrection, learned_expectation

    planes = [
        PlaneSun(key="roof", name="Roof", source="solcast", correction=SunCorrection(overall=0.6, days=400)),
        PlaneSun(key="carport", name="Carport", source="solcast", correction=SunCorrection(overall=0.3, days=6)),
    ]
    expected = learned_expectation(planes, Places((50.0, 8.0)))
    noon = datetime(2026, 6, 1, 11, tzinfo=UTC)
    assert expected is not None
    assert expected("roof", noon, 1000.0) == pytest.approx(600.0)
    assert expected("carport", noon, 1000.0) == 1000.0
    # At night nothing is corrected
    assert expected("roof", datetime(2026, 6, 1, 0, tzinfo=UTC), 1000.0) == 1000.0
    assert learned_expectation(planes[1:], Places((50.0, 8.0))) is None


def test_a_plane_far_away_is_expected_by_the_sun_at_its_place() -> None:
    """At 6:00 UTC in June the sun is down at home in Seattle but up at a plane's property in Germany: that plane is corrected."""
    from sunflow.config.site import Places
    from sunflow.planning.pv_sun import PlaneSun, SunCorrection, learned_expectation

    planes = [
        PlaneSun(key="home", name="Home", source="solcast", correction=SunCorrection(overall=0.6, days=400)),
        PlaneSun(key="far", name="Far", source="solcast", correction=SunCorrection(overall=0.6, days=400)),
    ]
    expected = learned_expectation(planes, Places((47.6, -122.3), {"far": (50.0, 8.0)}))
    morning = datetime(2026, 6, 21, 6, tzinfo=UTC)

    assert expected is not None
    assert (expected("home", morning, 1000.0), expected("far", morning, 1000.0)) == (1000.0, pytest.approx(600.0))


PV_DEVICE = "inv"
SE_POWER = {"se:1": ["sensor.opt_1_power", "sensor.opt_2_power"]}


@pytest.mark.parametrize(
    ("pv_power", "optimizer_power", "expected"),
    [
        pytest.param({"key": "dc_power", "unit": "W"}, SE_POWER, ["sensor.inv_dc_power"], id="pv-input-is-the-string"),
        # The history of the first entity alone holds the battery's discharge too
        pytest.param(
            {"key": "dc_power", "unit": "W", "fine_keys": ["dc_power", "battery_dc_power"]}, SE_POWER,
            ["sensor.opt_1_power", "sensor.opt_2_power"], id="composite-measured-by-optimizers",
        ),
        pytest.param(
            {"key": "dc_power", "unit": "W", "fine_keys": ["dc_power", "battery_dc_power"]}, None, [], id="composite-without-optimizers",
        ),
    ],
)
def test_string_power_of_a_device_without_strings(
    pv_power: dict[str, object], optimizer_power: dict[str, list[str]] | None, expected: list[str]
) -> None:
    """An inverter without string values is one string: its PV input, or the sum of its optimizers."""
    from sunflow.config.models import DeviceConfig, ForecastPlane, SunflowConfig
    from sunflow.devices.discovery import Snapshot
    from sunflow.planning.pv_sun import string_power_entities

    entities = [
        {"entity_id": f"sensor.inv_{key}", "unique_id": f"SE1_{key}", "device_id": PV_DEVICE}
        for key in ("dc_power", "battery_dc_power")
    ]
    states = {e["entity_id"]: {"state": "500", "attributes": {"unit_of_measurement": "W"}} for e in entities}
    snapshot = Snapshot(
        entries=[], devices=[{"id": PV_DEVICE, "name": "SE", "identifiers": [], "config_entries": []}],
        entities=entities, states=states, energy_prefs=None,
    )
    config = SunflowConfig(devices=[DeviceConfig(id="se", ha_device_id=PV_DEVICE, profile="p", profile_version=1, name="SE")])
    plane = ForecastPlane(source="solcast", ref="house", name="Haus", device_id="se", strings=["se:1"])

    assert string_power_entities(config, {"p": {"roles": {"pv_power": pv_power}}}, snapshot, plane, optimizer_power) == expected
