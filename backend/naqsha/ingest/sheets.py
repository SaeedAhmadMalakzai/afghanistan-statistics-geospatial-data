"""Readers for GSIA-style statistical tables in Excel.

GSIA tables have 1-3 header rows with merged cells (group label written once,
then blank cells), a 'Total' row, then one row per province. The reader
forward-fills group labels across merged cells and returns, per data row, a
mapping from header path (tuple of labels) to the cell value.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import openpyxl

YEAR_RE = re.compile(r"^(\d{4})\s*-\s*(\d{2,4})$")


@dataclass(frozen=True)
class Table:
    title: str
    columns: dict[int, tuple[str, ...]]
    rows: list[tuple[str, dict[int, Any]]]   # (row label, {col: value})


def _clean(v: Any) -> str:
    if v is None:
        return ""
    return " ".join(str(v).replace("\n", " ").split())


def load_rows(path: Path, sheet: str, max_col: int | None = None) -> list[tuple]:
    """Every row of a sheet. `max_col` stops at that column: some files pad each row to thousands of empty cells."""
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        return [tuple(r) for r in wb[sheet].iter_rows(values_only=True, max_col=max_col)]
    finally:
        wb.close()


def sheet_names(path: Path) -> list[str]:
    wb = openpyxl.load_workbook(path, read_only=True)
    try:
        return list(wb.sheetnames)
    finally:
        wb.close()


def read_table(rows: list[tuple], header_rows: list[int], label_col: int, first_data_row: int,
               stop_after_blank: int = 3, max_rows: int | None = None) -> Table:
    """Build a Table from explicit header rows (0-based indexes into rows)."""
    title = next((_clean(c) for r in rows[:max(header_rows) + 1] for c in r
                  if _clean(c).lower().startswith("table")), "")
    width = max(len(r) for r in rows)
    columns: dict[int, list[str]] = {i: [] for i in range(width)}
    for hr in header_rows:
        last = ""
        row = rows[hr] + (None,) * (width - len(rows[hr]))
        for i in range(width):
            if i == label_col:
                continue
            v = _clean(row[i])
            if v:
                last = v
            elif hr != header_rows[-1]:
                v = last  # merged group label spans the following blank cells
            if v:
                columns[i].append(v)
    cols = {i: tuple(p) for i, p in columns.items() if p and i != label_col}
    out: list[tuple[str, dict[int, Any]]] = []
    blanks = 0
    for r in rows[first_data_row:]:
        label = _clean(r[label_col]) if label_col < len(r) else ""
        if not label:
            blanks += 1
            if blanks >= stop_after_blank:
                break
            continue
        blanks = 0
        out.append((label, {i: r[i] for i in cols if i < len(r)}))
        if max_rows and len(out) >= max_rows:
            break
    return Table(title=title, columns=cols, rows=out)


def year_of(path: tuple[str, ...]) -> str | None:
    for p in path:
        m = YEAR_RE.match(p.replace("‌", "").strip())
        if m:
            y = int(m.group(1))
            return f"{y}-{str(y + 1)[2:]}"
    return None
