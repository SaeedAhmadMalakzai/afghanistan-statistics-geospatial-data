"""Population: GSIA official estimate (1403-1405), DWG interim 2027 estimate,
WorldPop modelled grids (district sums computed here)."""
from __future__ import annotations

import csv
import re
from collections.abc import Callable, Iterator
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import numpy as np

from ...stats.indicators import INDICATORS
from ..framework import (Ctx, Fetched, Matcher, connector, download, ensure_indicators, fold, parse_number,
                         raw_path, sha256_file, solar_year_period, year_period)
from ..sheets import load_rows, sheet_names
from .hdx import hdx_fetch


def register_indicators(ctx: Ctx) -> None:
    ensure_indicators(ctx.conn, INDICATORS)
    for ind in INDICATORS:
        ctx.conn.execute("UPDATE stat.indicator SET preferred_datasets = %s WHERE indicator_id = %s",
                         (ind["preferred"], ind["indicator_id"]))


def _whole(v: float | None) -> float | int | None:
    """A cell such as 1500000.0000000002 is binary noise from a spreadsheet formula: give back the whole
    number the table shows. Any other value is returned unchanged."""
    if v is None:
        return None
    r = round(v)
    return r if abs(v - r) < 1e-6 else v


def _round(v: float | None) -> int | None:
    """A count of people or households as the table shows it (format '#,##0'). Missing stays missing, never 0.

    Excel shows x.5 rounded away from zero (2.5 as 3); Python's round() would give 2, so Decimal does it."""
    if v is None:
        return None
    return int(Decimal(repr(v)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


# ------------------------------------------------------------- DWG 2027

def fetch_codps(ctx: Ctx) -> list[Fetched]:
    out = []
    for lvl in (0, 1, 2):
        name = f"afg_estimated_population_2027_dwg_202607_admin{lvl}.csv"
        out.append(hdx_fetch(ctx, "cod-ps-afg", f"_Admin{lvl}", "csv", raw_path("cod_ps", name)))
    return out


AGE_GROUPS = ["0-2", "3-5", "6-12", "13-17", "18-59", "60+"]
# DWG's Readme (sheet 'Readme' of the workbook): age and sex shares come from the Whole of Afghanistan Assessment
# 2026, averaged by region and applied to the rural and urban population; urban means 66 towns and cities picked
# from built-up land and density, not official boundaries.
DWG_AGE_SEX_NOTE = ("Age and sex shares are DWG regional averages, applied to the rural and urban population of each "
                    "district. They are not local figures.")
DWG_URBAN_NOTE = ("DWG's own urban definition: 66 towns and cities picked from built-up land and population density, "
                  "not official urban boundaries.")
DWG_RURAL_NOTE = ("DWG's own rural definition: everywhere outside the 66 towns and cities it picked from built-up land "
                  "and population density, not official urban boundaries.")


@connector("codps_pop", fetch_codps)
def load_codps(ctx: Ctx) -> None:
    register_indicators(ctx)
    label, start, end = year_period(2027)
    known = {r["entity_id"] for r in ctx.conn.execute("SELECT entity_id FROM geo.entity")}
    common = dict(period_label=label, period_start=start, period_end=end, estimate_type="projection",
                  confidence="medium", verification_status="verified", boundary_basis="COD-AB v04 (457 units)")
    for lvl in (0, 1, 2):
        path = ctx.file(f"admin{lvl}.csv")
        with path.open(encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                eid = row[f"adm{lvl}_pcode"].strip()
                if eid not in known:
                    ctx.stat("unknown_pcode")
                    continue
                n = {k: parse_number(v) for k, v in row.items()}
                total = n.get("Total Estimated Population 2027")
                female = sum(n.get(f"Total {'Girls' if g in AGE_GROUPS[:4] else 'Women'} ({g})") or 0 for g in AGE_GROUPS)
                male = sum(n.get(f"Total {'Boys' if g in AGE_GROUPS[:4] else 'Men'} ({g})") or 0 for g in AGE_GROUPS)
                kids = sum((n.get(f"Total Girls ({g})") or 0) + (n.get(f"Total Boys ({g})") or 0) for g in AGE_GROUPS[:4])
                old = (n.get("Total Women (60+)") or 0) + (n.get("Total Men (60+)") or 0)
                ctx.obs("pop.total", eid, total, **common)
                ctx.obs("pop.urban", eid, n.get("Urban Total") or 0, notes=DWG_URBAN_NOTE, **common)
                ctx.obs("pop.rural", eid, n.get("Rural Total") or 0, notes=DWG_RURAL_NOTE, **common)
                ctx.obs("pop.female", eid, female, notes=DWG_AGE_SEX_NOTE, **common)
                ctx.obs("pop.male", eid, male, notes=DWG_AGE_SEX_NOTE, **common)
                ctx.obs("pop.age_0_17", eid, kids, notes=DWG_AGE_SEX_NOTE, **common)
                ctx.obs("pop.age_60p", eid, old, notes=DWG_AGE_SEX_NOTE, **common)
                if lvl < 2:
                    for g in AGE_GROUPS:
                        fk = f"Total {'Girls' if g in AGE_GROUPS[:4] else 'Women'} ({g})"
                        mk = f"Total {'Boys' if g in AGE_GROUPS[:4] else 'Men'} ({g})"
                        ctx.obs("pop.by_age_sex", eid, n.get(fk), disagg=f"f:{g}", notes=DWG_AGE_SEX_NOTE, **common)
                        ctx.obs("pop.by_age_sex", eid, n.get(mk), disagg=f"m:{g}", notes=DWG_AGE_SEX_NOTE, **common)
                ctx.stat(f"adm{lvl}")


# ------------------------------------------------------------- GSIA 1405

GSIA_POP_URL = "https://gsia.gov.af:8443/wp-content/uploads/2023/01/Estimated-Population-of-Afghanistan-2026.xlsx"
# Province and district figures are settled population; only the national rows include the nomads.
GSIA_PROVINCE_NOTE = ("Settled population only. GSIA does not allocate the 1.5 million nomadic (Kuchi) population to "
                      "provinces.")
GSIA_DISTRICT_NOTE = "Settled population."
GSIA_HOUSEHOLD_METHOD = ("GSIA Table 76 (1405): average household size by province, and households worked out by GSIA "
                         "as population divided by it.")
# GSIA notes under the tables of Panjsher, Nuristan and Daykundi that it has not officially received their urban
# areas: their urban 0 means none on record, and everyone counts as rural. Keyed by (indicator, level).
GSIA_NO_URBAN = {
    ("pop.urban", 1): "GSIA has no urban areas on record for this province yet, so 0 means none recorded, not that "
                      "there are no towns.",
    ("pop.rural", 1): "GSIA has no urban areas on record for this province yet, so all its people count as rural.",
    ("pop.urban", 2): "GSIA has no urban areas on record for this district's province yet, so 0 means none recorded, "
                      "not that there are no towns.",
    ("pop.rural", 2): "GSIA has no urban areas on record for this district's province yet, so all the district's people "
                      "count as rural.",
}
NO_URBAN_SOURCE_NOTE = re.compile(r"has not .{0,40}urban areas", re.I)
GSIA_PERIOD = "2026-27"                      # the year of GSIA's district tables (1405)
YEAR_LABEL = re.compile(r"\d{4}-\d{2}")
TITLE_PERIOD = re.compile(r"\bin\s+(\d{4})\s*-\s*(\d{2})\b", re.I)


def fetch_gsia_pop(ctx: Ctx) -> list[Fetched]:
    return [download(GSIA_POP_URL, raw_path("gsia", "Estimated-Population-of-Afghanistan-2026.xlsx"),
                     refresh=bool(ctx.dataset.get("refresh")))]


def _province(m: Matcher, name: str) -> str | None:
    name = name.strip()
    return m.province(name) or m.province(name.replace("Maydanwardag", "Maidan Wardak"))


def _province_from_title(m: Matcher, title: str) -> str | None:
    mm = re.search(r"Population of\s+(.+?)\s+Province", title, re.I)
    if not mm:
        return None
    return _province(m, mm.group(1))


def _text(v: object) -> str:
    return str(v).strip() if v is not None else ""


def period_in(title: str) -> str | None:
    """The solar year a GSIA table title names ('... in 2026-27 (Person)', '... in 2026 -27'), as '2026-27'."""
    m = TITLE_PERIOD.search(title)
    if not m or (int(m.group(1)) + 1) % 100 != int(m.group(2)):
        return None
    return f"{m.group(1)}-{m.group(2)}"


def title_period(rows: list[tuple], head: int = 8) -> str | None:
    """The period in the English title of a GSIA table ('Table 3: ... in 2026-27'). None if there is none."""
    for r in rows[:head]:
        for c in r:
            t = _text(c)
            if t.lower().startswith("table") and period_in(t):
                return period_in(t)
    return None


def table2_sex_totals(rows: list[tuple]) -> dict[str, dict[str, int | None]]:
    """National female and male totals of GSIA's Table 2 (age groups), by solar year: {'2024-25': {...}}.

    Table 4 gives the same totals, but as unrounded formula results. Empty if the layout is not the one known."""
    head = next((i for i, r in enumerate(rows) if r and _text(r[0]) == "Female"), None)
    if head is None:
        return {}
    years = next((r for r in rows[:head] if any(YEAR_LABEL.fullmatch(_text(c)) for c in r)), None)
    total = next((r for r in rows[head + 1:] if any("total" in _text(c).lower() for c in r)), None)
    if years is None or total is None:
        return {}
    out: dict[str, dict[str, int | None]] = {}
    for f, cell in enumerate(rows[head]):
        if _text(cell) != "Female" or f + 1 >= len(total):
            continue
        label = next((_text(c) for c in years[f:f + 3] if YEAR_LABEL.fullmatch(_text(c))), None)
        if label:
            out[label] = {"pop.female": _round(parse_number(total[f])), "pop.male": _round(parse_number(total[f + 1]))}
    return out


def table3_residence(rows: list[tuple], province: Callable[[str], str | None]
                     ) -> tuple[dict[str, tuple[float | None, float | None]], tuple[float | None, float | None] | None]:
    """GSIA Table 3 (1405): {entity: (rural, urban)} for 'AF' (the 'Total Population' row) and each province,
    and the (rural, urban) of the 'Nomadic' row. Both sexes. Empty if the layout is not the one known."""
    start: dict[str, int] = {}
    for r in rows[:8]:
        for i, c in enumerate(r):
            for key in ("Rural", "Urban"):
                if key in _text(c):
                    start.setdefault(key, i)
    if set(start) != {"Rural", "Urban"}:
        return {}, None
    rb, ub = start["Rural"] + 2, start["Urban"] + 2     # Female, Male, Both sexes
    out: dict[str, tuple[float | None, float | None]] = {}
    nomads = None
    for r in rows:
        if len(r) <= ub:
            continue
        first, name = _text(r[0]).lower(), _text(r[2])
        if first.startswith("total population"):
            out["AF"] = (parse_number(r[rb]), parse_number(r[ub]))
        elif first.startswith("nomadic"):
            nomads = (parse_number(r[rb]), parse_number(r[ub]))
        elif name and not name.lower().startswith(("total", "province")):
            pid = province(name)
            if pid:
                out[pid] = (parse_number(r[rb]), parse_number(r[ub]))
    return out, nomads


def _table76_rows(rows: list[tuple], province: Callable[[str], str | None]
                  ) -> Iterator[tuple[str, str | None, float | None, float | None, float | None]]:
    """Rows of GSIA Table 76 as (kind, entity, average household size, households, population). kind is 'AF'
    (the 'Total Population' row), 'nomadic', 'provinces' (GSIA's 'Total of provinces' row) or 'province'.
    Nothing if the layout is not the one known."""
    head = next((r for r in rows if any(_text(c) == "Average Household Size" for c in r)), None)
    if head is None:
        return
    cells = [_text(c) for c in head]
    if "Household" not in cells:
        return
    cs, ch = cells.index("Average Household Size"), cells.index("Household")
    cp = cells.index("Population") if "Population" in cells else None
    for r in rows:
        if len(r) <= max(cs, ch):
            continue
        label = _text(r[1])
        low = label.lower()
        vals = (parse_number(r[cs]), parse_number(r[ch]), parse_number(r[cp]) if cp is not None and cp < len(r) else None)
        if low.startswith("total population"):
            yield ("AF", "AF", *vals)
        elif low.startswith("nomadic"):
            yield ("nomadic", None, *vals)
        elif low.startswith("total of province"):
            yield ("provinces", None, *vals)
        elif label and not low.startswith(("total", "residence")):
            pid = province(label)
            if pid:
                yield ("province", pid, *vals)


def table76_households(rows: list[tuple], province: Callable[[str], str | None]
                       ) -> tuple[dict[str, tuple[float | None, float | None]], float | None]:
    """GSIA Table 76 (1405): {entity: (average household size, households)} for 'AF' (the 'Total Population'
    row) and each province, and the households of the 'Nomadic' row. Empty if the layout is not the one known."""
    out: dict[str, tuple[float | None, float | None]] = {}
    nomads = None
    for kind, eid, size, hh, _ in _table76_rows(rows, province):
        if kind == "nomadic":
            nomads = hh
        elif eid:
            out[eid] = (size, hh)
    return out, nomads


def table76_check(rows: list[tuple], province: Callable[[str], str | None]) -> dict | None:
    """What a reader can check in Table 76: the province rows added up (households as the table shows them),
    against GSIA's own 'Total of provinces' row and the national row. None if a part is missing."""
    prov = [(hh, popn) for kind, _, _, hh, popn in _table76_rows(rows, province) if kind == "province"]
    total = next(((size, hh) for kind, _, size, hh, _ in _table76_rows(rows, province) if kind == "provinces"), None)
    if not prov or total is None or None in total or any(hh is None for hh, _ in prov):
        return None
    out = dict(provinces=len(prov), households=sum(_round(hh) for hh, _ in prov),
               total_households=_round(total[1]), total_size=total[0])
    if all(p is not None for _, p in prov):
        out["population"] = sum(p for _, p in prov)
    return out


def households_mismatch(check: dict | None) -> bool:
    """True when the province rows of Table 76 add up to more than rounding (half a household each) explains."""
    return bool(check) and abs(check["households"] - check["total_households"]) > check["provinces"]


def household_notes(check: dict | None, nomad_hh: float | None) -> tuple[str | None, str]:
    """Notes for the national households and household size of Table 76. GSIA's national figures are not built
    from its provinces: when the province rows add up to more than rounding explains, both notes say so."""
    hh_note = f"Includes {_round(nomad_hh):,} nomadic (Kuchi) households." if nomad_hh is not None else None
    size_note = "Includes nomadic (Kuchi) households."
    if not households_mismatch(check):
        return hh_note, size_note
    n = check["provinces"]
    hh_gap = (f"GSIA's national figure is not the sum of its provinces: the {n} province figures add up to "
              f"{check['households']:,} households, while GSIA's own total for the provinces is "
              f"{check['total_households']:,}.")
    hh_note = " ".join(x for x in (hh_note, hh_gap) if x)
    if check.get("population"):
        size_note += (f" It does not follow from GSIA's provinces: their figures give "
                      f"{check['population'] / check['households']:.2f} people per household, while GSIA's own total "
                      f"for the provinces gives {check['total_size']:.2f}.")
    return hh_note, size_note


def identical_rows(recs: list[tuple[str, list[float | None]]]) -> dict[str, list[str]]:
    """Districts whose nine published figures (rural, urban and total, each by sex) equal another district's."""
    groups: dict[tuple, list[str]] = {}
    for eid, vals in recs:
        if vals[8]:
            groups.setdefault(tuple(vals), []).append(eid)
    return {e: [o for o in ids if o != e] for ids in groups.values() if len(set(ids)) > 1 for e in ids}


def district_note(indicator_id: str, twin: str | None, no_urban: bool) -> str | None:
    """Note on a GSIA district value: its scope, GSIA's missing urban areas, and an identical twin row."""
    base = GSIA_DISTRICT_NOTE if indicator_id in ("pop.total", "pop.female", "pop.male") else None
    unrecorded = GSIA_NO_URBAN.get((indicator_id, 2)) if no_urban else None
    return " ".join(x for x in (base, unrecorded, twin) if x) or None


def province_residence_note(indicator_id: str, no_urban: bool) -> str:
    """Note on a GSIA province rural or urban value, summed from its district rows."""
    unrecorded = GSIA_NO_URBAN.get((indicator_id, 1)) if no_urban else None
    return " ".join(x for x in ("Sum of GSIA district rows for the province.", unrecorded) if x)


def twin_note(others: list[str], names: dict[str, tuple[str, str]]) -> str:
    where = " and ".join(f"{names[o][0]} ({names[o][1]})" if o in names else o for o in others)
    return (f"GSIA's table gives exactly the same figures for {where}. "
            "This may be chance or a copying error in the source.")


def national_sex_notes(total_f: float | None, nomads_f: float | None, settled_f: float | None, who: str,
                       table2: int | None) -> str | None:
    """Note on a national female or male figure: what it includes, and GSIA's Table 2 figure if it differs."""
    parts = []
    if nomads_f is not None:
        parts.append(f"Includes {_round(nomads_f):,} nomadic (Kuchi) {who}.")
    if settled_f is not None:
        parts.append(f"Without the nomads, the figure is {_round(settled_f):,}.")
    if table2 is not None and total_f is not None and table2 != _round(total_f):
        parts.append(f"GSIA's Table 2 gives {table2:,} for this year.")
    return " ".join(parts) or None


def _gsia_national(ctx: Ctx, nat: dict[str, tuple], years: dict[str, tuple[int, int, int]],
                   table2: dict[str, dict[str, int | None]], common: dict) -> None:
    """Afghanistan rows of Table 4: 'Total Population' (with the nomads), 'Nomadic' and the settled 'Total'.

    The national female and male figures come from the 'Total Population' row, like the national total beside
    them, so that female plus male equals the total. The settled split is given in their note."""
    tot, nom, settled = nat.get("pop.total"), nat.get("pop.nomadic"), nat.get("pop.settled")
    for ylabel, (fc, mc, bc) in years.items():
        pl, ps, pe = solar_year_period(ylabel)
        when = dict(period_label=pl, period_start=ps, period_end=pe, **common)
        nomads = _whole(parse_number(nom[bc])) if nom else None
        if nom:
            ctx.obs("pop.nomadic", "AF", nomads, **when)
        if settled:
            ctx.obs("pop.settled", "AF", _whole(parse_number(settled[bc])), **when)
        if not tot:
            continue
        ctx.obs("pop.total", "AF", _whole(parse_number(tot[bc])),
                notes=f"Includes the nomadic (Kuchi) population ({nomads:,} people)." if nomads is not None else None,
                **when)
        for ind, col, who in (("pop.female", fc, "women and girls"), ("pop.male", mc, "men and boys")):
            v = parse_number(tot[col])
            note = national_sex_notes(v, parse_number(nom[col]) if nom else None,
                                      parse_number(settled[col]) if settled else None, who,
                                      table2.get(ylabel, {}).get(ind))
            ctx.obs(ind, "AF", _round(v), notes=note, **when)


def _optional_rows(ctx: Ctx, path: Path, sheets: list[str], sheet: str, max_col: int, what: str) -> list[tuple]:
    """Rows of a sheet the load can do without. A renamed or missing sheet skips that table, and says so,
    instead of stopping the whole load."""
    if sheet in sheets:
        return load_rows(path, sheet, max_col=max_col)
    ctx.stat(f"{what.replace(' ', '').lower()}_sheet_missing")
    ctx.finding("anomaly", "warning", f"GSIA population file has no sheet '{sheet}', so {what} was not loaded",
                sheet=sheet)
    return []


def _table_period(ctx: Ctx, rows: list[tuple], what: str) -> str | None:
    """The period of a GSIA table, from its title. Without one the table is skipped: its year is never assumed."""
    if not rows:
        return None
    period = title_period(rows)
    if period is None:
        ctx.stat(f"{what.replace(' ', '').lower()}_no_period")
        ctx.finding("anomaly", "warning", f"GSIA {what} title gives no year, so the table was not loaded")
    return period


@connector("gsia_pop", fetch_gsia_pop)
def load_gsia_pop(ctx: Ctx) -> None:
    register_indicators(ctx)
    path = ctx.file(".xlsx")
    m = Matcher(ctx.conn)
    common = dict(estimate_type="official_estimate", confidence="medium", verification_status="verified",
                  boundary_basis="GSIA administrative units 1405")
    # Table 4: provinces, three solar years, sexes.
    rows = load_rows(path, "نفوس سه ساله ولایات")
    years = {"2024-25": (2, 3, 4), "2025-26": (5, 6, 7), "2026-27": (8, 9, 10)}
    nat: dict[str, tuple] = {}
    for r in rows[9:60]:
        label = str(r[1] or "").strip()
        if not label or label.lower() == "province":
            continue
        if label.lower().startswith("total population"):
            eid, ind = "AF", "pop.total"
        elif label.lower().startswith("nomadic"):
            eid, ind = "AF", "pop.nomadic"
        elif label.lower().startswith("total"):
            eid, ind = "AF", "pop.settled"
        else:
            eid, ind = m.province(label), "pop.settled"
            if not eid:
                ctx.stat("unmatched_province")
                ctx.stats.setdefault("unmatched", []).append(label)
                continue
        ctx.stat("table4_rows")
        if eid == "AF":
            nat[ind] = r
            continue
        for ylabel, (fc, mc, bc) in years.items():
            pl, ps, pe = solar_year_period(ylabel)
            when = dict(period_label=pl, period_start=ps, period_end=pe, **common)
            ctx.obs(ind, eid, _whole(parse_number(r[bc])), **when)
            ctx.obs("pop.female", eid, _round(parse_number(r[fc])), notes=GSIA_PROVINCE_NOTE, **when)
            ctx.obs("pop.male", eid, _round(parse_number(r[mc])), notes=GSIA_PROVINCE_NOTE, **when)
    sheets = sheet_names(path)
    _gsia_national(ctx, nat, years,
                   table2_sex_totals(_optional_rows(ctx, path, sheets, "گروپ های سه ساله", 12, "Table 2")), common)
    # Province pop.total = settled (nomads are not allocated to provinces). Say so on every row.
    pl, ps, pe = solar_year_period(GSIA_PERIOD)
    for o in list(ctx._obs):
        if o["indicator_id"] == "pop.settled" and o["entity_id"] != "AF":
            ctx.obs("pop.total", o["entity_id"], o["value"], period_label=o["period_label"],
                    period_start=o["period_start"], period_end=o["period_end"], notes=GSIA_PROVINCE_NOTE, **common)
    # Tables 6..: districts per province, rural/urban by sex, 1405.
    rows = load_rows(path, "نفوس ولایات")
    prov = None
    caps = {r["parent_id"]: r["entity_id"] for r in ctx.conn.execute(
        "SELECT entity_id, parent_id FROM geo.entity WHERE level = 2 AND adm_type IN ('Provincial Capital','Capital')")}
    recs: list[tuple[str, list[float | None]]] = []
    prov_of: dict[str, str] = {}
    no_urban: set[str] = set()       # provinces whose table GSIA marks as having no urban areas on record
    for r in rows:
        cells = [str(x).strip() if x is not None else "" for x in r]
        joined = " ".join(cells)
        if "Settled Population of" in joined and "Table" in joined:
            prov = _province_from_title(m, joined)
            if not prov:
                ctx.stats.setdefault("unmatched_tables", []).append(joined[:90])
            elif period_in(joined) != pl:
                # Every value of these tables is stamped with GSIA_PERIOD: a table of another year is not loaded.
                ctx.stat("district_tables_other_year")
                ctx.finding("anomaly", "warning", f"GSIA district table of {prov} is not for {pl}, so it was not loaded",
                            entity_id=prov, table_title=joined[:200])
                prov = None
            continue
        if prov and NO_URBAN_SOURCE_NOTE.search(joined):
            no_urban.add(prov)
            continue
        if not prov or len(cells) < 12 or not cells[1].isdigit():
            continue
        name_en, name_prs = cells[2], cells[12] if len(cells) > 12 else ""
        low = name_en.lower()
        if (re.search(r"\b(capital|center|centre)\b", low) or "مرکز ولایت" in name_prs
                or "د ولایت مرکز" in name_prs):
            eid = caps.get(prov)
            if not eid:  # COD-AB types a few capitals as plain districts; use the name in brackets.
                br = re.search(r"\(([^)]+)\)", name_en)
                eid = m.district(br.group(1), prov) if br else None
        else:
            eid = m.district(name_en, prov) or m.district(name_prs, prov)
        if not eid:
            ctx.stat("unmatched_district")
            ctx.stats.setdefault("unmatched_districts", []).append(f"{prov}:{name_en}")
            continue
        vals = [parse_number(c) for c in r[3:12]]
        if vals[8] is None:
            continue
        recs.append((eid, vals))
        prov_of[eid] = prov
        ctx.stat("districts")
    # Some districts in different provinces carry exactly the same nine figures. Kept as published, and said so.
    twins = identical_rows(recs)
    names: dict[str, tuple[str, str]] = {}
    if twins:
        ctx.stats["districts_identical_rows"] = len(twins)
        names = {r["entity_id"]: (r["name_en"], r["province"]) for r in ctx.conn.execute(
            "SELECT d.entity_id, d.name_en, p.name_en AS province FROM geo.entity d "
            "JOIN geo.entity p ON p.entity_id = d.parent_id WHERE d.entity_id = ANY(%s)", (sorted(twins),))}
    if no_urban:
        ctx.stats["provinces_no_urban_on_record"] = sorted(no_urban)
    for eid, vals in recs:
        twin = twin_note(twins[eid], names) if eid in twins else None
        unrecorded = prov_of[eid] in no_urban and vals[5] == 0
        for ind, v in (("pop.rural", vals[2]), ("pop.urban", vals[5]), ("pop.settled", vals[8]),
                       ("pop.total", vals[8]), ("pop.female", vals[6]), ("pop.male", vals[7])):
            ctx.obs(ind, eid, v, period_label=pl, period_start=ps, period_end=pe,
                    notes=district_note(ind, twin, unrecorded), **common)
    # Province rural/urban from district sums (same table, same year).
    agg: dict[str, dict[str, float]] = {}
    for o in ctx._obs:
        if o["indicator_id"] in ("pop.rural", "pop.urban") and o["period_label"] == pl and len(o["entity_id"]) == 6:
            p = o["entity_id"][:4]
            agg.setdefault(p, {}).setdefault(o["indicator_id"], 0)
            agg[p][o["indicator_id"]] += o["value"]
    for p, d in agg.items():
        unrecorded = p in no_urban and d.get("pop.urban", 0) == 0
        for ind, v in d.items():
            ctx.obs(ind, p, v, period_label=pl, period_start=ps, period_end=pe,
                    notes=province_residence_note(ind, unrecorded), **common)
    # Table 3: national rural and urban. GSIA counts the nomads as neither rural nor urban.
    rows = _optional_rows(ctx, path, sheets, "زونها", 15, "Table 3")
    p3 = _table_period(ctx, rows, "Table 3")
    residence, nomads = table3_residence(rows, lambda n: _province(m, n)) if p3 else ({}, None)
    if "AF" in residence:
        note = ("Settled population only. GSIA counts the nomadic (Kuchi) population as neither rural nor urban."
                if nomads == (0, 0) else None)
        l3, s3, e3 = solar_year_period(p3)
        for ind, v in zip(("pop.rural", "pop.urban"), residence["AF"]):
            ctx.obs(ind, "AF", _whole(v), period_label=l3, period_start=s3, period_end=e3, notes=note, **common)
    else:
        ctx.stat("table3_not_read")
    for p, d in agg.items():
        given = residence.get(p) if p3 == pl else None
        summed = (d.get("pop.rural", 0), d.get("pop.urban", 0))
        if given and tuple(_whole(x) for x in given) != tuple(_whole(x) for x in summed):
            ctx.finding("anomaly", "warning", f"GSIA district rows of {p} do not add up to the province in Table 3",
                        entity_id=p, district_sum=list(summed), table3=list(given))
    # Table 76: average household size and households.
    rows = _optional_rows(ctx, path, sheets, "اندازه خانوار", 8, "Table 76")
    p76 = _table_period(ctx, rows, "Table 76")
    province = lambda n: _province(m, n)  # noqa: E731
    households, nomad_hh = table76_households(rows, province) if p76 else ({}, None)
    if rows and p76 and not households:
        ctx.stat("table76_not_read")
    check = table76_check(rows, province) if p76 else None
    national_notes = household_notes(check, nomad_hh)
    if households_mismatch(check):
        # Kept as published. It is a question for GSIA.
        ctx.finding("anomaly", "warning", "GSIA Table 76: the provinces' households do not add up to GSIA's own totals",
                    entity_id="AF", indicator_id="pop.households", period=p76, provinces=check["provinces"],
                    province_sum=check["households"], total_of_provinces=check["total_households"],
                    national=_round(households.get("AF", (None, None))[1]), nomadic=_round(nomad_hh))
    for eid, (size, hh) in households.items():
        hh_note, size_note = national_notes if eid == "AF" else (GSIA_PROVINCE_NOTE, GSIA_PROVINCE_NOTE)
        l76, s76, e76 = solar_year_period(p76)
        when = dict(period_label=l76, period_start=s76, period_end=e76, methodology=GSIA_HOUSEHOLD_METHOD, **common)
        ctx.obs("pop.households", eid, _round(hh), notes=hh_note, **when)
        ctx.obs("pop.hh_size", eid, size, notes=size_note, **when)
        ctx.stat("table76_rows")


# ------------------------------------------------------------- WorldPop

WP_YEARS = (2000, 2005, 2010, 2015, 2020)
WP_URL = "https://data.worldpop.org/GIS/Population/Global_2000_2020_1km_UNadj/{y}/AFG/afg_ppp_{y}_1km_Aggregated_UNadj.tif"
WP_NATIONAL_BASIS = "WorldPop's own outline of Afghanistan (the whole grid)"
# The dataset's methodology speaks of district sums on COD-AB; the national row is not one, so it gets its own text.
WP_NATIONAL_METHOD = ("Random-forest dasymetric model, adjusted to UN WPP totals. National figure computed by this "
                      "site: the sum of every cell of the WorldPop grid for Afghanistan, not a sum inside COD-AB "
                      "boundaries.")


def fetch_worldpop(ctx: Ctx) -> list[Fetched]:
    out = []
    for y in WP_YEARS:
        out.append(download(WP_URL.format(y=y), raw_path("worldpop", f"afg_ppp_{y}_1km_Aggregated_UNadj.tif")))
    return out


def worldpop_national_note(gap: int) -> str:
    """The national WorldPop row is the whole grid; the provinces count only cells inside COD-AB. Say so."""
    note = ("Sum of every cell of the WorldPop grid for Afghanistan. WorldPop's outline of the country is not the "
            "COD-AB outline.")
    if gap > 0:
        note += (f" The 34 provinces, counted inside COD-AB boundaries, add up to {gap:,} fewer people. Those people "
                 "are in grid cells whose centre lies outside the COD-AB border line.")
    return note


def worldpop_national_labels(gap: int) -> dict[str, str]:
    """Method, boundary label and note of the national WorldPop row. All three say it is the whole grid, so none
    of them may speak of COD-AB zonal sums, as the district and province rows do."""
    return dict(methodology=WP_NATIONAL_METHOD, boundary_basis=WP_NATIONAL_BASIS, notes=worldpop_national_note(gap))


@connector("worldpop", fetch_worldpop)
def load_worldpop(ctx: Ctx) -> None:
    import geopandas as gpd
    import rasterio
    from rasterio.features import rasterize
    from shapely import wkb as _wkb

    register_indicators(ctx)
    rows = ctx.conn.execute("SELECT entity_id, ST_AsBinary(geom) g FROM geo.boundary WHERE is_primary AND level = 2").fetchall()
    ids = [r["entity_id"] for r in rows]
    geoms = [_wkb.loads(bytes(r["g"])) for r in rows]
    parent = {r["entity_id"]: r["parent_id"] for r in ctx.conn.execute("SELECT entity_id, parent_id FROM geo.entity")}
    labels = None
    for y in WP_YEARS:
        with rasterio.open(ctx.file(f"{y}_1km_Aggregated_UNadj.tif")) as src:
            arr = src.read(1).astype("float64")
            nod = src.nodata
            if labels is None:
                labels = rasterize(((g, i + 1) for i, g in enumerate(geoms)), out_shape=arr.shape,
                                   transform=src.transform, fill=0, dtype="int32", all_touched=False)
        arr[(arr < 0) | (arr == nod) | ~np.isfinite(arr)] = 0
        sums = np.bincount(labels.ravel(), weights=arr.ravel(), minlength=len(ids) + 1)
        pl, ps, pe = year_period(y)
        common = dict(period_label=pl, period_start=ps, period_end=pe, estimate_type="modeled", confidence="low",
                      verification_status="provisional", boundary_basis="COD-AB v04 applied to the WorldPop grid",
                      notes="Zonal sum of the WorldPop 1 km UN-adjusted grid computed by this site.")
        prov: dict[str, float] = {}
        for i, eid in enumerate(ids):
            v = float(sums[i + 1])
            ctx.obs("pop.modeled", eid, round(v), **common)
            prov[parent[eid]] = prov.get(parent[eid], 0) + v
        for p, v in prov.items():
            ctx.obs("pop.modeled", p, round(v), **common)
        # The national figure is WorldPop's whole grid, on its own outline of the country, not the COD-AB cells.
        national = round(float(arr.sum()))
        gap = national - sum(round(v) for v in prov.values())
        ctx.obs("pop.modeled", "AF", national, **dict(common, **worldpop_national_labels(gap)))
        ctx.stat("years")
