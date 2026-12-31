"""Keeping the shadow database: the copy before a migration and importing all tables of an export."""

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
import sqlite3

import pytest
from sunflow.shadow import store as shadow
from sunflow.shadow.store import IMPORT_TABLES, SCHEMA_VERSION, ShadowStore

START = datetime(2026, 10, 25, 10, 0, tzinfo=UTC)
PLANNED = {"action": "auto", "power": None, "soc": 1, "pv": 0, "load": 0, "price": 0.3}
SESSION = {"source": "evcc", "id": "1", "start": "2026-10-25T08:00:00+00:00", "energy_wh": 5000.0}
HEAT_PUMP = {"device_id": "hp", "start": START, "samples": 5, "tv_c": 30.5, "program": "heating", "flags": {"valid": True}}


def _sql(path: Path, *statements: str) -> None:
    db = sqlite3.connect(path)
    try:
        for statement in statements:
            db.execute(statement)
        db.commit()
    finally:
        db.close()


def _query(path: Path, sql: str) -> list[tuple]:
    db = sqlite3.connect(path)
    try:
        return db.execute(sql).fetchall()
    finally:
        db.close()


def _version(path: Path) -> int:
    return _query(path, "PRAGMA user_version")[0][0]


def _filled(directory: Path, action: str = "auto") -> Path:
    """A database of the current version with a row in every table."""
    store = ShadowStore(directory)
    try:
        store.store_planned(START, PLANNED | {"action": action})
        store.store_ahead(START, 900.0, {"house": 900.0}, pv_w=1500.0, load_w=400.0)
        store.store_soiling_ahead(date(2026, 10, 25), "south", 0.9, 0.95)
        store.store_imported_sessions([SESSION])
        store.store_heat_pump_samples([HEAT_PUMP])
    finally:
        store.close()
    return directory / "shadow.db"


# Backup before the migration


def test_backup_before_migration(tmp_path: Path) -> None:
    """Migrating keeps a copy of the old version next to the database; nothing else is left behind."""
    path = _filled(tmp_path)
    _sql(path, f"PRAGMA user_version = {SCHEMA_VERSION - 1}")

    ShadowStore(tmp_path).close()

    kept = tmp_path / f"shadow.v{SCHEMA_VERSION - 1}.db"
    assert _version(kept) == SCHEMA_VERSION - 1
    assert _query(kept, "SELECT planned_action FROM slots") == [("auto",)]
    assert _version(path) == SCHEMA_VERSION
    assert sorted(p.name for p in tmp_path.iterdir()) == ["shadow.db", kept.name]


def test_existing_backup_is_not_overwritten(tmp_path: Path) -> None:
    """A copy of the same version stays as it was made first."""
    path = _filled(tmp_path)
    _sql(path, f"PRAGMA user_version = {SCHEMA_VERSION - 1}")
    ShadowStore(tmp_path).close()
    _sql(path, f"PRAGMA user_version = {SCHEMA_VERSION - 1}", "UPDATE slots SET planned_action = 'hold'")

    ShadowStore(tmp_path).close()

    assert _query(tmp_path / f"shadow.v{SCHEMA_VERSION - 1}.db", "SELECT planned_action FROM slots") == [("auto",)]


def test_no_backup_without_migration(tmp_path: Path) -> None:
    """A fresh database and one already current are not copied, however often Sunflow starts."""
    ShadowStore(tmp_path).close()
    _filled(tmp_path)
    ShadowStore(tmp_path).close()

    assert [p.name for p in tmp_path.iterdir()] == ["shadow.db"]


def test_newer_database_is_not_copied(tmp_path: Path) -> None:
    """A database of a newer Sunflow is neither migrated nor copied."""
    path = _filled(tmp_path)
    _sql(path, "PRAGMA user_version = 99")

    ShadowStore(tmp_path).close()

    assert [p.name for p in tmp_path.iterdir()] == ["shadow.db"]
    assert _version(path) == 99


