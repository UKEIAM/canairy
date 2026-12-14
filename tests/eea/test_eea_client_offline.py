import json
import sys
from datetime import datetime

import httpx2
import pytest
from eea_data import URL, parquet, row

from canairy import _http
from canairy.eea import EEAClient, EEAFileResult

FILE = f"{URL}SPO.DE_DEBB021_NO2_dataGroup1.parquet"
PARQUET = parquet([row(datetime(2026, 12, 14, h)) for h in (0, 1, 2)])


class FakeTime:
    """Stands in for ``_http.time``: sleeping advances the clock."""

    def __init__(self):
        self.now = 1000.0
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    clock = FakeTime()
    monkeypatch.setattr(_http, "time", clock)
    return clock


def make_client(api=None, blob=None) -> EEAClient:
    from canairy.eea._client import API_RETRY_STATUSES

    client = EEAClient()
    if api is not None:
        client._api = httpx2.Client(
            transport=_http.build_transport(
                httpx2.MockTransport(api), API_RETRY_STATUSES
            )
        )
    if blob is not None:
        client._blob = httpx2.Client(
            transport=_http.build_transport(
                httpx2.MockTransport(blob), _http.UBA_RETRY_STATUSES
            )
        )
    return client


def urls_client(requests, text=None):
    text = text or f"﻿ParquetFileUrl\r\n{FILE}\r\n"

    def handler(request):
        requests.append(request)
        return httpx2.Response(
            200, content=text.encode("utf-8"), headers={"content-type": "text/csv"}
        )

    return make_client(api=handler)


# Metadata


def test_get_countries_and_pollutants():
    def handler(request):
        if request.url.path == "/Country":
            return httpx2.Response(
                200, json=[{"countryCode": "DE", "countryName": "Germany"}]
            )
        return httpx2.Response(
            200, json=[{"notation": "NO2", "id": "http://x/8", "pk": 423, "code": 8}]
        )

    client = make_client(api=handler)
    (country,) = client.get_countries()
    assert (country.country_code, country.country_name) == ("DE", "Germany")
    (pollutant,) = client.get_pollutants()
    assert (pollutant.notation, pollutant.pk, pollutant.code) == ("NO2", 423, 8)


def test_get_summary():
    requests = []

    def handler(request):
        requests.append(request)
        return httpx2.Response(200, json={"numberFiles": 402, "size": 86})

    summary = make_client(api=handler).get_summary(["DE"], ["NO2", "NO"], 1)
    assert (summary.number_files, summary.size) == (402, 86)
    (request,) = requests
    assert request.method == "POST" and request.url.path == "/DownloadSummary"
    assert json.loads(request.content)["pollutants"] == ["NO2", "NO"]


# File listing


def test_get_file_urls_posts_quirky_body_and_parses_csv():
    requests = []
    (ref,) = urls_client(requests).get_file_urls(
        ["DE"],
        ["NO2"],
        1,
        datetime(2026, 12, 13),
        datetime(2026, 12, 14),
    )
    (request,) = requests
    assert request.url.path == "/ParquetFile/urls"
    body = json.loads(request.content)
    assert body == {
        "countries": ["DE"],
        "cities": [],
        "pollutants": ["NO2"],
        "dataset": 1,
        "source": "API",
        "aggregationType": "hour",
        "dateTimeStart": "2026-12-12T23:00:00Z",  # naive = Berlin (CET in winter)
        "dateTimeEnd": "2026-12-13T23:00:00Z",
    }
    assert (ref.url, ref.station, ref.pollutant) == (FILE, "DEBB021", "NO2")


def test_get_file_urls_requests_one_pollutant_per_call():
    requests = []
    text = f"ParquetFileUrl\n{URL}SPO.DE_DEBB029_PM1_dataGroup1.parquet\n"
    refs = urls_client(requests, text).get_file_urls(["DE"], ["PM10", "PM2.5"], 1)
    assert [json.loads(r.content)["pollutants"] for r in requests] == [
        ["PM10"],
        ["PM2.5"],
    ]
    assert [r.pollutant for r in refs] == ["PM10", "PM2.5"]
    assert "dateTimeStart" not in json.loads(requests[0].content)


def test_get_file_urls_header_only_is_empty():
    assert urls_client([], "﻿ParquetFileUrl\r\n").get_file_urls(["DE"], ["NO2"], 1) == []


# Reading files


def blob_client(requests, *responses):
    queue = list(responses)

    def handler(request):
        requests.append(request)
        return queue.pop(0) if len(queue) > 1 else queue[0]

    return make_client(blob=handler)


