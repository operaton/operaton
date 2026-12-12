"""The sheet reader (S3-59): one `.xlsx` or `.csv` file as headers and rows, for every
import (sites, people, data lists). A Google Sheet is File → Download → .xlsx.
`.xlsx` is read with openpyxl in read-only mode (its first sheet, values not formulas);
`.csv` with the stdlib, UTF-8 (with or without a BOM) or Windows-1252, comma, semicolon
or tab separated.

Cells stay as the sheet holds them (text, numbers, dates, booleans); the importer converts each to
its field's type with `convert`, which reads Indian number formats ("2,20,000", "₹ 1.5 L") and
day-first dates ("05/03/2025" is 5 March), as the sheets this replaces are written.
"""

import csv
import io
import re
import zipfile
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time
from difflib import SequenceMatcher
from typing import Any

MAX_ROWS = 5000
"""Rows a sheet may have (after its header row)."""
MAX_BYTES = 20 * 1024 * 1024
"""A sheet file's size limit."""

Cell = str | int | float | bool | date | datetime | None


class SheetError(ValueError):
    """The file can't be read as a sheet; the message says why, for the person."""


@dataclass(frozen=True)
class Sheet:
    headers: list[str]
    rows: list[dict[str, Cell]]
    """Each row by header; a blank cell is None. Rows with every cell blank are left out."""


def _headers(raw: list[Cell]) -> list[str]:
    """Blank headers become "Column N"; a repeat gets " (2)", " (3)"."""
    out: list[str] = []
    for i, h in enumerate(raw, start=1):
        name = str(h).strip() if h not in (None, "") else f"Column {i}"
        base, n = name, 2
        while name in out:
            name = f"{base} ({n})"
            n += 1
        out.append(name)
    return out


def _clean(v: Any) -> Cell:
    if isinstance(v, str):
        v = v.strip()
        return v or None
    if isinstance(v, time):  # a time-only cell: as text
        return v.isoformat()
    return v


def _table(lines: Iterator[list[Any]]) -> Sheet:
    headers: list[str] | None = None
    rows: list[dict[str, Cell]] = []
    for line in lines:
        cells = [_clean(v) for v in line]
        if all(v is None for v in cells):
            continue
        if headers is None:
            while cells and cells[-1] is None:
                cells.pop()
            headers = _headers(cells)
            continue
        if len(rows) == MAX_ROWS:
            raise SheetError(f"The sheet has more than {MAX_ROWS} rows: split it")
        if any(v is not None for v in cells[len(headers) :]):
            raise SheetError(f"Row {len(rows) + 2} has more cells than the header row")
        rows.append({h: cells[i] if i < len(cells) else None for i, h in enumerate(headers)})
    if headers is None:
        raise SheetError("The sheet is empty")
    return Sheet(headers, rows)


