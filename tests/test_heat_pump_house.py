"""The house model (design/heat_pump.md, 14.1): the hold curve and its inertia in values of the house, with the
transfer Kf measured from the 5 minute rows of heat_pump_samples; its test against "the temperature stays", the
preview of the heating curve (16) and the endpoints /heat_pump/<id>/house_model and /heat_pump/<id>/preview."""

from datetime import UTC, datetime, timedelta
import json
import math
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
import numpy as np
from pydantic import ValidationError
import pytest
from sunflow.api.heat_pump import router as heat_pump_router
from sunflow.api.house import router as house_router
from sunflow.config.models import CONFIG_VERSION, DeviceConfig, HouseSettings, Room, SunflowConfig
from sunflow.config.store import ConfigStore
from sunflow.heat_pump.curve import Curve
from sunflow.heat_pump.house import (
    GAINS,
    STEP,
    STORAGE,
    TAU,
    TRANSFER,
    Learning,
    Params,
    crossing,
    everyday,
    learn,
    outside_hours,
    predict,
    run,
    steps,
    transfer,
)
from sunflow.planning.house_plan import carnot_cop, heat_pump_device

NOW = datetime(2026, 11, 24, 12, tzinfo=UTC)
ROOM = "sensor.wohnen"
WEIGHTS = {ROOM: 1.0}
# The house: transfer 0.42 kW/K, loss 0.19 kW/K, storage 36 kWh/K, gains 0.3 kW
KF, U, C, G = 0.42, 0.19, 36.0, 0.3
PROFILE = "daikin_heat_pump_control/rocon"


def curve(slope: float = U / KF, shift_k: float = -G / KF, inertia_h: float = C / KF, share: float = 0.67, **extra: Any) -> Curve:
    """A hold curve as the house above would teach it."""
    return Curve(
        slope=slope, shift_k=shift_k, start_slope=0.5, start_shift_k=0.0, start_source="user", hours=200.0, learned_share=0.9,
        computed_at=NOW, inertia_h=inertia_h, share=share, **extra,
    )


def _row(start: datetime, **values: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "start": start.isoformat(), "activity": "heating", "compressor": 1.0, "heat_w": 1000.0, "tv_c": 31.0,
        "tr_c": 29.0, "outside_c": 2.0, "rooms": {ROOM: 21.0}, "flags": {},
    }
    return row | values