def ok(headers=None):
    return httpx2.Response(
        200,
        content=PARQUET,
        headers={"ETag": "0xA", "Last-Modified": "Mon, 14 Dec 2026 11:07:03 GMT"}
        | (headers or {}),
    )


def test_read_file_200_returns_new_validators_and_rows():
    result = blob_client([], ok()).read_file(FILE)
    assert isinstance(result, EEAFileResult)
    assert result.modified is True
    assert result.etag == "0xA"
    assert result.last_modified == "Mon, 14 Dec 2026 11:07:03 GMT"
    assert [o.start.hour for o in result.observations] == [0, 1, 2]


def test_read_file_sends_validators():
    requests = []
    blob_client(requests, ok()).read_file(
        FILE, etag="0xOLD", last_modified="Sun, 13 Dec 2026 11:00:00 GMT"
    )
    (request,) = requests
    assert request.headers["If-None-Match"] == "0xOLD"
    assert request.headers["If-Modified-Since"] == "Sun, 13 Dec 2026 11:00:00 GMT"
    plain = []
    blob_client(plain, ok()).read_file(FILE)
    assert "If-None-Match" not in plain[0].headers
    assert "If-Modified-Since" not in plain[0].headers


def test_read_file_304_returns_not_modified_without_parsing_or_pyarrow(monkeypatch):
    monkeypatch.setitem(sys.modules, "pyarrow", None)
    monkeypatch.setitem(sys.modules, "pyarrow.parquet", None)
    response = httpx2.Response(304, headers={"ETag": "0xB"})
    result = blob_client([], response).read_file(FILE, etag="0xA")
    assert result == EEAFileResult(
        modified=False, etag="0xB", last_modified=None, observations=[]
    )


def test_read_file_304_without_headers_keeps_passed_validators():
    result = blob_client([], httpx2.Response(304)).read_file(
        FILE, etag="0xA", last_modified="Sun, 13 Dec 2026 11:00:00 GMT"
    )
    assert result.modified is False
    assert result.etag == "0xA"
    assert result.last_modified == "Sun, 13 Dec 2026 11:00:00 GMT"


def test_read_file_filters_by_range():
    result = blob_client([], ok()).read_file(
        FILE, start=datetime(2026, 12, 14, 1), end=datetime(2026, 12, 14, 3)
    )
    assert [o.start.hour for o in result.observations] == [1, 2]


def test_read_file_retries_503_then_succeeds(clock):
    requests = []
    result = blob_client(requests, httpx2.Response(503), ok()).read_file(FILE)
    assert len(requests) == 2 and clock.sleeps == [2]
    assert len(result.observations) == 3


def test_read_file_permanent_503_raises_httpstatuserror():
    requests = []
    with pytest.raises(httpx2.HTTPStatusError):
        blob_client(requests, httpx2.Response(503)).read_file(FILE)
    assert len(requests) == _http.MAX_RETRIES


def test_read_file_404_raises_httpstatuserror():
    with pytest.raises(httpx2.HTTPStatusError):
        blob_client([], httpx2.Response(404)).read_file(FILE)


def test_api_500_is_not_retried():
    requests = []

    def handler(request):
        requests.append(request)
        return httpx2.Response(500, text="Processing error")

    with pytest.raises(httpx2.HTTPStatusError):
        make_client(api=handler).get_countries()
    assert len(requests) == 1


def test_api_503_is_retried(clock):
    requests = []

    def handler(request):
        requests.append(request)
        if len(requests) == 1:
            return httpx2.Response(503)
        return httpx2.Response(200, json=[])

    assert make_client(api=handler).get_countries() == []
    assert len(requests) == 2


def test_blob_client_never_serves_from_the_cache(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    calls = []

    def handler(request):
        calls.append(request)
        return httpx2.Response(
            200, content=PARQUET, headers={"Cache-Control": "max-age=300"}
        )

    monkeypatch.setattr(
        _http.httpx2, "HTTPTransport", lambda: httpx2.MockTransport(handler)
    )
    client = EEAClient(cache=True)
    client.read_file(FILE)
    client.read_file(FILE)
    assert len(calls) == 2


def test_start_after_end_raises_valueerror():
    client = make_client(blob=lambda r: ok())
    with pytest.raises(ValueError, match="before"):
        client.read_file(FILE, start=datetime(2026, 12, 15), end=datetime(2026, 12, 14))
    with pytest.raises(ValueError, match="before"):
        make_client(api=lambda r: httpx2.Response(200, json={})).get_file_urls(
            ["DE"], ["NO2"], 1, datetime(2026, 12, 15), datetime(2026, 12, 14)
        )
