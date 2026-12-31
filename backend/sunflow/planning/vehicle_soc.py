"""A car's state of charge between its reports.

Some cars (e.g. a Fiat 500e through its cloud) report their SoC only now and then. Between two
reports Sunflow adds what the wallbox charged into the car since the last one. At each new report
it compares the estimate with it and learns how much of the wallbox's energy really ends up in the
battery, so the estimate gets better with every charge.

The same reports show what charging costs besides: the share lost and a constant draw (losses()).
While Sunflow controls the wallbox it also learns where the car takes less than it could get, near
full (offered(), extra_hours()).

A car without any SoC sensor can be followed too (track_soc): it is full when it stops charging by
itself although the wallbox gives power, or as the user enters it; from full to full its usual use
is learned, which counts down while it is away.
"""

from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timedelta
import json
import logging
from pathlib import Path
from statistics import median
from typing import Any

from sunflow.config.models import Vehicle

_LOGGER = logging.getLogger(__name__)

FILE = "vehicle_soc.json"
# Energy (Wh) between two reports to learn from; less is mostly rounding of the car's SoC
LEARN_MIN_WH = 1500.0
# Learned share of the wallbox's energy that is plausible
EFFICIENCY_RANGE = (0.5, 1.0)
# Energy (Wh) the learned value is averaged over: older charges fade (cold weather charges worse)
LEARN_MEMORY_WH = 60_000.0
# A charging pause longer than this is not integrated over (missed samples)
MAX_GAP_S = 600.0
# Longer than this between two samples (one a minute): Home Assistant may have started anew
MISSED_S = 90.0

# Charges kept to tell the constant draw from the share lost: from this many on and this much
# between their smallest and largest mean power
SAMPLES = 30
MIN_SAMPLES = 6
MIN_POWER_SPREAD = 2.0
ETA_RANGE = (0.75, 0.99)
MAX_OVERHEAD_W = 1000.0

# Taper: per band of this many percent from TAPER_FROM_PCT on, the power the car limits itself to
BAND_PCT = 5
TAPER_FROM_PCT = 70
# Clearly below what it takes at this current otherwise
LIMITED_BELOW = 0.9
MIN_TAPER_W = 500.0
STEADY = timedelta(minutes=3)
TAPER_WEIGHT = 0.1
MAX_EXTRA_HOURS = 3.0
# On fewer phases than the wallbox: the power stays this close to a whole number of phases for this long
PHASE_TOLERANCE = 0.1
PHASES_SURE = timedelta(minutes=30)
PHASE_VOLTS = 230.0

CHARGING_W = 200.0
# A car that charged and takes nothing for this long although it could is full
FULL_AFTER = timedelta(minutes=10)
# One of unknown level that does not even start is full as well; waking it is tried before
NOT_STARTING = timedelta(minutes=12)
# Times from full to full its use is learned from
MIN_CYCLES = 3
MAX_CYCLES = 10
MIN_AWAY_H = 2.0
# Without a learned use the SoC is unknown after being away this long
UNKNOWN_AFTER_H = 1.0
SAVE_EVERY = timedelta(minutes=15)
# Not seen plugged in for this long: what the car was charged with counts anew
STAY_GAP = timedelta(minutes=30)


@dataclass(kw_only=True)
class Learned:
    """What a car's reports taught about charging it."""

    efficiency: float
    # Energy (Wh) the efficiency is averaged over, at most LEARN_MEMORY_WH
    weight_wh: float = 0.0
    charges: int = 0
    # Mean deviation (percentage points) of the estimate from the next report
    error_pct: float | None = None
    # Charges as [mean power (W), share that reached the battery, energy (Wh)]
    samples: list[list[float]] = field(default_factory=list)
    # Most power seen per current setting, and per SoC band what the car limits itself to (W)
    full_power: dict[str, float] = field(default_factory=dict)
    taper: dict[str, float] = field(default_factory=dict)
    # Without a sensor: the followed SoC (None: unknown), what was charged and how long it was
    # away since it was last full, at which SoC that was, and the use per hour away (%) learned
    soc: float | None = None
    full_soc: float | None = None
    since_full_wh: float = 0.0
    since_full_away_h: float = 0.0
    away_h: float = 0.0
    use_pct_per_h: list[float] = field(default_factory=list)
    # Since it was plugged in: what it was charged with, whether it takes no more, and when it was last seen there
    plugged_wh: float = 0.0
    plugged_full: bool = False
    plugged_at: str | None = None
    # Phases it was seen to charge on
    phases: int | None = None


