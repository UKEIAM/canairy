from pathlib import Path

import httpx2
import pytest

from canairy import _http
from canairy.by import BYClient, BYComponent, BYStation, BYValue

DATA = Path(__file__).parent / "data"
PAGES = "/luft/immissionsmessungen/messwerte/stationen"
CSV_DIR = "/_data_extern/luft/immissionsmessungen/csv"


def make_client(handler) -> BYClient:
    client = BYClient()
    client._client = httpx2.Client(
        transport=_http.build_transport(httpx2.MockTransport(handler))
    )
    return client


def test_get_stations():
    def handler(request):
        assert request.url.path == f"{PAGES}/index.htm"
        return httpx2.Response(200, content=(DATA / "index.htm").read_bytes())

    stations = make_client(handler).get_stations()
    assert len(stations) == 53
    assert all(isinstance(s, BYStation) for s in stations)


def test_get_values_url_and_result():
    requests = []

    def handler(request):
        requests.append(request)
        return httpx2.Response(
            200,
            content=(DATA / "csv_607_172.csv").read_bytes(),
            headers={"content-type": "text/csv"},
        )

    values = make_client(handler).get_values(607, 172)
    assert requests[0].url.path == f"{CSV_DIR}/csv_607_172.csv"
    assert len(values) == 48
    assert all(isinstance(v, BYValue) for v in values)


def test_get_values_unknown_combination_raises():
    html = b"<!doctype html><html lang='de'>Fehlerseite</html>"
    client = make_client(lambda request: httpx2.Response(404, content=html))
    with pytest.raises(ValueError, match="607.*999"):
        client.get_values(607, 999)


def test_get_values_server_error_raises_http_error():
    client = make_client(lambda request: httpx2.Response(500))
    with pytest.raises(httpx2.HTTPStatusError):
        client.get_values(607, 172)


def test_get_values_html_with_200_raises_value_error():
    client = make_client(
        lambda request: httpx2.Response(200, content=b"<!doctype html><html></html>")
    )
    with pytest.raises(ValueError, match="CSV"):
        client.get_values(607, 172)


def test_get_components_follows_redirect():
    seen = []

    def handler(request):
        seen.append(request.url.path)
        if request.url.path == f"{PAGES}/detail/607":
            return httpx2.Response(
                302, headers={"location": f"{PAGES}/detail/607/172"}
            )
        assert request.url.path == f"{PAGES}/detail/607/172"
        return httpx2.Response(200, content=(DATA / "detail_607.html").read_bytes())

    components = make_client(handler).get_components(607)
    assert seen == [f"{PAGES}/detail/607", f"{PAGES}/detail/607/172"]
    assert all(isinstance(c, BYComponent) for c in components)
    assert [c.code for c in components] == [130, 172, 180]
