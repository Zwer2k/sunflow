"""Tests for the site's PV, battery, grid and house load: measured, else from the balance."""

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest
from sunflow.analysis.energy import energy_sources
from sunflow.api import create_app
from sunflow.config.models import DeviceConfig, MeasuredBy, RoleOverride, SunflowConfig
from sunflow.config.store import ConfigStore
from sunflow.devices.discovery import Snapshot
from sunflow.devices.profiles import ProfileLibrary, load_profiles, load_schema
from sunflow.devices.site import site_status
from sunflow.devices.site_values import Term, feed_in, site_values

REPO = Path(__file__).resolve().parents[1]
W = {"unit_of_measurement": "W"}
# A PV-only inverter (AC output 2000 W), a grid meter (500 W import) and a load meter (2600 W)
PV = DeviceConfig(id="pv", name="WR", ha_device_id="ha_pv", profile="huawei_solar/pv_only", profile_version=1)
GRID = DeviceConfig(
    id="grid", name="Netz", ha_device_id="ha_grid", profile="generic/grid_meter", profile_version=1,
    role_overrides={"grid_power": RoleOverride(entity_id="sensor.grid")},
)
LOAD = DeviceConfig(
    id="load", name="Hauszähler", ha_device_id="ha_load", profile="generic/load_meter", profile_version=1,
    role_overrides={"load_power": RoleOverride(entity_id="sensor.house")},
)
SNAPSHOT = Snapshot(
    entries=[], devices=[],
    entities=[{"entity_id": "sensor.pv_ac", "unique_id": "HV1_active_power", "device_id": "ha_pv"}],
    states={"sensor.pv_ac": {"state": "2000", "attributes": W}, "sensor.grid": {"state": "500", "attributes": W},
            "sensor.house": {"state": "2600", "attributes": W}},
    energy_prefs=None,
)


@pytest.mark.parametrize(
    ("devices", "quantity", "expected"),
    [
        # Nothing measures the house load: PV + grid - battery
        pytest.param([PV, GRID], "load", (2500.0, "calculated", [Term(entity_id="sensor.pv_ac", factor=1.0),
                     Term(entity_id="sensor.grid", factor=1.0)]), id="load-from-balance"),
        # A meter of its own (e.g. a template) comes first
        pytest.param([PV, GRID, LOAD], "load", (2600.0, "measured", [Term(entity_id="sensor.house", factor=1.0)]), id="load-meter"),
        # Only the house load measured: grid = load - PV
        pytest.param([PV, LOAD], "grid", (600.0, "calculated", [Term(entity_id="sensor.house", factor=1.0),
                     Term(entity_id="sensor.pv_ac", factor=-1.0)]), id="grid-from-balance"),
        pytest.param([PV], "load", (None, None, []), id="nothing-to-tell"),
    ],
)
def test_measured_else_from_the_balance(
    library: ProfileLibrary, devices: list[DeviceConfig], quantity: str, expected: tuple[float | None, str | None, list[Term]]
) -> None:
    """Each quantity is measured, else calculated with the statistics its history is summed from."""
    value = site_values(SunflowConfig(devices=devices), library.profiles, SNAPSHOT)[quantity]

    assert (value.value, value.origin, value.terms) == expected


def test_a_hybrid_gives_its_pv_not_its_ac_output(library: ProfileLibrary) -> None:
    """A hybrid's AC output also holds what its battery gives: its PV counts, else the battery counted twice."""
    entities = [
        {"entity_id": f"sensor.{key}", "unique_id": f"HV2_{key}", "device_id": "ha_hybrid"}
        for key in ("input_power", "active_power", "storage_charge_discharge_power", "storage_state_of_capacity",
                    "power_meter_active_power", "storage_maximum_discharging_power")
    ]
    states = {
        # PV 1500 W, battery discharging 1000 W, so 2500 W AC; meter + = export: 200 W imported
        "sensor.input_power": {"state": "1500", "attributes": W},
        "sensor.active_power": {"state": "2500", "attributes": W},
        "sensor.storage_charge_discharge_power": {"state": "-1000", "attributes": W},
        "sensor.power_meter_active_power": {"state": "-200", "attributes": W},
    }
    hybrid = DeviceConfig(id="h", name="Huawei", ha_device_id="ha_hybrid", profile="huawei_solar/sun2000_luna2000", profile_version=1)
    snapshot = Snapshot(entries=[], devices=[], entities=entities, states=states, energy_prefs=None)

    values = site_values(SunflowConfig(devices=[hybrid]), library.profiles, snapshot)

    assert values["pv"].value == 1500
    assert (values["load"].value, values["load"].origin) == (2700, "calculated")


