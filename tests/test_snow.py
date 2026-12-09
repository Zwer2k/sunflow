"""Tests for snow on the modules: when it falls, when it goes, and what the plan expects meanwhile."""

from datetime import UTC, date, datetime, timedelta
import json
from zoneinfo import ZoneInfo

import pytest
from sunflow.planning.optimizer import SlotInput
from sunflow.planning.plan import with_snow
from sunflow.planning.pv_sun import current_level
from sunflow.planning.snow import (
    SNOW_SHARE,
    Hour,
    conditions_by_hour,
    follow,
    forecast_hours,
    frost_days,
    recorded_hours,
)

BERLIN = ZoneInfo("Europe/Berlin")
START = datetime(2026, 12, 9, 0, tzinfo=UTC)
H = timedelta(hours=1)
PLANES = ("roof", "west")


def _hours(*specs: dict[str, object]) -> list[Hour]:
    return [Hour(start=START + i * H, **spec) for i, spec in enumerate(specs)]  # type: ignore[arg-type]


def _covered(hours: list[Hour]) -> list[set[str]]:
    snow = follow(hours, PLANES)
    return [set(snow.at(h.start)) for h in hours]


ALL = set(PLANES)


@pytest.mark.parametrize(
    ("specs", "expected"),
    [
        pytest.param(
            [{"condition": "snowy", "temperature": -1.0}, {"condition": "snowy", "temperature": -1.0}, {"condition": "cloudy", "temperature": -2.0}],
            [set(), ALL, ALL],
            id="recorded-snowfall-two-hours",
        ),
        pytest.param(
            [{"condition": "snowy", "temperature": -1.0}, {"condition": "cloudy", "temperature": -1.0}],
            [set(), set()],
            id="a-short-flurry",
        ),
        pytest.param(
            [{"condition": "snowy", "temperature": 4.0}, {"condition": "snowy", "temperature": 4.0}],
            [set(), set()],
            id="snow-in-the-warm-does-not-stay",
        ),
        pytest.param(
            [{"condition": "snowy", "temperature": -0.5, "precipitation": 0.6}, {"condition": "cloudy", "temperature": -0.5, "precipitation": 0.0}],
            [ALL, ALL],
            id="forecast-snowfall",
        ),
        pytest.param(
            [{"condition": "snowy", "temperature": -3.0, "precipitation": 0.0}],
            [set()],
            id="forecast-snowy-without-precipitation",
        ),
        pytest.param(
            [
                {"condition": "snowy", "temperature": 0.0, "precipitation": 1.0},
                {"condition": "cloudy", "temperature": 3.5},
                {"condition": "cloudy", "temperature": 4.0},
                {"condition": "cloudy", "temperature": 4.0},
            ],
            [ALL, ALL, ALL, set()],
            id="thaw-after-three-mild-hours",
        ),
        pytest.param(
            [
                {"condition": "snowy", "temperature": 0.0, "precipitation": 1.0},
                {"condition": "rainy", "temperature": 1.5},
                {"condition": "rainy", "temperature": 1.5},
            ],
            [ALL, ALL, set()],
            id="rain-washes-it-off",
        ),
    ],
)
def test_snow_by_the_weather(specs: list[dict[str, object]], expected: list[set[str]]) -> None:
    """Snow falls with the weather in frost and goes with thaw or rain."""
    assert _covered(_hours(*specs)) == expected


@pytest.mark.parametrize(
    ("measured", "temperature", "expected"),
    [
        # Both planes next to nothing in frost while the forecast expects power: covered from the second hour
        pytest.param([{"roof": (5.0, 400.0), "west": (2.0, 300.0)}] * 3, -1.0, [set(), ALL, ALL], id="covered"),
        pytest.param([{"roof": (5.0, 400.0), "west": (2.0, 300.0)}] * 3, 4.0, [set(), set(), set()], id="no-frost"),
        # A grey day: a quarter of the raw forecast is no snow
        pytest.param([{"roof": (100.0, 400.0), "west": (75.0, 300.0)}] * 3, -1.0, [set(), set(), set()], id="grey-day"),
        # Dark morning: too little forecast to tell
        pytest.param([{"roof": (0.0, 70.0), "west": (0.0, 60.0)}] * 3, -1.0, [set(), set(), set()], id="too-little-forecast"),
        # Only one plane tells (the other in the morning shade or without forecast): no snow
        pytest.param([{"roof": (5.0, 400.0), "west": (0.0, 50.0)}] * 3, -1.0, [set(), set(), set()], id="one-plane-only"),
    ],
)
def test_snow_by_measurement(measured: list[dict[str, tuple[float, float]]], temperature: float, expected: list[set[str]]) -> None:
    """Every plane far below its raw forecast in frost for two hours is snow, without any weather."""
    hours = [Hour(start=START + i * H, temperature=temperature, measured=m) for i, m in enumerate(measured)]

    assert _covered(hours) == expected


