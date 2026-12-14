"""Models and parsers for the EEA downloads API and its Parquet files."""

import io
import logging
import re
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator

logger = logging.getLogger(__name__)

# Start, End and ResultTime of the Parquet files are fixed CET all year (checked
# against UBA in a December and a July week, see docs/apis/eea.md).
EEA_UTC_OFFSET_HOURS = 1
EEA_TZ = timezone(timedelta(hours=EEA_UTC_OFFSET_HOURS))
BERLIN = ZoneInfo("Europe/Berlin")

PLACEHOLDER_VALUE = Decimal(-999)
PLACEHOLDER_VALIDITY = -1

_FILE_NAME = re.compile(
    r"^SPO\.(?P<country>[A-Z]{2})_(?P<station>.+)_(?P<token>.+)"
    r"_dataGroup(?P<group>\d+)\.parquet$"
)


def _aware(dt: datetime) -> datetime:
    """Naive datetimes are Europe/Berlin local time, like in the other clients."""
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=BERLIN)


def to_utc(dt: datetime) -> datetime:
    return _aware(dt).astimezone(UTC)


def to_eea(dt: datetime) -> datetime:
    return _aware(dt).astimezone(EEA_TZ)


class ParquetDownloadParams(BaseModel):
    """Body of ``/ParquetFile/urls`` and ``/DownloadSummary``.

    The API answers HTTP 500 unless ``cities`` is an empty list, ``source`` is
    ``"API"`` and ``aggregationType`` is ``"hour"``. The ``email`` field of the
    API is deliberately absent.
    """

    countries: list[str]
    cities: list[str] = []
    pollutants: list[str]
    dataset: int
    source: str = "API"
    aggregationType: str = "hour"
    dateTimeStart: datetime | None = None
    dateTimeEnd: datetime | None = None

    @field_validator("dateTimeStart", "dateTimeEnd")
    @classmethod
    def _utc(cls, value: datetime | None) -> datetime | None:
        return None if value is None else to_utc(value)

    def dump(self) -> dict[str, Any]:
        return self.model_dump(mode="json", exclude_none=True)


class _Model(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class EEACountry(_Model):
    country_code: str = Field(validation_alias="countryCode")
    country_name: str = Field(validation_alias="countryName")


class EEAPollutant(_Model):
    notation: str
    id: str
    pk: int
    code: int | None = None


class EEASummary(_Model):
    number_files: int = Field(validation_alias="numberFiles")
    size: int  # MB


class EEAFileRef(BaseModel):
    """One Parquet file of a station and pollutant.

    ``token`` is the pollutant part of the file name, which is not always the
    notation (PM10 files say ``PM1``, PM2.5 files ``PM2``). ``pollutant`` is the
    requested notation if the caller knows it, else the token.
    """

    url: str
    country: str
    station: str
    pollutant: str
    token: str
    data_group: int


class EEAObservation(BaseModel):
    start: datetime
    end: datetime
    value: float | None
    unit: str | None
    validity: int
    verification: int
    result_time: datetime
    data_capture: float | None
    is_placeholder: bool


class EEAFileResult(BaseModel):
    modified: bool
    etag: str | None
    last_modified: str | None
    observations: list[EEAObservation]


def parse_file_urls(text: str, pollutant: str | None = None) -> list[EEAFileRef]:
    """Parse the CSV answer of ``/ParquetFile/urls`` (BOM, header, blank lines).

    Names that do not look like ``SPO.<country>_<station>_<token>_dataGroup<n>.parquet``
    are skipped with a warning.
    """
    refs = []
    for line in text.splitlines():
        url = line.strip().lstrip("﻿")
        if not url.startswith("http"):
            continue  # header line or blank
        name = url.rsplit("/", 1)[-1]
        match = _FILE_NAME.match(name)
        if match is None:
            # One odd name must not make the other files of the listing unusable.
            logger.warning(f"skipping unexpected EEA file name: {name!r}")
            continue
        refs.append(
            EEAFileRef(
                url=url,
                country=match["country"],
                station=match["station"],
                pollutant=pollutant or match["token"],
                token=match["token"],
                data_group=int(match["group"]),
            )
        )
    return refs


def parse_parquet(
    content: bytes, start: datetime | None, end: datetime | None
) -> list[EEAObservation]:
    """Read observations from a Parquet file, oldest first as stored.

    With ``start``/``end`` only intervals lying completely within
    ``[start, end]`` are returned. Naive datetimes are Europe/Berlin.
    """
    try:
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise ImportError(
            "canairy.eea needs pyarrow to read files: pip install 'canairy[eea]'"
        ) from exc
    first = None if start is None else to_eea(start)
    last = None if end is None else to_eea(end)
    observations = []
    for row in pq.read_table(io.BytesIO(content)).to_pylist():
        begin = row["Start"].replace(tzinfo=EEA_TZ)
        finish = row["End"].replace(tzinfo=EEA_TZ)
        if (first is not None and begin < first) or (
            last is not None and finish > last
        ):
            continue
        raw = row["Value"]
        placeholder = (
            raw == PLACEHOLDER_VALUE and row["Validity"] == PLACEHOLDER_VALIDITY
        )
        capture = row["DataCapture"]
        observations.append(
            EEAObservation(
                start=begin,
                end=finish,
                value=None if placeholder or raw is None else float(raw),
                unit=row["Unit"],
                validity=row["Validity"],
                verification=row["Verification"],
                result_time=row["ResultTime"].replace(tzinfo=EEA_TZ),
                data_capture=None if capture is None else float(capture),
                is_placeholder=placeholder,
            )
        )
    return observations
