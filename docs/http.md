# HTTP behaviour

All clients send their requests through the same transport stack, built by
`canairy._http.build_client`:

```text
httpx2.Client → CacheTransport → RetryTransport → RateLimitTransport → HTTPTransport
```

The limiter sits below the cache, so cache hits don't count against the budget, and below the
retry layer, so every retry does.

## Caching

Responses are cached with [hishel](https://hishel.com) in `.cache/hishel/hishel_cache_v2.db`
under the current working directory, for as long as the servers allow (RFC 9111):

| Source | Cached for |
|---|---|
| UBA | 3 hours, measurements included |
| HH, BE, HB | 5 minutes |
| BY | heuristic: 10 % of the CSV file's age (no `Cache-Control`), minutes while it is updated hourly, longer after the nightly pause |
| MV | not cached (`Cache-Control: max-age=0`) |
| NI | a few minutes (no `Cache-Control`; heuristic freshness from `Last-Modified`) |
| NRW | not cached (`Cache-Control: max-age=0`) |

Repeated calls within that time don't hit the API. Other files in `.cache/hishel/`, left by
canairy versions before the switch to hishel 2.0, are no longer read and can be deleted.

`canairy` keeps hishel's `rfc=True`: hishel 2.0's default ignores `Cache-Control` and caches
every GET forever.

## Disabling the cache

Every client takes a keyword-only `cache` argument (default `True`):

```python
from canairy.hh import HHClient

client = HHClient(cache=False)
```

With `cache=False`:

- the cache layer is left out of the transport stack, so every call reaches the server and
  nothing is read from or written to `.cache/hishel/`;
- every call counts against the rate limit (120 requests per 60 seconds per host);
- every request carries `Cache-Control: no-cache`, which asks proxies and CDNs between you and
  the server to revalidate. canairy has not verified that each server honors it.

## Rate limiting

At most 120 requests per 60 seconds (sliding window) **per API host, process-wide**. Each data
source has its own budget, and extra client instances don't raise it. When the limit is
reached, the next request waits.

Hosts that were probed and tolerate more get a larger budget (`HOST_BUDGETS` in
`canairy._http`). The probes ramped the request rate step by step on 2026-12-14 and stopped at the
first refusal; the budgets are well below what was reached.

| Host | Budget per 60 s | Reached without errors |
|---|---|---|
| `hamburg.luftmessnetz.de`, `luftdaten.berlin.de`, `luftqualitaet.nrw.de` | 300 | 600 |
| EEA Parquet hosts (`eeadmz1batchservice<NN>.blob.core.windows.net`, one shared budget) | 600 | 4,800 |
| everything else | 120 | not probed |

UBA is left at 120: it answered HTTP 429 after about 160 requests in one minute. MV, BY, HB and
NI have not been probed on purpose (MV refused connections once).

## Retries

- Dropped connections (`RemoteProtocolError`, also while reading the body) are retried for all
  clients.
- The UBA client also retries HTTP 429 and 5xx; other 4xx raise `HTTPStatusError` at once.
- The EEA client retries 429 and 5xx on the Parquet file hosts, and 429, 502, 503 and 504 on the
  API host (its 500 means a malformed request).
- Up to 8 attempts with exponential backoff (`2**i` seconds). Once they are exhausted, the last
  error is raised or the last response returned.
- Timeouts (60 s) and connect errors are not retried.

## Proxies

Because the clients pass an explicit transport, proxies from `HTTP_PROXY`/`HTTPS_PROXY` are
not used.
