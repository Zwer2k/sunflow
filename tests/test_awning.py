"""Tests for awnings moved by sun, wind and rain."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sunflow.config.models import ControlSettings, DisplaySettings, OptimizerConfig, SunflowConfig
from sunflow.config.site import AwningControl, SiteScene
from sunflow.control.awning import AwningController, AwningState, Weather, decide, read_weather
from sunflow.ha import HACommandError

COVER = "cover.markise"
WEATHER = "weather.home"
# Facing south, the sun at noon in front of it
SOUTH = 180.0
NOON = (40.0, 180.0)
NOW = datetime(2026, 7, 1, 11, 0, tzinfo=UTC)


def _decide(weather: Weather, sun: tuple[float, float] = NOON, position: int | None = 0, state: AwningState | None = None,
            now: datetime = NOW, **settings: Any) -> tuple[int | None, str]:
    return decide(AwningControl(mode="dry_run", **settings), weather, sun, SOUTH, position, state or AwningState(), now)


@pytest.mark.parametrize(
    ("weather", "sun", "expected"),
    [
        pytest.param(Weather(condition="rainy", rain=True), NOON, (0, "rain"), id="rain-rolls-in"),
        pytest.param(Weather(condition="sunny", rain=False, wind_kmh=45.0), NOON, (0, "wind"), id="wind-rolls-in"),
        pytest.param(Weather(condition="sunny", rain=False), (40.0, 20.0), (0, "no_sun"), id="sun-behind-it"),
        pytest.param(Weather(condition="sunny", rain=False), (5.0, 180.0), (0, "no_sun"), id="sun-too-low"),
        pytest.param(Weather(condition="cloudy", rain=False), NOON, (0, "no_sun"), id="clouds"),
    ],
)
def test_decides_by_rain_wind_and_sun(weather: Weather, sun: tuple[float, float], expected: tuple[int | None, str]) -> None:
    """Rain and wind roll the awning in; without the sun in front of it, it stays in."""
    assert _decide(weather, sun) == expected


def test_out_only_after_the_sun_held() -> None:
    """The sun has to shine a while before the awning goes out: a passing gap in the clouds moves nothing."""
    state = AwningState()
    sunny = Weather(condition="sunny", rain=False)

    assert _decide(sunny, state=state) == (None, "sun_wait")
    assert _decide(sunny, state=state, now=NOW + timedelta(minutes=11)) == (100, "sun")


def test_wind_holds_it_in_for_a_while() -> None:
    """After a gust it stays in until the wind was calm for the set minutes."""
    state = AwningState()
    _decide(Weather(condition="sunny", rain=False, wind_kmh=50.0), state=state)

    assert _decide(Weather(condition="sunny", rain=False, wind_kmh=5.0), state=state, now=NOW + timedelta(minutes=10)) == (0, "wind_calm")
    assert _decide(Weather(condition="sunny", rain=False, wind_kmh=5.0), state=state, now=NOW + timedelta(minutes=25))[1] == "sun_wait"


def test_moved_by_hand_is_left_alone_but_rain_still_counts() -> None:
    """During the hold after a move by hand the sun moves nothing; rain does."""
    state = AwningState(manual_until=NOW + timedelta(hours=2))

    assert _decide(Weather(condition="sunny", rain=False), state=state) == (None, "manual")
    assert _decide(Weather(condition="rainy", rain=True), state=state) == (0, "rain")


@pytest.mark.parametrize(
    ("states", "settings", "wind", "rain"),
    [
        pytest.param({WEATHER: {"state": "sunny", "attributes": {"wind_speed": 3, "wind_gust_speed": 12, "wind_speed_unit": "m/s"}}},
                     {}, pytest.approx(43.2), False, id="weather-gusts-in-m-s"),
        pytest.param({WEATHER: {"state": "rainy", "attributes": {}}}, {}, None, True, id="weather-rain"),
        pytest.param({"binary_sensor.rain": {"state": "on"}, "sensor.wind": {"state": "20", "attributes": {"unit_of_measurement": "km/h"}}},
                     {"rain_sensor": "binary_sensor.rain", "wind_sensor": "sensor.wind"}, pytest.approx(20.0), True, id="own-sensors"),
        pytest.param({"sensor.rain_rate": {"state": "0.0"}}, {"rain_sensor": "sensor.rain_rate"}, None, False, id="rain-rate-zero"),
        # An empty battery, the radio gone: the weather entity instead
        pytest.param({WEATHER: {"state": "pouring", "attributes": {"wind_speed": 45, "wind_gust_speed": 70}},
                      "binary_sensor.rain": {"state": "unavailable"}, "sensor.wind": {"state": "unknown"}},
                     {"rain_sensor": "binary_sensor.rain", "wind_sensor": "sensor.wind"}, 70.0, True, id="own-sensors-silent"),
        pytest.param({WEATHER: {"state": "unavailable", "attributes": {}}}, {}, None, None, id="weather-silent"),
    ],
)
def test_reads_wind_and_rain(states: dict[str, Any], settings: dict[str, str], wind: object, rain: bool | None) -> None:
    """Wind in km/h from the weather's speed and gusts or an own sensor; rain from a sensor or the condition."""
    weather = read_weather(AwningControl(weather=WEATHER, **settings), None, states)

    assert (weather.wind_kmh, weather.rain) == (wind, rain)


