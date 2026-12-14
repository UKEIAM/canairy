"""Builders for EEA Parquet test data (same columns and types as the real files)."""

import io
from datetime import datetime, timedelta
from decimal import Decimal

import pyarrow as pa
import pyarrow.parquet as pq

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
