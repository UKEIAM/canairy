import itertools
from datetime import datetime, timedelta

import httpx2
import pytest

from canairy import _http
from canairy.hb import HBClient
from canairy.hb._client import RANGE_LIMITS, split_range


def test_range_within_limit_is_not_split():
    start, end = datetime(2026, 1, 1), datetime(2026, 12, 31, 23)
    assert split_range(start, end, "1h") == [(start, end)]


def test_exactly_the_limit_is_not_split():
    end = datetime(2026, 12, 9, 23)
    start = end - timedelta(days=365)
    assert split_range(start, end, "1h") == [(start, end)]


def test_hourly_range_exceeding_limit_is_split_without_overlap():
    windows = split_range(datetime(2024, 1, 1), datetime(2026, 12, 9, 23), "1h")
    assert windows[0] == (datetime(2024, 1, 1), datetime(2024, 12, 31))
    assert windows[1][0] == datetime(2024, 12, 31, 1)
    assert len(windows) == 3


@pytest.mark.parametrize("period", sorted(RANGE_LIMITS))
def test_windows_cover_the_range_exactly(period):
    start, end = datetime(2000, 1, 1), datetime(2026, 12, 9, 23)
    windows = split_range(start, end, period)
    step = timedelta(hours=1) if period == "1h" else timedelta(days=1)
    assert windows[0][0] == start and windows[-1][1] == end
    assert all(b[0] - a[1] == step for a, b in itertools.pairwise(windows))
    assert all(e - s <= RANGE_LIMITS[period] for s, e in windows)


def test_get_data_requests_windows_and_concatenates_oldest_first():
    requests = []

    def handler(request):
        requests.append(request)
        p = request.url.params
        fmt = "%d.%m.%Y %H"
        first = datetime.strptime(f"{p['start[date]']} {p['start[hour]']}", fmt)
        last = datetime.strptime(f"{p['end[date]']} {p['end[hour]']}", fmt)
        lines = [
            "Station;Bremen-Mitte",
            "Messkomponente;Stickstoffdioxid",
            "Einheit;µg/m³",
            "Messzeit (Angaben in MESZ bzw. MEZ);Stundenwerte",
            "",
        ]
        t = first
        while t <= last:
            lines.append(f"{t:%d.%m.%Y %H:%M};1")
            t += timedelta(hours=1)
        return httpx2.Response(200, content="\n".join(lines).encode())

    client = HBClient()
    client._client = httpx2.Client(
        transport=_http.build_transport(httpx2.MockTransport(handler))
    )
    start, end = datetime(2024, 12, 1), datetime(2025, 12, 31, 23)
    values = client.get_data("DEHB001", start, end)
    assert len(requests) == 2
    labels = [v.datetime.replace(tzinfo=None) for v in values]
    expected = [start + timedelta(hours=i) for i in range(int((end - start) / timedelta(hours=1)) + 1)]
    assert labels == expected
