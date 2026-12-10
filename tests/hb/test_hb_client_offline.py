from datetime import UTC, datetime
from pathlib import Path

import httpx2
import pytest

from canairy import _http
from canairy.hb import HBClient, HBStation, HBValue

DATA = Path(__file__).parent / "data"
CSV = (DATA / "DEHB001_1h.csv").read_bytes()


def make_client(handler) -> HBClient:
    client = HBClient()
    client._client = httpx2.Client(
        transport=_http.build_transport(httpx2.MockTransport(handler))
    )
    return client


def csv_client(requests: list[httpx2.Request]) -> HBClient:
    def handler(request):
        requests.append(request)
        return httpx2.Response(
            200, content=CSV, headers={"content-type": "text/csv; charset=UTF-8"}
        )

    return make_client(handler)


def test_get_data_request():
    requests: list[httpx2.Request] = []
    values = csv_client(requests).get_data(
        "DEHB001", datetime(2026, 12, 8, 14), datetime(2026, 12, 9, 14)
    )
    (request,) = requests
    assert request.url.path == "/station/DEHB001.csv"
    assert request.url.query.decode() == (
        "group=pollution&period=1h&timespan=custom"
        "&start%5Bdate%5D=08.12.2026&start%5Bhour%5D=14"
        "&end%5Bdate%5D=09.12.2026&end%5Bhour%5D=14"
    )
    assert len(values) == 42
    assert all(isinstance(v, HBValue) and v.station == "DEHB001" for v in values)


def test_period_and_group_are_passed():
    requests: list[httpx2.Request] = []
    csv_client(requests).get_data(
        "DEHB013",
        datetime(2026, 12, 8),
        datetime(2026, 12, 9),
        period="24h",
        group="meteorology",
    )
    params = requests[0].url.params
    assert (params["group"], params["period"]) == ("meteorology", "24h")


def test_aware_datetimes_converted_to_berlin():
    requests: list[httpx2.Request] = []
    csv_client(requests).get_data(
        "DEHB001",
        datetime(2026, 12, 8, 13, tzinfo=UTC),
        datetime(2026, 12, 9, 13, tzinfo=UTC),
    )
    params = requests[0].url.params
    assert (params["start[date]"], params["start[hour]"]) == ("08.12.2026", "14")


def test_minutes_truncate_to_the_hour():
    requests: list[httpx2.Request] = []
    csv_client(requests).get_data(
        "DEHB001", datetime(2026, 12, 8, 14, 45), datetime(2026, 12, 9, 15, 59)
    )
    params = requests[0].url.params
    assert (params["start[hour]"], params["end[hour]"]) == ("14", "15")


@pytest.mark.parametrize("end", [datetime(2026, 12, 8, 14), datetime(2026, 12, 8, 13)])
def test_start_not_before_end_raises(end):
    requests: list[httpx2.Request] = []
    with pytest.raises(ValueError, match="before"):
        csv_client(requests).get_data("DEHB001", datetime(2026, 12, 8, 14), end)
    assert requests == []


def test_http_error_raises():
    client = make_client(lambda request: httpx2.Response(404))
    with pytest.raises(httpx2.HTTPStatusError):
        client.get_data("DEHB999", datetime(2026, 12, 8), datetime(2026, 12, 9))


def test_get_stations():
    requests: list[httpx2.Request] = []

    def handler(request):
        requests.append(request)
        return httpx2.Response(200, content=(DATA / "lqi.html").read_bytes())

    stations = make_client(handler).get_stations()
    assert requests[0].url.path == "/lqi"
    assert all(isinstance(s, HBStation) for s in stations)
    assert len(stations) == 9
