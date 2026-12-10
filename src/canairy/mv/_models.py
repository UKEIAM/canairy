"""Models and parsers for the LUNG Mecklenburg-Vorpommern air-quality portal (LUME).

There is no documented API. Hourly values come from a CSV download endpoint;
stations and components are scraped from the portal's HTML.
"""

import csv
import io
import re
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from typing import Any

from pydantic import BaseModel

# Provisional: the zone of the labels could not be verified (see docs/apis/mv.md).
# Fixed CET is assumed because every day, also the DST days, has exactly 24 labels.
CET = timezone(timedelta(hours=1))

MISSING = -999.0
_ZEIT = re.compile(r"^ZEIT(\d{2})(\d{2})$")


class Station(BaseModel):
    id: int
    name: str


class Component(BaseModel):
    code: str
    name: str


class Value(BaseModel):
    station: int
    component: str
    datetime: datetime
    value: float | None


class _OptionParser(HTMLParser):
    """Collect ``(value, text)`` of the ``<option>``s of one ``<select>``."""

    def __init__(self, select_id: str | None = None) -> None:
        super().__init__()
        self.select_id = select_id
        self.options: list[tuple[str, str]] = []
        self._in_select = select_id is None
        self._value: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "select" and self.select_id is not None:
            self._in_select = a.get("id") == self.select_id
        elif tag == "option" and self._in_select:
            self._value, self._text = a.get("value") or "", []

    def handle_data(self, data: str) -> None:
        if self._value is not None:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "option" and self._value is not None:
            self.options.append((self._value, "".join(self._text).strip()))
            self._value = None
        elif tag == "select" and self.select_id is not None:
            self._in_select = False


def parse_stations(html: str) -> list[Station]:
    """Stations of the ``<select id="stations">`` on ``/stationswerte``."""
    parser = _OptionParser("stations")
    parser.feed(html)
    return [Station(id=int(v), name=n) for v, n in parser.options if v.isdigit() and v != "0"]


def parse_components(answer: dict[str, Any]) -> list[Component]:
    """Components from the ``formKomponenten`` HTML of a ``stationkomponenten`` answer."""
    parser = _OptionParser()
    parser.feed(answer.get("formKomponenten", ""))
    return [Component(code=v, name=n) for v, n in parser.options if v != "0"]


def _timestamp(day: str, zeit: str) -> datetime:
    m = _ZEIT.match(zeit)
    if m is None:
        raise ValueError(f"unrecognised time label {zeit!r}")
    # Hours count 1..24, so ZEIT2400 is 00:00 of the next day.
    start = datetime.combine(date.fromisoformat(day), datetime.min.time(), tzinfo=CET)
    return start + timedelta(hours=int(m.group(1)), minutes=int(m.group(2)))


def parse_csv(text: str) -> list[Value]:
    """Parse the CSV of one station and component (oldest first).

    ``-999`` marks a missing value and becomes ``None``. A response holds one
    series; see `trim_trailing_missing` for the padding of the current day.
    """
    values = []
    for rec in csv.DictReader(io.StringIO(text)):
        raw = float(rec["Wert"])
        values.append(
            Value(
                station=int(rec["StationsID"]),
                component=rec["Komponente"],
                datetime=_timestamp(rec["Datum"], rec["Zeit"]),
                value=None if raw == MISSING else raw,
            )
        )
    return values


def trim_trailing_missing(values: list[Value]) -> list[Value]:
    """Drop the trailing run of missing values.

    A range that reaches into the present is padded with ``-999`` up to the end of
    the day, which cannot be told from a real outage at the end.
    """
    end = len(values)
    while end and values[end - 1].value is None:
        end -= 1
    return values[:end]
