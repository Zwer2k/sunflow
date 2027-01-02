"""Shadow mode: record what Sunflow would do next to what actually happened.

Every minute the live values are sampled; at each 15 minute boundary the
finished slot is stored with its averages and the plan is recomputed. The
first slot of a fresh plan is what Sunflow would command right now.
"""

from collections.abc import Callable, Iterator
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
import json
import logging
from pathlib import Path
import sqlite3
from statistics import fmean
import threading
from typing import Any

from sunflow.planning.optimizer import Settings

_LOGGER = logging.getLogger(__name__)

SLOT = timedelta(minutes=15)

# Schema version 1; later changes go into SCHEMA_STEPS only, so new and old databases end up alike
SCHEMA = """
CREATE TABLE IF NOT EXISTS slots (
    start TEXT PRIMARY KEY,
    planned_action TEXT,
    planned_power_w REAL,
    planned_soc_wh REAL,
    planned_pv_w REAL,
    planned_load_w REAL,
    planned_price REAL,
    actual_soc_wh REAL,
    actual_battery_w REAL,
    actual_grid_w REAL,
    actual_pv_w REAL,
    actual_load_w REAL,
    actual_action TEXT,
    samples INTEGER,
    forecast_pv_w REAL,
    weather_cloud REAL,
    actual_loadpoint_w REAL,
    weather_temp REAL,
    plane_forecasts TEXT,
    actual_strings TEXT
)
"""
# Databases from before the schema version (user_version 0) get these columns
ADDED_COLUMNS = {"forecast_pv_w": "REAL", "weather_cloud": "REAL", "actual_loadpoint_w": "REAL", "weather_temp": "REAL", "plane_forecasts": "TEXT", "actual_strings": "TEXT"}
SCHEMA_VERSION = 19
# Heat pump development releases reached this version with the heat pump steps as 9 and 10
BRANCH_HEAT_PUMP_VERSION = 11
# SQL from version n to n + 1; steps only ever get added
SCHEMA_STEPS: dict[int, list[str | Callable[[sqlite3.Connection], None]]] = {
    # Power per controllable consumer (device id -> W)
    1: ["ALTER TABLE slots ADD COLUMN actual_consumers TEXT"],
    # Level per controllable consumer (vehicle %, tank °C)
    2: ["ALTER TABLE slots ADD COLUMN actual_levels TEXT"],
    # Per battery (device id -> {"soc_wh", "action"} planned, {"soc_wh", "battery_w"} measured)
    3: ["ALTER TABLE slots ADD COLUMN planned_batteries TEXT", "ALTER TABLE slots ADD COLUMN actual_batteries TEXT"],
    # The SoC a plan made PLAN_AHEAD before a slot expected at its end, in total and per battery
    4: ["CREATE TABLE plan_ahead (start TEXT PRIMARY KEY, soc_wh REAL, batteries TEXT)"],
    # Per plane and local day: the share of its clean yield expected the day before, by season and as now
    5: ["CREATE TABLE soiling_ahead (day TEXT, plane TEXT, expected REAL, current REAL, PRIMARY KEY (day, plane))"],
    # PV and house load that plan expected for the slot: the plan of the slot itself is corrected by the day so far
    6: ["ALTER TABLE plan_ahead ADD COLUMN pv_w REAL", "ALTER TABLE plan_ahead ADD COLUMN load_w REAL"],
    # Per wallbox the vehicle plugged in during the slot (and the scanned card); sessions imported from evcc
    7: [
        "ALTER TABLE slots ADD COLUMN actual_vehicles TEXT",
        "CREATE TABLE imported_sessions (source TEXT, id TEXT, start TEXT, end TEXT, device_id TEXT, loadpoint TEXT,"
        " vehicle_id TEXT, vehicle TEXT, card TEXT, energy_wh REAL, charging_s REAL, solar_share REAL, cost_eur REAL,"
        " co2_g_per_kwh REAL,"
        " PRIMARY KEY (source, id))",
    ],
    # evcc's CSV export also has the vehicle's state of charge before and after
    8: ["ALTER TABLE imported_sessions ADD COLUMN soc_start REAL", "ALTER TABLE imported_sessions ADD COLUMN soc_end REAL"],
    # What the evening plan of the day before expected per slot (PV corrected and raw, load, SoC, raw forecast
    # per plane including planes not planned with); forecasts of planes not planned with per slot
    9: [
        "CREATE TABLE plan_dayahead (start TEXT PRIMARY KEY, made TEXT, pv_w REAL, raw_pv_w REAL, load_w REAL,"
        " soc_wh REAL, planes TEXT)",
        "ALTER TABLE slots ADD COLUMN unused_plane_forecasts TEXT",
    ],
    # Why the plan charged from the grid (kept when the charge began, by the end of the period it was for);
    # each past day computed again as it ran, without control and with a perfect forecast
    10: [
        "CREATE TABLE charge_reasons (until TEXT PRIMARY KEY, start TEXT, made TEXT, data TEXT)",
        "CREATE TABLE day_reviews (day TEXT PRIMARY KEY, version INTEGER, made TEXT, data TEXT)",
    ],
    # 5 minute means of a heat pump with its states (design/heat_pump.md, sections 13 and 15); kept a year
    11: [
        "CREATE TABLE heat_pump_samples (device_id TEXT, start TEXT, samples INTEGER,"
        " tv_c REAL, tr_c REAL, tvbh_c REAL, tv_max_c REAL, heat_w REAL, heat_source TEXT, outside_c REAL,"
        " bypass_pct REAL, setpoint_c REAL, max_setpoint_c REAL, written_c REAL, compressor REAL,"
        " program TEXT, activity TEXT, strategy TEXT, error TEXT, rooms TEXT, events TEXT, flags TEXT,"
        " PRIMARY KEY (device_id, start))",
        # Clearing out rows older than a year goes by start over all devices
        "CREATE INDEX heat_pump_samples_start ON heat_pump_samples (start)",
    ],
    # Per heat pump row the flow target and the room setpoint in force (mean of the minutes), for the history view
    12: [
        "ALTER TABLE heat_pump_samples ADD COLUMN target_c REAL",
        "ALTER TABLE heat_pump_samples ADD COLUMN room_setpoint_c REAL",
    ],
    # Heat that does not come from the heating, only recorded (design/heat_pump.md 6.1): persons at home, guests,
    # PV power per string (string key -> W)
    13: [
        "ALTER TABLE heat_pump_samples ADD COLUMN persons REAL",
        "ALTER TABLE heat_pump_samples ADD COLUMN guests REAL",
        "ALTER TABLE heat_pump_samples ADD COLUMN pv TEXT",
    ],
    # Heat pump rows from before flags.stale: rooms back from unavailable with a value an integration only sent
    # again count as stale until that value changes (design/heat_pump.md 6)
    14: [lambda db: _mark_returned_rooms(db)],
    # Electric power of the heat pump per row (mean W), for the heating statistics
    15: ["ALTER TABLE heat_pump_samples ADD COLUMN electric_w REAL"],
    # Strings and consumers without any value in the slot (JSON list of keys); their power is stored as 0 W
    16: ["ALTER TABLE slots ADD COLUMN missing_values TEXT"],
    # How many of the chosen persons were at home (mean), to know when nobody was
    17: ["ALTER TABLE slots ADD COLUMN actual_persons REAL"],
    # 1 where the PV sat at a limit (Sunflow's or the fixed feed-in limit): less than the sun gave
    18: ["ALTER TABLE slots ADD COLUMN pv_cut INTEGER"],
}
# Per table whether an import takes it over; a table missing here is taken over too.
# Only what can be thrown away may be left out.
IMPORT_TABLES: dict[str, bool] = {
    "slots": True,
    "plan_ahead": True,
    "soiling_ahead": True,
    "imported_sessions": True,
    "plan_dayahead": True,
    "charge_reasons": True,
    "day_reviews": True,
    "heat_pump_samples": True,
}
HEAT_PUMP_COLUMNS = (
    "device_id", "start", "samples", "tv_c", "tr_c", "tvbh_c", "tv_max_c", "heat_w", "heat_source", "outside_c",
    "bypass_pct", "setpoint_c", "max_setpoint_c", "written_c", "compressor", "program", "activity", "strategy",
    "error", "rooms", "events", "flags", "target_c", "room_setpoint_c", "persons", "guests", "pv", "electric_w",
)  # fmt: skip
HEAT_PUMP_JSON = ("rooms", "events", "flags", "pv")
# Heat pump samples are kept this long; older ones are deleted in blocks of this many rows
HEAT_PUMP_KEEP = timedelta(days=365)
PRUNE_BLOCK = 5000
# A string or consumer silent for longer was off, not only unreachable
GAP_MAX = timedelta(hours=3)
# Power (W) next to a gap from which a consumer counts as running
GAP_RUNNING_W = 50.0
# Stored as JSON objects (key -> W)
JSON_COLUMNS = (
    "plane_forecasts", "actual_strings", "actual_consumers", "actual_levels", "planned_batteries", "actual_batteries",
    "ahead_batteries", "actual_vehicles", "unused_plane_forecasts", "dayahead_planes",
)  # fmt: skip
# each_row() reads this much at once
ROWS_AT_ONCE = timedelta(days=30)
# The plan a slot is compared with: every replan starts from the measured SoC, so the latest one
# matches the measurement by construction
PLAN_AHEAD = timedelta(hours=6)
# The first plan from this local hour on is kept as the day-ahead forecast of the next day
DAYAHEAD_HOUR = 18