def house_rows(hours: int, seed: int = 1, end: datetime = NOW, noise_w: float = 150.0) -> list[dict[str, Any]]:
    """5 minute rows of the house above: the heating circuit served two hours of three with the flow stepping between
    28 and 31 °C, hot water half an hour a day and a defrost of 10 min every 6 h (no heat for the house, whatever the
    meter shows); outside a daily wave; the heat meter noisy, the room sensor in 0.1 K steps."""
    rng = np.random.default_rng(seed)
    room = 21.5
    rows = []
    start = end - timedelta(hours=hours)
    for k in range(hours * 12):
        at = start + k * STEP
        outside = 2 + 5 * math.sin(2 * math.pi * k / 288)
        activity = "hot_water" if 60 <= k % 288 < 66 else "defrost" if k % 72 in (10, 11) else "heating"
        on = (k // 12) % 3 != 2 and activity == "heating"
        flow = 28.0 if (k // 96) % 2 else 31.0
        heat = KF * (flow - room) if on else 0.0
        shown = {"heating": heat * 1000 + rng.normal(0, noise_w) if on else 0.0, "hot_water": 3000.0, "defrost": -2500.0}[activity]
        rows.append(_row(
            at, activity=activity, compressor=1.0 if on else 0.0, heat_w=shown, tv_c=flow if on else room + 0.5,
            outside_c=outside, rooms={ROOM: round(room / 0.1) * 0.1},
        ))
        room += (heat - U * (room - outside) + G) / C * STEP.total_seconds() / 3600
    return rows


# Transfer and values


def test_transfer_from_heating_rows_only() -> None:
    """Kf from the heat against Tv − room; hot water, defrost, a block and rooms the control did not count leave the rows out."""
    rows = house_rows(48)
    rows += [_row(NOW, heat_w=99000.0, flags={"blocked": True}), _row(NOW, heat_w=99000.0, flags={"stale": [ROOM]})]

    kf = transfer(rows, WEIGHTS)

    assert kf is not None and kf.kf == pytest.approx(KF, rel=0.05)
    assert kf.r2 > 0.8 and kf.known and kf.hours == pytest.approx(48 * 2 / 3 - 0.5, abs=1.5)


def test_values_of_the_house_come_from_the_curve() -> None:
    params = Params.of(curve(), KF)

    assert (params.u, params.g, params.c) == (pytest.approx(U), pytest.approx(G), pytest.approx(C))
    assert params.tau_h == pytest.approx(C / U)
    assert params.hold_kw(21.0, 1.0) == pytest.approx(U * 20 - G)
    # Where a range knows more than the line, that holds: x = 20 K lies in range 6 (18-21 K)
    beyond = Params.of(curve(residuals={6: 1.0}), KF)
    assert beyond.hold_kw(21.0, 1.0) == pytest.approx(U * 20 - G + KF)
    u, g = beyond.linear_at(20.0)
    assert u * 20 - g == pytest.approx(beyond.hold_kw(21.0, 1.0))


def test_the_house_holds_where_the_curve_holds() -> None:
    """Heat = Kf · H(x): the room stays."""
    params = Params.of(curve(), KF)
    room = 21.0
    for _ in range(24 * 12):
        room = params.step(room, params.hold_kw(room, 3.0), 3.0)

    assert room == pytest.approx(21.0, abs=1e-6)


@pytest.mark.parametrize(
    ("changes", "heat_kw"),
    [
        pytest.param({"heat_w": 2000.0}, [2.0], id="heating"),
        pytest.param({"activity": "hot_water", "heat_w": 3000.0}, [0.0], id="hot water: nothing for the house"),
        pytest.param({"heat_w": None}, [], id="heating without a heat value"),
        pytest.param({"activity": "unknown", "heat_w": None}, [], id="no values of the heat pump: not no heat"),
    ],
)
def test_heat_a_row_brings_into_the_house(changes: dict[str, Any], heat_kw: list[float]) -> None:
    assert [i.heat_kw for i in steps([_row(NOW, **changes)], WEIGHTS)] == heat_kw


def test_a_row_with_a_room_left_out_has_no_room_for_the_model() -> None:
    """The other rooms alone are no measurement of the house (6): another composition, not another temperature."""
    weights = {ROOM: 1.0, "sensor.kian": 1.0}
    rows = [
        _row(NOW, rooms={ROOM: 23.9, "sensor.kian": 21.5}),
        _row(NOW + STEP, rooms={ROOM: 23.9, "sensor.kian": 21.5}, flags={"stale": ["sensor.kian"]}),
    ]

    assert [i.room_c for i in steps(rows, weights)] == [22.7, None]


def test_run_starts_anew_after_a_gap_and_at_the_restart() -> None:
    params = Params.of(curve(), KF)
    rows = [_row(NOW + k * STEP, heat_w=0.0, rooms={ROOM: 21.0 + k * 0.01}) for k in range(30)]
    rows += [_row(NOW + timedelta(hours=5) + k * STEP, heat_w=0.0, rooms={ROOM: 25.0}) for k in range(3)]
    items = steps(rows, WEIGHTS)

    model = run(params, items, restart=timedelta(hours=1))

    assert model[0] == 21.0 and model[1] is not None and model[1] < 21.0
    assert model[12] == pytest.approx(21.12) and model[30] == 25.0


def test_learn_finds_the_house_and_beats_it_stays() -> None:
    rows = house_rows(5 * 24)

    learning = learn(rows, WEIGHTS, curve(), curve(), NOW)

    assert learning.state == "ok" and learning.model is not None
    model = learning.model
    assert model.params.u == pytest.approx(U, rel=0.1) and model.params.c == pytest.approx(C, rel=0.1)
    assert model.plausible and model.test_rms_k is not None and model.stay_rms_k is not None
    assert model.test_rms_k < model.stay_rms_k and model.usable and model.reason() is None
    assert model.chart and model.room_c == pytest.approx(rows[-1]["rooms"][ROOM])


@pytest.mark.parametrize(
    ("hours", "shape", "names"),
    [
        pytest.param(5 * 24, {}, [], id="plausible"),
        pytest.param(12, {}, [TRANSFER], id="transfer measured too briefly"),
        pytest.param(5 * 24, {"inertia_h": 2.0}, [STORAGE, TAU], id="inertia far too small"),
        pytest.param(5 * 24, {"shift_k": -10.0}, [GAINS], id="gains beyond what a house has"),
    ],
)
def test_plausible(hours: int, shape: dict[str, float], names: list[str]) -> None:
    learning = learn(house_rows(hours), WEIGHTS, curve(**shape), None, NOW)

    assert learning.model is not None and learning.model.implausible == names
    assert learning.model.reason() == ("implausible" if names else "test")


@pytest.mark.parametrize(
    ("rows", "known", "state"),
    [
        pytest.param([_row(NOW, heat_w=None)], True, "no_heat", id="heat not measured"),
        pytest.param([_row(NOW)], False, "no_curve", id="no hold curve"),
        pytest.param([_row(NOW, activity="hot_water")], True, "learning", id="no heating row"),
    ],
)
def test_learn_states(rows: list[dict[str, Any]], known: bool, state: str) -> None:
    assert learn(rows, WEIGHTS, curve() if known else None, None, NOW).state == state


# Preview of the heating curve (16)


def test_the_curve_that_holds_keeps_the_room() -> None:
    model = learn(house_rows(5 * 24), WEIGHTS, curve(), None, NOW).model
    assert model is not None
    model.room_c = 21.0
    hold = curve()

    result = predict(model, NOW, [3.0] * 24, 21.0, hold.slope, hold.shift_k, (15.0, 45.0))

    assert result["room_c"][-1] == pytest.approx(21.0, abs=0.05)


def test_a_steeper_curve_reaches_the_setpoint_sooner() -> None:
    model = learn(house_rows(5 * 24), WEIGHTS, curve(), None, NOW).model
    assert model is not None
    model.room_c = 20.0

    flat = predict(model, NOW, [3.0] * 72, 21.0, 0.5, 0.0, (15.0, 45.0))
    steep = predict(model, NOW, [3.0] * 72, 21.0, 0.9, 0.0, (15.0, 45.0))

    assert steep["reach_at"] is not None and (flat["reach_at"] is None or steep["reach_at"] < flat["reach_at"])
    assert all(f <= s for f, s in zip(flat["flow_c"], steep["flow_c"], strict=True))


@pytest.mark.parametrize("power_kw", [pytest.param(4.0, id="small"), pytest.param(6.2, id="medium"), pytest.param(9.0, id="large")])
def test_everyday_sentences_follow_the_house(power_kw: float) -> None:
    params = Params.of(curve(), KF)

    result = everyday(params, power_kw, power_kw, 21.0, 21.0, 5.0)

    assert result["cool_k"] > 0 and result["cool_hours"] == 12
    assert result["heat_hours"] is not None and result["heat_hours"] > 0
    assert "reach_c" not in result
    assert result["gains_w"] == round(G * 1000) and result["heat_power_w"] == round(power_kw * 1000)
    trend = result["trend"]
    assert trend["power_w"] == round(power_kw * 1000)
    assert len(trend["off"]) == len(trend["full"]) == 24
    assert all(a > b for a, b in zip(trend["off"], trend["off"][1:], strict=False))
    assert all(a < b for a, b in zip(trend["full"], trend["full"][1:], strict=False))


def test_more_power_heats_sooner() -> None:
    params = Params.of(curve(), KF)

    small, large = everyday(params, 4.0, 4.0, 21.0, 21.0, 5.0), everyday(params, 9.0, 9.0, 21.0, 21.0, 5.0)

    assert large["heat_hours"] < small["heat_hours"]


def test_everyday_too_weak_for_three_days() -> None:
    weak = everyday(Params.of(curve(), KF), 0.1, 0.1, 21.0, 21.0, 5.0)

    assert weak["heat_hours"] is None and weak["heat_power_w"] == 100


def test_everyday_without_a_learned_output() -> None:
    """Before the heat output is learned: cooling and gains only, no heating up and no trend at full output."""
    result = everyday(Params.of(curve(), KF), None, None, 21.0, 21.0, 5.0)

    assert (result["heat_hours"], result["heat_power_w"], result["trend"]["full"], result["trend"]["power_w"]) == (None, None, None, None)
    assert result["cool_k"] > 0 and len(result["trend"]["off"]) == 24


def test_crossing_between_the_hours() -> None:
    assert crossing(NOW, [21.0, 21.6, 22.2], 20.4, 22.0) == NOW + timedelta(hours=2 + 4 / 6)
    assert crossing(NOW, [23.0, 22.4], 23.5, 22.5) == NOW + timedelta(hours=1 + 5 / 6)
    assert crossing(NOW, [21.0, 21.1], 20.9, 23.0) is None


def test_outside_from_the_hourly_then_the_daily_forecast() -> None:
    hourly_forecast = [{"datetime": (NOW + timedelta(hours=i)).isoformat(), "temperature": 1.0 + i} for i in range(3)]
    daily = [{"datetime": (NOW + timedelta(hours=3)).isoformat(), "temperature": 8.0, "templow": 2.0}]

    values, source = outside_hours(NOW, 5, hourly_forecast, daily, measured=-5.0)
    none, measured = outside_hours(NOW, 3, [], [], measured=-5.0)

    assert values == [1.0, 2.0, 3.0, 5.0, 5.0]
    assert source == "forecast"
    assert (none, measured) == ([-5.0] * 3, "measured")


# Helpers of the planning


@pytest.mark.parametrize(("outside", "cop"), [pytest.param(-10.0, 2.74, id="cold"), pytest.param(7.0, 4.40, id="mild"), pytest.param(40.0, 6.0, id="hot")])
def test_carnot_cop(outside: float, cop: float) -> None:
    """A rough COP from the Carnot limit when nothing measures it (14.3)."""
    assert carnot_cop(outside) == pytest.approx(cop, abs=0.01)


@pytest.mark.parametrize(
    ("profile", "found"),
    [
        pytest.param("x/hp", True, id="capability heat_pump"),
        pytest.param("x/meter", False, id="other device"),
        pytest.param("x/gone", False, id="unknown profile"),
    ],
)
def test_heat_pump_device(profile: str, found: bool) -> None:
    """The house model learns from the first device whose profile has the capability heat_pump."""
    profiles = {"x/hp": {"capabilities": ["heat_pump"]}, "x/meter": {"capabilities": ["appliance"]}}
    device = DeviceConfig(id="d", ha_device_id="d", profile=profile, profile_version=1, name="D")

    assert (heat_pump_device(SunflowConfig(devices=[device]), profiles) is device) is found


# Endpoints


def _api(tmp_path: Path, library: Any, learning: Learning | None, devices: int = 1) -> TestClient:
    app = FastAPI()
    app.include_router(heat_pump_router, prefix="/api/v1")
    app.include_router(house_router, prefix="/api/v1")
    app.state.profiles = library
    app.state.store = ConfigStore(tmp_path / "config", lambda: library.profiles)
    config = app.state.store.load()
    config.devices = [
        DeviceConfig(id=f"hp{i}", ha_device_id=f"x{i}", profile=PROFILE, profile_version=3, name=f"HPSU {i}") for i in range(devices)
    ]
    config.house = HouseSettings(rooms=[Room(entity_id=ROOM)])
    app.state.store.save(config)
    relearned: list[int] = []
    app.state.runner = SimpleNamespace(
        heat_pump=None, shadow=None, house=learning, relearn_house=lambda: relearned.append(1), request_replan=lambda: None,
    )
    app.state.relearned = relearned
    return TestClient(app)


@pytest.fixture(scope="module")
def learned() -> Learning:
    return learn(house_rows(5 * 24), WEIGHTS, curve(), curve(), NOW)


def test_house_model_endpoint(tmp_path: Path, library: Any, learned: Learning) -> None:
    client = _api(tmp_path, library, learned, devices=2)

    answer = client.get("/api/v1/heat_pump/hp0/house_model").json()
    other = client.get("/api/v1/heat_pump/hp1/house_model").json()

    assert answer["state"] == "ok" and answer["plan_model"] == "auto"
    assert (answer["transfer_hours"], answer["transfer_r2"]) == (24, 0.5)
    assert answer["used"] is True and answer["reason"] is None
    model = answer["model"]
    assert model["transfer_w_per_k"] == pytest.approx(420, rel=0.05) and model["transfer_r2"] > 0.8
    assert model["loss_w_per_k"] == pytest.approx(190, rel=0.1) and model["gains_w"] == pytest.approx(300, rel=0.1)
    assert model["storage_kwh_per_k"] == pytest.approx(36, rel=0.1) and model["tau_h"] == pytest.approx(189, rel=0.1)
    assert model["curve"]["inertia_h"] == round(C / KF)
    assert model["test_rms_k"] < model["stay_rms_k"] and model["usable"] and model["implausible"] == []
    assert answer["chart"]
    assert {"cool_k", "heat_hours", "heat_power_w", "gains_w", "trend"} <= answer["everyday"].keys()
    assert (other["state"], other["first"]) == ("other_heat_pump", "HPSU 0")
    assert client.get("/api/v1/heat_pump/nope/house_model").status_code == 404


def test_house_model_endpoint_while_learning(tmp_path: Path, library: Any) -> None:
    learning = _api(tmp_path / "a", library, Learning(state="learning", heating_hours=10, computed_at=NOW))
    pending = _api(tmp_path / "b", library, None)

    answer = learning.get("/api/v1/heat_pump/hp0/house_model").json()

    assert (answer["state"], answer["heating_hours"], answer["used"]) == ("learning", 10, False)
    assert pending.get("/api/v1/heat_pump/hp0/house_model").json()["state"] == "pending"


def test_the_setting_off_keeps_the_model_out(tmp_path: Path, library: Any, learned: Learning) -> None:
    client = _api(tmp_path, library, learned)

    assert client.put("/api/v1/house/climate", json={"plan_model": "off"}).json()["plan_model"] == "off"
    answer = client.get("/api/v1/heat_pump/hp0/house_model").json()

    assert (answer["plan_model"], answer["used"]) == ("off", False)
    assert client.put("/api/v1/house/climate", json={"plan_model": "sometimes"}).status_code == 422


def test_preview_endpoint(tmp_path: Path, library: Any, learned: Learning, monkeypatch: pytest.MonkeyPatch) -> None:
    class Clock(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> datetime:
            return NOW.astimezone(tz)

    monkeypatch.setattr("sunflow.api.heat_pump.datetime", Clock)
    client = _api(tmp_path, library, learned, devices=2)

    answer = client.get("/api/v1/heat_pump/hp0/preview", params={"days": 3, "slope": 0.5, "shift_k": 1.0, "setpoint_c": 23.0}).json()
    other = client.get("/api/v1/heat_pump/hp1/preview").json()
    too_long = client.get("/api/v1/heat_pump/hp0/preview", params={"days": 8})

    assert answer["state"] == "ok"
    assert len(answer["times"]) == len(answer["outside_c"]) == len(answer["entered"]["room_c"]) == 72
    assert answer["entered"]["slope"] == 0.5 and answer["entered"]["shift_k"] == 1.0 and answer["setpoint_c"] == 23.0
    assert answer["outside_source"] == "measured"
    assert answer["model"]["test_rms_k"] < answer["model"]["stay_rms_k"] and answer["past"] and len(answer["past"]) <= 49
    assert answer["model"]["tau_h"] > 0
    assert other["state"] == "not_enough_data"
    assert too_long.status_code == 422


def test_preview_without_a_model(tmp_path: Path, library: Any) -> None:
    answer = _api(tmp_path, library, Learning(state="learning", computed_at=NOW)).get("/api/v1/heat_pump/hp0/preview").json()

    assert answer["state"] == "not_enough_data"


# House settings


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"rooms": [{"entity_id": "sensor.a", "weight": 0}]}, id="weight zero"),
        pytest.param({"rooms": [{"weight": 1}]}, id="no sensor"),
    ],
)
def test_house_settings_refused(body: dict[str, object]) -> None:
    """A room without a sensor or weight is refused."""
    with pytest.raises(ValidationError):
        HouseSettings.model_validate(body)


