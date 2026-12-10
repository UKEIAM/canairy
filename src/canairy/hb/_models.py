"""Models and parsers for the Bremen luftmessnetz frontend.

Bremen (BLUES) runs the luftmessnetz software like Hamburg and Berlin, but
without the JSON API. Data comes from the CSV export of the station pages and
the station list from the embedded JSON of the ``/lqi`` page.
"""

import csv
import json
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel

BERLIN = ZoneInfo("Europe/Berlin")

HBPeriod = Literal["1h", "24h"]
HBGroup = Literal["pollution", "meteorology"]

_DATETIME_FORMATS = ("%d.%m.%Y %H:%M", "%d.%m.%Y")


class Station(BaseModel):
    code: str
    name: str
    lat: float
    lng: float


class Value(BaseModel):
    datetime: datetime
    station: str
    component: str
    unit: str
    period: HBPeriod
    value: float | None


def parse_stations(html: str) -> list[Station]:
    """Read the ``var stations = [...]`` literal embedded in the ``/lqi`` page."""
    marker = "var stations = "
    start = html.index(marker) + len(marker)
    items, _ = json.JSONDecoder().raw_decode(html[start:])
    return [Station.model_validate(item) for item in items]


def _parse_datetime(label: str) -> datetime:
    for fmt in _DATETIME_FORMATS:
        try:
            parsed = datetime.strptime(label, fmt)
        except ValueError:
            continue
        # Wall-clock Berlin time. The only ambiguous hour (autumn) is served
        # as an all-empty row, so fold=0 never selects a real value.
        return parsed.replace(tzinfo=BERLIN)
    raise ValueError(f"unrecognised timestamp {label!r}")


def _parse_number(cell: str) -> float | None:
    cell = cell.strip()
    return float(cell) if cell else None


def parse_csv(text: str, station: str, period: HBPeriod) -> list[Value]:
    """Parse a station CSV export into one `Value` per row and component.

    Rows keep the file order (oldest first). Empty cells become ``None``.
    """
    components: list[str] = []
    units: list[str] = []
    values: list[Value] = []
    for row in csv.reader(text.splitlines(), delimiter=";"):
        if not row:
            continue
        label, cells = row[0], row[1:]
        if label == "Messkomponente":
            components = cells
        elif label == "Einheit":
            units = cells
        elif label.startswith(("Station", "Messzeit")):
            continue
        else:
            if not components or len(cells) > len(components):
                raise ValueError(f"data row without matching header: {row!r}")
            when = _parse_datetime(label)
            for component, unit, cell in zip(components, units, cells, strict=False):
                values.append(
                    Value(
                        datetime=when,
                        station=station,
                        component=component,
                        unit=unit,
                        period=period,
                        value=_parse_number(cell),
                    )
                )
    return values