class _Client:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, Any, Any]] = []

    async def call_service(self, domain: str, service: str, data: Any = None, target: Any = None) -> None:
        self.calls.append((domain, service, data, target))


def _config(mode: str, enabled: bool) -> SunflowConfig:
    scene = SiteScene.model_validate({
        "id": "main", "north": 0, "latitude": 48.0, "longitude": 9.0,
        "objects": [{"id": "awning", "kind": "awning", "x": 0, "z": 0, "rotation": 0, "entity": COVER, "control": {"mode": mode, "weather": WEATHER}}],
    })
    return SunflowConfig(display=DisplaySettings(sites=[scene]), control=ControlSettings(enabled=enabled), optimizer=OptimizerConfig())


STATES = {
    COVER: {"state": "closed", "attributes": {"current_position": 0, "supported_features": 15}},
    WEATHER: {"state": "rainy", "attributes": {"wind_speed": 0}},
}
OPEN = STATES | {COVER: {"state": "open", "attributes": {"current_position": 100, "supported_features": 15}}}


@pytest.mark.parametrize(
    ("mode", "enabled", "calls"),
    [
        pytest.param("dry_run", True, [], id="dry-run-moves-nothing"),
        pytest.param("on", False, [], id="sunflow-not-controlling"),
        pytest.param("on", True, [("cover", "set_cover_position", {"position": 0}, {"entity_id": COVER})], id="on-rolls-in"),
    ],
)
async def test_moves_only_when_on_and_controlling(mode: str, enabled: bool, calls: list[tuple[str, str, Any, Any]]) -> None:
    """In the rain an open awning is rolled in only with mode on while Sunflow controls; the decision is told either way."""
    client = _Client()
    controller = AwningController(client)

    await controller.tick(_config(mode, enabled), OPEN, None, NOW)

    assert client.calls == calls
    assert controller.status()[0]["target"] == 0
    assert controller.status()[0]["reason"] == "rain"


def test_without_any_wind_value_it_does_not_stay_out() -> None:
    """The user chose a wind sensor as protection: blind for a while it comes in, and the sun does not get it out."""
    state, sunny = AwningState(), Weather(condition="sunny", rain=False)
    late = NOW + timedelta(minutes=16)

    assert _decide(sunny, position=100, state=state, wind_sensor="sensor.wind") == (None, "no_wind")
    assert _decide(sunny, position=100, state=state, now=late, wind_sensor="sensor.wind") == (0, "no_wind")
    assert _decide(sunny, position=0, state=state, now=late, wind_sensor="sensor.wind") == (0, "no_wind")


async def test_an_awning_that_does_not_answer_leaves_no_other_out(caplog: pytest.LogCaptureFixture) -> None:
    """In the rain the first cover refuses: the second one comes in, the first is tried again, the log tells it once."""

    class Broken(_Client):
        async def call_service(self, domain: str, service: str, data: Any = None, target: Any = None) -> None:
            await super().call_service(domain, service, data, target)
            if target["entity_id"] == COVER:
                raise HACommandError("Device did not answer")

    config, client = _config("on", True), Broken()
    config.display.sites[0].objects.append(config.display.sites[0].objects[0].model_copy(update={"id": "second", "entity": "cover.second"}))
    controller = AwningController(client)

    for minute in range(2):
        await controller.tick(config, OPEN | {"cover.second": OPEN[COVER]}, None, NOW + timedelta(minutes=minute))

    assert [target["entity_id"] for _, _, _, target in client.calls] == [COVER, "cover.second"] * 2
    assert [r.getMessage() for r in caplog.records if r.levelname == "WARNING"] == ["Awning awning not moved: Device did not answer"]


