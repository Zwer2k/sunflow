"""Learned household load: hour of day, weekend and outside temperature.

A weighted ridge regression on the shadow data (measured base load without the
controllable consumers, forecast temperature of the slot):

    load = profile[hour] + weekend[block] + heating * max(T_heat - T, 0) + cooling * max(T - T_cool, 0)

Recent days weigh more (half-life), so the model follows seasons and habits. It is
used only when it beats the simple per hour average on the last days it was not
trained on.

Consumers that are only measured (stove, washing machine …) are learned apart where that
predicts those days better: the regression then sees the load without them, and their
usual power per hour, on workdays and at the weekend, comes on top.

How long a deviation from the forecast lasts is learned as well: per quarter hour ahead the share of what the
house uses more or less now, and of the mean of the last three hours.
"""

from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta, tzinfo
from typing import Any

import numpy as np

from .day_context import NOTHING, DayContext

MIN_DAYS = 14
HALF_LIFE_DAYS = 21
HOLDOUT_DAYS = 5
HEATING_BELOW_C = 15.0
COOLING_ABOVE_C = 22.0
# Regularization of the weekend and temperature terms only; the hourly levels stay free
RIDGE = 1.0
WEEKEND_BLOCKS = 6  # 4 hour blocks
HOME_OFFICE = 24 + WEEKEND_BLOCKS + 2
HOME_OFFICE_BLOCKS = 3  # 8 to 20 o'clock in 4 hour blocks


