"""Time-variable grid fees on top of the import price (Germany: section 14a EnWG, module 3).

The grid operator sets three levels of the grid fee and the daily windows of the high and the low
one, per quarter of the year. The import price of the tariff holds the standard level; here the
difference of the level that holds is added, so planning, charts and costs see what a kWh costs
at each time.
"""

from datetime import UTC, datetime, timedelta, tzinfo

from sunflow.config.models import GridFees

from .sources import PricePoint

SLOT = timedelta(minutes=15)


def fee_delta(fees: GridFees | None, moment: datetime, tz: tzinfo) -> float:
    """What the grid fee at a moment adds to (or takes off) the import price, in €/kWh."""
    if fees is None or not fees.windows:
        return 0.0
    local = moment.astimezone(tz)
    return fees.delta(local.date(), local.time())


def hour_delta(fees: GridFees | None, hour: datetime, tz: tzinfo) -> float:
    """The same for an hour of the past: the mean of its quarter hours."""
    return sum(fee_delta(fees, hour + quarter * SLOT, tz) for quarter in range(4)) / 4


def _next_quarter(moment: datetime) -> datetime:
    """The next full quarter hour after a moment."""
    start = moment.astimezone(UTC).replace(second=0, microsecond=0)
    return start - timedelta(minutes=start.minute % 15) + SLOT


def with_grid_fees(points: list[PricePoint], fees: GridFees | None, tz: tzinfo) -> list[PricePoint]:
    """The price points with the grid fee of each time on top; a point is cut where the fee changes within it."""
    if fees is None or not fees.windows:
        return points
    result: list[PricePoint] = []
    for point in points:
        # In UTC: adding to a local time is wall-clock arithmetic and breaks at DST changes
        start = point.start
        delta = fee_delta(fees, start, tz)
        edge = _next_quarter(start)
        while edge < point.end:
            if (following := fee_delta(fees, edge, tz)) != delta:
                result.append(PricePoint(start=start, end=edge.astimezone(tz), price=point.price + delta, estimated=point.estimated))
                start, delta = edge.astimezone(tz), following
            edge += SLOT
        result.append(PricePoint(start=start, end=point.end, price=point.price + delta, estimated=point.estimated))
    return result
