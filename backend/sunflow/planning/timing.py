"""How long the parts of a plan take: learning, each source in Home Assistant, the solver.

A plan opens a measurement with `measure()`; code on its way wraps a part in `phase(name)`, or
ends a block of computing with `lap(name)`, which counts the time since the last part ended.
Parts without a running measurement (tests, the API computing a plan on its own) cost nothing.
The context travels into `asyncio.to_thread`, so the solver in its thread counts as well.
"""

from collections.abc import Awaitable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from statistics import median
from time import perf_counter
from typing import Any


@dataclass
class PlanTiming:
    """One plan: when, why, how long in total and per part (s)."""

    at: datetime
    trigger: str
    phases: dict[str, float] = field(default_factory=dict)
    total_s: float = 0.0
    failed: bool = False
    # End of the last part counted: lap() counts the code since then
    mark: float = field(default_factory=perf_counter)

    @property
    def other_s(self) -> float:
        """What no part accounts for (snapshot of states aside: the plan's own computing)."""
        return max(self.total_s - sum(self.phases.values()), 0.0)

    def slowest(self) -> tuple[str, float]:
        """The part that took longest, "other" included."""
        return max([*self.phases.items(), ("other", self.other_s)], key=lambda item: item[1])

    def as_dict(self) -> dict[str, Any]:
        """For the API: seconds rounded to milliseconds."""
        return {
            "at": self.at.isoformat(),
            "trigger": self.trigger,
            "total_s": round(self.total_s, 3),
            "failed": self.failed,
            "phases": {name: round(seconds, 3) for name, seconds in [*self.phases.items(), ("other", self.other_s)]},
        }

    def add(self, name: str, seconds: float) -> None:
        """Count seconds to the part name; what follows starts from now."""
        self.phases[name] = self.phases.get(name, 0.0) + seconds
        self.mark = perf_counter()


_current: ContextVar[PlanTiming | None] = ContextVar("plan_timing", default=None)


@contextmanager
def measure(trigger: str) -> Iterator[PlanTiming]:
    """Measure a plan; the parts below add to the timing yielded, the total is set on leaving."""
    timing = PlanTiming(at=datetime.now(UTC), trigger=trigger)
    token = _current.set(timing)
    start = perf_counter()
    try:
        yield timing
    except BaseException:
        timing.failed = True
        raise
    finally:
        timing.total_s = perf_counter() - start
        _current.reset(token)


@contextmanager
def phase(name: str) -> Iterator[None]:
    """Count the time of the block to the part name of the running plan, if one is measured."""
    timing = _current.get()
    if timing is None:
        yield
        return
    start = perf_counter()
    try:
        yield
    finally:
        timing.add(name, perf_counter() - start)


def lap(name: str) -> None:
    """Count the code run since the last part ended to the part name (a block computing in between)."""
    if (timing := _current.get()) is not None:
        timing.add(name, perf_counter() - timing.mark)


async def timed[T](name: str, awaitable: Awaitable[T]) -> T:
    """Await it, counting the time to the part name."""
    with phase(name):
        return await awaitable


def summary(timings: list[PlanTiming]) -> dict[str, Any]:
    """Median and longest time in total and per part over the plans that finished."""
    done = [timing for timing in timings if not timing.failed]
    if not done:
        return {"count": 0, "total": None, "phases": {}}
    parts: dict[str, list[float]] = {}
    for timing in done:
        for name, seconds in [*timing.phases.items(), ("other", timing.other_s)]:
            parts.setdefault(name, []).append(seconds)

    def spread(values: list[float]) -> dict[str, float]:
        # A part missing from a plan (not reached, nothing to fetch) took no time there
        values = sorted([*values, *[0.0] * (len(done) - len(values))])
        return {"median_s": round(median(values), 3), "max_s": round(values[-1], 3)}

    return {
        "count": len(done),
        "total": spread([timing.total_s for timing in done]),
        "phases": {name: spread(values) for name, values in parts.items()},
    }