def _text(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _csv(data: bytes) -> Sheet:
    body = _text(data)
    first = body.split("\n", 1)[0]
    delimiter = max((",", ";", "\t"), key=first.count)
    return _table(iter(csv.reader(io.StringIO(body), delimiter=delimiter)))


def _xlsx(data: bytes) -> Sheet:
    from openpyxl import load_workbook  # only an import that has an .xlsx loads it

    try:
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except (zipfile.BadZipFile, KeyError, OSError, ValueError) as e:
        raise SheetError("This isn't an .xlsx file Excel or Google Sheets saved") from e
    try:
        ws = book.worksheets[0]
        return _table(list(r) for r in ws.iter_rows(values_only=True))
    finally:
        book.close()


def read(name: str, data: bytes) -> Sheet:
    """A sheet from a file's name and bytes; SheetError for anything else."""
    if len(data) > MAX_BYTES:
        raise SheetError(f"The file is over {MAX_BYTES // (1024 * 1024)} MB")
    kind = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if kind == "csv":
        return _csv(data)
    if kind == "xlsx":
        return _xlsx(data)
    raise SheetError("Upload an .xlsx or .csv file (a Google Sheet: File → Download → .xlsx)")


# --- cells to field values -----------------------------------------------------------------------

_SCALE = {"l": 100_000, "lakh": 100_000, "lakhs": 100_000, "lac": 100_000, "lacs": 100_000}
_SCALE |= {"cr": 10_000_000, "crore": 10_000_000, "crores": 10_000_000, "k": 1_000}
_NUMBER = re.compile(r"^(-?\d+(?:\.\d+)?)\s*([a-z]*)$")


def number(v: Cell) -> int | float | None:
    """A number from a cell: 220000, "2,20,000", "₹ 2,20,000", "Rs. 1.5 L", "2 Cr", "(500)"; None
    when it isn't one."""
    if isinstance(v, bool) or v is None or isinstance(v, date):
        return None
    if isinstance(v, int | float):
        return v
    s = v.strip().lower()
    negative = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    for sign in ("₹", "rs.", "rs", "inr"):
        s = s.removeprefix(sign).strip()
    s = s.replace(",", "").replace(" ", "")
    m = _NUMBER.match(s)
    if m is None or (m.group(2) and m.group(2) not in _SCALE):
        return None
    found = float(m.group(1)) * _SCALE.get(m.group(2), 1)
    found = -found if negative else found
    return int(found) if found.is_integer() else found


_MONTHS = {
    m: i
    for i, names in enumerate(
        [
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ],
        start=1,
    )
    for m in names
}


def _year(y: int) -> int:
    return y + 2000 if y < 100 else y


def as_date(v: Cell) -> date | None:
    """A date from a cell: a date cell, "2025-03-05", day first "05/03/2025", "5-3-25",
    "5 Mar 2025", "05-Mar-2025"; None when it isn't one."""
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if not isinstance(v, str):
        return None
    s = v.strip()
    try:
        return datetime.fromisoformat(s).date()
    except ValueError:
        pass
    parts = [p for p in re.split(r"[\s/.,-]+", s.lower()) if p]
    if len(parts) != 3:
        return None
    d, m, y = parts
    month = _MONTHS.get(m) if not m.isdigit() else int(m)
    try:
        return date(_year(int(y)), month or 0, int(d))
    except ValueError:
        return None


_YES = {"yes", "y", "true", "1", "done", "✓"}
_NO = {"no", "n", "false", "0", "not done"}


def as_bool(v: Cell) -> bool | None:
    if isinstance(v, bool):
        return v
    if isinstance(v, int | float):
        return bool(v) if v in (0, 1) else None
    s = str(v or "").strip().lower()
    return True if s in _YES else False if s in _NO else None


def as_text(v: Cell) -> str:
    """A cell as the person sees it: a date as YYYY-MM-DD, 220000.0 as 220000."""
    if isinstance(v, datetime) and v.time() == time():
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, bool):
        return "Yes" if v else "No"
    return "" if v is None else str(v)


def convert(kind: str, v: Cell) -> tuple[Any, str | None]:
    """A cell as a value of a field or column of type `kind`, or the problem with it. A blank cell
    is (None, None): the importer decides whether a blank is allowed."""
    if v is None:
        return None, None
    if kind in {"number", "currency", "integer"}:
        found = number(v)
        if found is None:
            return None, f"{as_text(v)!r} isn't a number"
        if kind == "integer" and not float(found).is_integer():
            return None, f"{as_text(v)!r} isn't a whole number"
        return found, None
    if kind == "date":
        d = as_date(v)
        return (d.isoformat(), None) if d else (None, f"{as_text(v)!r} isn't a date")
    if kind in {"yes_no", "boolean"}:
        b = as_bool(v)
        return (b, None) if b is not None else (None, f"{as_text(v)!r} isn't yes or no")
    return as_text(v), None


def jsonable(row: Mapping[str, Cell]) -> dict[str, Any]:
    """A row as JSON can keep it: a date as its ISO text."""
    return {k: v.isoformat() if isinstance(v, date) else v for k, v in row.items() if v is not None}


# --- headers to fields ---------------------------------------------------------------------------


def _norm(s: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", s.lower().replace("_", " ")))


def similarity(header: str, key: str, label: str) -> float:
    """How alike a header is to a field (its key or label), 0..1."""
    h = _norm(header)
    if not h:
        return 0.0
    names = {_norm(key), _norm(label)}
    if h in names or h.replace(" ", "") in {n.replace(" ", "") for n in names}:
        return 1.0
    return max(SequenceMatcher(None, h, n).ratio() for n in names)


def suggest(
    headers: Iterable[str], fields: Mapping[str, str], threshold: float = 0.75
) -> dict[str, str]:
    """header → field key for the headers alike enough to a field (`fields`: key → label), best
    pairs first, each field at most once."""
    pairs = sorted(
        (
            (similarity(h, k, label), i, h, k)
            for i, h in enumerate(headers)
            for k, label in fields.items()
        ),
        key=lambda p: (-p[0], p[1]),
    )
    out: dict[str, str] = {}
    for score, _, h, k in pairs:
        if score < threshold:
            break
        if h not in out and k not in out.values():
            out[h] = k
    return out


def distinct(rows: Iterable[Mapping[str, Cell]], header: str, limit: int = 50) -> list[str]:
    """The column's distinct non-blank values as text, in first-seen order, at most `limit`."""
    seen: dict[str, None] = {}
    for r in rows:
        v = r.get(header)
        if v is not None:
            seen.setdefault(as_text(v), None)
            if len(seen) >= limit:
                break
    return list(seen)