def slot_start(moment: datetime) -> datetime:
    """Return the start of the 15 minute slot containing moment (UTC)."""
    moment = moment.astimezone(UTC)
    return moment.replace(minute=moment.minute - moment.minute % 15, second=0, microsecond=0)


@dataclass(kw_only=True)
class Sample:
    """Live values at one moment (W, Wh; battery + = charge, grid + = import)."""

    soc_wh: float | None
    battery_w: float | None
    grid_w: float | None
    pv_w: float | None
    load_w: float | None
    # Power of all controllable consumers (wallbox, heating rod, own consumers)
    loadpoint_w: float | None = None
    # The same per consumer (device id)
    consumers: dict[str, float] = field(default_factory=dict)
    # Their level (vehicle %, tank °C) by device id
    levels: dict[str, float] = field(default_factory=dict)
    # DC power per PV string ("<device id>:<string>")
    strings: dict[str, float] = field(default_factory=dict)
    # SoC and power of every battery (device id); soc_wh and battery_w are their sums
    battery_socs: dict[str, float] = field(default_factory=dict)
    battery_powers: dict[str, float] = field(default_factory=dict)
    # load_w from the balance, not measured
    load_calculated: bool = False
    # Strings and consumers without a value, counted as 0 W above
    missing: set[str] = field(default_factory=set)
    # Persons at home, None unless the user chose persons
    persons: int | None = None
    # When it was read
    at: datetime | None = None
    # The PV sits at a limit: it says nothing about the sun
    pv_cut: bool = False