def _features(local: datetime, temperature: float, context: DayContext = NOTHING) -> np.ndarray:
    row = np.zeros(HOME_OFFICE + HOME_OFFICE_BLOCKS)
    row[local.hour] = 1.0
    if context.at_home_office(local) and (block := local.hour // 4 - 2) in range(HOME_OFFICE_BLOCKS):
        row[HOME_OFFICE + block] = 1.0
    if context.free(local):
        row[24 + local.hour // 4] = 1.0
    row[24 + WEEKEND_BLOCKS] = max(HEATING_BELOW_C - temperature, 0.0)
    row[24 + WEEKEND_BLOCKS + 1] = max(temperature - COOLING_ABOVE_C, 0.0)
    return row


# A deviation is followed this many quarter hours; later it says nothing any more
FADE_SLOTS = 12
# Quarter hours of the longer look back
RECENT_SLOTS = 12
# Watts squared: without enough deviations the shares stay near zero
FADE_RIDGE = 1e4
MIN_FADE_SAMPLES = 500


def fixed_fade(steps: int) -> np.ndarray:
    """Shares of the deviation now that are expected ahead while nothing better is learned: half after 30 minutes."""
    return 0.5 ** (np.arange(steps) / 2)


@dataclass(kw_only=True)
class LoadFade:
    """How a deviation from the forecast goes on, and how well that did on unseen days (energy of 3 h, Wh)."""

    # [deviation now, mean deviation of the last three hours][quarter hour ahead]
    weights: np.ndarray
    error: float
    error_fixed: float

    @property
    def useful(self) -> bool:
        """Better than the fixed fade on the held out days."""
        return self.error < self.error_fixed

    def ahead(self, now_w: float, recent_w: float) -> np.ndarray:
        """Deviation (W) expected in each quarter hour from now on."""
        return np.array([now_w, recent_w]) @ self.weights


@dataclass(kw_only=True)
class LoadModel:
    """Fitted coefficients and how well they did on unseen days."""

    coefficients: np.ndarray
    days: int
    samples: int
    error_model: float
    error_average: float
    # Usual power (W) of the measured consumers by [weekend][hour]; None: not learned apart
    appliance_w: np.ndarray | None = None
    # Error (root mean square per hour, W) with and without learning them apart; None: not compared yet
    error_apart: float | None = None
    error_whole: float | None = None
    fade: LoadFade | None = None

    @property
    def useful(self) -> bool:
        """Better than the plain average on the held out days."""
        return self.error_model < self.error_average

    @property
    def heating_w_per_k(self) -> float:
        """Extra base load per degree below the heating limit."""
        return float(self.coefficients[24 + WEEKEND_BLOCKS])

    def predict(self, local: datetime, temperature: float, context: DayContext = NOTHING) -> float:
        """Base load (W) at a local time and outside temperature."""
        base = max(float(_features(local, temperature, context) @ self.coefficients), 0.0)
        if self.appliance_w is None:
            return base
        return base + float(self.appliance_w[int(context.free(local)), local.hour])

    def as_dict(self) -> dict[str, Any]:
        """For the API."""
        return {
            "days": self.days,
            "samples": self.samples,
            "error_model": self.error_model,
            "error_average": self.error_average,
            "useful": self.useful,
            "heating_w_per_k": self.heating_w_per_k,
            "appliances_apart": self.appliance_w is not None,
            "error_apart": self.error_apart,
            "error_whole": self.error_whole,
            "fade": {"error": self.fade.error, "error_fixed": self.fade.error_fixed, "useful": self.fade.useful} if self.fade else None,
        }


def _samples(rows: list[dict[str, Any]], tz: tzinfo, threshold: float | None, context: DayContext) -> list[tuple[datetime, float, float]]:
    result = []
    for row in rows:
        load, consumers, temperature = row.get("actual_load_w"), row.get("actual_loadpoint_w"), row.get("weather_temp")
        if load is None or consumers is None or temperature is None:
            continue
        start = datetime.fromisoformat(row["start"])
        # Days with nobody at home teach nothing about the others
        if context.is_away(start):
            continue
        base = max(load - consumers, 0.0)
        # Like the statistical forecast: sporadic large loads are not part of the base load
        if threshold is not None and base > threshold:
            continue
        result.append((start.astimezone(tz), temperature, base))
    return result


def _fit(samples: list[tuple[datetime, float, float]], newest: datetime, context: DayContext) -> np.ndarray:
    x = np.array([_features(local, temperature, context) for local, temperature, _ in samples])
    y = np.array([load for _, _, load in samples])
    age = np.array([(newest - local).total_seconds() / 86400 for local, _, _ in samples])
    weights = 0.5 ** (age / HALF_LIFE_DAYS)
    xw = x * weights[:, None]
    penalty = np.full(x.shape[1], RIDGE)
    penalty[:24] = 1e-6
    return np.linalg.solve(x.T @ xw + np.diag(penalty), xw.T @ y)


def _hour_average(samples: list[tuple[datetime, float, float]]) -> dict[int, float]:
    sums: dict[int, list[float]] = {}
    for local, _, load in samples:
        sums.setdefault(local.hour, []).append(load)
    return {hour: sum(values) / len(values) for hour, values in sums.items()}


@dataclass(kw_only=True)
class _Hour:
    local: datetime
    temperature: float
    base: float
    appliances: float


def _hours(
    rows: list[dict[str, Any]], tz: tzinfo, threshold: float | None, appliances: list[dict[datetime, float]], context: DayContext
) -> list[_Hour]:
    """Whole hours with the load, and what the measured consumers had of it (their means are hourly)."""
    by_hour: dict[datetime, list[tuple[datetime, float, float]]] = {}
    for sample in _samples(rows, tz, None, context):
        hour = sample[0].astimezone(UTC).replace(minute=0, second=0, microsecond=0)
        by_hour.setdefault(hour, []).append(sample)
    result = []
    for hour, samples in sorted(by_hour.items()):
        if len(samples) < 4 or any(hour not in powers for powers in appliances):
            continue
        base = sum(load for _, _, load in samples) / len(samples)
        measured = sum(powers[hour] for powers in appliances)
        # What is left is unknown: a large load in it stays out, like in the model of the whole
        if threshold is not None and base - measured > threshold:
            continue
        temperature = sum(t for _, t, _ in samples) / len(samples)
        result.append(_Hour(local=hour.astimezone(tz), temperature=temperature, base=base, appliances=measured))
    return result


def _appliance_profile(hours: list[_Hour], newest: datetime, context: DayContext) -> np.ndarray:
    """Mean power of the measured consumers by [weekend][hour], recent days weigh more."""
    sums, weights = np.zeros((2, 24)), np.zeros((2, 24))
    for hour in hours:
        weight = 0.5 ** ((newest - hour.local).total_seconds() / 86400 / HALF_LIFE_DAYS)
        at = int(context.free(hour.local)), hour.local.hour
        sums[at] += weight * hour.appliances
        weights[at] += weight
    return np.divide(sums, weights, out=np.zeros((2, 24)), where=weights > 0)


def _fit_apart(hours: list[_Hour], newest: datetime, context: DayContext) -> tuple[np.ndarray, np.ndarray]:
    rest = _fit([(h.local, h.temperature, h.base - h.appliances) for h in hours], newest, context)
    return rest, _appliance_profile(hours, newest, context)


def _learn_apart(
    model: LoadModel,
    rows: list[dict[str, Any]],
    tz: tzinfo,
    threshold: float | None,
    appliances: list[dict[datetime, float]],
    context: DayContext,
) -> LoadModel:
    """The model with the measured consumers learned apart, if that predicts the held out days better."""
    hours = _hours(rows, tz, threshold, appliances, context)
    if len({h.local.date() for h in hours}) < MIN_DAYS:
        return model
    newest = hours[-1].local
    split = newest - timedelta(days=HOLDOUT_DAYS)
    train, test = [h for h in hours if h.local < split], [h for h in hours if h.local >= split]
    # The whole as it is learned otherwise: large loads are left out there
    known = [(h.local, h.temperature, h.base) for h in train if threshold is None or h.base <= threshold]
    if not known:
        return model
    whole = replace(model, coefficients=_fit(known, split, context), appliance_w=None)
    rest, profile = _fit_apart(train, split, context)
    apart = replace(model, coefficients=rest, appliance_w=profile)

    def error(candidate: LoadModel) -> float:
        # Squares: rare runs are judged by their mean energy, absolute errors would favour leaving them out
        return float(np.sqrt(np.mean([(h.base - candidate.predict(h.local, h.temperature, context)) ** 2 for h in test])))

    compared = replace(model, error_apart=error(apart), error_whole=error(whole))
    if compared.error_apart >= compared.error_whole:
        return compared
    rest, profile = _fit_apart(hours, newest, context)
    return replace(compared, coefficients=rest, appliance_w=profile)


def fit(
    rows: list[dict[str, Any]],
    tz: tzinfo,
    threshold: float | None = None,
    appliances: list[dict[datetime, float]] | None = None,
    context: DayContext = NOTHING,
) -> LoadModel | None:
    """Fit the model; None until there are enough days with temperature and consumer data.

    appliances: hourly mean powers (W) of each consumer that is only measured, by start of the hour (UTC).
    context: days off, home office and times nobody was at home.
    """
    samples = sorted(_samples(rows, tz, threshold, context))
    days = len({local.date() for local, _, _ in samples})
    if days < MIN_DAYS:
        return None
    newest = samples[-1][0]
    split = newest - timedelta(days=HOLDOUT_DAYS)
    train = [s for s in samples if s[0] < split]
    test = [s for s in samples if s[0] >= split]
    coefficients = _fit(train, split, context)
    average = _hour_average(train)
    error_model = float(np.mean([abs(load - max(float(_features(t, temp, context) @ coefficients), 0.0)) for t, temp, load in test]))
    error_average = float(np.mean([abs(load - average.get(t.hour, 0.0)) for t, _, load in test]))
    model = LoadModel(
        coefficients=_fit(samples, newest, context),
        days=days,
        samples=len(samples),
        error_model=error_model,
        error_average=error_average,
    )
    if appliances:
        model = _learn_apart(model, rows, tz, threshold, appliances, context)
    everything = _samples(rows, tz, None, context)
    held_out = replace(model, coefficients=coefficients, appliance_w=None)
    return replace(model, fade=_learn_fade(held_out, everything, split, context))


def deviations(model: LoadModel, samples: list[tuple[datetime, float, float]], context: DayContext = NOTHING) -> dict[datetime, float]:
    """Measured minus predicted base load (W) by quarter hour (UTC)."""
    return {local.astimezone(UTC): load - model.predict(local, temperature, context) for local, temperature, load in samples}


def recent_deviation(model: LoadModel, rows: list[dict[str, Any]], tz: tzinfo, context: DayContext = NOTHING) -> float | None:
    """Mean deviation (W) over the recorded quarter hours given; None without any."""
    values = list(deviations(model, _samples(rows, tz, None, context), context).values())
    return sum(values) / len(values) if values else None


def _learn_fade(
    model: LoadModel, samples: list[tuple[datetime, float, float]], split: datetime, context: DayContext
) -> LoadFade | None:
    """The shares from the days before split, compared with the fixed fade on those after; model: fitted before split."""
    step = timedelta(minutes=15)
    off = deviations(model, samples, context)
    seen: dict[bool, tuple[list[list[float]], list[list[float]]]] = {False: ([], []), True: ([], [])}
    for moment in off:
        before = [off.get(moment - step * k) for k in range(1, RECENT_SLOTS + 1)]
        after = [off.get(moment + step * k) for k in range(FADE_SLOTS)]
        if None in before or None in after:
            continue
        x, y = seen[moment >= split]
        x.append([before[0], sum(before) / RECENT_SLOTS])  # type: ignore[arg-type,list-item]
        y.append(after)  # type: ignore[arg-type]
    (x, y), (x_test, y_test) = seen[False], seen[True]
    if len(x) < MIN_FADE_SAMPLES or not x_test:
        return None
    known, went = np.array(x), np.array(y)
    squares, products = known.T @ known + np.eye(2) * FADE_RIDGE, known.T @ went
    weights = np.linalg.solve(squares, products)
    # A share below zero makes no sense; the other one alone is then another one than both together
    alone = products / np.diag(squares)[:, None]
    for share in (0, 1):
        negative = weights[share] < 0
        weights[1 - share, negative] = alone[1 - share, negative]
    weights = np.clip(weights, 0.0, 1.0)
    # The running quarter hour is what is measured; anything else would look like a deviation from the plan
    weights[:, 0] = 1.0, 0.0
    now, then = np.array(x_test), np.array(y_test)

    def error(expected: np.ndarray) -> float:
        # The plan needs the energy of the next hours; squares, as a large miss costs more than several small ones
        return float(np.sqrt(np.mean((then - expected).sum(axis=1) ** 2))) / 4

    return LoadFade(weights=weights, error=error(now @ weights), error_fixed=error(now[:, :1] * fixed_fade(FADE_SLOTS)))
