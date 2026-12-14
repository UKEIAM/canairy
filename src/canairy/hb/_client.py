from datetime import datetime, timedelta
from typing import ClassVar

from .._http import build_client
from ._models import (
    BERLIN,
    HBGroup,
    HBPeriod,
    Station,
    Value,
    parse_csv,
    parse_stations,
)

__all__ = ["HBClient"]


# The API moves a custom ``start`` forward to ``end - limit`` (measured on
# 2026-12-10, no hint in the response). 1h: end - 365 days; 24h: end - 10
# calendar years, for which 3650 days is a safe lower bound.
RANGE_LIMITS: dict[HBPeriod, timedelta] = {
    "1h": timedelta(days=365),
    "24h": timedelta(days=3650),
}
_STEPS: dict[HBPeriod, timedelta] = {"1h": timedelta(hours=1), "24h": timedelta(days=1)}


def split_range(
    start: datetime, end: datetime, period: HBPeriod
) -> list[tuple[datetime, datetime]]:
    """Split [start, end] into windows the API returns without truncation.

    Both ends of a request are inclusive, so consecutive windows are one row
    apart and do not overlap. Windows are oldest first, on naive wall-clock time.
    """
    limit, step = RANGE_LIMITS[period], _STEPS[period]
    windows = []
    while end - start > limit:
        windows.append((start, start + limit))
        start += limit + step
    windows.append((start, end))
    return windows


def _naive_berlin(dt: datetime) -> datetime:
    """Naive Berlin wall-clock time; naive input is taken as Berlin time."""
    if dt.tzinfo is not None:
        dt = dt.astimezone(BERLIN).replace(tzinfo=None)
    return dt


def _floor_hour(dt: datetime) -> datetime:
    return dt.replace(minute=0, second=0, microsecond=0)


def _floor_day(dt: datetime) -> datetime:
    return dt.replace(hour=0, minute=0, second=0, microsecond=0)


class HBClient:
    """Bremen (BLUES), the luftmessnetz frontend without a JSON API.

    Data comes from the CSV export of the station pages, the station list from
    the ``/lqi`` page. Components are identified by their German names.
    """

    BASE_URL: ClassVar[str] = "https://bremen.luftmessnetz.de"

    def __init__(self, *, cache: bool = True) -> None:
        self._client = build_client(cache=cache)

    def get_stations(self) -> list[Station]:
        rsp = self._client.get(f"{self.BASE_URL}/lqi").raise_for_status()
        return parse_stations(rsp.text)

    def get_data(
        self,
        station: str,
        start: datetime,
        end: datetime,
        *,
        period: HBPeriod = "1h",
        group: HBGroup = "pollution",
    ) -> list[Value]:
        """Fetch values of all components of ``group`` for a station.

        The API works on whole hours (whole days for ``period="24h"``): the
        remainder is dropped, and the hour or day of ``end`` is included. Rows come oldest first. The API silently shortens
        long ranges, so they are requested in windows (see `RANGE_LIMITS`). Naive datetimes are Berlin
        local time, aware ones are converted.
        """
        first, last = _naive_berlin(start), _naive_berlin(end)
        if first >= last:
            raise ValueError(f"start ({start}) must be before end ({end})")
        values: list[Value] = []
        # Daily rows are labelled with the date only, and the server drops the
        # first day if start[hour] is not 0, so daily ranges are whole days.
        floor = _floor_day if period == "24h" else _floor_hour
        for window in split_range(floor(first), floor(last), period):
            values += self._get_window(station, *window, period, group)
        return values

    def _get_window(
        self,
        station: str,
        first: datetime,
        last: datetime,
        period: HBPeriod,
        group: HBGroup,
    ) -> list[Value]:
        params = {
            "group": group,
            "period": period,
            "timespan": "custom",
            "start[date]": first.strftime("%d.%m.%Y"),
            "start[hour]": str(first.hour),
            "end[date]": last.strftime("%d.%m.%Y"),
            "end[hour]": str(last.hour),
        }
        rsp = self._client.get(
            f"{self.BASE_URL}/station/{station}.csv", params=params
        ).raise_for_status()
        return parse_csv(rsp.content.decode("utf-8"), station, period)
