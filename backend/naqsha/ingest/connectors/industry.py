"""GSIA Industry Statistical Yearbook: three national tables by year.

Read: mining (quantity and value by mineral, table 9-5) and private industry by ISIC division (production value,
table 9-6; number of companies that reported, table 9-7). Every figure is for the whole country and is stored for
Afghanistan only. Nothing is spread over provinces.

Not read: the product tables (9-1 to 9-4). Their rows carry units of their own and the public ones name single
enterprises; they need a table view, not an indicator.

The columns are found from the table's own header (year labels, "Unit", "Indicator"), so a later edition with
other years loads without a change here. A row the loader does not know is reported as a finding and not stored.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ...stats.indicators import INDICATORS
from ..framework import Ctx, Fetched, connector, download, ensure_indicators, parse_number, raw_path, solar_year_period
from ..sheets import load_rows

FILE = "Industry-Yearbook-Data_-2025-26.xlsx"
COMMON = dict(estimate_type="administrative", confidence="medium", verification_status="verified",
              boundary_basis="National")
YEAR = re.compile(r"^\d{4}-\d{2}$")
STOP = re.compile(r"^(source|note|\d?\s*international standard)", re.I)
MISMATCH_TOLERANCE = 0.01
HEADER_ROWS = 4

MINING_SHEET = " Quantity and Value of Mining"
VALUE_UNIT = "milion afn"                     # as the table spells it
# Row label of the mining table -> (breakdown key, the unit its quantity row must carry; None: value only).
MINING_ROWS = {
    "Coal": ("coal", "thousand tons"),
    "Coal(*)": ("coal_north_companies", "thousand tons"),
    "Natural Gas": ("natural_gas", "million m3"),
    "Crude Oil": ("crude_oil", "thousand tons"),
    "Salt": ("salt", "ton"),
    "Plaster Stone": ("plaster_stone", "ton"),
    "Limestone": ("limestone", "ton"),
    "Marble Stone": ("marble", "ton"),
    "Rukhm Stone": ("rukham_stone", "ton"),
    "Building Stone": ("building_stone", "thousand m3"),
    "Sand and Grit": ("sand_grit", "thousand m3"),
    "Lapis lazuli": ("lapis_lazuli", "ton"),
    "Emerald": ("emerald", "qarat"),
    "Talc": ("talc", "ton"),
    "Lead and zinc": ("lead_zinc", "ton"),
    "Nephrid": ("nephrite", "ton"),
    "Fluoride": ("fluorite", "ton"),
    "Serpentine": ("serpentine", "ton"),
    "Chromite": ("chromite", "ton"),
    "Other Minerals": ("other_minerals", None),
}
# The table lists coal twice. Its source line marks the second row as the figures of the coal companies of the
# north. The table's own total adds both rows, and so does the coal indicator here, saying so.
COAL_ROWS = ("coal", "coal_north_companies")
COAL_NOTE = ("Sum of the table's two coal rows. The row marked * holds the figures of the coal companies of the "
             "north, as the table's source line says.")
COAL_ONE_ROW_NOTE = "The table has a figure in only one of its two coal rows for this year."

VALUE_SHEET = "Value of Private Industries"
NUMBER_SHEET = " Number of  private  industries"
# ISIC division -> breakdown key, in the words of the table.
ISIC = {
    "10": "food", "11": "non_alcoholic_beverages", "12": "tobacco_products", "13": "textiles", "14": "wearing_apparel",
    "15": "leather_products", "16": "carpentry", "17": "paper_products", "18": "printing",
    "19": "coal_and_refined_petroleum_products", "20": "chemical_products", "21": "medicines", "22": "plastics_products",
    "23": "other_non_metallic_mineral_products", "24": "basic_metals", "25": "metal_products",
    "27": "electrical_equipment", "31": "furniture", "32": "other_manufacturing", "33": "repair_and_installation_of_machinery",
    "35": "electricity_gas_steam_supply",
}
# The yearbook dates the rise twice: its value table (9-4) to 1403, which is 2024-25, its quantity table (9-3) to
# 2025-26. The figures rose most in 2024-25 (production value 16,855 to 29,304 million AFN, companies 560 to 667).
REPORTING_NOTE = ("Only the industrial and manufacturing companies that gave their figures to GSIA are in this table, "
                  "so a change between years is partly a change in who reported. The yearbook says production value "
                  "rose because of better reporting and more companies giving data. Its value table (9-4) puts that "
                  "rise in 1403 (2024-25), its quantity table (9-3) in 2025-26.")
# Mineral names for the note on a year's total that lacks some of them.
MINERAL_NAMES = {"coal_north_companies": "coal from the northern coal companies", "sand_grit": "sand and grit",
                 "lead_zinc": "lead and zinc", "other_minerals": "other minerals"}


@dataclass(frozen=True)
class Header:
    years: tuple[tuple[int, str], ...]      # (column, period label)
    label: int
    unit: int | None
    code: int | None
    first_row: int


def _text(v: object) -> str:
    return " ".join(str(v).split()) if isinstance(v, str) else ""


def _code(v: object) -> str:
    if isinstance(v, (int, float)):
        return str(int(v))
    return _text(v)


def _cell(row: tuple, col: int | None) -> object:
    return row[col] if col is not None and col < len(row) else None


def _header(rows: list[tuple]) -> Header | None:
    """Where the years, the labels, the unit and the ISIC code stand in this table."""
    years: tuple[tuple[int, str], ...] = ()
    label = unit = code = None
    last = 0
    for i, r in enumerate(rows[:HEADER_ROWS]):
        found = tuple((c, _text(v)) for c, v in enumerate(r) if YEAR.match(_text(v)))
        if found and not years:
            years, last = found, i
        for c, v in enumerate(r):
            t = _text(v).lower()
            if t in ("indicator", "indicators"):
                label, last = c, max(last, i)
            elif t == "unit":
                unit = c
            elif t.startswith("isic"):
                code, last = c, max(last, i)
    if not years or label is None:
        return None
    return Header(years, label, unit, code, last + 1)


def _values(row: tuple, head: Header) -> dict[str, float]:
    """The figures of one row by year. A dash or an empty cell is no figure, not a zero."""
    return {year: v for col, year in head.years if (v := parse_number(_cell(row, col))) is not None}


def _fetch(ctx: Ctx) -> list[Fetched]:
    return [download(ctx.dataset["url"], raw_path("gsia", FILE), refresh=bool(ctx.dataset.get("refresh")))]


def _no_header(ctx: Ctx, sheet: str) -> None:
    ctx.finding("anomaly", "error", f"Sheet {sheet.strip()!r}: the header with the years was not found",
                check="header", sheet=sheet.strip())


def _store(ctx: Ctx, indicator: str, year: str, value: float, disagg: str = "total", notes: str | None = None) -> None:
    pl, ps, pe = solar_year_period(year)
    ctx.obs(indicator, "AF", value, period_label=pl, period_start=ps, period_end=pe, disagg=disagg, notes=notes, **COMMON)


def _check_total(ctx: Ctx, indicator: str, sheet: str, totals: dict[str, float], sums: dict[str, float]) -> None:
    for year, total in totals.items():
        if not total or year not in sums:
            continue
        if abs(sums[year] - total) / abs(total) > MISMATCH_TOLERANCE:
            ctx.finding("anomaly", "warning",
                        f"{indicator} ({year}): the rows sum to {sums[year]:,.1f}, the table's total says {total:,.1f}",
                        check="total_mismatch", indicator_id=indicator, entity_id="AF", sheet=sheet.strip(),
                        row_sum=sums[year], table_total=total, period=year)


def _coverage_note(year: str, valued: dict[str, set[str]]) -> str | None:
    """The note on a year's mining total when the table gives that year no value for minerals it values in another.

    The table's total adds only the minerals with a figure, so such a total covers fewer minerals than the others."""
    others = set().union(*(keys for y, keys in valued.items() if y != year))
    lacking = [key for key, _ in MINING_ROWS.values() if key in others - valued.get(year, set())]
    if not lacking:
        return None
    names = [MINERAL_NAMES.get(key, key.replace("_", " ")) for key in lacking]
    listed = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
    return (f"The table has no {year} value for {listed}, though it has one for another year. This total adds only "
            "the minerals with a figure, so it is not comparable with the totals of other years.")


