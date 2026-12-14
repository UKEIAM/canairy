from datetime import date, datetime, timedelta
from typing import ClassVar
from zoneinfo import ZoneInfo

from .._http import build_client
from ._models import (
    Component,
    Station,
    Value,
    parse_components,
    parse_csv,
    parse_stations,
    trim_trailing_missing,
)

__all__ = ["MAX_DAYS", "MVClient"]

# The CSV endpoint rejects longer ranges ("Zeitraum zu lang (max. 400 Tage)");
# 400 days inclusive were accepted.
MAX_DAYS = 400
BERLIN = ZoneInfo("Europe/Berlin")
NO_DATA = "Keine Daten gefunden"


def _as_date(d: date) -> date:
    """Calendar day in Berlin: aware datetimes are converted, naive ones taken as is."""
    if isinstance(d, datetime):
        return (d.astimezone(BERLIN) if d.tzinfo else d).date()
    return d


class MVClient:
    """Landesamt für Umwelt, Naturschutz und Geologie Mecklenburg-Vorpommern (LUNG).

    The portal LUME has no documented API. Hourly values come from its CSV
    download endpoint; stations and components are scraped from the portal's
    HTML. Stations are referenced by their numeric id, components by code
    (``PM10``, ``PM2_5``, ``NO2``, …).
    """

    BASE_URL: ClassVar[str] = "https://umweltportal.mv-regierung.de/lung/lume"

    def __init__(self, *, cache: bool = True) -> None:
        self._client = build_client(cache=cache)

    def get_stations(self) -> list[Station]:
        rsp = self._client.get(f"{self.BASE_URL}/stationswerte").raise_for_status()
        return parse_stations(rsp.text)

    def get_components(self, station: int) -> list[Component]:
        """Components of a station, as listed by the portal's component menu."""
        today = datetime.now(BERLIN).date()
        body = {
            "st": str(station),
            "komp": "0",
            "unit": "0.0",
            "tst": (today - timedelta(days=1)).strftime("%d.%m.%Y"),
            "tsp": today.strftime("%d.%m.%Y"),
        }
        rsp = self._client.post(f"{self.BASE_URL}/api/stationkomponenten", json=body)
        if rsp.status_code == 400:
            raise ValueError(rsp.text.strip())
        components = parse_components(rsp.raise_for_status().json())
        if not components:
            raise ValueError(f"no components in the answer for station {station}")
        return components

    def get_hourly(
        self, station: int, component: str, start: date, end: date
    ) -> list[Value]:
        """Hourly values from ``start`` to ``end``, both whole days inclusive.

        Rows come oldest first. Datetimes are reduced to their Berlin calendar
        day. A range longer than `MAX_DAYS` is requested in consecutive windows;
        windows without data are skipped. If the range reaches today, the
        trailing hours that are not available yet are dropped.
        """
        start, end = _as_date(start), _as_date(end)
        if start > end:
            raise ValueError(f"start ({start}) must be before end ({end})")
        values: list[Value] = []
        first = start
        while first <= end:
            last = min(first + timedelta(days=MAX_DAYS - 1), end)
            values += self._get_window(station, component, first, last)
            first = last + timedelta(days=1)
        if end >= datetime.now(BERLIN).date():
            values = trim_trailing_missing(values)
        return values

    def _get_window(
        self, station: int, component: str, first: date, last: date
    ) -> list[Value]:
        rsp = self._client.get(
            f"{self.BASE_URL}/api/download-stationsdaten",
            params={
                "st": str(station),
                "komp": component,
                "tst": first.isoformat(),
                "tsp": last.isoformat(),
            },
        )
        if rsp.status_code == 400:
            raise ValueError(rsp.text.strip())
        if rsp.status_code == 404 and NO_DATA in rsp.text:
            return []
        rsp.raise_for_status()
        return parse_csv(rsp.text)
