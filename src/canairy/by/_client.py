import re
from typing import ClassVar

from .._http import build_client
from ._models import (
    Component,
    Station,
    Value,
    parse_components,
    parse_csv,
    parse_stations,
)

__all__ = ["BYClient"]

PAGES = "/luft/immissionsmessungen/messwerte/stationen"
CSV_DIR = "/_data_extern/luft/immissionsmessungen/csv"
_COMPONENT_IN_PATH = re.compile(r"/detail/\d+/(\d+)/?$")


class BYClient:
    """Bayerisches Landesamt für Umwelt (LfU), Lufthygienisches Landesüberwachungssystem.

    Bayern has no API: stations and components are scraped from the public
    pages, values come from one CSV file per station and component that holds
    only the last 48 hours of hourly means (some unchecked). Poll regularly to
    build longer series.
    """

    BASE_URL: ClassVar[str] = "https://www.lfu.bayern.de"

    def __init__(self, *, cache: bool = True) -> None:
        self._client = build_client(cache=cache)

    def get_stations(self) -> list[Station]:
        rsp = self._client.get(f"{self.BASE_URL}{PAGES}/index.htm").raise_for_status()
        return parse_stations(rsp.text)

    def get_components(self, station: int) -> list[Component]:
        """Components measured at a station (code and German name)."""
        # The station page redirects to its first component's page, whose URL
        # also tells which component the page was rendered for.
        rsp = self._client.get(
            f"{self.BASE_URL}{PAGES}/detail/{station}", follow_redirects=True
        ).raise_for_status()
        match = _COMPONENT_IN_PATH.search(rsp.url.path)
        if match is None:
            raise ValueError(f"no component page for station {station}: {rsp.url}")
        return parse_components(rsp.text, station, int(match.group(1)))

    def get_values(self, station: int, component: int) -> list[Value]:
        """Hourly values of the last 48 hours, newest first.

        Labels mark the end of the hour. Raises `ValueError` if the station
        does not measure the component.
        """
        rsp = self._client.get(f"{self.BASE_URL}{CSV_DIR}/csv_{station}_{component}.csv")
        if rsp.status_code == 404:
            raise ValueError(f"no data for station {station}, component {component}")
        rsp.raise_for_status()
        return parse_csv(rsp.text, station, component)