@dataclass(kw_only=True)
class Offer:
    """The wallbox gives power to a car."""

    setting: str
    since: datetime
    charged: bool = False
    idle_since: datetime | None = None
    # Phases it seems to charge on, and since when
    phases: int | None = None
    phases_since: datetime | None = None


@dataclass(kw_only=True)
class Track:
    """A car's last report and what the wallbox charged since."""

    soc: float
    updated: str | None
    energy_wh: float = 0.0
    hours: float = 0.0
    power_w: float = 0.0
    power_at: datetime | None = None
    # The sensor was away, or a sample was missed
    away: bool = False


@dataclass(kw_only=True)
class SocEstimator:
    """Estimated SoC of every car between its reports, learned from the reports themselves."""

    path: Path | None = None
    tracks: dict[str, Track] = field(default_factory=dict)
    learned: dict[str, Learned] = field(default_factory=dict)
    offers: dict[str, Offer] = field(default_factory=dict)
    seen: dict[str, datetime] = field(default_factory=dict)
    saved_at: datetime | None = None

    def load(self, data_dir: Path) -> None:
        """Read what was learned before."""
        self.path = data_dir / FILE
        self.learned |= self._read(self.path)
        self.tracks |= self._read_tracks(self.path)

    def take_over(self, path: Path) -> int:
        """What another installation learned about the same cars; how many cars."""
        theirs = self._read(path)
        self.learned |= theirs
        self._save()
        return len(theirs)

    @staticmethod
    def _read(path: Path) -> dict[str, Learned]:
        known = {f.name for f in fields(Learned)}
        try:
            raw = json.loads(path.read_text())
            # Values of a newer version are left out
            return {key: Learned(**{name: v for name, v in value.items() if name in known}) for key, value in raw.items()}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, TypeError, AttributeError) as err:
            _LOGGER.warning("Learned vehicle charging not readable, starting anew: %s", err)
            return {}

    @staticmethod
    def _read_tracks(path: Path) -> dict[str, Track]:
        """The cars' last reports and what was charged since; the sensor may have a new time by now."""
        try:
            raw = json.loads(path.read_text())
            return {key: Track(**value["track"], away=True) for key, value in raw.items() if value.get("track")}
        except OSError, ValueError, TypeError, AttributeError:
            # Told by _read() already
            return {}

    def save(self) -> None:
        """Keep what is known now, when the App stops."""
        self._save()

    def _stored(self, vehicle_id: str, learned: Learned) -> dict[str, Any]:
        track = self.tracks.get(vehicle_id)
        report = {name: getattr(track, name) for name in ("soc", "updated", "energy_wh", "hours")} if track else None
        return asdict(learned) | {"track": report}

    def _save(self) -> None:
        if self.path is None:
            return
        try:
            self.path.write_text(json.dumps({key: self._stored(key, value) for key, value in self.learned.items()}))
        except OSError as err:
            _LOGGER.warning("Learned vehicle charging not saved: %s", err)

    def _save_later(self, now: datetime) -> None:
        """Slowly changing values: not written every minute."""
        if self.saved_at is None or now - self.saved_at >= SAVE_EVERY:
            self.saved_at = now
            self._save()

    def _of(self, vehicle: Vehicle) -> Learned:
        return self.learned.setdefault(vehicle.id, Learned(efficiency=vehicle.charge_efficiency_pct / 100))

    def efficiency(self, vehicle: Vehicle) -> float:
        """Share of the wallbox's energy that ends up in the battery: learned, else as set."""
        learned = self.learned.get(vehicle.id)
        return learned.efficiency if learned and learned.charges else vehicle.charge_efficiency_pct / 100

    def observe(
        self, vehicles: list[Vehicle], states: dict[str, dict[str, Any]], charging: dict[str, float], now: datetime,
        connected: set[str] | frozenset[str] = frozenset(),
    ) -> None:
        """Take the cars' reports and integrate what each one is charged (W by vehicle id) since the last sample."""
        for vehicle in vehicles:
            if vehicle.id in connected:
                self._stay(vehicle, charging.get(vehicle.id, 0.0), now)
            if follows(vehicle):
                self._follow(vehicle, charging.get(vehicle.id, 0.0), vehicle.id in connected, now)
                continue
            if not vehicle.estimate_soc or not vehicle.soc_entity:
                self.tracks.pop(vehicle.id, None)
                continue
            track = self.tracks.get(vehicle.id)
            if track is not None and track.power_at is not None:
                seconds = (now - track.power_at).total_seconds()
                if 0 < seconds <= MAX_GAP_S:
                    track.energy_wh += track.power_w * seconds / 3600
                    track.hours += seconds / 3600 if track.power_w > 0 else 0.0
                track.away = track.away or seconds > MISSED_S
            reported = reading(vehicle, states)
            if reported is None and track is not None:
                track.away = True
            elif track is not None and track.away and reported is not None and reported[0] == track.soc:
                # Back after a restart: the same old report with a new time
                track.updated, track.away = reported[1], False
            elif reported is not None and (track is None or reported != (track.soc, track.updated)):
                if track is not None:
                    self._learn(vehicle, track, reported[0])
                track = self.tracks[vehicle.id] = Track(soc=reported[0], updated=reported[1])
            if track is not None:
                track.power_w = max(charging.get(vehicle.id, 0.0), 0.0)
                track.power_at = now

    def _stay(self, vehicle: Vehicle, power_w: float, now: datetime) -> None:
        """What a car got since it was plugged in: all that is known of its level while nothing reports it."""
        learned = self._of(vehicle)
        last = datetime.fromisoformat(learned.plugged_at) if learned.plugged_at else None
        if last is None or now - last > STAY_GAP:
            learned.plugged_wh, learned.plugged_full = 0.0, False
        elif power_w > 0 and 0 < (seconds := (now - last).total_seconds()) <= MAX_GAP_S:
            learned.plugged_wh += power_w * seconds / 3600
            self._save_later(now)
        learned.plugged_at = now.isoformat()

    def assumed(self, vehicle: Vehicle) -> float:
        """Level (%) of a plugged-in car nobody knows the level of: empty plus what it got, full once it takes no more."""
        learned = self.learned.get(vehicle.id)
        if learned is None:
            return 0.0
        if learned.plugged_full:
            return 100.0
        return min(learned.plugged_wh * self.efficiency(vehicle) / vehicle.capacity_wh * 100, 99.0)

    def _learn(self, vehicle: Vehicle, track: Track, soc: float) -> None:
        if track.energy_wh < LEARN_MIN_WH or soc >= 100 or soc <= track.soc:
            return
        efficiency = (soc - track.soc) / 100 * vehicle.capacity_wh / track.energy_wh
        if not EFFICIENCY_RANGE[0] <= efficiency <= EFFICIENCY_RANGE[1]:
            return
        learned = self._of(vehicle)
        if track.hours > 0:
            learned.samples = [*learned.samples, [round(track.energy_wh / track.hours), round(efficiency, 4), round(track.energy_wh)]][-SAMPLES:]
        error = abs(self._estimate(vehicle, track) - soc)
        learned.error_pct = error if learned.error_pct is None else 0.7 * learned.error_pct + 0.3 * error
        # The first charge replaces the set value; later ones average with the recent ones
        prior = max(min(learned.weight_wh, LEARN_MEMORY_WH - track.energy_wh), 0.0) if learned.charges else 0.0
        learned.efficiency = (learned.efficiency * prior + efficiency * track.energy_wh) / (prior + track.energy_wh)
        learned.weight_wh = min(prior + track.energy_wh, LEARN_MEMORY_WH)
        learned.charges += 1
        self._save()

    def _estimate(self, vehicle: Vehicle, track: Track) -> float:
        return min(track.soc + track.energy_wh * self.efficiency(vehicle) / vehicle.capacity_wh * 100, 100.0)

    def losses(self, vehicle: Vehicle) -> tuple[float, float]:
        """Share of the charge that reaches the battery and the constant draw besides (W), learned or as set.

        The share measured at a mean power P is eta - draw / P. Charges at different powers tell
        both; before that the draw stays as set and only the share is learned.
        """
        learned = self.learned.get(vehicle.id)
        eta, draw = vehicle.charge_efficiency_pct / 100, vehicle.charge_overhead_w
        if learned is None or not learned.samples:
            return eta, draw
        points = [(1 / power, share, energy) for power, share, energy in learned.samples if power > 0]
        weight = sum(w for *_, w in points)
        mean_x = sum(x * w for x, _, w in points) / weight
        mean_y = sum(y * w for _, y, w in points) / weight
        if len(points) >= MIN_SAMPLES and max(x for x, *_ in points) >= MIN_POWER_SPREAD * min(x for x, *_ in points):
            slope = sum(w * (x - mean_x) * (y - mean_y) for x, y, w in points) / sum(w * (x - mean_x) ** 2 for x, _, w in points)
            draw = min(max(-slope, 0.0), MAX_OVERHEAD_W)
        return min(max(mean_y + draw * mean_x, ETA_RANGE[0]), ETA_RANGE[1]), draw

    def offered(
        self, vehicle: Vehicle, states: dict[str, dict[str, Any]], setting: str | None, power_w: float, now: datetime,
        current_a: float | None = None, phases: int = 3,
    ) -> None:
        """What the car takes while the wallbox gives it power (setting: current and phases); None: it gives none."""
        if setting is None:
            self.offers.pop(vehicle.id, None)
            return
        offer = self.offers.setdefault(vehicle.id, Offer(setting=setting, since=now))
        if offer.setting != setting:
            offer.setting, offer.since = setting, now
        if power_w >= CHARGING_W:
            offer.charged, offer.idle_since = True, None
        else:
            offer.idle_since = offer.idle_since or now
            idle, unknown = now - offer.idle_since, self.soc(vehicle, states)[0] is None
            if offer.charged and idle >= FULL_AFTER:
                offer.charged = False
                self._takes_no_more(vehicle, states, unknown, charged=True)
            elif unknown and not offer.charged and idle >= NOT_STARTING:
                self._takes_no_more(vehicle, states, unknown, charged=False)
        if current_a and now - offer.since >= STEADY:
            self._learn_phases(vehicle, offer, self.soc(vehicle, states)[0], power_w / (current_a * PHASE_VOLTS), phases, now)
        if power_w >= MIN_TAPER_W and now - offer.since >= STEADY:
            self._learn_taper(vehicle, self.soc(vehicle, states)[0], setting, power_w, now)

    def phases(self, vehicle: Vehicle) -> int | None:
        """Phases the car was seen to charge on, None until that is sure."""
        learned = self.learned.get(vehicle.id)
        return learned.phases if learned else None

    def _learn_phases(self, vehicle: Vehicle, offer: Offer, soc: float | None, measured: float, phases: int, now: datetime) -> None:
        """measured: phases by the power at this current; phases: what the wallbox gives.

        Near full, or in the cold, a car limits its power itself, but not for long to just one or two phases.
        """
        seen = round(measured)
        if not 1 <= seen <= phases or abs(measured - seen) > PHASE_TOLERANCE * seen or (soc is not None and soc >= TAPER_FROM_PCT):
            offer.phases = offer.phases_since = None
            return
        if seen != offer.phases:
            offer.phases, offer.phases_since = seen, now
        learned = self._of(vehicle)
        # All phases of a one-phase wallbox say nothing about the car
        sure = seen > (learned.phases or 0) if seen == phases else offer.phases_since is not None and now - offer.phases_since >= PHASES_SURE
        if phases == 1 or not sure or learned.phases == seen or (learned.phases or 0) > seen:
            return
        learned.phases = seen
        if seen < phases:
            _LOGGER.info("%s charges on %d of %d phases (measured)", vehicle.name, seen, phases)
        self._save()

    def _learn_taper(self, vehicle: Vehicle, soc: float | None, setting: str, power_w: float, now: datetime) -> None:
        learned = self._of(vehicle)
        full = learned.full_power[setting] = max(power_w, learned.full_power.get(setting, 0.0))
        if soc is None or soc < TAPER_FROM_PCT or soc >= 100:
            return
        band = str(int(soc // BAND_PCT * BAND_PCT))
        limit = learned.taper.get(band)
        if limit is None and power_w < LIMITED_BELOW * full:
            learned.taper[band] = power_w
        elif limit is not None and (power_w < LIMITED_BELOW * full or power_w > limit):
            learned.taper[band] = limit + TAPER_WEIGHT * (power_w - limit)
        self._save_later(now)

    def extra_hours(self, vehicle: Vehicle, soc: float, target: float, power_w: float, efficiency: float) -> float:
        """How much longer charging takes than at full power, as the car takes less near full."""
        learned = self.learned.get(vehicle.id)
        if learned is None or power_w <= 0:
            return 0.0
        hours = 0.0
        for band, limit in learned.taper.items():
            share = min(target, int(band) + BAND_PCT) - max(soc, int(band))
            if share > 0 and 0 < limit < power_w:
                hours += share / 100 * vehicle.capacity_wh / efficiency * (1 / limit - 1 / power_w)
        return min(hours, MAX_EXTRA_HOURS)

    def _follow(self, vehicle: Vehicle, power_w: float, connected: bool, now: datetime) -> None:
        """A car without a sensor: up by what is charged, down by its usual use while away."""
        learned = self._of(vehicle)
        last, self.seen[vehicle.id] = self.seen.get(vehicle.id), now
        hours = (now - last).total_seconds() / 3600 if last is not None else 0.0
        if not 0 < hours <= MAX_GAP_S / 3600:
            return
        if connected:
            learned.away_h = 0.0
            energy = max(power_w, 0.0) * hours
            learned.since_full_wh += energy
            if learned.soc is not None and energy:
                # Full only once it stops by itself
                learned.soc = max(learned.soc, min(learned.soc + energy * self.efficiency(vehicle) / vehicle.capacity_wh * 100, 99.0))
        else:
            learned.away_h += hours
            learned.since_full_away_h += hours
            if (use := self._use(learned)) is None:
                learned.soc = learned.soc if learned.away_h < UNKNOWN_AFTER_H else None
            elif learned.soc is not None:
                learned.soc = max(learned.soc - use * hours, 0.0)
        self._save_later(now)

    @staticmethod
    def _use(learned: Learned) -> float | None:
        """Usual use per hour away (%), None until learned."""
        return median(learned.use_pct_per_h) if len(learned.use_pct_per_h) >= MIN_CYCLES else None

    def _takes_no_more(self, vehicle: Vehicle, states: dict[str, dict[str, Any]], unknown: bool, charged: bool) -> None:
        """It could charge and does not: full, as far as nothing else tells its level."""
        if follows(vehicle):
            self._full(vehicle, states, charged)
        elif unknown and not (learned := self._of(vehicle)).plugged_full:
            learned.plugged_full = True
            _LOGGER.info("%s takes no more power and its state of charge is unknown: taken as full", vehicle.name)
            self._save()

    def _full(self, vehicle: Vehicle, states: dict[str, dict[str, Any]], charged: bool = True) -> None:
        """It stopped by itself: full, or at the limit set in the car."""
        learned = self._of(vehicle)
        try:
            soc = float(states.get(vehicle.charge_limit_entity or "", {}).get("state") or 100)
        except ValueError:
            soc = 100.0
        # Not charged here at all: it was charged elsewhere, which says nothing about its use
        if charged and learned.full_soc is not None and learned.since_full_away_h >= MIN_AWAY_H:
            used = learned.full_soc + learned.since_full_wh * self.efficiency(vehicle) / vehicle.capacity_wh * 100 - soc
            if used >= 0:
                learned.use_pct_per_h = [*learned.use_pct_per_h, used / learned.since_full_away_h][-MAX_CYCLES:]
        learned.soc = learned.full_soc = soc
        learned.since_full_wh = learned.since_full_away_h = 0.0
        _LOGGER.info("%s stopped charging by itself: taken as charged to %.0f %%", vehicle.name, soc)
        self._save()

    def enter(self, vehicle: Vehicle, soc: float) -> None:
        """The SoC of a car without a sensor, as the user reads it in the car."""
        learned = self._of(vehicle)
        learned.soc, learned.away_h = soc, 0.0
        self._save()

    def soc(self, vehicle: Vehicle, states: dict[str, dict[str, Any]]) -> tuple[float | None, bool]:
        """The SoC in % and whether it is estimated; the car's report as long as nothing was charged since."""
        if follows(vehicle):
            learned = self.learned.get(vehicle.id)
            soc = learned.soc if learned else None
            return (round(soc, 1) if soc is not None else None), soc is not None
        reported = reading(vehicle, states)
        track = self.tracks.get(vehicle.id) if vehicle.estimate_soc else None
        # A report not yet taken by observe() is newer than the track
        if track is None or (reported is not None and reported[0] != track.soc):
            return (reported[0] if reported else None), False
        if track.energy_wh <= 0:
            return track.soc, reported is None
        return round(self._estimate(vehicle, track), 1), True

    def as_dict(self, vehicle: Vehicle) -> dict[str, Any]:
        """For the API: what was learned and since when the estimate runs."""
        learned = self.learned.get(vehicle.id)
        track = self.tracks.get(vehicle.id)
        eta, draw = self.losses(vehicle)
        return {
            # What the plan reckons with
            "charge_share": round(eta, 3),
            "charge_draw_w": round(draw),
            "taper": dict(sorted(learned.taper.items(), key=lambda item: int(item[0]))) if learned else {},
            # Without a sensor: from how many times full to full its use is learned
            "cycles": len(learned.use_pct_per_h) if learned else 0,
            "cycles_needed": MIN_CYCLES,
            "efficiency": self.efficiency(vehicle),
            "phases": learned.phases if learned else None,
            "learned": bool(learned and learned.charges),
            "charges": learned.charges if learned else 0,
            "error_pct": learned.error_pct if learned else None,
            "reported_soc": track.soc if track else None,
            "charged_since_wh": round(track.energy_wh) if track else None,
        }


def follows(vehicle: Vehicle) -> bool:
    """Whether the SoC of this car is only known by following it."""
    return vehicle.track_soc and not vehicle.soc_entity


def reading(vehicle: Vehicle, states: dict[str, dict[str, Any]]) -> tuple[float, str | None] | None:
    """The car's own report: SoC and when it changed; None while unreadable or invalid."""
    state = states.get(vehicle.soc_entity or "") or {}
    try:
        soc = float(state.get("state"))
    except TypeError, ValueError:
        return None
    # A car never runs down to 0 %: its cloud sends that while it has no value (e.g. Fiat)
    return (soc, state.get("last_updated")) if 0 < soc <= 100 else None


# One per app: the runner feeds it, everything reading a car's SoC asks it
estimator = SocEstimator()