def load_mining(ctx: Ctx, rows: list[tuple]) -> None:
    head = _header(rows)
    if not head or head.unit is None:
        return _no_header(ctx, MINING_SHEET)
    totals: dict[str, float] = {}
    sums: dict[str, float] = {}
    coal: dict[str, dict[str, float]] = {}          # year -> coal row -> thousand tonnes
    valued: dict[str, set[str]] = {}                # year -> minerals with a value that year
    seen: set[str] = set()
    current: tuple[str, str | None] | None = None   # the mineral of the value row just read
    for r in rows[head.first_row:]:
        label, unit = _text(_cell(r, head.label)), _text(_cell(r, head.unit)).lower()
        if STOP.match(label) or STOP.match(_text(_cell(r, 0))):
            break
        if label.lower() == "total":
            totals = _values(r, head)
            current = None
            continue
        if label:
            current = MINING_ROWS.get(label)
            if current is None:
                ctx.finding("anomaly", "warning", f"Mining table: unknown row {label!r}, not stored",
                            check="unknown_row", sheet=MINING_SHEET.strip(), label=label)
                continue
            if current[0] in seen:
                current = None
                continue
            seen.add(current[0])
            if unit != VALUE_UNIT:
                ctx.finding("anomaly", "warning", f"Mining table: the value of {label!r} is in {unit!r}, not stored",
                            check="unit", sheet=MINING_SHEET.strip(), label=label, unit=unit)
                continue
            for year, v in _values(r, head).items():
                _store(ctx, "mining.value", year, v, disagg=current[0])
                sums[year] = sums.get(year, 0.0) + v
                valued.setdefault(year, set()).add(current[0])
            ctx.stat("mining_value_rows")
            continue
        if current is None or not unit:
            continue
        key, wanted = current                       # the quantity row under a value row
        current = None
        if wanted is None or unit != wanted:
            ctx.finding("anomaly", "warning",
                        f"Mining table: the quantity of {key.replace('_', ' ')} is in {unit!r}, expected {wanted!r}; not stored",
                        check="unit", sheet=MINING_SHEET.strip(), mineral=key, unit=unit, expected=wanted)
            continue
        for year, v in _values(r, head).items():
            if key in COAL_ROWS:
                coal.setdefault(year, {})[key] = v
            else:
                _store(ctx, f"mining.{key}", year, v)
        ctx.stat("mining_quantity_rows")
    for year, parts in coal.items():
        for key, v in parts.items():
            _store(ctx, "mining.coal", year, v, disagg=key)
        _store(ctx, "mining.coal", year, sum(parts.values()),
               notes=COAL_NOTE if len(parts) == len(COAL_ROWS) else COAL_ONE_ROW_NOTE)
    for year, total in totals.items():
        _store(ctx, "mining.value", year, total, notes=_coverage_note(year, valued))
    _check_total(ctx, "mining.value", MINING_SHEET, totals, sums)
    missing = sorted(key for key, _ in MINING_ROWS.values() if key not in seen)
    if missing or not totals:
        ctx.finding("anomaly", "warning",
                    f"Mining table: no row for {', '.join(missing) or 'the total'}",
                    check="series_rows", sheet=MINING_SHEET.strip(), missing=missing, total=bool(totals))


