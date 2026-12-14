import io
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from canairy.eea._models import (
    EEA_TZ,
    ParquetDownloadParams,
    parse_file_urls,
    parse_parquet,
)

BERLIN = ZoneInfo("Europe/Berlin")
URL = "https://eeadmz1batchservice02.blob.core.windows.net/airquality-p/DE/"

SCHEMA = pa.schema(
    [
        ("Samplingpoint", pa.string()),
        ("Pollutant", pa.int32()),
        ("Start", pa.timestamp("ns")),
        ("End", pa.timestamp("ns")),
        ("Value", pa.decimal128(38, 18)),
        ("Unit", pa.string()),
        ("AggType", pa.string()),
        ("Validity", pa.int32()),
        ("Verification", pa.int32()),
        ("ResultTime", pa.timestamp("ns")),
        ("DataCapture", pa.decimal128(38, 18)),
        ("FkObservationLog", pa.string()),
    ]
)


def row(start, value="12.5", validity=1, verification=3):
    return {
        "Samplingpoint": "DE/SPO.DE_DEBB021_NO2_dataGroup1",
        "Pollutant": 8,
        "Start": start,
        "End": start + timedelta(hours=1),
        "Value": None if value is None else Decimal(value),
        "Unit": "ug.m-3",
        "AggType": "hour",
        "Validity": validity,
        "Verification": verification,
        "ResultTime": datetime(2026, 12, 14, 12, 47, 31),
        "DataCapture": None,
        "FkObservationLog": "x",
    }


def parquet(rows) -> bytes:
    buf = io.BytesIO()
    pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMA), buf)
    return buf.getvalue()


# Params


def test_params_dump_has_quirks_and_no_email():
    params = ParquetDownloadParams(
        countries=["DE"],
        pollutants=["NO2"],
        dataset=1,
        dateTimeStart=datetime(2026, 12, 14, 1, tzinfo=EEA_TZ),
    )
    dump = params.dump()
    assert dump["cities"] == []
    assert dump["source"] == "API"
    assert dump["aggregationType"] == "hour"
    assert "email" not in dump
    assert dump["dateTimeStart"] == "2026-12-14T00:00:00Z"
    assert "dateTimeEnd" not in dump


# File URLs


def test_parse_file_urls_with_bom_and_crlf():
    text = (
        "﻿ParquetFileUrl\r\n"
        f"{URL}SPO.DE_DEBB021_NO2_dataGroup1.parquet\r\n"
        "\r\n"
        f"{URL}SPO.DE_DEBB029_NO2_dataGroup1.parquet\r\n"
    )
    first, second = parse_file_urls(text)
    assert first.url == f"{URL}SPO.DE_DEBB021_NO2_dataGroup1.parquet"
    assert (first.country, first.station, first.pollutant, first.data_group) == (
        "DE",
        "DEBB021",
        "NO2",
        1,
    )
    assert second.station == "DEBB029"


def test_parse_file_urls_pollutant_argument_replaces_the_file_name_token():
    # PM10 files are named ..._PM1_..., PM2.5 files ..._PM2_...
    text = f"ParquetFileUrl\n{URL}SPO.DE_DEBB029_PM1_dataGroup1.parquet\n"
    (ref,) = parse_file_urls(text, pollutant="PM10")
    assert (ref.pollutant, ref.token) == ("PM10", "PM1")
    (ref,) = parse_file_urls(text)
    assert ref.pollutant == "PM1"


def test_parse_file_urls_header_only_is_empty():
    assert parse_file_urls("﻿ParquetFileUrl\r\n") == []


# Parquet files


def test_placeholder_row_is_marked():
    (obs,) = parse_parquet(
        parquet([row(datetime(2026, 12, 14, 21), "-999", validity=-1)]), None, None
    )
    assert obs.is_placeholder is True
    assert obs.value is None
    assert (obs.validity, obs.verification) == (-1, 3)


def test_null_value_is_not_placeholder():
    (obs,) = parse_parquet(parquet([row(datetime(2026, 12, 14), None)]), None, None)
    assert obs.value is None
    assert obs.is_placeholder is False


def test_decimal_becomes_float_with_cet_datetimes():
    (obs,) = parse_parquet(parquet([row(datetime(2026, 12, 14, 0))]), None, None)
    assert obs.value == 12.5 and isinstance(obs.value, float)
    assert obs.start == datetime(2026, 12, 14, 0, tzinfo=EEA_TZ)
    assert obs.end == datetime(2026, 12, 14, 1, tzinfo=EEA_TZ)
    assert obs.start.utcoffset() == timedelta(hours=1)
    assert obs.result_time == datetime(2026, 12, 14, 12, 47, 31, tzinfo=EEA_TZ)
    assert obs.unit == "ug.m-3"
    assert obs.data_capture is None


def test_eea_tz_is_fixed_cet():
    assert EEA_TZ == timezone(timedelta(hours=1))


def hours(day=14, *, month=12):
    return parquet([row(datetime(2026, month, day, h)) for h in (0, 1, 2)])


def test_range_filter_keeps_whole_intervals_only():
    start = datetime(2026, 12, 14, 1, tzinfo=EEA_TZ)
    end = datetime(2026, 12, 14, 3, tzinfo=EEA_TZ)
    got = parse_parquet(hours(), start, end)
    assert [o.start.hour for o in got] == [1, 2]
    assert [o.start.hour for o in parse_parquet(hours(), start, start)] == []
    half = datetime(2026, 12, 14, 2, 30, tzinfo=EEA_TZ)
    assert [o.start.hour for o in parse_parquet(hours(), start, half)] == [1]


def test_range_filter_naive_start_is_berlin():
    data = parquet([row(datetime(2026, 7, 1, h)) for h in (10, 11, 12)])
    naive = parse_parquet(data, datetime(2026, 7, 1, 12), datetime(2026, 7, 1, 15))
    aware = parse_parquet(
        data,
        datetime(2026, 7, 1, 12, tzinfo=BERLIN),
        datetime(2026, 7, 1, 15, tzinfo=BERLIN),
    )
    assert naive == aware
    # 12:00 CEST is 11:00 CET: the 11:00-12:00 and 12:00-13:00 CET rows qualify.
    assert [o.start.hour for o in naive] == [11, 12]


def test_empty_range_returns_empty_list():
    start = datetime(2027, 1, 1, tzinfo=EEA_TZ)
    assert parse_parquet(hours(), start, start + timedelta(days=1)) == []


def test_only_placeholders_do_not_crash():
    rows = [row(datetime(2026, 12, 14, h), "-999", validity=-1) for h in (22, 23)]
    got = parse_parquet(parquet(rows), None, None)
    assert [o.is_placeholder for o in got] == [True, True]


def test_missing_pyarrow_raises_import_error_naming_the_extra(monkeypatch):
    data = hours()
    monkeypatch.setitem(sys.modules, "pyarrow", None)
    monkeypatch.setitem(sys.modules, "pyarrow.parquet", None)
    with pytest.raises(ImportError, match=r"canairy\[eea\]"):
        parse_parquet(data, None, None)
