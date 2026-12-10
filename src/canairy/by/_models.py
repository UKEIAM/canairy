"""Models and parsers for the Bayerisches Landesamt für Umwelt (LfU) air data.

Bayern has no API. Stations and components are scraped from the public station
pages; values come from one static CSV file per station and component holding
the last 48 hours.
"""

import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

from pydantic import BaseModel

# The label's time zone is Berlin local time as far as known; it could not be
# distinguished from CET in winter with a 48 h window (see docs/apis/by.md).
TZ = ZoneInfo("Europe/Berlin")

_DETAIL = re.compile(r"/detail/(\d+)/(\d+)/?$")


class Station(BaseModel):
    id: int
    name: str


class Component(BaseModel):
    code: int
    name: str


class Value(BaseModel):
    datetime: datetime
    station: int
    component: int
    value: float | None


class _StationParser(HTMLParser):
    """Collect the ``<area id="102" title="Name|Luftgüteklasse">`` map entries."""

    def __init__(self) -> None:
        super().__init__()
        self.stations: list[Station] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "area":
            return
        a = dict(attrs)
        title, ident = a.get("title"), a.get("id")
        if title and ident and ident.isdigit():
            self.stations.append(Station(id=int(ident), name=title.split("|")[0]))


def parse_stations(html: str) -> list[Station]:
    parser = _StationParser()
    parser.feed(html)
    return parser.stations


class _ComponentParser(HTMLParser):
    """Read the component buttons of ``<nav class="cmp_btn_nav">``.

    The active button has no link (its code is `current`), the other available
    components link to ``…/detail/<station>/<code>/`` and unavailable ones are
    disabled ``<span>``s.
    """

    def __init__(self, station: int, current: int) -> None:
        super().__init__()
        self.station, self.current = station, current
        self.components: list[Component] = []
        self._in_nav = False
        self._code: int | None = None
        self._text: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "nav" and "cmp_btn_nav" in (a.get("class") or ""):
            self._in_nav = True
        elif self._in_nav and tag in ("a", "span"):
            self._text = []
            self._code = None
            if tag == "a" and "active" in (a.get("class") or "").split():
                self._code = self.current
            elif tag == "a":
                m = _DETAIL.search(a.get("href") or "")
                if m and int(m.group(1)) == self.station:
                    self._code = int(m.group(2))

    def handle_data(self, data: str) -> None:
        if self._text is not None:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "nav":
            self._in_nav = False
        elif self._in_nav and tag in ("a", "span") and self._text is not None:
            if self._code is not None:
                name = " ".join("".join(self._text).split())
                self.components.append(Component(code=self._code, name=name))
            self._text = None


def parse_components(html: str, station: int, current: int) -> list[Component]:
    """Components available at a station, sorted by code.

    ``current`` is the code of the component the page was rendered for.
    """
    parser = _ComponentParser(station, current)
    parser.feed(html)
    return sorted(parser.components, key=lambda c: c.code)


def parse_csv(text: str, station: int, component: int) -> list[Value]:
    """Parse ``dd.mm.yyyy;HH:MM;value`` rows (newest first); ``-`` is missing.

    The labels are read as Berlin local time and returned with the fixed UTC offset
    that applies to them (``+01:00``/``+02:00``). On the autumn DST day a local label
    appears twice. The file is newest first, so the first of two identical labels is
    the later hour (``fold=1``). Fixed offsets keep the two hours distinct: datetimes
    in one `ZoneInfo` compare and hash by wall clock and ignore ``fold``.
    """
    rows = []
    for line in text.splitlines():
        if not line.strip():
            continue
        parts = line.split(";")
        if len(parts) != 3:
            raise ValueError(f"expected CSV rows 'date;time;value', got {line[:60]!r}")
        day, hour, raw = parts
        label = datetime.strptime(f"{day} {hour}", "%d.%m.%Y %H:%M")
        rows.append((label, None if raw.strip() == "-" else float(raw)))
    return [
        Value(
            datetime=_with_offset(
                label, fold=int(i + 1 < len(rows) and rows[i + 1][0] == label)
            ),
            station=station,
            component=component,
            value=value,
        )
        for i, (label, value) in enumerate(rows)
    ]


def _with_offset(label: datetime, fold: int) -> datetime:
    offset = label.replace(tzinfo=TZ, fold=fold).utcoffset()
    assert offset is not None
    return label.replace(tzinfo=timezone(offset))
