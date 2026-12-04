"""GSIA trade and transit tables for one solar year.

Five files, one dataset each: exports, imports, duty-free imports and re-exports (value in US dollars and
quantity, by commodity, by country, and by both), and transit (tonnes by commodity, by the customs posts of
entry and exit, and by the countries of origin and destination).

Every figure is national. The source has no trade by province, and nothing here is spread over provinces.
One row of a table is stored once, as the table gives it, in stat.trade_flow. A table's grand total is stored
as a national indicator value. Tables are never added to one another: the files do not say whether the imports
table includes the duty-free imports, so the two stay apart.

Columns are found from each table's own header. The row numbers in the files repeat and skip, so they are not
relied on: what a row is follows from which of its cells are filled. Rows that do not add up to the figure
above them, and tables that disagree with one another, are reported as findings.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, fields
from decimal import Decimal, InvalidOperation

from ...stats.indicators import INDICATORS
from ..framework import Ctx, Fetched, check_shrink, connector, download, ensure_indicators, raw_path, solar_year_period
from ..sheets import load_rows

COMMON = dict(estimate_type="administrative", confidence="medium", verification_status="verified",
              boundary_basis="National")
MISMATCH_TOLERANCE = Decimal("0.01")
MAX_COLS = 24                               # the widest table has 19 columns; the files pad rows to 15,000 cells
HEADER_ROWS = 4
CENTS, FINE = Decimal("0.01"), Decimal("0.0001")
TRANSIT_UNIT = "Ton"                        # the transit tables say so in their titles
UNIT_SPELLING = {"kg": "Kg"}                # three rows of the imports table write the unit in lower case
GRAND_TOTAL = "grand total"

# Header cell (letters, digits and $ only) -> what the column holds.
ROLES = {
    "commodity": "commodity", "hscode": "hs", "unit": "unit", "unite": "unit", "quantity": "quantity",
    "valuein$": "value", "country": "partner", "countrycode": "partner_code",
    "producingcountry": "origin", "producingcountrycode": "origin_code",
    "countryofdestination": "partner", "countryofdestinationcode": "partner_code",
    "codeofdestinationcountry": "partner_code",
}


@dataclass(frozen=True)
class Matrix:
    """A transit table with one column per place: the word that names the columns stands first in its corner cell."""
    sheet: str
    rows_are: str                           # field the row groups fill
    cols_are: str                           # field the columns fill
    corner: tuple[str, str]                 # (word for the columns, word for the rows), in that order in the cell
    pair_kind: str


@dataclass(frozen=True)
class Spec:
    flow: str
    file: str
    indicator: str
    by_commodity: str
    by_place: str | None = None             # by country, or by producing country and destination
    by_place_and_commodity: str | None = None
    places: tuple[str, ...] = ("partner",)
    matrices: tuple[Matrix, ...] = ()


SPECS = {
    "gsia.exports": Spec("export", "Value-of-Exports2025-2026.xlsx", "trade.exports", "Value of Exports by Sector",
                         "Value of Exports by Country", "Value of Exports by Country & C"),
    "gsia.imports": Spec("import", "Value-of-Imports2025-2026.xlsx", "trade.imports", "Value of Imports by Commodity",
                         "Value of Imports by Country", "Value of Imports by Country & C"),
    "gsia.duty_free_imports": Spec("duty_free_import", "Value-of-Duty-free-Imports2025-2026.xlsx",
                                   "trade.duty_free_imports", "Value of Imports by Commodity",
                                   "Value of Imports by Country", "Value of Imports by Country & C"),
    "gsia.reexports": Spec("reexport", "Value-of-Re-Exports2025-2026.xlsx", "trade.reexports",
                           "Value of Re-Exports by Commodit", "Value of Re-Exports by Country",
                           "Value of Re-Exports by Country ", places=("origin", "partner")),
    "gsia.transit": Spec("transit", "Quantity-of-Transit2025-2026.xlsx", "trade.transit", "Transit by Commodity",
                         matrices=(Matrix("Transit by Inbound and Outboun ", "post_in", "post_out",
                                          ("outbound", "inbound"), "post_pair"),
                                   Matrix("Transit by Country", "origin", "partner", ("destination", "origin"),
                                          "origin_partner"))),
}


@dataclass
class Row:
    kind: str
    table: str
    sector: str | None = None
    commodity_group: str | None = None
    commodity: str | None = None
    hs_code: str | None = None
    partner: str | None = None
    partner_code: str | None = None
    origin: str | None = None
    origin_code: str | None = None
    post_in: str | None = None
    post_out: str | None = None
    unit: str | None = None
    quantity: Decimal | None = None
    value_usd: Decimal | None = None

    def identity(self) -> tuple:
        return (self.table, self.kind, self.sector, self.commodity_group, self.commodity, self.hs_code,
                self.partner_code or self.partner, self.origin_code or self.origin, self.post_in, self.post_out, self.unit)


DIMENSIONS = tuple(f.name for f in fields(Row) if f.name not in ("kind", "table"))


@dataclass(frozen=True)
class Sheet:
    name: str
    table: str                              # 'Table 13'
    period: str                             # '2025-26'
    cols: dict[str, int]
    header: tuple
    body: list[tuple]


@dataclass
class Book:
    """What one file gave: its rows, the grand total of its first table, and the period its titles name."""
    spec: Spec
    rows: list[Row] = field(default_factory=list)
    total: Decimal | None = None
    period: str | None = None
    total_table: str | None = None
    place_table: str | None = None          # the table by place without commodities, e.g. 'Table 15'


def _text(v: object) -> str:
    return " ".join(str(v).split()) if isinstance(v, str) else ""


def _cell(row: tuple, col: int | None) -> object:
    return row[col] if col is not None and col < len(row) else None


def _dec(v: object, step: Decimal) -> Decimal | None:
    """A cell as an exact decimal. An empty cell or a dash is no figure, not a zero."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, str):
        v = v.strip().replace(",", "")
        if v in {"", "-", "–", "—", "ـ", "‐"}:
            return None
    try:
        return Decimal(str(v)).quantize(step)
    except (InvalidOperation, ValueError):
        return None