def uncut(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The slots whose measured PV is what the sun gave, to learn and correct the forecast from."""
    return [row for row in rows if not row.get("pv_cut")]


@dataclass(kw_only=True)
class SlotRecorder:
    """Collects samples of the running slot."""

    start: datetime
    samples: list[Sample] = field(default_factory=list)

    def means(self, attribute: str) -> dict[str, float]:
        """Per key the mean of the samples that had a value; 0 W without any."""
        result = {}
        for key in {k for s in self.samples for k in getattr(s, attribute)}:
            present = [getattr(s, attribute)[key] for s in self.samples if key in getattr(s, attribute) and key not in s.missing]
            result[key] = fmean(present) if present else 0.0
        return result

    def summary(self) -> dict[str, Any]:
        """Average the powers; the SoC is the last reading of the slot."""

        def mean(attribute: str) -> float | None:
            values = [getattr(s, attribute) for s in self.samples if getattr(s, attribute) is not None]
            return fmean(values) if values else None

        socs = [s.soc_wh for s in self.samples if s.soc_wh is not None]
        strings, consumers = self.means("strings"), self.means("consumers")
        silent = {
            key
            for key in (*strings, *consumers)
            if all(key in s.missing or (key not in s.strings and key not in s.consumers) for s in self.samples)
        }
        result = {
            "actual_soc_wh": socs[-1] if socs else None,
            "actual_battery_w": mean("battery_w"),
            "actual_grid_w": mean("grid_w"),
            "actual_pv_w": mean("pv_w"),
            "pv_cut": int(any(s.pv_cut for s in self.samples)),
            "actual_load_w": mean("load_w"),
            # A short dropout must not dilute the power
            "actual_loadpoint_w": sum(consumers.values())
            if any(s.missing & consumers.keys() for s in self.samples)
            else mean("loadpoint_w"),
            "missing_values": json.dumps(sorted(silent)) if silent else None,
            "actual_strings": json.dumps(strings),
            "actual_consumers": json.dumps(consumers),
            "actual_levels": json.dumps(
                {
                    key: fmean(s.levels[key] for s in self.samples if key in s.levels)
                    for key in {k for s in self.samples for k in s.levels}
                }
            ),
            "actual_batteries": json.dumps(
                {
                    key: {
                        # The SoC at the slot end, like the site's; the power as mean
                        "soc_wh": next((s.battery_socs[key] for s in reversed(self.samples) if key in s.battery_socs), None),
                        "battery_w": fmean(values) if (values := [s.battery_powers[key] for s in self.samples if key in s.battery_powers]) else None,
                    }
                    for key in {k for s in self.samples for k in (*s.battery_socs, *s.battery_powers)}
                }
            ),
            "samples": len(self.samples),
            "actual_persons": mean("persons"),
        }
        result["actual_action"] = actual_action(result["actual_grid_w"], result["actual_battery_w"])
        return result


def consumed_wh(
    rows: list[dict[str, Any]], running: SlotRecorder | None, device_id: str, since: datetime, now: datetime
) -> float:
    """What a consumer took since then: the recorded quarter hours and the running one so far."""
    parts = [(datetime.fromisoformat(row["start"]), SLOT, row["actual_consumers"].get(device_id) or 0.0) for row in rows]
    if running is not None:
        parts.append((running.start, now - running.start, running.means("consumers").get(device_id, 0.0)))
    return sum(power * max((start + length - max(start, since)) / timedelta(hours=1), 0.0) for start, length, power in parts)


def actual_action(grid: float | None, battery: float | None) -> str | None:
    """Classify what the battery actually did from grid (+ import) and battery (+ charge).

    The grid meter is the reliable reference: PV readings of hybrid inverters are
    often coarse DC values that do not balance with the AC load.
    """
    if grid is None or battery is None:
        return None
    threshold = Settings().action_threshold_w
    if battery < -threshold and grid < -threshold:
        return "force_discharge"
    if battery > threshold and grid > threshold:
        return "force_charge"
    if abs(battery) <= threshold and grid > threshold:
        return "hold"
    if battery < -threshold and grid > threshold:
        # The battery covers only part of the deficit
        return "limit_discharge"
    return "auto"


class ShadowBackupError(Exception):
    """The copy before a migration could not be written (the database is migrated all the same)."""


def backup_before_migration(db: sqlite3.Connection, path: Path) -> Path | None:
    """Keep a copy <name>.v<n>.db of a database about to be migrated, for going back to that release.

    Nothing is copied for a database at (or above) SCHEMA_VERSION or a fresh, empty one; an
    existing copy of the same name stays as it is. Raises ShadowBackupError if the copy fails.
    """
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version >= SCHEMA_VERSION or db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table'").fetchone() is None:
        return None
    kept = path.with_name(f"{path.stem}.v{version}.db")
    if kept.exists():
        _drop_older_copies(path, kept)
        return kept
    # Written under a temporary name: a copy cut short (disk full) must not pass for a complete one
    partial = kept.with_name(f"{kept.name}.tmp")
    try:
        target = sqlite3.connect(partial)
        try:
            db.backup(target)
        finally:
            target.close()
        partial.replace(kept)
    except (sqlite3.Error, OSError) as err:
        with suppress(OSError):
            partial.unlink(missing_ok=True)
        raise ShadowBackupError(f"Could not back up {path.name} to {kept.name} before migrating it: {err}") from err
    _LOGGER.info("Shadow database backed up to %s before migrating it from version %s", kept.name, version)
    _drop_older_copies(path, kept)
    return kept


def _drop_older_copies(path: Path, kept: Path) -> None:
    """Only the copy of the latest migration is kept: the way back to the release before it."""
    for other in path.parent.glob(f"{path.stem}.v*.db"):
        if other != kept:
            with suppress(OSError):
                other.unlink()
                _LOGGER.info("Older copy %s of the shadow database removed", other.name)


def migrate(db: sqlite3.Connection) -> None:
    """Bring a shadow database to SCHEMA_VERSION; one of a newer Sunflow is left as it is."""
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version > SCHEMA_VERSION:
        return
    with db:
        db.execute(SCHEMA)
        if version == 0:
            existing = {row[1] for row in db.execute("PRAGMA table_info(slots)")}
            for column, kind in ADDED_COLUMNS.items():
                if column not in existing:
                    db.execute(f"ALTER TABLE slots ADD COLUMN {column} {kind}")
            version = 1
        if version <= BRANCH_HEAT_PUMP_VERSION and _has_table(db, "heat_pump_samples"):
            # Written by a heat pump development release, which used versions 9 and 10 for the heat pump
            # steps: every step from 9 on runs again, those already done leave nothing to change
            version = min(version, 9)
        for step in range(version, SCHEMA_VERSION):
            for statement in SCHEMA_STEPS[step]:
                if callable(statement):
                    # A step on the data itself; it leaves rows it already changed as they are
                    statement(db)
                    continue
                try:
                    db.execute(statement)
                except sqlite3.OperationalError as err:
                    # Each statement commits on its own: one interrupted between them left its part behind
                    if "duplicate column name" not in str(err) and "already exists" not in str(err):
                        raise
            db.execute(f"PRAGMA user_version = {step + 1}")
        db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def returned_rooms(rows: list[tuple[dict[str, Any], dict[str, Any]]]) -> list[set[str]]:
    """Per row (rooms, flags) of one device, oldest first: the rooms that came back after rows without them with
    the value they had before, as long as it does not change (design/heat_pump.md 6). Rows missing altogether are
    no absence."""
    result: list[set[str]] = []
    last: dict[str, float] = {}
    away: set[str] = set()
    back: dict[str, float] = {}
    for rooms, _ in rows:
        marked: set[str] = set()
        for entity_id in set(last) - set(rooms):
            away.add(entity_id)
            back.pop(entity_id, None)
        for entity_id, value in rooms.items():
            if not isinstance(value, int | float) or isinstance(value, bool):
                continue
            if entity_id in away:
                away.discard(entity_id)
                if abs(float(value) - last[entity_id]) <= 1e-9:
                    back[entity_id] = float(value)
            if entity_id in back:
                if abs(float(value) - back[entity_id]) > 1e-9:
                    del back[entity_id]
                else:
                    marked.add(entity_id)
            last[entity_id] = float(value)
        result.append(marked)
    return result


def _mark_returned_rooms(db: sqlite3.Connection) -> None:
    """Add the rooms returned_rooms finds to flags.stale of the heat pump rows."""
    if not _has_table(db, "heat_pump_samples"):
        return
    devices = [row[0] for row in db.execute("SELECT DISTINCT device_id FROM heat_pump_samples")]
    for device_id in devices:
        stored = db.execute(
            "SELECT rowid, rooms, flags FROM heat_pump_samples WHERE device_id = ? ORDER BY start", (device_id,)
        ).fetchall()
        rows = []
        for _, rooms, flags in stored:
            try:
                parsed_rooms = json.loads(rooms) if rooms else {}
                parsed_flags = json.loads(flags) if flags else {}
            except ValueError:
                parsed_rooms, parsed_flags = {}, {}
            rows.append((parsed_rooms if isinstance(parsed_rooms, dict) else {}, parsed_flags if isinstance(parsed_flags, dict) else {}))
        updates = []
        for (rowid, _, _), (_, flags), marked in zip(stored, rows, returned_rooms(rows), strict=True):
            if not marked:
                continue
            known = set(flags.get("stale") or [])
            if marked <= known:
                continue
            updates.append((json.dumps(flags | {"stale": sorted(known | marked)}, ensure_ascii=False), rowid))
        db.executemany("UPDATE heat_pump_samples SET flags = ? WHERE rowid = ?", updates)


def _has_table(db: sqlite3.Connection, name: str) -> bool:
    """Whether the main database has a table of that name."""
    return db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone() is not None


def _tables(db: sqlite3.Connection, schema: str) -> list[str]:
    """Names of the tables in an attached database (main, export), SQLite's own left out."""
    return [
        row[0]
        for row in db.execute(
            f"SELECT name FROM {schema}.sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"  # noqa: S608
        )
    ]


def _columns(db: sqlite3.Connection, schema: str, table: str) -> list[str]:
    """Column names of a table in an attached database."""
    return [row[0] for row in db.execute("SELECT name FROM pragma_table_info(?, ?)", (table, schema))]


class ShadowStore:
    """SQLite storage of planned and actual slot values."""

    def __init__(self, data_dir: Path) -> None:
        """Open (and create) the database."""
        data_dir.mkdir(parents=True, exist_ok=True)
        path = data_dir / "shadow.db"
        self._db = sqlite3.connect(path, check_same_thread=False)
        # The connection is shared by worker threads (runner, export, import); sqlite3
        # leaves serializing writes to the caller
        self._lock = threading.Lock()
        # Why no copy was kept before the migration (no room, no permission); shown in the setup summary
        self.backup_error: str | None = None
        try:
            try:
                backup_before_migration(self._db, path)
            except ShadowBackupError as err:
                # Migrated all the same: without it Sunflow would not start and control nothing at all; only going
                # back to the release before is not possible then
                _LOGGER.warning("%s; migrated without it", err)
                self.backup_error = str(err)
            migrate(self._db)
        except BaseException:
            self._db.close()
            raise

    def close(self) -> None:
        """Close the database."""
        with self._lock:
            self._db.close()

    def store_planned(self, start: datetime, planned: dict[str, Any]) -> None:
        """Store what Sunflow would do in the slot starting at start."""
        with self._lock:
            self._db.execute(
                """
                INSERT INTO slots (start, planned_action, planned_power_w, planned_soc_wh,
                                   planned_pv_w, planned_load_w, planned_price, forecast_pv_w, weather_cloud,
                                   weather_temp, plane_forecasts, planned_batteries, unused_plane_forecasts)
                VALUES (:start, :action, :power, :soc, :pv, :load, :price, :forecast_pv, :cloud, :temp, :planes, :batteries,
                        :unused_planes)
                ON CONFLICT(start) DO UPDATE SET
                    planned_batteries = excluded.planned_batteries,
                    unused_plane_forecasts = excluded.unused_plane_forecasts,
                    forecast_pv_w = excluded.forecast_pv_w,
                    weather_cloud = excluded.weather_cloud,
                    weather_temp = excluded.weather_temp,
                    plane_forecasts = excluded.plane_forecasts,
                    planned_action = excluded.planned_action,
                    planned_power_w = excluded.planned_power_w,
                    planned_soc_wh = excluded.planned_soc_wh,
                    planned_pv_w = excluded.planned_pv_w,
                    planned_load_w = excluded.planned_load_w,
                    planned_price = excluded.planned_price
                """,
                {
                    "start": start.isoformat(), "forecast_pv": None, "cloud": None, "temp": None, "planes": None,
                    "batteries": None, "unused_planes": None, **planned,
                },
            )
            self._db.commit()

    def store_outlook(self, start: datetime, outlook: dict[str, Any]) -> None:
        """Store forecast, weather and price of a slot without a plan; what a plan stored for it before stays."""
        with self._lock:
            self._db.execute(
                """
                INSERT INTO slots (start, planned_price, forecast_pv_w, weather_cloud, weather_temp, plane_forecasts,
                                   unused_plane_forecasts)
                VALUES (:start, :price, :forecast_pv, :cloud, :temp, :planes, :unused_planes)
                ON CONFLICT(start) DO UPDATE SET
                    planned_price = excluded.planned_price,
                    forecast_pv_w = excluded.forecast_pv_w,
                    weather_cloud = excluded.weather_cloud,
                    weather_temp = excluded.weather_temp,
                    plane_forecasts = excluded.plane_forecasts,
                    unused_plane_forecasts = excluded.unused_plane_forecasts
                WHERE planned_action IS NULL
                """,
                {"start": start.isoformat(), **outlook},
            )
            self._db.commit()

    def store_ahead(
        self, start: datetime, soc_wh: float, batteries: dict[str, float], pv_w: float | None = None, load_w: float | None = None
    ) -> None:
        """Keep what the plan expects for the slot at start (SoC at its end, PV, load); the first plan to say so stays."""
        with self._lock:
            self._db.execute(
                "INSERT OR IGNORE INTO plan_ahead (start, soc_wh, batteries, pv_w, load_w) VALUES (?, ?, ?, ?, ?)",
                (start.astimezone(UTC).isoformat(), soc_wh, json.dumps(batteries), pv_w, load_w),
            )
            self._db.commit()

    def store_dayahead(self, made: datetime, rows: list[tuple[datetime, float, float, float, float, dict[str, float]]]) -> None:
        """Keep the next day's expectation (start, PV, raw PV, load, SoC, raw forecast per plane); the first plan stays."""
        with self._lock:
            self._db.executemany(
                "INSERT OR IGNORE INTO plan_dayahead (start, made, pv_w, raw_pv_w, load_w, soc_wh, planes)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    (start.astimezone(UTC).isoformat(), made.astimezone(UTC).isoformat(), pv, raw, load, soc, json.dumps(planes))
                    for start, pv, raw, load, soc, planes in rows
                ],
            )
            self._db.commit()

    def store_soiling_ahead(self, day: date, plane: str, expected: float, current: float) -> None:
        """Keep the expectation for a day; the first one made stays."""
        with self._lock:
            self._db.execute(
                "INSERT OR IGNORE INTO soiling_ahead (day, plane, expected, current) VALUES (?, ?, ?, ?)",
                (day.isoformat(), plane, expected, current),
            )
            self._db.commit()

    def soiling_ahead(self, since: date) -> dict[str, dict[date, tuple[float, float]]]:
        """Stored expectations per plane: day -> (by season, as now)."""
        with self._lock:
            rows = self._db.execute(
                "SELECT day, plane, expected, current FROM soiling_ahead WHERE day >= ?", (since.isoformat(),)
            ).fetchall()
        result: dict[str, dict[date, tuple[float, float]]] = {}
        for day, plane, expected, current in rows:
            result.setdefault(plane, {})[date.fromisoformat(day)] = (expected, current)
        return result

    def store_charge_reason(self, until: datetime, start: datetime, data: dict[str, Any]) -> None:
        """Keep why the plan charges from the grid; the plan at the beginning of the charge stays."""
        with self._lock:
            self._db.execute(
                "INSERT OR IGNORE INTO charge_reasons (until, start, made, data) VALUES (?, ?, ?, ?)",
                (until.astimezone(UTC).isoformat(), start.astimezone(UTC).isoformat(), datetime.now(UTC).isoformat(), json.dumps(data)),
            )
            self._db.commit()

    def charge_reasons(self, since: datetime) -> list[dict[str, Any]]:
        """The kept reasons of charges that began at or after since, oldest first."""
        with self._lock:
            rows = self._db.execute(
                "SELECT data FROM charge_reasons WHERE start >= ? ORDER BY start", (since.astimezone(UTC).isoformat(),)
            ).fetchall()
        return [json.loads(data) for (data,) in rows]

    def store_review(self, day: date, version: int, data: dict[str, Any] | None) -> None:
        """Keep the review of a day; None marks a day without a complete record (not tried again)."""
        with self._lock:
            self._db.execute(
                "INSERT OR REPLACE INTO day_reviews (day, version, made, data) VALUES (?, ?, ?, ?)",
                (day.isoformat(), version, datetime.now(UTC).isoformat(), json.dumps(data) if data is not None else None),
            )
            self._db.commit()

    def reviewed_days(self, version: int) -> set[date]:
        """Days reviewed (or found incomplete) with this version of the computation."""
        with self._lock:
            rows = self._db.execute("SELECT day FROM day_reviews WHERE version = ?", (version,)).fetchall()
        return {date.fromisoformat(day) for (day,) in rows}

    def reviews(self, since: date) -> list[dict[str, Any]]:
        """The reviews of complete days from since on, oldest first."""
        with self._lock:
            rows = self._db.execute(
                "SELECT data FROM day_reviews WHERE day >= ? AND data IS NOT NULL ORDER BY day", (since.isoformat(),)
            ).fetchall()
        return [json.loads(data) for (data,) in rows]

    def store_vehicles(self, start: datetime, vehicles: dict[str, dict[str, Any]]) -> None:
        """Per wallbox the vehicle plugged in during the slot (and its card), for the charging statistics."""
        with self._lock:
            self._db.execute(
                "INSERT INTO slots (start, actual_vehicles) VALUES (?, ?)"
                " ON CONFLICT(start) DO UPDATE SET actual_vehicles = excluded.actual_vehicles",
                (start.astimezone(UTC).isoformat(), json.dumps(vehicles)),
            )
            self._db.commit()

    def store_imported_sessions(self, sessions: list[dict[str, Any]]) -> int:
        """Keep sessions imported from another system; one already there (same source and id) stays as it is."""
        columns = (
            "source", "id", "start", "end", "device_id", "loadpoint", "vehicle_id", "vehicle", "card", "energy_wh",
            "charging_s", "solar_share", "cost_eur", "co2_g_per_kwh", "soc_start", "soc_end",
        )  # fmt: skip
        with self._lock:
            before = self._db.total_changes
            self._db.executemany(
                f"INSERT OR IGNORE INTO imported_sessions ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})",  # noqa: S608
                [tuple(s.get(c) for c in columns) for s in sessions],
            )
            self._db.commit()
            return self._db.total_changes - before

    def imported_sessions(self) -> list[dict[str, Any]]:
        """All imported sessions, oldest first."""
        with self._lock:
            cursor = self._db.execute("SELECT * FROM imported_sessions ORDER BY start")
            names = [c[0] for c in cursor.description]
            return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]

    def remove_imported_sessions(self, source: str) -> int:
        """Forget the sessions of one import source (to import again)."""
        with self._lock:
            removed = self._db.execute("DELETE FROM imported_sessions WHERE source = ?", (source,)).rowcount
            self._db.commit()
            return removed

    def store_heat_pump_samples(self, rows: list[dict[str, Any]]) -> None:
        """Keep 5 minute rows of heat pumps; a row of the same device and start is replaced."""
        if not rows:
            return
        values = []
        for row in rows:
            record = {c: row.get(c) for c in HEAT_PUMP_COLUMNS}
            record["start"] = row["start"].astimezone(UTC).isoformat() if isinstance(row["start"], datetime) else row["start"]
            for column in HEAT_PUMP_JSON:
                if record[column] is not None:
                    record[column] = json.dumps(record[column], ensure_ascii=False)
            values.append(tuple(record[c] for c in HEAT_PUMP_COLUMNS))
        with self._lock:
            self._db.executemany(
                f"INSERT OR REPLACE INTO heat_pump_samples ({', '.join(HEAT_PUMP_COLUMNS)})"  # noqa: S608
                f" VALUES ({', '.join('?' for _ in HEAT_PUMP_COLUMNS)})",
                values,
            )
            self._db.commit()

    def heat_pump_samples(self, device_id: str, since: datetime, until: datetime | None = None) -> list[dict[str, Any]]:
        """The 5 minute rows of a heat pump from since on (before until, if given), oldest first; JSON columns decoded."""
        with self._lock:
            cursor = self._db.execute(
                "SELECT * FROM heat_pump_samples WHERE device_id = ? AND start >= ? AND (? IS NULL OR start < ?) ORDER BY start",
                (device_id, since.astimezone(UTC).isoformat(), *([until.astimezone(UTC).isoformat()] * 2 if until else [None, None])),
            )
            names = [c[0] for c in cursor.description]
            rows = [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
        for row in rows:
            for column in HEAT_PUMP_JSON:
                # A row written by another version may hold something else: then empty
                try:
                    row[column] = json.loads(row[column]) if row.get(column) else None
                except ValueError:
                    row[column] = None
        return rows

    def heat_pump_sample_devices(self) -> list[dict[str, Any]]:
        """Per device id in heat_pump_samples: rows, first and last start."""
        with self._lock:
            rows = self._db.execute(
                "SELECT device_id, COUNT(*), MIN(start), MAX(start) FROM heat_pump_samples GROUP BY device_id ORDER BY MIN(start)"
            ).fetchall()
        return [{"device_id": d, "rows": n, "first": first, "last": last} for d, n, first, last in rows]

    def adopt_heat_pump_samples(self, source: str, target: str) -> int:
        """Move the rows of source to target; where target has a row of the same start, the target's stays.
        Returns how many rows moved (the rest of source is deleted)."""
        with self._lock:
            moved = self._db.execute(
                "UPDATE OR IGNORE heat_pump_samples SET device_id = ? WHERE device_id = ?", (target, source)
            ).rowcount
            self._db.execute("DELETE FROM heat_pump_samples WHERE device_id = ?", (source,))
            self._db.commit()
        return moved

    def prune_heat_pump_samples(self, before: datetime, block: int = PRUNE_BLOCK) -> int:
        """Delete heat pump rows starting before before, a block at a time; returns how many."""
        removed = 0
        cutoff = before.astimezone(UTC).isoformat()
        while True:
            # The lock is released between the blocks: recording and reading go on meanwhile
            with self._lock:
                count = self._db.execute(
                    "DELETE FROM heat_pump_samples WHERE rowid IN"
                    " (SELECT rowid FROM heat_pump_samples WHERE start < ? LIMIT ?)",
                    (cutoff, block),
                ).rowcount
                self._db.commit()
            removed += count
            if count < block:
                return removed

    def rename_string(self, old: str, new: str) -> None:
        """Recorded values of a PV string go on under another key."""
        paths = {"old": f'$."{old}"', "new": f'$."{new}"'}
        with self._lock:
            self._db.execute(
                "UPDATE slots SET actual_strings = json_set(json_remove(actual_strings, :old), :new, json_extract(actual_strings, :old)) "
                "WHERE json_extract(actual_strings, :old) IS NOT NULL",
                paths,
            )
            self._db.commit()

    def store_actual(self, start: datetime, actual: dict[str, Any]) -> None:
        """Store the measured averages of a finished slot."""
        with self._lock:
            columns = ", ".join(actual)
            updates = ", ".join(f"{k} = excluded.{k}" for k in actual)
            self._db.execute(
                f"INSERT INTO slots (start, {columns}) VALUES (:start, {', '.join(':' + k for k in actual)}) "  # noqa: S608
                f"ON CONFLICT(start) DO UPDATE SET {updates}",
                {"start": start.isoformat(), **actual},
            )
            self._db.commit()

    def backup_to(self, path: Path) -> None:
        """Write a consistent copy of the database to path."""
        with self._lock:
            target = sqlite3.connect(path)
            try:
                self._db.backup(target)
            finally:
                target.close()

    def merge_from(self, path: Path) -> dict[str, int]:
        """Merge the tables of another shadow database (an unpacked export); rows with the same key are replaced.

        An export of an older version is migrated first (path must be a copy); tables and columns
        only a newer version knows are left out, tables only this database has stay as they are.
        All tables are merged in one transaction. Returns the number of rows taken per table.
        """
        other = sqlite3.connect(path)
        try:
            migrate(other)
        finally:
            other.close()
        with self._lock:
            self._db.execute("ATTACH DATABASE ? AS export", (str(path),))
            try:
                theirs = set(_tables(self._db, "export"))
                counts: dict[str, int] = {}
                # Commits all tables or, on an error, none
                with self._db:
                    for table in _tables(self._db, "main"):
                        if table not in theirs or not IMPORT_TABLES.get(table, True):
                            continue
                        known = set(_columns(self._db, "export", table))
                        # Only names of the own schema reach the SQL
                        names = ", ".join(f'"{c}"' for c in _columns(self._db, "main", table) if c in known)
                        counts[table] = self._db.execute(
                            f'INSERT OR REPLACE INTO main."{table}" ({names}) SELECT {names} FROM export."{table}"'  # noqa: S608
                        ).rowcount
            finally:
                self._db.execute("DETACH DATABASE export")
            return counts

    def hourly_prices(self, since: datetime) -> dict[datetime, float]:
        """The planned import price of the slots (€/kWh as paid), as mean per hour."""
        with self._lock:
            rows = self._db.execute(
                "SELECT start, planned_price FROM slots WHERE start >= ? AND planned_price IS NOT NULL",
                (since.astimezone(UTC).isoformat(),),
            ).fetchall()
        sums: dict[datetime, list[float]] = {}
        for start, price in rows:
            hour = datetime.fromisoformat(start).astimezone(UTC).replace(minute=0, second=0, microsecond=0)
            sums.setdefault(hour, []).append(price)
        return {hour: sum(values) / len(values) for hour, values in sums.items()}

    def cut_hours(self) -> set[datetime]:
        """The hours (UTC) in which the PV sat at a limit, to leave out of what is learned from it."""
        with self._lock:
            rows = self._db.execute("SELECT start FROM slots WHERE pv_cut = 1").fetchall()
        return {datetime.fromisoformat(start).astimezone(UTC).replace(minute=0, second=0, microsecond=0) for (start,) in rows}

    def each_row(self, since: datetime) -> Iterator[dict[str, Any]]:
        """All slots starting at or after since, oldest first, read month by month: years at once fill the memory."""
        with self._lock:
            first = self._db.execute("SELECT min(start) FROM slots WHERE start >= ?", (since.astimezone(UTC).isoformat(),)).fetchone()[0]
        if first is None:
            return
        begin, now = datetime.fromisoformat(first), datetime.now(UTC)
        # A gap across the border is seen whole from both sides
        margin = GAP_MAX + 2 * SLOT
        while begin <= now:
            end = begin + ROWS_AT_ONCE
            for row in self.rows(begin - margin, end + margin):
                if begin <= datetime.fromisoformat(row["start"]) < end:
                    yield row
            begin = end

    def rows(self, since: datetime, until: datetime | None = None) -> list[dict[str, Any]]:
        """Return all slots starting at or after since (and before until), oldest first."""
        with self._lock:
            cursor = self._db.execute(
                "SELECT slots.*, plan_ahead.soc_wh AS ahead_soc_wh, plan_ahead.batteries AS ahead_batteries,"
                " plan_ahead.pv_w AS ahead_pv_w, plan_ahead.load_w AS ahead_load_w,"
                " plan_dayahead.pv_w AS dayahead_pv_w, plan_dayahead.raw_pv_w AS dayahead_raw_pv_w,"
                " plan_dayahead.load_w AS dayahead_load_w, plan_dayahead.soc_wh AS dayahead_soc_wh,"
                " plan_dayahead.planes AS dayahead_planes"
                " FROM slots LEFT JOIN plan_ahead USING (start) LEFT JOIN plan_dayahead USING (start)"
                " WHERE start >= ? AND start < ? ORDER BY start",
                (since.astimezone(UTC).isoformat(), until.astimezone(UTC).isoformat() if until is not None else "9999"),
            )
            names = [c[0] for c in cursor.description]
            rows = [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
            for row in rows:
                for column in JSON_COLUMNS:
                    row[column] = json.loads(row[column]) if row.get(column) else {}
                row["missing_values"] = json.loads(row["missing_values"]) if row.get("missing_values") else []
            drop_gaps(rows)
            # Classify from the stored values so older rows follow the current rules
            for row in rows:
                if row["actual_grid_w"] is not None and row["actual_battery_w"] is not None:
                    row["actual_action"] = actual_action(row["actual_grid_w"], row["actual_battery_w"])
            return rows


def drop_gaps(rows: list[dict[str, Any]]) -> None:
    """Take out powers stored as 0 W only because the value was missing for a while.

    Without a value a device is usually off (an inverter at night or under snow), so 0 W stays. Between
    two measured powers and for at most GAP_MAX it was only silent: a string then has no value, and what
    the consumers took is unknown if this one ran before or after.
    """
    for key in {key for row in rows for key in row["missing_values"]}:
        index = 0
        while index < len(rows):
            if key not in rows[index]["missing_values"]:
                index += 1
                continue
            first = index
            while index < len(rows) and key in rows[index]["missing_values"]:
                index += 1
            if first == 0 or index == len(rows):
                continue
            before, after = rows[first - 1], rows[index]
            if datetime.fromisoformat(after["start"]) - datetime.fromisoformat(before["start"]) > GAP_MAX + SLOT:
                continue
            around = [side[column].get(key) for side in (before, after) for column in ("actual_strings", "actual_consumers")]
            powers = [power for power in around if power is not None]
            for row in rows[first:index]:
                if key in row["actual_strings"] and len(powers) == 2 and min(powers) > 0:
                    del row["actual_strings"][key]
                elif key in row["actual_consumers"] and powers and max(powers) > GAP_RUNNING_W:
                    row["actual_loadpoint_w"] = None


def comparable(planned: str) -> str:
    """Planned action as the measurement can tell it.

    Charging while exporting looks the same for a limited charge and for a battery
    charging at its maximum power, so both count as self-consumption.
    """
    return "auto" if planned == "limit_charge" else planned


def same_decision(planned: str, planned_power_w: float | None, actual: str, battery_w: float | None) -> bool:
    """The measurement matches the plan.

    A discharge limit above the demand never bites: the battery covers everything, which looks
    like self-consumption. Discharging at most the limit (with some tolerance) keeps to the plan.
    """
    if comparable(planned) == actual:
        return True
    if planned != "limit_discharge" or actual != "auto" or battery_w is None:
        return False
    limit = abs(planned_power_w) if planned_power_w is not None else None
    tolerance = max(Settings().action_threshold_w, 0.1 * (limit or 0.0))
    return limit is None or -battery_w <= limit + tolerance


def evaluate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare planned and actual values of slots that have both."""
    complete = [r for r in rows if r["planned_action"] is not None and r["actual_action"] is not None]
    # The load forecast leaves out the controllable consumers (wallbox, heater), the meter includes them
    for r in complete:
        load = r["actual_load_w"]
        r["actual_base_load_w"] = None if load is None else max(load - (r.get("actual_loadpoint_w") or 0.0), 0.0)

    def energy(key: str) -> float:
        return sum(r[key] or 0 for r in complete) * 0.25 / 1000

    def mae(planned: str, actual: str) -> float | None:
        pairs = [(r.get(planned), r[actual]) for r in complete if r.get(planned) is not None and r[actual] is not None]
        return fmean(abs(p - a) for p, a in pairs) if pairs else None

    def bias(planned: str, actual: str) -> float | None:
        pairs = [(r.get(planned), r[actual]) for r in complete if r.get(planned) is not None and r[actual] is not None]
        return fmean(p - a for p, a in pairs) if pairs else None

    differing = [
        r
        for r in complete
        if not same_decision(r["planned_action"], r.get("planned_power_w"), r["actual_action"], r.get("actual_battery_w"))
    ]
    return {
        "slots": len(rows),
        "compared": len(complete),
        "pv_forecast_kwh": energy("planned_pv_w"),
        "pv_actual_kwh": energy("actual_pv_w"),
        "pv_mae_w": mae("planned_pv_w", "actual_pv_w"),
        "load_forecast_kwh": energy("planned_load_w"),
        "load_actual_kwh": energy("actual_base_load_w"),
        "load_mae_w": mae("planned_load_w", "actual_base_load_w"),
        "soc_mae_wh": mae("ahead_soc_wh", "actual_soc_wh"),
        "pv_ahead_mae_w": mae("ahead_pv_w", "actual_pv_w"),
        "pv_ahead_bias_w": bias("ahead_pv_w", "actual_pv_w"),
        "load_ahead_mae_w": mae("ahead_load_w", "actual_base_load_w"),
        "load_ahead_bias_w": bias("ahead_load_w", "actual_base_load_w"),
        "soc_ahead_hours": PLAN_AHEAD.total_seconds() / 3600,
        "agreement": 1 - len(differing) / len(complete) if complete else None,
        "differing_slots": len(differing),
    }


# Days the forecast quality looks back over: long enough that a single odd day does not decide
FORECAST_QUALITY_DAYS = 14


def _forecast_stats(pairs: list[tuple[float, float]]) -> dict[str, float] | None:
    if not pairs:
        return None
    return {
        "slots": len(pairs),
        "forecast_kwh": sum(f for f, _ in pairs) * 0.25 / 1000,
        "actual_kwh": sum(a for _, a in pairs) * 0.25 / 1000,
        "mae_w": fmean(abs(f - a) for f, a in pairs),
        "bias_w": fmean(f - a for f, a in pairs),
    }


def forecast_quality(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """How well the forecasts known in advance matched the measurement.

    Compared are the plan of the evening before, the plan PLAN_AHEAD before and the raw forecast of each
    service (summed over its planes, also of planes not planned with).

    PV counts only slots with daylight in forecast or measurement, so nights do not dilute the error.
    """
    measured = [r for r in rows if r["actual_pv_w"] is not None and r["actual_load_w"] is not None]

    def base_load(r: dict[str, Any]) -> float:
        return max(r["actual_load_w"] - (r.get("actual_loadpoint_w") or 0.0), 0.0)

    def pv(key: str) -> dict[str, float] | None:
        return _forecast_stats([
            (r[key], r["actual_pv_w"]) for r in measured if r.get(key) is not None and max(r[key], r["actual_pv_w"]) > 0
        ])

    def load(key: str) -> dict[str, float] | None:
        return _forecast_stats([(r[key], base_load(r)) for r in measured if r.get(key) is not None])

    services: dict[str, list[tuple[float, float]]] = {}
    planned_with: set[str] = set()
    for r in measured:
        planned_with |= {key.split(":", 1)[0] for key in r.get("plane_forecasts") or {}}
        totals: dict[str, float] = {}
        for key, power in (r.get("dayahead_planes") or {}).items():
            totals[key.split(":", 1)[0]] = totals.get(key.split(":", 1)[0], 0.0) + power
        for service, power in totals.items():
            if max(power, r["actual_pv_w"]) > 0:
                services.setdefault(service, []).append((power, r["actual_pv_w"]))
    return {
        "days": len({r["start"][:10] for r in measured if r.get("dayahead_pv_w") is not None}),
        "ahead_hours": PLAN_AHEAD.total_seconds() / 3600,
        "dayahead_hour": DAYAHEAD_HOUR,
        "pv": {"dayahead": pv("dayahead_pv_w"), "ahead": pv("ahead_pv_w")},
        "load": {"dayahead": load("dayahead_load_w"), "ahead": load("ahead_load_w")},
        "services": [
            {"service": service, "planned_with": service in planned_with, "raw": _forecast_stats(pairs)}
            for service, pairs in sorted(services.items())
        ],
    }