def test_a_plane_delivering_again_is_clear() -> None:
    """The steeper plane sheds the snow first; the other one stays covered."""
    hours = _hours(
        {"condition": "snowy", "temperature": -1.0, "precipitation": 1.0},
        {"condition": "cloudy", "temperature": -1.0, "measured": {"roof": (5.0, 400.0), "west": (90.0, 300.0)}},
        {"condition": "cloudy", "temperature": -1.0},
    )

    assert _covered(hours) == [ALL, {"roof"}, {"roof"}]


def test_as_on_a_site_on_dec_9() -> None:
    """Snow since the early morning (the weather's state), nothing from the planes until it melted at noon."""
    raw = {8: (367, 1), 9: (310, 1), 10: (806, 96), 11: (1431, 84), 12: (1092, 127), 13: (809, 245)}
    hours = [Hour(start=START + h * H, condition="snowy", temperature=-0.5) for h in (5, 6, 7)]
    hours += [
        Hour(
            start=START + h * H, condition="cloudy", temperature=0.2 if h < 11 else 1.3,
            measured={"roof": (actual / 2, forecast / 2), "west": (actual / 2, forecast / 2)},
        )
        for h, (forecast, actual) in raw.items()
    ]

    snow = follow(hours, PLANES)

    assert [bool(snow.at(START + h * H)) for h in range(5, 14)] == [False, True, True, True, True, True, True, True, False]
    assert snow.status(START + 9 * H, {"roof": "Süd-Ost", "west": "Nord-West"}) == {
        "planes": ["Nord-West", "Süd-Ost"],
        "since": (START + 6 * H).isoformat(),
        "until": (START + 13 * H).isoformat(),
        "cause": "weather",
    }


def test_status_of_snow_ahead() -> None:
    """Snow forecast for later: when it comes and until when; nothing covered yet."""
    hours = _hours(
        {"condition": "cloudy", "temperature": 0.0, "precipitation": 0.0},
        {"condition": "snowy", "temperature": -1.0, "precipitation": 1.0},
        {"condition": "rainy", "temperature": 2.0, "precipitation": 1.0},
        {"condition": "rainy", "temperature": 2.0, "precipitation": 1.0},
    )

    assert follow(hours, PLANES).status(START, {}) == {"planes": [], "from": (START + H).isoformat(), "until": (START + 3 * H).isoformat()}


def test_recorded_hours_per_plane() -> None:
    """Slots become hours: the planes' strings summed, the raw forecast per plane, the weather's state."""
    rows = [
        {
            "start": (START + m * timedelta(minutes=15)).isoformat(), "weather_temp": -1.0,
            "actual_strings": json.dumps({"inv:1": 10.0, "inv:2": 4.0, "other:1": 50.0}),
            "plane_forecasts": json.dumps({"roof": 400.0, "west": 200.0}),
        }
        for m in range(4)
    ]

    hours = recorded_hours(rows, {"roof": ["inv:1"], "west": ["inv:2"]}, {START: "snowy"})

    assert hours == [Hour(start=START, condition="snowy", temperature=-1.0, measured={"roof": (10.0, 400.0), "west": (4.0, 200.0)})]


def test_forecast_hours_take_the_first_slot_of_each_hour() -> None:
    """The plan's slots and their weather become hours; a missing amount stays unknown."""
    starts = [START + m * timedelta(minutes=15) for m in range(6)]
    weather = {"condition": ["snowy"] * 6, "temperature": [-1.0] * 6, "precipitation": [0.4, 0.4, 0.4, 0.4, None, None]}

    assert forecast_hours(starts, weather) == [
        Hour(start=START, condition="snowy", temperature=-1.0, precipitation=0.4),
        Hour(start=START + H, condition="snowy", temperature=-1.0, precipitation=None),
    ]