def _code(v: object, digits: tuple[int, int]) -> str | None:
    """An HS or country code as text. A code Excel kept as a number has lost its leading zeros and is not guessed back."""
    t = _text(v) if isinstance(v, str) else (str(int(v)) if isinstance(v, (int, float)) and float(v).is_integer() else "")
    return t if t.isdigit() and digits[0] <= len(t) <= digits[1] else None


def _unit(v: object) -> str | None:
    t = _text(v)
    return UNIT_SPELLING.get(t, t) or None


def _open(ctx: Ctx, path, name: str, need: tuple[str, ...]) -> Sheet | None:
    """The table of one sheet: its number and year from the title, its columns from the header row."""
    rows = [r[:MAX_COLS] for r in load_rows(path, name, max_col=MAX_COLS)]
    title = next((_text(c) for r in rows[:2] for c in r if _text(c)), "")
    number, year = re.match(r"Table\s+(\d+)\s*:", title), re.search(r"\b(\d{4}-\d{2})\b", title)
    head = next((i for i, r in enumerate(rows[:HEADER_ROWS]) if _text(_cell(r, 0)).lower() in ("number", "numbers")), None)
    cols: dict[str, int] = {}
    if head is not None:
        for c, v in enumerate(rows[head]):
            role = ROLES.get(re.sub(r"[^a-z0-9$]", "", _text(v).lower()))
            if role and role not in cols:
                cols[role] = c
    missing = [r for r in need if r not in cols]
    if not number or not year or head is None or missing:
        ctx.finding("anomaly", "error", f"Sheet {name.strip()!r}: its table number, its year or a column was not found",
                    check="header", sheet=name.strip(), sheet_title=title, missing=missing)
        return None
    return Sheet(name.strip(), f"Table {number.group(1)}", year.group(1), cols, rows[head], rows[head + 1:])


def _differs(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) > max(abs(b) * MISMATCH_TOLERANCE, Decimal(1))


def _check(ctx: Ctx, sheet: Sheet, what: str, said: Decimal | None, summed: Decimal | None) -> None:
    """Report rows that do not add up to the figure the table gives above them."""
    if said is None or summed is None or not _differs(summed, said):
        return
    ctx.finding("anomaly", "warning", f"{sheet.table}, {what}: the rows sum to {summed:,.2f}, the table says {said:,.2f}",
                check="total_mismatch", sheet=sheet.name, table=sheet.table, what=what,
                row_sum=float(summed), table_total=float(said))


def _amounts(sheet: Sheet, r: tuple, transit: bool) -> dict:
    """Quantity, unit and value of a row. A transit table has one figure, in tonnes."""
    if transit:
        return dict(quantity=_dec(_cell(r, sheet.cols.get("quantity")), FINE), unit=TRANSIT_UNIT)
    return dict(quantity=_dec(_cell(r, sheet.cols.get("quantity")), FINE), unit=_unit(_cell(r, sheet.cols.get("unit"))),
                value_usd=_dec(_cell(r, sheet.cols.get("value")), CENTS))