def test_failed_backup_is_noted_and_the_database_migrated_all_the_same(tmp_path: Path) -> None:
    """Without a copy (here: its path is taken by a directory) the database is migrated all the same: otherwise
    Sunflow would not start; why there is no copy is kept for the setup summary."""
    path = _filled(tmp_path)
    _sql(path, f"PRAGMA user_version = {SCHEMA_VERSION - 1}")
    (tmp_path / f"shadow.v{SCHEMA_VERSION - 1}.db.tmp").mkdir()

    store = ShadowStore(tmp_path)
    store.close()

    assert _version(path) == SCHEMA_VERSION
    assert not (tmp_path / f"shadow.v{SCHEMA_VERSION - 1}.db").exists()
    assert store.backup_error is not None and f"shadow.v{SCHEMA_VERSION - 1}.db" in store.backup_error


def test_only_the_copy_of_the_latest_migration_is_kept(tmp_path: Path) -> None:
    """Copies of earlier migrations are removed; the database itself and other files stay."""
    path = _filled(tmp_path)
    _sql(path, f"PRAGMA user_version = {SCHEMA_VERSION - 1}")
    for old in (SCHEMA_VERSION - 3, SCHEMA_VERSION - 2):
        (tmp_path / f"shadow.v{old}.db").write_bytes(b"old")
    (tmp_path / "other.v1.db").write_bytes(b"other")

    ShadowStore(tmp_path).close()

    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(["shadow.db", f"shadow.v{SCHEMA_VERSION - 1}.db", "other.v1.db"])


def test_old_database_without_version_is_copied(tmp_path: Path) -> None:
    """A database from before the schema version (user_version 0) is copied as v0."""
    _sql(tmp_path / "shadow.db", "CREATE TABLE slots (start TEXT PRIMARY KEY, planned_action TEXT)")

    ShadowStore(tmp_path).close()

    assert _query(tmp_path / "shadow.v0.db", "SELECT name FROM pragma_table_info('slots')") == [("start",), ("planned_action",)]


# Import of all tables


def test_import_list_covers_all_tables(tmp_path: Path) -> None:
    """Every table decides whether an import takes it over: a new one must be added to IMPORT_TABLES."""
    ShadowStore(tmp_path).close()

    tables = {row[0] for row in _query(tmp_path / "shadow.db", "SELECT name FROM sqlite_master WHERE type = 'table'")}

    assert tables == set(IMPORT_TABLES)


@pytest.fixture
def own(tmp_path: Path) -> Iterator[ShadowStore]:
    """The database an export is imported into: other plan at START, rows the export lacks."""
    store = ShadowStore(tmp_path / "own")
    store.store_planned(START, PLANNED | {"action": "force_charge"})
    store.store_ahead(START - timedelta(hours=1), 500.0, {})
    store.store_soiling_ahead(date(2026, 10, 1), "west", 0.8, 0.8)
    store.store_imported_sessions([SESSION | {"id": "own"}])
    store.store_heat_pump_samples([HEAT_PUMP | {"device_id": "own", "tv_c": 25.0}, HEAT_PUMP | {"tv_c": 20.0}])
    yield store
    store.close()


def _rows(store: ShadowStore) -> dict[str, list[tuple]]:
    queries = {
        "slots": "SELECT start, planned_action FROM slots ORDER BY start",
        "plan_ahead": "SELECT start, soc_wh FROM plan_ahead ORDER BY start",
        "soiling_ahead": "SELECT day, plane FROM soiling_ahead ORDER BY day",
        "imported_sessions": "SELECT id FROM imported_sessions ORDER BY id",
        "heat_pump_samples": "SELECT device_id, tv_c FROM heat_pump_samples ORDER BY device_id",
    }
    return {table: store._db.execute(sql).fetchall() for table, sql in queries.items()}


def test_import_of_an_older_export(tmp_path: Path, own: ShadowStore) -> None:
    """An export of version 6 is migrated and merged table by table; equal keys are replaced."""
    path = _filled(tmp_path / "old")
    # Back to version 6: before the expectations of PV and load, vehicles and evcc sessions
    _sql(
        path,
        "DROP TABLE imported_sessions",
        "DROP TABLE heat_pump_samples",
        "DROP TABLE plan_dayahead",
        "DROP TABLE charge_reasons",
        "DROP TABLE day_reviews",
        "ALTER TABLE slots DROP COLUMN unused_plane_forecasts",
        "ALTER TABLE plan_ahead DROP COLUMN pv_w",
        "ALTER TABLE plan_ahead DROP COLUMN load_w",
        "ALTER TABLE slots DROP COLUMN actual_vehicles",
        "PRAGMA user_version = 6",
    )

    counts = own.merge_from(path)

    assert counts == {
        "charge_reasons": 0, "day_reviews": 0, "heat_pump_samples": 0, "imported_sessions": 0, "plan_ahead": 1,
        "plan_dayahead": 0, "slots": 1, "soiling_ahead": 1,
    }
    start, before = START.isoformat(), (START - timedelta(hours=1)).isoformat()
    assert _rows(own) == {
        "slots": [(start, "auto")],
        "plan_ahead": [(before, 500.0), (start, 900.0)],
        "soiling_ahead": [("2026-10-01", "west"), ("2026-10-25", "south")],
        "imported_sessions": [("own",)],
        "heat_pump_samples": [("hp", 20.0), ("own", 25.0)],
    }