def test_conditions_by_hour() -> None:
    """The state in effect in the middle of each hour; unavailable is left out."""
    changes = [(START - H, "cloudy"), (START + timedelta(minutes=50), "snowy"), (START + timedelta(hours=2, minutes=10), "unavailable")]

    assert conditions_by_hour(changes, START, START + 3 * H) == {START: "cloudy", START + H: "snowy"}


def test_covered_planes_plan_with_little_pv() -> None:
    """Only the covered plane's part of the slot shrinks, the range with it."""
    snow = follow(_hours({"condition": "snowy", "temperature": -1.0, "precipitation": 1.0}), ["roof"])
    inputs = [SlotInput(start=START, pv_w=1000.0, pv_low_w=500.0, load_w=300.0, price=0.3, feed_in=0.08)]
    expected = {"roof": [600.0], "west": [400.0]}

    slots, band = with_snow(inputs, [(500.0, 1500.0)], expected, snow)

    factor = (600.0 * SNOW_SHARE + 400.0) / 1000.0
    assert slots[0].pv_w == pytest.approx(1000.0 * factor)
    assert slots[0].pv_low_w == pytest.approx(500.0 * factor)
    assert band == [(pytest.approx(500.0 * factor), pytest.approx(1500.0 * factor))]
    assert expected == {"roof": [pytest.approx(600.0 * SNOW_SHARE)], "west": [400.0]}


def test_frost_days_while_the_sun_is_up() -> None:
    """Frost in the night does not count, frost while the forecast expects PV does."""
    rows = [
        {"start": "2026-12-08T03:00:00+00:00", "forecast_pv_w": 0.0, "weather_temp": -4.0},
        {"start": "2026-12-08T11:00:00+00:00", "forecast_pv_w": 800.0, "weather_temp": 3.0},
        {"start": "2026-12-09T09:00:00+00:00", "forecast_pv_w": 300.0, "weather_temp": 0.2},
    ]

    assert frost_days(rows, BERLIN) == {date(2026, 12, 9)}


def test_frost_days_do_not_lower_the_state_of_the_planes() -> None:
    """Three dull days, two of them with snow: without them the plane counts as clean."""
    ratios = [(date(2026, 12, 8), 0.3), (date(2026, 12, 9), 0.1), (date(2026, 12, 10), 0.4)]

    assert current_level(ratios, date(2026, 12, 10)) < 0.9
    assert current_level(ratios, date(2026, 12, 10), {date(2026, 12, 8), date(2026, 12, 9)}) == 1.0


# Hourly means as recorded on a site (W, measured / raw forecast; south-east, north-west, carport)
SITE = ("se", "nw", "cp")
SITE_DAYS = {
    # Grey and frosty, no snow on the modules: about a quarter of the raw forecast
    "2026-12-07": {7: ((33, 302), (28, 77), (16, 78), -4.6), 8: ((181, 1196), (163, 214), (100, 404), -4.0)},
    "2026-12-08": {8: ((86, 362), (62, 288), (34, 194), -3.1), 9: ((158, 436), (130, 423), (87, 257), -2.8)},
    # Snow since the night, melting from noon
    "2026-12-09": {
        8: ((0, 131), (1, 128), (0, 76), 0.1),
        9: ((7, 182), (9, 177), (0, 107), 0.2),
        10: ((31, 468), (29, 454), (25, 278), 0.3),
        11: ((49, 499), (44, 484), (38, 296), 0.9),
        12: ((56, 303), (46, 293), (37, 179), 1.4),
        13: ((78, 237), (61, 231), (53, 140), 1.3),
    },
}


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        pytest.param("2026-12-07", {7: set(), 8: set()}, id="grey-frost"),
        pytest.param("2026-12-08", {8: set(), 9: set()}, id="grey-frost-after-a-night-of-frost"),
        pytest.param(
            "2026-12-09",
            {8: set(), 9: set(SITE), 10: set(SITE), 11: set(SITE), 12: {"se", "nw"}, 13: set()},
            id="snow",
        ),
    ],
)
def test_measured_on_a_site(day: str, expected: dict[int, set[str]]) -> None:
    """Without any weather: snow only where the planes delivered next to nothing, and gone as they deliver."""
    base = datetime.fromisoformat(f"{day}T00:00:00+00:00")
    hours = [
        Hour(start=base + hour * H, temperature=values[3], measured=dict(zip(SITE, values[:3], strict=True)))
        for hour, values in SITE_DAYS[day].items()
    ]

    snow = follow(hours, SITE)

    assert {hour: set(snow.at(base + hour * H)) for hour in SITE_DAYS[day]} == expected