def _measure(row: Row, transit: bool) -> Decimal | None:
    return row.quantity if transit else row.value_usd


def load_by_commodity(ctx: Ctx, book: Book, sheet: Sheet) -> None:
    """A row with an HS code is a commodity. One without is a sector (roman numeral) or a group under it."""
    transit = book.spec.flow == "transit"
    sector = group = None
    said: dict[tuple, Decimal] = {}                 # ('sector', name) or ('group', sector, name) -> its own figure
    sums: dict[tuple, Decimal] = {}
    for r in sheet.body:
        label = _text(_cell(r, sheet.cols["commodity"]))
        if not label:
            continue
        hs = _code(_cell(r, sheet.cols["hs"]), (6, 10))
        row = Row("commodity", sheet.table, commodity=label, hs_code=hs, **_amounts(sheet, r, transit))
        amount = _measure(row, transit)
        if label.lower() == GRAND_TOTAL:
            book.total, book.total_table = amount, sheet.table
            continue
        if amount is None and row.quantity is None:
            continue
        if hs is None:                              # a heading row: its figure is the sum of the rows under it
            # A heading keeps the table's own figure only: tonnes in a transit table, US dollars in the others.
            figure = dict(quantity=row.quantity, unit=row.unit) if transit else dict(value_usd=row.value_usd)
            if _text(_cell(r, 0)).isalpha():
                sector, group, key = label, None, ("sector", label)
                row = Row("sector", sheet.table, sector=label, **figure)
            else:
                group, key = label, ("group", sector, label)
                row = Row("group", sheet.table, sector=sector, commodity_group=label, **figure)
            if amount is None:                      # without that figure it names the rows under it, and is not stored
                continue
            said[key] = amount
            sums[("total",)] = sums.get(("total",), Decimal(0)) + (amount if key[0] == "sector" else 0)
            if key[0] == "group" and sector:
                sums[("sector", sector)] = sums.get(("sector", sector), Decimal(0)) + amount
        else:
            row.sector, row.commodity_group = sector, group
            if amount is not None:
                parent = ("group", sector, group) if group else ("sector", sector) if sector else ("total",)
                sums[parent] = sums.get(parent, Decimal(0)) + amount
        book.rows.append(row)
        ctx.stat(f"{sheet.table}:{row.kind}")
    if book.total is None:
        ctx.finding("anomaly", "error", f"{sheet.table}: no grand total row", check="grand_total", sheet=sheet.name)
    _check(ctx, sheet, "grand total", book.total, sums.get(("total",)))
    for key, figure in said.items():
        _check(ctx, sheet, " / ".join(k for k in key[1:] if k), figure, sums.get(key))


