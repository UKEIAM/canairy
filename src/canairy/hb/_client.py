from datetime import datetime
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


def _naive_berlin(dt: datetime) -> datetime:
    """Naive Berlin wall-clock time; naive input is taken as Berlin time."""
    if dt.tzinfo is not None:
        dt = dt.astimezone(BERLIN).replace(tzinfo=None)
    return dt


class HBClient:
    """Bremen (BLUES), the luftmessnetz frontend without a JSON API.

    Data comes from the CSV export of the station pages, the station list from
    the ``/lqi`` page. Components are identified by their German names.
    """

    BASE_URL: ClassVar[str] = "https://bremen.luftmessnetz.de"

    def __init__(self) -> None:
        self._client = build_client()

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

        The API works on whole hours: minutes are dropped, and the hour of
        ``end`` is included. Rows come oldest first. Naive datetimes are Berlin
        local time, aware ones are converted.
        """
        first, last = _naive_berlin(start), _naive_berlin(end)
        if first >= last:
            raise ValueError(f"start ({start}) must be before end ({end})")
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