async def test_a_cover_without_positions_is_not_moved_by_hand() -> None:
    """Out to 80 % was chosen, but it only opens and closes: standing at 100 % is what Sunflow did."""
    client, config = _Client(), _config("on", True)
    config.display.sites[0].objects[0].control.out_position = 80
    controller = AwningController(client)
    closed, opened = ({COVER: {"state": s, "attributes": {"supported_features": 3}}} for s in ("closed", "open"))
    sunny, cloudy = ({WEATHER: {"state": s, "attributes": {"wind_speed": 0}}} for s in ("sunny", "cloudy"))

    for minute in (0, 11):
        await controller.tick(config, closed | sunny, None, NOW + timedelta(minutes=minute))
    for minute in (20, 36):
        await controller.tick(config, opened | cloudy, None, NOW + timedelta(minutes=minute))

    assert [service for _, service, _, _ in client.calls] == ["open_cover", "close_cover"]


async def test_a_move_by_hand_starts_the_hold() -> None:
    """Rolled in by Sunflow, then opened by hand: Sunflow notices and leaves it for the set hours."""
    client = _Client()
    controller = AwningController(client)
    config = _config("on", True)
    await controller.tick(config, OPEN, None, NOW)
    sunny = {COVER: OPEN[COVER], WEATHER: {"state": "cloudy", "attributes": {"wind_speed": 0}}}

    await controller.tick(config, sunny, None, NOW + timedelta(minutes=10))

    assert controller.status()[0]["reason"] == "manual"
    assert len(client.calls) == 1


def _cover(position: int) -> dict[str, Any]:
    return {COVER: {"state": "open" if position else "closed", "attributes": {"current_position": position, "supported_features": 15}}}


CALM = {WEATHER: {"state": "sunny", "attributes": {"wind_speed": 5, "wind_speed_unit": "km/h"}}}


async def _moved_out() -> tuple[AwningController, _Client]:
    client = _Client()
    controller = AwningController(client)
    for minute in range(12):
        await controller.tick(_config("on", True), _cover(0) | CALM, None, SUNNY_NOON + timedelta(minutes=minute))
    return controller, client


SUNNY_NOON = datetime(2026, 6, 21, 11, 20, tzinfo=UTC)
ROLLED_IN = ("cover", "set_cover_position", {"position": 0}, {"entity_id": COVER})


@pytest.mark.parametrize(
    "config", [pytest.param(("on", False), id="main-switch-off"), pytest.param(("dry_run", True), id="dry-run"), pytest.param(("off", True), id="awning-off")]
)
async def test_rolls_in_once_when_control_ends(config: tuple[str, bool]) -> None:
    """Nobody watches the wind any more; moved out again by hand afterwards it is the user's."""
    controller, client = await _moved_out()
    before = len(client.calls)
    for minute in range(20, 40):
        await controller.tick(_config(*config), _cover(100) | CALM, None, SUNNY_NOON + timedelta(minutes=minute))
    assert [tuple(call) for call in client.calls[before:]] == [ROLLED_IN]


async def test_rolls_in_when_the_app_stops() -> None:
    """The same when Sunflow is stopped or updated."""
    controller, client = await _moved_out()
    before = len(client.calls)
    await controller.roll_in(_cover(100))
    await controller.roll_in(_cover(100))
    assert [tuple(call) for call in client.calls[before:]] == [ROLLED_IN]


async def test_an_awning_moved_by_hand_stays_when_control_ends() -> None:
    """Moved since by the user: it is no longer Sunflow's to roll in."""
    controller, client = await _moved_out()
    await controller.tick(_config("on", True), _cover(40) | CALM, None, SUNNY_NOON + timedelta(minutes=20))
    before = len(client.calls)
    await controller.tick(_config("on", False), _cover(40) | CALM, None, SUNNY_NOON + timedelta(minutes=30))
    assert client.calls[before:] == []