def load_by_place(ctx: Ctx, book: Book, sheet: Sheet, known: dict[tuple, Decimal]) -> None:
    """Tables by country, with or without the commodities under each country.

    A country is written once and holds for the rows under it. In the table without commodities every row is
    stored and remembered in `known`. In the table with commodities only the commodity rows are stored: a row
    without a commodity repeats a figure of the first table, and is compared with it.
    """
    places, detailed = book.spec.places, "commodity" in sheet.cols
    now: dict[str, tuple[str, str | None]] = {}
    said: dict[tuple, Decimal] = {}
    sums: dict[tuple, Decimal] = {}
    under: dict[tuple, Decimal] = {}                # (origin,) -> its commodity rows, when the table has two places
    total = None
    for r in sheet.body:
        filled = [p for p in places if _text(_cell(r, sheet.cols[p]))]
        if filled and _text(_cell(r, sheet.cols[filled[0]])).lower() == GRAND_TOTAL:
            total = _dec(_cell(r, sheet.cols["value"]), CENTS)
            continue
        for p in filled:
            now[p] = (_text(_cell(r, sheet.cols[p])), _code(_cell(r, sheet.cols.get(f"{p}_code")), (3, 3)))
            for deeper in places[places.index(p) + 1:]:
                if deeper not in filled:
                    now.pop(deeper, None)
        commodity = _text(_cell(r, sheet.cols["commodity"])) if detailed else ""
        if not now or (not filled and not commodity):
            continue
        held = [p for p in places if p in now]
        where = dict(kv for p in held for kv in ((p, now[p][0]), (f"{p}_code", now[p][1])))
        key = tuple(now[p][0] for p in held)
        row = Row("_".join(held) + ("_commodity" if commodity else ""), sheet.table, commodity=commodity or None,
                  hs_code=_code(_cell(r, sheet.cols.get("hs")), (6, 10)), **where, **_amounts(sheet, r, False))
        if row.value_usd is None and row.quantity is None:
            continue
        if commodity:
            sums[key] = sums.get(key, Decimal(0)) + (row.value_usd or 0)
            for i in range(1, len(key)):
                under[key[:i]] = under.get(key[:i], Decimal(0)) + (row.value_usd or 0)
        elif row.value_usd is not None:
            said[key] = row.value_usd
            if len(key) == 1:
                sums[()] = sums.get((), Decimal(0)) + row.value_usd
            else:
                sums[key[:-1]] = sums.get(key[:-1], Decimal(0)) + row.value_usd
        if detailed and not commodity:
            continue                                # the first table already holds this figure
        book.rows.append(row)
        ctx.stat(f"{sheet.table}:{row.kind}")
    _check(ctx, sheet, "grand total", total, sums.get(()))
    if book.total is not None and total is not None and _differs(total, book.total):
        ctx.finding("anomaly", "warning", f"{sheet.table}: its grand total is {total:,.2f}, {book.total_table} says {book.total:,.2f}",
                    check="tables_disagree", sheet=sheet.name, this_table=float(total), first_table=float(book.total))
    for key, figure in said.items():
        # A figure with no rows of its own right under it is compared with all the commodity rows under it.
        _check(ctx, sheet, " / ".join(key), figure, sums.get(key, under.get(key)))
        if detailed and key in known and _differs(figure, known[key]):
            ctx.finding("anomaly", "warning",
                        f"{sheet.table}, {' / '.join(key)}: {figure:,.2f} here, {known[key]:,.2f} in the table without commodities",
                        check="tables_disagree", sheet=sheet.name, place=list(key), this_table=float(figure),
                        other_table=float(known[key]))
    if detailed:
        _check_pairs(ctx, sheet, said, sums, known, book.place_table or "the table without commodities")
    if not detailed:
        known.update(said)
        book.place_table = sheet.table


# Two tables list the same goods in whole US dollars, so a pair whose rows differ from its figure by more than half a
# dollar is listed differently, not rounded differently.
PAIR_TOLERANCE = Decimal("0.5")


def _pairs_title(table: str, other: str, differ: int, only_there: int, only_here: int) -> str:
    """'Table 16: 3 pairs of places add up to a different figure than Table 15, and 4 pairs of Table 15 have no rows
    here; both kept as listed'."""
    def n(count: int, one: str, many: str) -> str:
        return f"{count} {one if count == 1 else many}"
    parts = []
    if differ:
        parts.append(f"{n(differ, 'pair of places adds', 'pairs of places add')} up to a different figure than {other}")
    if only_there:
        parts.append(f"{n(only_there, 'pair', 'pairs')} of {other} {'has' if only_there == 1 else 'have'} no rows here")
    if only_here:
        parts.append(f"{n(only_here, 'pair', 'pairs')} listed here {'is' if only_here == 1 else 'are'} not in {other}")
    listed = parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])}, and {parts[-1]}"
    return f"{table}: {listed}; both kept as listed"


def _check_pairs(ctx: Ctx, sheet: Sheet, said: dict[tuple, Decimal], sums: dict[tuple, Decimal],
                 known: dict[tuple, Decimal], other: str = "the table without commodities") -> None:
    """Pairs of places (producing country and destination) that this table gives only as commodity rows: their rows
    must add up to the pair's figure in the table without commodities (`other`). Both tables list whole dollars, so
    the sums are compared exactly (PAIR_TOLERANCE). Both tables stay as listed; a reviewer gets the pairs that differ,
    and the pairs only one table lists."""
    if not known:                                   # the table without commodities was not read: nothing to compare
        return
    pairs = {k for k in (*known, *sums) if len(k) > 1 and k not in said}
    off = []
    for key in sorted(pairs):
        here, there = sums.get(key), known.get(key)
        if here is not None and there is not None and abs(here - there) <= PAIR_TOLERANCE:
            continue
        off.append(dict(place=list(key), this_table=float(here) if here is not None else None,
                        other_table=float(there) if there is not None else None))
    if off:
        differ = sum(1 for p in off if p["this_table"] is not None and p["other_table"] is not None)
        only_there = sum(1 for p in off if p["this_table"] is None)
        title = _pairs_title(sheet.table, other, differ, only_there, len(off) - differ - only_there)
        ctx.finding("anomaly", "warning", title, check="tables_disagree_pairs", sheet=sheet.name, table=sheet.table,
                    compared_with=other, pairs=off)


