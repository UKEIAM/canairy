import json
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx2
import pytest

from canairy import _http
from canairy.mv import MAX_DAYS, MVClient, MVComponent, MVStation, MVValue

DATA = Path(__file__).parent / "data"
HEADER = "Stationsname,StationsID,Komponente,Datum,Zeit,Wert\n"


def make_client(handler) -> MVClient:
    client = MVClient()
    client._client = httpx2.Client(
        transport=_http.build_transport(httpx2.MockTransport(handler))
    )
    return client


def day_csv(request: httpx2.Request) -> httpx2.Response:
    """A CSV with one value per hour for every day of the requested range."""
    p = request.url.params
    day, last = date.fromisoformat(p["tst"]), date.fromisoformat(p["tsp"])
    lines = []
    while day <= last:
        for h in range(1, 25):
            lines.append(f"Güstrow,32,PM2_5,{day},ZEIT{h:02d}00,1.5")
        day += timedelta(days=1)
    return httpx2.Response(200, content=(HEADER + "\n".join(lines) + "\n").encode())


def test_get_stations():
    def handler(request):
        assert request.url.path == "/lung/lume/stationswerte"
        return httpx2.Response(200, content=(DATA / "stationswerte.html").read_bytes())

    stations = make_client(handler).get_stations()
    assert len(stations) == 16 and all(isinstance(s, MVStation) for s in stations)


def test_get_hourly_request():
    requests = []

    def handler(request):
        requests.append(request)
        return httpx2.Response(
            200, content=(DATA / "guestrow_pm2_5.csv").read_bytes()
        )

    values = make_client(handler).get_hourly(
        32, "PM2_5", date(2026, 12, 8), date(2026, 12, 10)
    )
    (request,) = requests
    assert request.url.path == "/lung/lume/api/download-stationsdaten"
    assert dict(request.url.params) == {
        "st": "32",
        "komp": "PM2_5",
        "tst": "2026-12-08",
        "tsp": "2026-12-10",
    }
    assert len(values) == 5 and all(isinstance(v, MVValue) for v in values)


def test_long_range_is_split():
    requests = []

    def handler(request):
        requests.append(request)
        return day_csv(request)

    start, end = date(2025, 1, 1), date(2026, 12, 10)
    values = make_client(handler).get_hourly(32, "PM2_5", start, end)
    assert len(requests) == 2
    windows = [
        (date.fromisoformat(r.url.params["tst"]), date.fromisoformat(r.url.params["tsp"]))
        for r in requests
    ]
    assert windows[0][0] == start and windows[-1][1] == end
    assert windows[1][0] - windows[0][1] == timedelta(days=1)
    assert all((e - s).days + 1 <= MAX_DAYS for s, e in windows)
    stamps = [v.datetime for v in values]
    assert stamps == sorted(set(stamps))
    assert len(stamps) == ((end - start).days + 1) * 24


def test_start_after_end_raises_without_request():
    requests = []

    def handler(request):
        requests.append(request)
        return day_csv(request)

    with pytest.raises(ValueError, match="before"):
        make_client(handler).get_hourly(32, "PM2_5", date(2026, 12, 10), date(2026, 12, 9))
    assert requests == []


@pytest.mark.parametrize("text", ["Ungültige Komponente", "Station nicht gefunden"])
def test_400_plain_text_raises_value_error(text):
    client = make_client(lambda request: httpx2.Response(400, content=text.encode()))
    with pytest.raises(ValueError, match=text):
        client.get_hourly(32, "XYZ", date(2026, 12, 8), date(2026, 12, 9))


def test_404_no_data_returns_empty():
    client = make_client(
        lambda request: httpx2.Response(404, content=b"Keine Daten gefunden")
    )
    assert client.get_hourly(32, "PM10", date(2000, 1, 1), date(2000, 1, 5)) == []


def test_404_window_is_skipped_in_a_split_range():
    def handler(request):
        if request.url.params["tst"] == "2025-01-01":
            return httpx2.Response(404, content=b"Keine Daten gefunden")
        return day_csv(request)

    values = make_client(handler).get_hourly(
        32, "PM2_5", date(2025, 1, 1), date(2026, 12, 10)
    )
    assert values and values[0].datetime > datetime(2026, 2, 4, tzinfo=values[0].datetime.tzinfo)


def test_get_components_posts_json():
    requests = []

    def handler(request):
        requests.append(request)
        return httpx2.Response(200, content=(DATA / "stationkomponenten.json").read_bytes())

    components = make_client(handler).get_components(32)
    (request,) = requests
    assert request.method == "POST"
    assert request.headers["content-type"].startswith("application/json")
    assert request.url.path == "/lung/lume/api/stationkomponenten"
    body = json.loads(request.content)
    assert body["st"] == "32" and set(body) == {"st", "komp", "unit", "tst", "tsp"}
    assert "PM2_5" in {c.code for c in components}
    assert all(isinstance(c, MVComponent) for c in components)
