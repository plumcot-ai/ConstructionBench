"""Any estimator sheet (xlsx or csv) as rows of item, description, unit, quantity.

The header row is found in the first 30 rows by its words (item / no / bid item / #; description / name / subject;
unit / uom; qty / quantity / total / measurement / amount; sheet / page), on any sheet. A money column ("$", price,
cost, currency format) is never the quantity. With several sheets, the one with a header and the most numeric
quantity rows is read (a sheet named "By trade", our app's per-item sheet, first; sheets named Example /
Instructions / Legend are skipped). Blank, subtotal and total rows are
skipped. Our takeoff app's "By trade" export (Item "18 REMOVE CONCRETE", Unit, Quantity) is one such sheet.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path

from .units import number_and_unit, unit

HEADER_SCAN = 30
# Our takeoff app's export: "By trade" holds one line per item; "Lines" holds the per-sheet pieces of the same
# quantities (more rows, and summing them with "By trade" would double count). A preferred sheet wins.
PREFERRED_SHEETS = re.compile(r"^\s*by trade\s*$", re.I)
SKIP_SHEETS = re.compile(r"^\s*(example|examples|instructions?|legend|read ?me|notes)\s*$", re.I)
TOTAL_ROW = re.compile(r"\b(sub\s*-?\s*total|grand\s+total|total)\b", re.I)

# role -> header words, best first (the first column found for the best word wins)
ROLES: dict[str, list[str]] = {
    "item_no": ["item no", "item number", "bid item no", "bid item #", "bid item", "item #", "item", "no", "#", "line"],
    "description": ["description", "item description", "desc", "work item", "name", "subject", "label"],
    "unit": ["measure in", "measure unit", "unit", "units", "uom", "u/m", "unit of measure"],
    "bid_unit": ["bid unit"],
    "qty": ["quantity", "qty", "takeoff qty", "takeoff quantity", "measured", "measurement", "total", "amount"],
    "sheet": ["sheet", "sheets", "page", "pages", "dwg", "drawing", "sheet no"],
    "notes": ["notes", "note", "comments", "remarks"],
}
MONEY = re.compile(r"\$|price|cost|extension|dollar|value|bid amount|total amount|amount \(\$\)", re.I)


def _norm_header(v: object) -> str:
    s = str(v or "").strip().lower()
    s = s.replace("(s)", "").replace(":", "")
    s = re.sub(r"\(.*?\)", " ", s)
    return " ".join(s.replace(".", " ").replace("_", " ").split()).strip()


def role_of(header: object) -> tuple[str, int] | None:
    """(role, rank) of a header cell; lower rank is a better word. None when it names no role or names money."""
    raw = str(header or "")
    if not raw.strip():
        return None
    h = _norm_header(raw)
    best = None
    for role, words in ROLES.items():
        for rank, w in enumerate(words):
            wn = _norm_header(w)
            hit = h == wn or (role == "unit" and rank < 2 and h.startswith(wn))
            if hit and (best is None or rank < best[1]):
                best = (role, rank)
    if best and best[0] == "qty" and MONEY.search(raw):
        return None
    if best and best[0] == "unit" and re.search(r"price|cost|\$", raw, re.I):
        return None
    return best


@dataclass
class Header:
    row: int  # 0-based index in the sheet's rows
    cols: dict[str, int]  # role -> column index


def find_header(rows: list[tuple], money_cols: set[int] | None = None) -> Header | None:
    """The best header row among the first HEADER_SCAN rows: it names a quantity and an item or a description."""
    best: tuple[int, Header] | None = None
    for r, row in enumerate(rows[:HEADER_SCAN]):
        found: dict[str, tuple[int, int]] = {}  # role -> (rank, col)
        for c, v in enumerate(row):
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                continue
            ro = role_of(v)
            if ro and (ro[0] not in found or ro[1] < found[ro[0]][0]):
                found[ro[0]] = (ro[1], c)
        if "qty" not in found or not ({"item_no", "description"} & set(found)):
            continue
        cols = {k: c for k, (_, c) in found.items()}
        score = len(cols)
        if best is None or score > best[0]:
            best = (score, Header(r, cols))
    return best[1] if best else None


@dataclass
class Row:
    source: str  # "file · sheet · row 7"
    text: str  # what the mapping CSV keys on: "18 REMOVE CONCRETE" / "41 Minor concrete (sidewalk)"
    item_no: str | None
    description: str
    unit: str | None
    qty: float | None
    sheet: str = ""
    notes: str = ""
    bid_unit: str | None = None


def _cell(row: tuple, c: int | None) -> object:
    return row[c] if c is not None and c < len(row) else None


def _s(v: object) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def rows_from_table(
    rows: list[tuple], label: str, money_cols: set[int] | None = None
) -> tuple[Header | None, list[Row]]:
    """The data rows below the header. A row needs an item or a description and a numeric quantity; total rows and
    rows with the quantity in a money column are skipped."""
    h = find_header(rows, money_cols)
    if h is None:
        return None, []
    c = h.cols
    out = []
    for r in range(h.row + 1, len(rows)):
        row = rows[r]
        no, desc = _s(_cell(row, c.get("item_no"))), _s(_cell(row, c.get("description")))
        if not no and not desc:
            continue
        if TOTAL_ROW.search(f"{no} {desc}") and not re.match(r"^\s*[0-9]+[A-Z]?\s*$", no):
            continue
        raw_q = _cell(row, c["qty"])
        q, u_in = number_and_unit(raw_q)
        if q is None:
            continue
        u = unit(_cell(row, c.get("unit"))) or u_in
        text = " ".join(x for x in (no, desc) if x)
        item_no = (
            no if no and "description" in c and re.match(r"^\s*(item\s*)?#?\s*[0-9]+[A-Z]?\s*\.?$", no, re.I) else None
        )
        description = desc if "description" in c else ""
        out.append(
            Row(
                source=f"{label} · row {r + 1}",
                text=text,
                item_no=item_no,
                description=description,
                unit=u,
                qty=q,
                sheet=_s(_cell(row, c.get("sheet"))),
                notes=_s(_cell(row, c.get("notes"))),
                bid_unit=unit(_cell(row, c.get("bid_unit"))),
            )
        )
    return h, out


def _xlsx_tables(path: Path) -> list[tuple[str, list[tuple], set[int]]]:
    import openpyxl

    wb = openpyxl.load_workbook(path, data_only=True)
    out = []
    for ws in wb.worksheets:
        rows = [tuple(r) for r in ws.iter_rows(values_only=True)]
        money: set[int] = set()
        for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 60)):
            for cell in row:
                if isinstance(cell.value, (int, float)) and "$" in str(cell.number_format or ""):
                    money.add(cell.column - 1)
        out.append((ws.title, rows, money))
    return out


def _csv_table(path: Path) -> list[tuple]:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    return [tuple(r) for r in csv.reader(text.splitlines(), dialect)]


@dataclass
class SheetRead:
    path: Path
    sheet: str | None  # the worksheet read (None for csv)
    header_row: int | None  # 1-based
    columns: dict[str, int]
    rows: list[Row]
    considered: list[tuple[str, int]]  # (sheet, numeric rows) for every sheet with a header


def read_sheet(path: str | Path, sheet: str | None = None) -> SheetRead:
    """The estimator rows of an xlsx or csv file (see the module doc for how the sheet and header are chosen)."""
    path = Path(path)
    if path.suffix.lower() in (".csv", ".tsv", ".txt"):
        h, rows = rows_from_table(_csv_table(path), path.name)
        return SheetRead(path, None, h.row + 1 if h else None, h.cols if h else {}, rows, [(path.name, len(rows))])
    best: SheetRead | None = None
    considered = []
    for title, table, money in _xlsx_tables(path):
        if sheet is not None and title != sheet:
            continue
        if sheet is None and SKIP_SHEETS.match(title):
            continue
        h, rows = rows_from_table(table, f"{path.name} · {title}", money)
        if h is None:
            continue
        if h.cols["qty"] in money:
            continue
        considered.append((title, len(rows)))
        rank = (bool(PREFERRED_SHEETS.match(title)), len(rows))
        if best is None or rank > (bool(PREFERRED_SHEETS.match(best.sheet or "")), len(best.rows)):
            best = SheetRead(path, title, h.row + 1, h.cols, rows, considered)
    if best is None:
        return SheetRead(path, sheet, None, {}, [], considered)
    best.considered = considered
    return best
