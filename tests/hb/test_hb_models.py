from datetime import UTC, datetime
from pathlib import Path

from canairy.hb._models import BERLIN, Station, Value, parse_csv, parse_stations

DATA = Path(__file__).parent / "data"

HEADER = (
    "Station;Bremen-Mitte;Bremen-Mitte\n"
    "Messkomponente;Feinstaub (PM10);Kohlenstoffmonoxid\n"
    "Einheit;µg/m³;mg/m³\n"
    "Messzeit (Angaben in MESZ bzw. MEZ);Stundenwerte;Stundenwerte\n"
    "\n"
)


def test_parse_stations():
    stations = parse_stations((DATA / "lqi.html").read_text(encoding="utf-8"))
    assert len(stations) == 9
    assert Station(code="DEHB001", name="Bremen-Mitte", lat=53.07711, lng=8.81575) in stations


def test_parse_csv_hourly():
    text = (DATA / "DEHB001_1h.csv").read_text(encoding="utf-8")
    values = parse_csv(text, "DEHB001", "1h")
    assert len(values) == 6 * 7
    assert values[0] == Value(
        datetime=datetime(2026, 12, 8, 14, tzinfo=BERLIN),
        station="DEHB001",
        component="Feinstaub (PM10)",
        unit="µg/m³",
        period="1h",
        value=4.0,
    )
    co = values[6]
    assert (co.component, co.unit, co.value) == ("Kohlenstoffmonoxid", "mg/m³", 0.3)


def test_parse_csv_daily():
    text = HEADER.replace("Stundenwerte", "Tageswerte") + "01.01.2024;35;9\n"
    values = parse_csv(text, "DEHB001", "24h")
    assert [v.datetime for v in values] == [datetime(2024, 1, 1, tzinfo=BERLIN)] * 2
    assert [v.value for v in values] == [35.0, 9.0]


def test_empty_cell_is_none():
    values = parse_csv(HEADER + "09.12.2026 06:00;6;\n", "DEHB001", "1h")
    assert [v.value for v in values] == [6.0, None]


def test_autumn_collapsed_hour():
    rows = "25.10.2026 01:00;11;0.3\n25.10.2026 02:00;;\n25.10.2026 03:00;9;0.2\n"
    values = parse_csv(HEADER + rows, "DEHB001", "1h")
    assert len(values) == 6
    assert [v.value for v in values[2:4]] == [None, None]
    utc = [v.datetime.astimezone(UTC) for v in values[::2]]
    assert utc == sorted(set(utc))


def test_spring_skipped_hour():
    rows = "29.03.2026 01:00;13;0.3\n29.03.2026 03:00;9;0.2\n"
    values = parse_csv(HEADER + rows, "DEHB001", "1h")
    assert [v.datetime.isoformat() for v in values[::2]] == [
        "2026-03-29T01:00:00+01:00",
        "2026-03-29T03:00:00+02:00",
    ]


def test_header_only_returns_empty():
    assert parse_csv(HEADER, "DEHB001", "1h") == []