def _client(tmp_path: Path, devices: list[DeviceConfig], now: Snapshot = SNAPSHOT) -> TestClient:
    app = create_app()
    app.state.store = ConfigStore(tmp_path)
    app.state.store.save(SunflowConfig(devices=devices))
    app.state.profiles = load_profiles(REPO / "profiles", load_schema(REPO / "schema"))

    async def snapshot(fresh: bool = False) -> Snapshot:
        return now

    app.state.snapshots = SimpleNamespace(get=snapshot)
    return TestClient(app)


HOUSE_METER = {"name": "Haus", "type": "load_meter", "power_entity": "sensor.house"}


@pytest.mark.parametrize(
    ("meters", "load", "origin"),
    [
        pytest.param([HOUSE_METER], 2600.0, "measured", id="load-meter-by-hand"),
        pytest.param([], 2500.0, "calculated", id="from-the-balance"),
    ],
)
def test_live_house_load(tmp_path: Path, meters: list[dict[str, str]], load: float, origin: str) -> None:
    """A load meter added by hand measures the house load in Live; without it the balance gives it."""
    client = _client(tmp_path, [PV, GRID])
    added = [client.post("/api/v1/config/devices/manual", json=body).status_code for body in meters]

    live = client.get("/api/v1/live").json()

    assert added == [200] * len(meters)
    assert (live["load_w"], live["origins"]["load"]) == (load, origin)


def _solaredge(meter_on: str, *others: tuple[str, str]) -> Snapshot:
    """Two inverters, 3 kW and 2 kW AC, and a meter exporting 4 kW: the house takes 1 kW."""
    values = [("a", "dc_power", "3000"), ("a", "ac_power", "3000"), ("b", "dc_power", "2000"), ("b", "ac_power", "2000"),
              (meter_on, "M1_ac_power", "4000"), *(("a", key, value) for key, value in others)]
    return Snapshot(
        entries=[], devices=[{"id": "a"}, {"id": "b"}],
        entities=[{"entity_id": f"sensor.{d}_{k}", "unique_id": f"SE_{d}_{k}", "device_id": d} for d, k, _ in values],
        states={f"sensor.{d}_{k}": {"state": v, "attributes": W} for d, k, v in values}, energy_prefs=None,
    )


@pytest.mark.parametrize(
    ("first", "snapshot"),
    [
        pytest.param("without_battery", _solaredge("a"), id="meter-on-the-first"),
        pytest.param("without_battery", _solaredge("b"), id="meter-on-the-second"),
        pytest.param("storedge", _solaredge("a", ("B1_dc_power", "0"), ("B1_battery_soe", "50")), id="hybrid-with-pv-only"),
    ],
)
def test_several_inverters_share_one_meter(library: ProfileLibrary, first: str, snapshot: Snapshot) -> None:
    """The inverter with the meter gives the grid; the house load counts what every inverter feeds in."""
    devices = [
        DeviceConfig(id=i, name=i, ha_device_id=i, profile=f"solaredge_modbus_multi/{profile}", profile_version=1)
        for i, profile in (("a", first), ("b", "without_battery"))
    ]

    values = site_values(SunflowConfig(devices=devices), library.profiles, snapshot)

    assert (values["grid"].value, values["load"].value, values["load"].origin) == (-4000, 1000, "calculated")


SOFAR = DeviceConfig(id="sofar", name="Sofar", ha_device_id="ha_sofar", profile="solax_modbus/sofar", profile_version=1)
# Sofar: 1.5 kW PV, 1.4 kW into the battery, 0.1 kW for the house as it sees it; the other inverter's
# 2 kW are fed in behind its meter, and the utility meter exports 1.5 kW: the house takes 600 W
SOFAR_KW = {
    "pv_power_total": "1.5", "battery_power_total": "1.4", "battery_capacity_total": "89", "active_power_pv_ext": "0",
    "active_power_pcc_total": "0", "active_power_load_sys": "0.1", "load_consumption_total": "1000",
}
TWO_PLANTS = Snapshot(
    entries=[], devices=[],
    entities=[*SNAPSHOT.entities, *({"entity_id": f"sensor.sofar_{k}", "unique_id": f"sofar_{k}", "device_id": "ha_sofar"} for k in SOFAR_KW)],
    states=SNAPSHOT.states
    | {"sensor.grid": {"state": "-1500", "attributes": W}}
    | {f"sensor.sofar_{k}": {"state": v, "attributes": {"unit_of_measurement": "kW"}} for k, v in SOFAR_KW.items()},
    energy_prefs=None,
)
SEEN = {"pv": MeasuredBy(device_id="sofar", role="pv_ext_power")}


