import httpx2
import pytest

from canairy import _http


@pytest.fixture
def serve(monkeypatch, tmp_path):
    """Replace the real network transport by a recording mock.

    ``serve(failures=n)`` drops the first ``n`` connections, then answers 200
    with ``Cache-Control: max-age=300``. Returns the list of requests seen.
    Runs in an empty directory, so a hishel cache would show up as ``.cache``.
    """
    monkeypatch.chdir(tmp_path)

    def install(failures: int = 0) -> list[httpx2.Request]:
        calls: list[httpx2.Request] = []

        def handler(request):
            calls.append(request)
            if len(calls) <= failures:
                raise httpx2.RemoteProtocolError("dropped")
            return httpx2.Response(
                200, json={"ok": True}, headers={"Cache-Control": "max-age=300"}
            )

        monkeypatch.setattr(
            _http.httpx2, "HTTPTransport", lambda: httpx2.MockTransport(handler)
        )
        return calls

    return install


@pytest.fixture(autouse=True)
def reset_limiters(monkeypatch):
    """Give every test fresh per-host rate limiters."""
    monkeypatch.setattr(_http, "_LIMITERS", {})