def load_matrix(ctx: Ctx, book: Book, path, m: Matrix) -> None:
    """A transit table with a column per place. Which side the columns are is read from the corner cell, never assumed."""
    sheet = _open(ctx, path, m.sheet, ("commodity", "hs"))
    if not sheet:
        return
    corner = _text(_cell(sheet.header, 1)).lower()
    first, second = (corner.find(w) for w in m.corner)
    last = next((c for c, v in enumerate(sheet.header) if _text(v).lower() == GRAND_TOTAL), None)
    if first < 0 or second < first or last is None:
        ctx.finding("anomaly", "error", f"{sheet.table}: the corner cell no longer says which side is which; nothing stored",
                    check="header", sheet=sheet.name, corner=corner)
        return
    places = {c: _text(v) for c, v in enumerate(sheet.header) if sheet.cols["hs"] < c < last and _text(v)}
    group = None
    said: dict[tuple, Decimal] = {}
    sums: dict[tuple, Decimal] = {}

    def add(kind: str, quantity: Decimal | None, key: tuple, part_of: tuple | None, **where: str | None) -> None:
        if quantity is None:
            return
        book.rows.append(Row(kind, sheet.table, unit=TRANSIT_UNIT, quantity=quantity, **where))
        ctx.stat(f"{sheet.table}:{kind}")
        if key:
            said[key] = quantity
        if part_of is not None:
            sums[part_of] = sums.get(part_of, Decimal(0)) + quantity

    for r in sheet.body:
        label, commodity = _text(_cell(r, 1)), _text(_cell(r, sheet.cols["commodity"]))
        across = {name: _dec(_cell(r, c), FINE) for c, name in places.items()}
        whole = _dec(_cell(r, last), FINE)
        if label.lower() == GRAND_TOTAL:
            for name, q in across.items():
                add(m.cols_are, q, ("col", name), ("all",), **{m.cols_are: name})
            said[("all",)] = whole if whole is not None else Decimal(0)
            if book.total is not None and whole is not None and _differs(whole, book.total):
                ctx.finding("anomaly", "warning", f"{sheet.table}: its grand total is {whole:,.4f}, {book.total_table} says {book.total:,.4f}",
                            check="tables_disagree", sheet=sheet.name, this_table=float(whole), first_table=float(book.total))
        elif label and not commodity:
            group = label
            add(m.rows_are, whole, ("row", group), None, **{m.rows_are: group})
            for name, q in across.items():
                add(m.pair_kind, q, ("pair", group, name), ("col", name), **{m.rows_are: group, m.cols_are: name})
            if whole is not None:
                sums[("row", group)] = sum((q for q in across.values() if q is not None), Decimal(0))
        elif commodity and group:
            hs = _code(_cell(r, sheet.cols["hs"]), (6, 10))
            for name, q in across.items():
                add(f"{m.pair_kind}_commodity", q, (), ("pair", group, name), commodity=commodity, hs_code=hs,
                    **{m.rows_are: group, m.cols_are: name})
    for key, figure in said.items():
        _check(ctx, sheet, " / ".join(key[1:]) or "grand total", figure, sums.get(key))


def read_book(ctx: Ctx, path, spec: Spec) -> Book:
    book = Book(spec)
    first = _open(ctx, path, spec.by_commodity, ("commodity", "hs", "quantity") + (() if spec.flow == "transit" else ("value",)))
    if not first:
        return book
    book.period = first.period
    load_by_commodity(ctx, book, first)
    known: dict[tuple, Decimal] = {}
    for name in (spec.by_place, spec.by_place_and_commodity):
        if name:
            need = spec.places + ("value",) + (("commodity", "hs") if name == spec.by_place_and_commodity else ())
            sheet = _open(ctx, path, name, need)
            if sheet:
                load_by_place(ctx, book, sheet, known)
    for m in spec.matrices:
        load_matrix(ctx, book, path, m)
    return book