def test_import_of_a_newer_export(tmp_path: Path, own: ShadowStore) -> None:
    """Tables and columns of a newer version are left out; a table the export lacks stays as it is."""
    path = _filled(tmp_path / "newer")
    _sql(
        path,
        "CREATE TABLE heat_pump_future (device_id TEXT, start TEXT, tv_c REAL, PRIMARY KEY (device_id, start))",
        "INSERT INTO heat_pump_future VALUES ('hp', '2026-10-25T10:00:00+00:00', 30.5)",
        "ALTER TABLE plan_ahead ADD COLUMN future_c REAL",
        "UPDATE plan_ahead SET future_c = 1",
        "DROP TABLE soiling_ahead",
        "PRAGMA user_version = 99",
    )

    counts = own.merge_from(path)

    assert counts == {
        "charge_reasons": 0, "day_reviews": 0, "heat_pump_samples": 1, "imported_sessions": 1, "plan_ahead": 1,
        "plan_dayahead": 0, "slots": 1,
    }
    rows = _rows(own)
    assert rows["soiling_ahead"] == [("2026-10-01", "west")]
    assert rows["imported_sessions"] == [("1",), ("own",)]
    assert rows["slots"] == [(START.isoformat(), "auto")]
    # The same device and start is replaced, another device stays
    assert rows["heat_pump_samples"] == [("hp", 30.5), ("own", 25.0)]
    tables = {row[0] for row in own._db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert "heat_pump_future" not in tables
    assert _version(path) == 99


def test_failed_import_changes_nothing(tmp_path: Path, own: ShadowStore) -> None:
    """An error in the last table leaves the tables merged before it as they were."""
    path = _filled(tmp_path / "export")
    before = _rows(own)
    # soiling_ahead comes last: slots, plan_ahead and imported_sessions are written already
    own._db.execute("CREATE TRIGGER fail BEFORE INSERT ON soiling_ahead BEGIN SELECT RAISE(ABORT, 'disk gone'); END")
    own._db.commit()

    with pytest.raises(sqlite3.Error):
        own.merge_from(path)

    assert _rows(own) == before
    # The export is detached again: a second try works
    own._db.execute("DROP TRIGGER fail")
    own._db.commit()
    assert own.merge_from(path)["soiling_ahead"] == 1


def test_excluded_table_is_not_imported(tmp_path: Path, own: ShadowStore, monkeypatch: pytest.MonkeyPatch) -> None:
    """A table marked as not imported keeps its own rows."""
    monkeypatch.setitem(shadow.IMPORT_TABLES, "soiling_ahead", False)

    counts = own.merge_from(_filled(tmp_path / "export"))

    assert "soiling_ahead" not in counts
    assert _rows(own)["soiling_ahead"] == [("2026-10-01", "west")]


# Heat pump samples (design/heat_pump.md, section 15)


def test_migration_adds_heat_pump_samples(tmp_path: Path) -> None:
    """A database of version 11 gets the table and its index; a second run changes nothing."""
    path = _filled(tmp_path)
    _sql(path, "DROP TABLE heat_pump_samples", "PRAGMA user_version = 11")

    ShadowStore(tmp_path).close()
    schema = _query(path, "SELECT type, name FROM sqlite_master WHERE tbl_name = 'heat_pump_samples' ORDER BY type, name")
    ShadowStore(tmp_path).close()

    assert _version(path) == SCHEMA_VERSION == 19
    assert ("electric_w",) in _query(path, "SELECT name FROM pragma_table_info('heat_pump_samples')")
    assert ("table", "heat_pump_samples") in schema
    assert ("index", "heat_pump_samples_start") in schema
    assert _query(path, "SELECT type, name FROM sqlite_master WHERE tbl_name = 'heat_pump_samples' ORDER BY type, name") == schema
    assert _query(path, "SELECT planned_action FROM slots") == [("auto",)]


def test_interrupted_heat_pump_step_runs_again(tmp_path: Path) -> None:
    """The table was created but the index not (interrupted): the step runs again without an error."""
    path = _filled(tmp_path)
    _sql(path, "DROP INDEX heat_pump_samples_start", "PRAGMA user_version = 11")

    ShadowStore(tmp_path).close()

    assert _query(path, "SELECT name FROM sqlite_master WHERE type = 'index' AND name = 'heat_pump_samples_start'")
    assert _query(path, "SELECT device_id, tv_c FROM heat_pump_samples") == [("hp", 30.5)]


def test_migration_adds_flow_target_columns(tmp_path: Path) -> None:
    """A database of version 12 (heat pump rows without flow target and room setpoint) gets both columns;
    its rows stay, a second run changes nothing and new rows keep the values."""
    path = _filled(tmp_path)
    columns = "device_id, start, samples, tv_c, program, flags"
    _sql(
        path,
        f"CREATE TABLE old AS SELECT {columns} FROM heat_pump_samples",
        "DROP TABLE heat_pump_samples",
        "CREATE TABLE heat_pump_samples (device_id TEXT, start TEXT, samples INTEGER,"
        " tv_c REAL, tr_c REAL, tvbh_c REAL, tv_max_c REAL, heat_w REAL, heat_source TEXT, outside_c REAL,"
        " bypass_pct REAL, setpoint_c REAL, max_setpoint_c REAL, written_c REAL, compressor REAL,"
        " program TEXT, activity TEXT, strategy TEXT, error TEXT, rooms TEXT, events TEXT, flags TEXT,"
        " PRIMARY KEY (device_id, start))",
        f"INSERT INTO heat_pump_samples ({columns}) SELECT {columns} FROM old",
        "DROP TABLE old",
        "PRAGMA user_version = 12",
    )

    ShadowStore(tmp_path).close()
    store = ShadowStore(tmp_path)
    try:
        store.store_heat_pump_samples([HEAT_PUMP | {"start": START + timedelta(minutes=5), "target_c": 29.4, "room_setpoint_c": 21.5}])
        rows = store.heat_pump_samples("hp", START)
    finally:
        store.close()

    assert _version(path) == SCHEMA_VERSION
    assert [(r["tv_c"], r["target_c"], r["room_setpoint_c"]) for r in rows] == [(30.5, None, None), (30.5, 29.4, 21.5)]


def test_migration_adds_presence_and_pv_columns(tmp_path: Path) -> None:
    """A database of version 13 gets persons, guests and pv (6.1); its rows stay, new rows keep the values."""
    path = _filled(tmp_path)
    columns = "device_id, start, samples, tv_c, program, flags, target_c, room_setpoint_c"
    _sql(
        path,
        f"CREATE TABLE old AS SELECT {columns} FROM heat_pump_samples",
        "DROP TABLE heat_pump_samples",
        "CREATE TABLE heat_pump_samples (device_id TEXT, start TEXT, samples INTEGER,"
        " tv_c REAL, tr_c REAL, tvbh_c REAL, tv_max_c REAL, heat_w REAL, heat_source TEXT, outside_c REAL,"
        " bypass_pct REAL, setpoint_c REAL, max_setpoint_c REAL, written_c REAL, compressor REAL,"
        " program TEXT, activity TEXT, strategy TEXT, error TEXT, rooms TEXT, events TEXT, flags TEXT,"
        " target_c REAL, room_setpoint_c REAL, PRIMARY KEY (device_id, start))",
        f"INSERT INTO heat_pump_samples ({columns}) SELECT {columns} FROM old",
        "DROP TABLE old",
        "PRAGMA user_version = 13",
    )

    ShadowStore(tmp_path).close()
    store = ShadowStore(tmp_path)
    try:
        store.store_heat_pump_samples([HEAT_PUMP | {"start": START + timedelta(minutes=5), "persons": 3.0, "guests": 1.0, "pv": {"a:1": 420.0}}])
        rows = store.heat_pump_samples("hp", START)
    finally:
        store.close()

    assert _version(path) == SCHEMA_VERSION
    assert [(r["tv_c"], r["persons"], r["guests"], r["pv"]) for r in rows] == [(30.5, None, None, None), (30.5, 3.0, 1.0, {"a:1": 420.0})]


@pytest.mark.parametrize("version", [pytest.param(10, id="version_10"), pytest.param(11, id="version_11")])
def test_heat_pump_development_database_gets_the_steps_9_and_10(tmp_path: Path, version: int) -> None:
    """A database of a heat pump development release (heat pump steps as 9 and 10) gets the tables and the
    column of steps 9 and 10; its heat pump rows stay."""
    path = _filled(tmp_path)
    _sql(
        path,
        "DROP TABLE plan_dayahead",
        "DROP TABLE charge_reasons",
        "DROP TABLE day_reviews",
        f"PRAGMA user_version = {version}",
    )

    ShadowStore(tmp_path).close()

    assert _version(path) == SCHEMA_VERSION
    tables = {row[0] for row in _query(path, "SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"plan_dayahead", "charge_reasons", "day_reviews", "heat_pump_samples"} <= tables
    assert _query(path, "SELECT device_id, tv_c FROM heat_pump_samples") == [("hp", 30.5)]


def test_heat_pump_samples_stored_and_read(tmp_path: Path) -> None:
    """Rows per device and start; JSON columns come back decoded, a row of the same key is replaced."""
    store = ShadowStore(tmp_path)
    try:
        rooms = {"sensor.wohnzimmer": 21.5}
        store.store_heat_pump_samples([HEAT_PUMP | {"rooms": rooms}, HEAT_PUMP | {"start": START + timedelta(minutes=5)}])
        store.store_heat_pump_samples([HEAT_PUMP | {"tv_c": 31.0, "rooms": rooms}])

        rows = store.heat_pump_samples("hp", START)
        other = store.heat_pump_samples("other", START)
    finally:
        store.close()

    assert [(r["start"], r["tv_c"], r["rooms"], r["flags"]) for r in rows] == [
        (START.isoformat(), 31.0, rooms, {"valid": True}),
        ((START + timedelta(minutes=5)).isoformat(), 30.5, None, {"valid": True}),
    ]
    assert other == []


def test_heat_pump_samples_older_than_a_year_are_pruned_in_blocks(tmp_path: Path) -> None:
    """Rows before the cutoff go in blocks; younger rows stay."""
    store = ShadowStore(tmp_path)
    try:
        old = [HEAT_PUMP | {"start": START - timedelta(days=400, minutes=5 * i)} for i in range(5)]
        store.store_heat_pump_samples([*old, HEAT_PUMP])

        removed = store.prune_heat_pump_samples(START - shadow.HEAT_PUMP_KEEP, block=2)
        again = store.prune_heat_pump_samples(START - shadow.HEAT_PUMP_KEEP, block=2)
        left = store.heat_pump_samples("hp", START - timedelta(days=1000))
    finally:
        store.close()

    assert (removed, again) == (5, 0)
    assert [r["start"] for r in left] == [START.isoformat()]


def test_heat_pump_samples_taken_over_by_another_device(tmp_path: Path) -> None:
    """Rows of a former device id move to the new one; at the same time the new one's row stays."""
    store = ShadowStore(tmp_path)
    try:
        store.store_heat_pump_samples([
            HEAT_PUMP | {"device_id": "old", "tv_c": 28.0},
            HEAT_PUMP | {"device_id": "old", "start": START + timedelta(minutes=5), "tv_c": 29.0},
            HEAT_PUMP | {"device_id": "new", "start": START + timedelta(minutes=5), "tv_c": 31.0},
        ])
        assert [(d["device_id"], d["rows"]) for d in store.heat_pump_sample_devices()] == [("old", 2), ("new", 1)]

        moved = store.adopt_heat_pump_samples("old", "new")

        rows = store.heat_pump_samples("new", START)
        devices = store.heat_pump_sample_devices()
    finally:
        store.close()

    assert moved == 1
    assert [r["tv_c"] for r in rows] == [28.0, 31.0]
    assert [d["device_id"] for d in devices] == ["new"]