@pytest.mark.parametrize(
    ("devices", "measured_by", "sources", "load"),
    [
        pytest.param([SOFAR, PV, GRID], {}, {}, (600.0, "calculated"), id="nobody-measures-the-other-inverter"),
        pytest.param([SOFAR, PV, GRID], SEEN, {}, (100.0, "measured"), id="measured-by-the-sofar"),
        pytest.param([SOFAR, PV, GRID], SEEN, {"load": "balance"}, (600.0, "calculated"), id="calculated-by-choice"),
        pytest.param([SOFAR, PV, GRID], {}, {"load": "sofar"}, (100.0, "measured"), id="the-inverter-by-choice"),
        pytest.param([SOFAR, PV, GRID, LOAD], {}, {}, (2600.0, "measured"), id="a-meter-sees-everything"),
        pytest.param([SOFAR, GRID], {}, {}, (100.0, "measured"), id="only-one-inverter"),
        # A choice made when there still was a grid measurement
        pytest.param([PV, LOAD], {}, {"load": "balance"}, (2600.0, "measured"), id="no-grid-to-calculate-with"),
    ],
)
def test_house_load_with_a_second_inverter(
    library: ProfileLibrary, devices: list[DeviceConfig], measured_by: dict[str, MeasuredBy], sources: dict[str, str],
    load: tuple[float, str],
) -> None:
    """An inverter that does not see another one reports too little: the balance counts both."""
    config = SunflowConfig(devices=devices, measured_by=measured_by, measurement_sources=sources)

    value = site_values(config, library.profiles, TWO_PLANTS)["load"]

    assert (pytest.approx(value.value), value.origin) == load


@pytest.mark.parametrize(
    ("measured_by", "counter"),
    [
        pytest.param(SEEN, ["sensor.sofar_load_consumption_total"], id="measured-by-the-sofar"),
        # None: the energy balance then takes what is left of PV, grid and battery
        pytest.param({}, None, id="nobody-measures-the-other-inverter"),
    ],
)
def test_energy_balance_takes_the_same_house_load(
    library: ProfileLibrary, measured_by: dict[str, MeasuredBy], counter: list[str] | None
) -> None:
    """The consumption counter of an inverter that misses another one does not count either."""
    config = SunflowConfig(devices=[SOFAR, PV, GRID], measured_by=measured_by)

    assert energy_sources(config, library.profiles, TWO_PLANTS).statistics.get("load") == counter


def test_choices_for_the_house_load(tmp_path: Path) -> None:
    """Each choice comes with its value now, and why the automatic one calculates; the grid cannot be calculated by choice."""
    client = _client(tmp_path, [SOFAR, PV, GRID], TWO_PLANTS)

    load = client.get("/api/v1/config/measurements").json()["load"]
    chosen = client.put("/api/v1/config/measurements", json={"load": "balance"}).json()["load"]
    grid = client.put("/api/v1/config/measurements", json={"grid": "balance"})

    assert {o["id"]: o["power_w"] for o in load["options"]} == pytest.approx({"sofar": 100, "balance": 600})
    assert (load["selected"], load["effective"], load["automatic"], load["unmeasured"]) == (None, None, "Sofar", ["WR"])
    assert (chosen["selected"], chosen["power_w"]) == ("balance", pytest.approx(600))
    assert grid.status_code == 422


def _ext(pv_ext_kw: str, load_kw: str) -> Snapshot:
    """The Sofar measuring that much of the other inverter."""
    kw = {"unit_of_measurement": "kW"}
    states = {"sensor.sofar_active_power_pv_ext": pv_ext_kw, "sensor.sofar_active_power_load_sys": load_kw}
    return replace(TWO_PLANTS, states=TWO_PLANTS.states | {e: {"state": v, "attributes": kw} for e, v in states.items()})


PV2 = PV.model_copy(update={"id": "pv2", "name": "WR 2"})


