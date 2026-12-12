"""S3-59: the sheet reader — .xlsx and .csv, cell types, Indian numbers, day-first dates, and
header matching."""

import io
from datetime import date, datetime

import pytest
from openpyxl import Workbook

from zm_api import sheets


def xlsx(rows: list[list]) -> bytes:
    book = Workbook()
    ws = book.active
    for r in rows:
        ws.append(r)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def test_xlsx_keeps_types_and_skips_blank_rows() -> None:
    data = xlsx(
        [
            [None],
            ["Site", "Rent", "LOI date", "Open", None],
            ["Indiranagar", 220000, datetime(2025, 3, 5), True],
            [None, None, None, None],
            ["  HSR  ", "2,20,000", "05/03/2025", "no"],
        ]
    )
    sheet = sheets.read("sites.XLSX", data)
    assert sheet.headers == ["Site", "Rent", "LOI date", "Open"]
    assert sheet.rows[0] == {
        "Site": "Indiranagar",
        "Rent": 220000,
        "LOI date": datetime(2025, 3, 5),
        "Open": True,
    }
    assert sheet.rows[1]["Site"] == "HSR"
    assert len(sheet.rows) == 2


def test_csv_with_bom_semicolons_and_repeated_headers() -> None:
    body = "﻿Site;City;City;\nA;Pune;;\n".encode()
    sheet = sheets.read("x.csv", body)
    assert sheet.headers == ["Site", "City", "City (2)"]
    assert sheet.rows == [{"Site": "A", "City": "Pune", "City (2)": None}]


def test_csv_in_windows_1252_and_blank_headers() -> None:
    sheet = sheets.read("x.csv", "Caf\xe9,,Rent\nA,b,1\n".encode("cp1252"))
    assert sheet.headers == ["Café", "Column 2", "Rent"]


@pytest.mark.parametrize(
    ("name", "data", "message"),
    [
        ("x.pdf", b"x", "Upload an .xlsx or .csv"),
        ("x", b"x", "Upload an .xlsx or .csv"),
        ("x.xlsx", b"not a zip", "isn't an .xlsx"),
        ("x.csv", b"\n\n", "empty"),
        ("x.csv", b"a,b\n1,2,3\n", "more cells than the header"),
    ],
)
def test_unreadable_files_say_why(name: str, data: bytes, message: str) -> None:
    with pytest.raises(sheets.SheetError, match=message):
        sheets.read(name, data)


def test_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sheets, "MAX_ROWS", 2)
    with pytest.raises(sheets.SheetError, match="more than 2 rows"):
        sheets.read("x.csv", b"a\n1\n2\n3\n")
    monkeypatch.setattr(sheets, "MAX_BYTES", 3)
    with pytest.raises(sheets.SheetError, match="over"):
        sheets.read("x.csv", b"a\n1\n")


@pytest.mark.parametrize(
    ("cell", "found"),
    [
        (220000, 220000),
        (12.5, 12.5),
        ("2,20,000", 220000),
        ("₹ 2,20,000", 220000),
        ("Rs. 1.5 L", 150000),
        ("2 Cr", 20000000),
        ("1.5 lakh", 150000),
        ("12k", 12000),
        ("(500)", -500),
        ("-3.25", -3.25),
        ("INR 1,000", 1000),
        ("abc", None),
        ("12 apples", None),
        (True, None),
        (None, None),
        (date(2025, 1, 1), None),
    ],
)
def test_numbers(cell: sheets.Cell, found: float | None) -> None:
    assert sheets.number(cell) == found


@pytest.mark.parametrize(
    ("cell", "found"),
    [
        (datetime(2025, 3, 5, 10), date(2025, 3, 5)),
        (date(2025, 3, 5), date(2025, 3, 5)),
        ("2025-03-05", date(2025, 3, 5)),
        ("2025-03-05T00:00:00", date(2025, 3, 5)),
        ("05/03/2025", date(2025, 3, 5)),
        ("5-3-25", date(2025, 3, 5)),
        ("5 Mar 2025", date(2025, 3, 5)),
        ("05-Sept-2025", date(2025, 9, 5)),
        ("31/02/2025", None),
        ("March 2025", None),
        ("5 Foo 2025", None),
        (45000, None),
    ],
)
def test_dates_are_day_first(cell: sheets.Cell, found: date | None) -> None:
    assert sheets.as_date(cell) == found


def test_convert_by_type() -> None:
    assert sheets.convert("currency", "2,20,000") == (220000, None)
    assert sheets.convert("number", "x")[1] == "'x' isn't a number"
    assert sheets.convert("integer", "1.5")[1] == "'1.5' isn't a whole number"
    assert sheets.convert("integer", "3") == (3, None)
    assert sheets.convert("date", "05/03/2025") == ("2025-03-05", None)
    assert sheets.convert("date", "soon")[1] == "'soon' isn't a date"
    assert sheets.convert("yes_no", "Y") == (True, None)
    assert sheets.convert("yes_no", 0) == (False, None)
    assert sheets.convert("yes_no", 7)[1] == "'7' isn't yes or no"
    assert sheets.convert("yes_no", "maybe")[1] == "'maybe' isn't yes or no"
    assert sheets.convert("text", 220000.0) == ("220000", None)
    assert sheets.convert("text", None) == (None, None)


def test_as_text_and_jsonable() -> None:
    assert sheets.as_text(datetime(2025, 3, 5)) == "2025-03-05"
    assert sheets.as_text(datetime(2025, 3, 5, 9, 30)) == "2025-03-05T09:30:00"
    assert sheets.as_text(date(2025, 3, 5)) == "2025-03-05"
    assert sheets.as_text(False) == "No"
    assert sheets.as_text(None) == ""
    assert sheets.jsonable({"a": date(2025, 3, 5), "b": None, "c": 1}) == {
        "a": "2025-03-05",
        "c": 1,
    }


def test_headers_are_matched_to_fields_once_each() -> None:
    fields = {"city": "City", "monthly_rent": "Monthly rent", "area_sqft": "Area (sq ft)"}
    found = sheets.suggest(["Site", "CITY", "Monthly Rent", "Area sq ft", "City (2)"], fields)
    assert found == {"CITY": "city", "Monthly Rent": "monthly_rent", "Area sq ft": "area_sqft"}
    assert sheets.similarity("", "a", "b") == 0.0
    assert sheets.similarity("monthly_rent", "monthly_rent", "x") == 1.0


def test_distinct_values() -> None:
    rows = [{"s": "LOI signed"}, {"s": None}, {"s": "Launched"}, {"s": "LOI signed"}]
    assert sheets.distinct(rows, "s") == ["LOI signed", "Launched"]
    assert sheets.distinct(rows, "s", limit=1) == ["LOI signed"]