def test_house_settings_api_learns_anew(tmp_path: Path, library: Any) -> None:
    """Rooms are stored; the house is learned anew, the setting of the planning kept."""
    client = _api(tmp_path, library, None)
    client.put("/api/v1/house/climate", json={"plan_model": "on"})
    body = HouseSettings(rooms=[Room(entity_id="sensor.wohnzimmer", weight=20)], heat_entity="sensor.heat").model_dump()

    stored = client.put("/api/v1/config/house", json=body).json()

    assert stored["rooms"] == body["rooms"] and stored["climate"]["plan_model"] == "on"
    assert client.app.state.relearned == [1]  # type: ignore[attr-defined]


def test_old_house_fields_survive(tmp_path: Path) -> None:
    """Fields of the former control stay in the file; rooms are kept; new fields get their default."""
    old_house = {
        "rooms": [{"entity_id": "sensor.a", "weight": 2.0, "reference": True}, {"entity_id": "sensor.b", "weight": 1.0}],
        "heat_entity": None,
        "comfort_min": 20.5, "comfort_max": 22.0, "night_min": 18.0, "night_start": "22:00", "night_end": "06:00",
    }
    store = ConfigStore(tmp_path)
    (tmp_path / "config.json").write_text(json.dumps({"version": CONFIG_VERSION, "house": old_house}))

    config = store.load()
    store.save(config)

    assert [(r.entity_id, r.weight) for r in config.house.rooms] == [("sensor.a", 2.0), ("sensor.b", 1.0)]
    assert json.loads((tmp_path / "config.json").read_text())["house"] == old_house | {
        "outside_source": "auto",
        "climate": {"setpoint_c": 21.0, "mode": "heat", "preheat_k": 1.0, "lower_k": 0.0, "plan_model": "auto"},
        "heating_surface": "underfloor",
        "fast_change": {"start_k": 0.8, "start_min": 20, "settle_k": 0.5, "settle_min": 30, "max_h": 2.0},
        "presence": {"persons": None, "guests_entity": None},
    }


