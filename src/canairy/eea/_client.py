from collections.abc import Sequence
from datetime import datetime
from typing import Any, ClassVar

import httpx2

from .._http import UBA_RETRY_STATUSES, build_client
from ._models import (
    EEACountry,
    EEAFileRef,
    EEAFileResult,
    EEAPollutant,
    EEASummary,
    ParquetDownloadParams,
    parse_file_urls,
    parse_parquet,
    to_utc,
)

__all__ = ["EEAClient"]

# The API answers a malformed body with 500 "Processing error", which retrying
# would not fix, so 500 is not retried there.
API_RETRY_STATUSES = frozenset({429, 502, 503, 504})


class EEAClient:
    """EEA air quality downloads API: file listing and Parquet reads.

    Files live on Azure blob hosts. Reading them needs ``pyarrow``
    (``pip install 'canairy[eea]'``); everything else works without. ``cache``
    applies to the API host only: ``read_file`` always asks the server, because
    a stale answer is what its validators are there to avoid.
    """

    BASE_URL: ClassVar[str] = (
        "https://eeadmz1-downloads-api-appservice.azurewebsites.net"
    )

    def __init__(self, *, cache: bool = True) -> None:
        self._api = build_client(API_RETRY_STATUSES, cache=cache)
        self._blob = build_client(UBA_RETRY_STATUSES, cache=False)

    def get_countries(self) -> list[EEACountry]:
        rsp = self._api.get(f"{self.BASE_URL}/Country").raise_for_status()
        return [EEACountry(**c) for c in rsp.json()]

    def get_pollutants(self) -> list[EEAPollutant]:
        rsp = self._api.get(f"{self.BASE_URL}/Pollutant").raise_for_status()
        return [EEAPollutant(**p) for p in rsp.json()]

    def get_summary(
        self,
        countries: Sequence[str],
        pollutants: Sequence[str],
        dataset: int,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> EEASummary:
        """Number of files and their total size (MB) for a selection."""
        params = _params(countries, pollutants, dataset, start, end)
        return EEASummary(**self._post("DownloadSummary", params).json())

    def get_file_urls(
        self,
        countries: Sequence[str],
        pollutants: Sequence[str],
        dataset: int,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[EEAFileRef]:
        """List the Parquet files, one request per pollutant.

        The API hardly filters by date (see docs/apis/eea.md): the listing is
        practically every file of the country and pollutant. Naive datetimes
        are Europe/Berlin.
        """
        refs: list[EEAFileRef] = []
        for pollutant in pollutants:
            params = _params(countries, [pollutant], dataset, start, end)
            rsp = self._post("ParquetFile/urls", params)
            refs += parse_file_urls(rsp.text, pollutant=pollutant)
        return refs

    def read_file(
        self,
        url: str,
        *,
        etag: str | None = None,
        last_modified: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> EEAFileResult:
        """Read one Parquet file, optionally only if it changed.

        Pass the ``etag`` and ``last_modified`` of a previous result to get
        ``modified=False`` (no rows, no ``pyarrow`` needed) when the file is
        unchanged. The result carries the validators to pass next time.
        ``start``/``end`` keep only intervals completely within the range;
        naive datetimes are Europe/Berlin.
        """
        _check_range(start, end)
        headers = {}
        if etag is not None:
            headers["If-None-Match"] = etag
        if last_modified is not None:
            headers["If-Modified-Since"] = last_modified
        rsp = self._blob.get(url, headers=headers)
        if rsp.status_code == 304:
            return EEAFileResult(
                modified=False,
                etag=rsp.headers.get("ETag", etag),
                last_modified=rsp.headers.get("Last-Modified", last_modified),
                observations=[],
            )
        rsp.raise_for_status()
        return EEAFileResult(
            modified=True,
            etag=rsp.headers.get("ETag"),
            last_modified=rsp.headers.get("Last-Modified"),
            observations=parse_parquet(rsp.content, start, end),
        )

    def _post(self, endpoint: str, params: ParquetDownloadParams) -> httpx2.Response:
        return self._api.post(
            f"{self.BASE_URL}/{endpoint}", json=params.dump()
        ).raise_for_status()


def _check_range(start: datetime | None, end: datetime | None) -> None:
    if start is not None and end is not None and to_utc(start) >= to_utc(end):
        raise ValueError(f"start ({start}) must be before end ({end})")


def _params(
    countries: Sequence[str],
    pollutants: Sequence[str],
    dataset: int,
    start: datetime | None,
    end: datetime | None,
) -> ParquetDownloadParams:
    _check_range(start, end)
    fields: dict[str, Any] = {
        "countries": list(countries),
        "pollutants": list(pollutants),
        "dataset": dataset,
        "dateTimeStart": start,
        "dateTimeEnd": end,
    }
    return ParquetDownloadParams(**fields)