def _keyed(ctx: Ctx, book: Book) -> list[tuple[str, Row]]:
    """Each row with its key. A table that lists the very same row twice keeps both, and the load says so."""
    seen: dict[tuple, int] = {}
    out = []
    for row in book.rows:
        ident = row.identity()
        seen[ident] = n = seen.get(ident, 0) + 1
        key = "|".join([ctx.dataset_id, book.period or ""] + [str(v or "") for v in ident]) + (f"|#{n}" if n > 1 else "")
        out.append((key, row))
    twice = [list(map(str, k)) for k, n in seen.items() if n > 1]
    if twice:
        ctx.finding("anomaly", "info", f"{ctx.dataset_id}: {len(twice)} row(s) are listed more than once; each is kept as listed",
                    check="repeated_row", rows=twice[:20], count=len(twice))
    return out


STORED = ("row_key", "dataset_id", "version_id", "flow", "kind", "source_table", "period_label", "period_start",
          "period_end") + DIMENSIONS
CONTENT = ("flow", "kind", "source_table", "period_label", "period_start", "period_end") + DIMENSIONS


def store(ctx: Ctx, book: Book) -> None:
    """Replace the dataset's rows with the file's. A changed or dropped row goes to meta.row_history first."""
    pl, ps, pe = solar_year_period(book.period)
    keyed = _keyed(ctx, book)
    with ctx.conn.cursor() as cur:
        before = cur.execute("SELECT count(*) n FROM stat.trade_flow WHERE dataset_id=%s", (ctx.dataset_id,)).fetchone()["n"]
        check_shrink(ctx, "trade rows", before, len(keyed))
        cur.execute("CREATE TEMP TABLE _trade_in (LIKE stat.trade_flow) ON COMMIT DROP")
        with cur.copy(f"COPY _trade_in ({', '.join(STORED)}) FROM STDIN") as cp:
            for key, row in keyed:
                cp.write_row([key, ctx.dataset_id, ctx.version_id, book.spec.flow, row.kind, row.table, pl, ps, pe]
                             + [getattr(row, d) for d in DIMENSIONS])
        dropped = cur.execute("DELETE FROM stat.trade_flow t WHERE t.dataset_id=%s AND NOT EXISTS "
                              "(SELECT 1 FROM _trade_in i WHERE i.row_key=t.row_key)", (ctx.dataset_id,)).rowcount
        same = cur.execute(f"""SELECT count(*) n FROM stat.trade_flow t JOIN _trade_in i USING (row_key)
                               WHERE ({', '.join('t.' + c for c in CONTENT)}) IS NOT DISTINCT FROM
                                     ({', '.join('i.' + c for c in CONTENT)})""").fetchone()["n"]
        cur.execute(f"""INSERT INTO stat.trade_flow ({', '.join(STORED)}) SELECT {', '.join(STORED)} FROM _trade_in
                        ON CONFLICT (row_key) DO UPDATE SET {', '.join(f'{c}=EXCLUDED.{c}' for c in STORED[2:])}
                        WHERE ({', '.join('stat.trade_flow.' + c for c in CONTENT)}) IS DISTINCT FROM
                              ({', '.join('EXCLUDED.' + c for c in CONTENT)})""")
        cur.execute("DROP TABLE _trade_in")
    kept_before = before - dropped
    ctx.stats.update(trade_rows=len(keyed), trade_rows_unchanged=same, trade_rows_changed=kept_before - same,
                     trade_rows_new=len(keyed) - kept_before, trade_rows_dropped=dropped)


def _note(book: Book) -> str:
    return (f"Grand total of {book.total_table} of the GSIA file, in "
            f"{'tonnes' if book.spec.flow == 'transit' else 'US dollars'} as the table gives it. National figure: "
            "the source has no trade by province.")


def _fetch(ctx: Ctx) -> list[Fetched]:
    spec = SPECS[ctx.dataset_id]
    return [download(ctx.dataset["url"], raw_path("gsia", spec.file), refresh=bool(ctx.dataset.get("refresh")))]


@connector("gsia_trade", _fetch)
def load_trade(ctx: Ctx) -> None:
    ensure_indicators(ctx.conn, INDICATORS)
    spec = SPECS[ctx.dataset_id]
    book = read_book(ctx, ctx.file(".xlsx"), spec)
    if not book.period or book.total is None:
        return                                      # reported by read_book: without a year or a total nothing is stored
    pl, ps, pe = solar_year_period(book.period)
    ctx.obs(spec.indicator, "AF", book.total, period_label=pl, period_start=ps, period_end=pe,
            notes=_note(book), **COMMON)
    store(ctx, book)