@pytest.mark.parametrize("stored", [pytest.param("sometimes", id="unknown_text"), pytest.param(None, id="none"), pytest.param(3, id="number")])
def test_unknown_plan_model_counts_as_auto(stored: object) -> None:
    assert HouseSettings.model_validate({"climate": {"plan_model": stored}}).climate.plan_model == "auto"


# The runner: after a start the house model waits for the observations of the hold curve (14.1)


async def test_runner_computes_the_house_again_once_the_curve_is_read(tmp_path: Path, library: Any) -> None:
    from sunflow.shadow.runner import ShadowRunner  # noqa: PLC0415
    from sunflow.shadow.store import ShadowStore  # noqa: PLC0415

    store = ConfigStore(tmp_path / "config", lambda: library.profiles)
    config = store.load()
    config.devices = [DeviceConfig(id="hp", ha_device_id="x", profile=PROFILE, profile_version=3, name="HPSU", curve_learn_since=NOW - timedelta(days=6))]
    config.house = HouseSettings(rooms=[Room(entity_id=ROOM)])
    store.save(config)
    shadow = ShadowStore(tmp_path / "data")
    shadow.store_heat_pump_samples([r | {"device_id": "hp", "samples": 5} for r in house_rows(5 * 24, end=datetime.now(UTC))])
    known: dict[str, Any] = {}
    flow = SimpleNamespace(knowledge=known, curve=lambda *_: curve(), fitted_then=lambda *_: curve() if known else None)
    runner = ShadowRunner(SimpleNamespace(connected=True), store, library, shadow)
    runner.heat_pump = SimpleNamespace(flow=flow)
    try:
        runner.learn_house()
        await runner._house_task
        first = runner.house_model
        runner.learn_house()
        unchanged = runner._house_task is None or runner._house_task.done()
        known["hp"] = object()
        runner.learn_house()
        await runner._house_task
    finally:
        shadow.close()

    assert first is not None and first.test_rms_k is None and unchanged
    assert runner.house_model is not None and runner.house_model.test_rms_k is not None
    assert runner._house_waits_curve is None