def load_by_division(ctx: Ctx, rows: list[tuple], sheet: str, indicator: str) -> None:
    head = _header(rows)
    if not head or head.code is None:
        return _no_header(ctx, sheet)
    totals: dict[str, float] = {}
    sums: dict[str, float] = {}
    seen: set[str] = set()
    for r in rows[head.first_row:]:
        label, code = _text(_cell(r, head.label)), _code(_cell(r, head.code))
        if STOP.match(label) or STOP.match(code):
            break
        values = _values(r, head)
        if label.lower().startswith("total") and not code:
            totals = values
            continue
        if not code or not label:
            continue
        key = ISIC.get(code)
        if key is None or key in seen:
            ctx.finding("anomaly", "warning", f"Sheet {sheet.strip()!r}: unknown or repeated ISIC division {code} ({label}), not stored",
                        check="unknown_row", sheet=sheet.strip(), code=code, label=label)
            continue
        seen.add(key)
        for year, v in values.items():
            _store(ctx, indicator, year, v, disagg=key, notes=REPORTING_NOTE)
            sums[year] = sums.get(year, 0.0) + v
        ctx.stat(f"rows:{sheet.strip()}")
    for year, total in totals.items():
        _store(ctx, indicator, year, total, notes=REPORTING_NOTE)
    _check_total(ctx, indicator, sheet, totals, sums)
    missing = sorted(set(ISIC.values()) - seen)
    if missing or not totals:
        ctx.finding("anomaly", "warning", f"Sheet {sheet.strip()!r}: no row for {', '.join(missing) or 'the total'}",
                    check="series_rows", sheet=sheet.strip(), missing=missing, total=bool(totals))


@connector("gsia_industry", _fetch)
def load_industry(ctx: Ctx) -> None:
    ensure_indicators(ctx.conn, INDICATORS)
    path = ctx.file(".xlsx")
    load_mining(ctx, load_rows(path, MINING_SHEET))
    load_by_division(ctx, load_rows(path, VALUE_SHEET), VALUE_SHEET, "industry.private_value")
    load_by_division(ctx, load_rows(path, NUMBER_SHEET), NUMBER_SHEET, "industry.private_companies")