@pytest.mark.parametrize(
    ("devices", "measured_by", "added", "snapshot", "load"),
    [
        pytest.param([SOFAR, PV, GRID], {}, ["pv"], TWO_PLANTS, 2100.0, id="external-pv-not-wired"),
        pytest.param([SOFAR, PV, GRID], SEEN, ["pv"], _ext("2.0", "2.1"), 2100.0, id="measured-counts-once"),
        pytest.param([SOFAR, PV, GRID], SEEN, ["pv"], _ext("0", "0.1"), 2100.0, id="measurement-fails"),
        pytest.param([SOFAR, PV, PV2, GRID], {}, ["pv2"], TWO_PLANTS, 2100.0, id="only-the-chosen-one"),
        # One measurement of both: adding one alone would take the other out
        pytest.param([SOFAR, PV, PV2, GRID], SEEN | {"pv2": SEEN["pv"]}, ["pv"], _ext("4.0", "4.1"), 4100.0, id="measured-together"),
        # A meter measures the whole house
        pytest.param([LOAD, PV, GRID], {}, ["pv"], TWO_PLANTS, 2600.0, id="nothing-added-to-a-meter"),
    ],
)
def test_plants_added_to_the_house_load(
    library: ProfileLibrary, devices: list[DeviceConfig], measured_by: dict[str, MeasuredBy], added: list[str],
    snapshot: Snapshot, load: float,
) -> None:
    """The plants the user picks count on top of the chosen inverter's house load, each once, now and in the history."""
    config = SunflowConfig(
        devices=devices, measured_by=measured_by, load_plants=added, measurement_sources={"load": devices[0].id}
    )

    value = site_values(config, library.profiles, snapshot)["load"]
    history = sum(
        term.factor * float(snapshot.states[term.entity_id]["state"])
        * {"W": 1, "kW": 1000}[snapshot.states[term.entity_id]["attributes"]["unit_of_measurement"]]
        for term in value.terms
    )

    assert (value.value, value.origin) == (pytest.approx(load), "measured")
    assert history == pytest.approx(load)


def test_a_battery_added_to_the_house_load(library: ProfileLibrary) -> None:
    """A plant without an AC output gives its PV minus what goes into its battery."""
    config = SunflowConfig(devices=[SOFAR], measurement_sources={})
    status = site_status(config.devices, library.profiles, TWO_PLANTS).devices[0]

    power, terms = feed_in(status)

    assert power == pytest.approx(100)
    assert terms == [Term(entity_id="sensor.sofar_pv_power_total", factor=1.0), Term(entity_id="sensor.sofar_battery_power_total", factor=-1.0)]


YIELD = {"entity_id": "sensor.pv_yield", "unique_id": "HV1_accumulated_yield_energy", "device_id": "ha_pv"}


@pytest.mark.parametrize(
    ("entities", "measured_by", "counters"),
    [
        pytest.param([YIELD], {}, ["sensor.sofar_load_consumption_total", "sensor.pv_yield"], id="yield-added"),
        pytest.param([YIELD], SEEN, ["sensor.sofar_load_consumption_total"], id="already-in-the-counter"),
        pytest.param([], {}, None, id="no-counter-so-the-balance"),
    ],
)
def test_energy_of_an_added_plant(
    library: ProfileLibrary, entities: list[dict[str, str]], measured_by: dict[str, MeasuredBy], counters: list[str] | None
) -> None:
    """The energy balance adds the yield of a plant the load counter misses."""
    snapshot = replace(TWO_PLANTS, entities=[*TWO_PLANTS.entities, *entities])
    config = SunflowConfig(
        devices=[SOFAR, PV, GRID], measured_by=measured_by, load_plants=["pv"], measurement_sources={"load": "sofar"}
    )

    assert energy_sources(config, library.profiles, snapshot).statistics.get("load") == counters


def test_choosing_the_plants(tmp_path: Path) -> None:
    """They are offered once an inverter is the source; only plants can be added, and a removed one is forgotten."""
    client = _client(tmp_path, [SOFAR, PV, GRID], TWO_PLANTS)
    url = "/api/v1/config/measurements"

    automatic = client.get(url).json()["load"]["plants"]
    chosen = client.put(url, json={"load": "sofar"}).json()["load"]
    added = client.put(f"{url}/plants", json=["pv"]).json()["load"]
    meter = client.put(f"{url}/plants", json=["grid"])
    config = client.app.state.store.load()
    config.forget_device("pv")

    assert automatic == []
    assert (chosen["power_w"], chosen["plants"]) == (100, [{"id": "pv", "name": "WR", "added": False, "power_w": 2000, "measured": False}])
    assert (added["power_w"], added["plants"][0]["added"]) == (2100, True)
    assert meter.status_code == 422
    assert config.load_plants == []
