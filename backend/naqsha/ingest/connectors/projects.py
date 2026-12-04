"""Financing records of two development funders: the World Bank's projects list for Afghanistan and the
Asian Development Bank's activity file (IATI 2).

One record of a funder's list is one row of org.project. A row says what the funder reports about its own
financing: a status, dates, a commitment. It does not say that anything was built. Every row is national: the
World Bank list has no coordinates, and the places in the ADB file are approximate and are not read.

What is kept of each answer is only what the loader reads, written as a snapshot whose hash is the version's.
The ADB file names staff as contacts; that part is never read, and the downloaded file is deleted once the
snapshot is written. A snapshot is replaced only when a record changed: the day of the answer alone is not a
new version.

Amounts are in US dollars as both lists give them. A zero is "not given". An amount of a record that was never
approved is stored as proposed, not as a commitment. Amounts of different records are not added together.
"""
from __future__ import annotations

import calendar
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import astuple, dataclass, fields
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from ...stats.indicators import INDICATORS
from ..framework import Ctx, Fetched, check_shrink, connector, download, ensure_indicators, get_json, raw_path, \
    sha256_file, snapshot_json

COMMON = dict(estimate_type="administrative", confidence="medium", verification_status="verified",
              boundary_basis="National")
CENTS = Decimal("0.01")
USD = "USD"
SHOWN = 25                                  # records named in one finding; the count is always whole

# ------------------------------------------------------------ World Bank

WB_FUNDER = "World Bank"
WB_INDICATOR = "dev.wb_projects"
WB_FIELDS = ("id", "project_name", "status", "totalcommamt", "boardapprovaldate", "closingdate", "mjsector",
             "impagency", "lendinginstr", "url")
WB_ROWS = 500                               # one answer; the fetch fails if the list is longer
WB_API = "https://search.worldbank.org/api/v2/projects"
WB_QUERY = {"format": "json", "countrycode_exact": "AF", "rows": WB_ROWS, "fl": ",".join(WB_FIELDS)}
WB_STATUS = {"Pipeline": "pipeline", "Active": "active", "Closed": "closed", "Dropped": "cancelled"}
WB_COMMITTED = ("active", "closed")         # approved records; the amount of any other was only proposed
WB_PAGE = re.compile(r"https://projects\.worldbank\.org/[A-Za-z0-9/_-]+")
WB_ID = re.compile(r"P[0-9]{6}")
ISO_DAY = re.compile(r"(\d{4})-(\d{2})-(\d{2})(T[0-9:.]+(Z|[+-]\d{2}:?\d{2})?)?")
US_DAY = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})( .*)?")

# ------------------------------------------------------------ Asian Development Bank (IATI 2)

ADB_FUNDER = "Asian Development Bank"
ADB_INDICATOR = "dev.adb_activities"
MAX_XML_BYTES = 64 * 2**20
XML_ENCODING = re.compile(rb"""<\?xml[^>]*?encoding\s*=\s*["']([A-Za-z0-9._-]+)["']""")
ADB_PAGE = re.compile(r"https://www\.adb\.org/projects/\d{5}-\d{3}/main")
ROLE_IMPLEMENTING = "4"
TX_COMMITMENT, TX_DISBURSEMENT = "2", "3"
DAC_5_DIGIT = "1"                           # sector vocabulary of the OECD DAC purpose codes
# The lists below are copied from the IATI 2.03 code lists (iatistandard.org), not typed from memory.
IATI_STATUS = {"1": ("pipeline", "Pipeline/identification"), "2": ("active", "Implementation"),
               "3": ("finalisation", "Finalisation"), "4": ("closed", "Closed"), "5": ("cancelled", "Cancelled"),
               "6": ("suspended", "Suspended")}
IATI_DATES = {"1": "start_planned", "2": "start_actual", "3": "end_planned", "4": "end_actual"}
IATI_FINANCE = {"110": "Standard grant", "421": "Standard loan"}
DAC_SECTORS = {
    "13040": "STD control including HIV/AIDS",
    "14015": "Water resources conservation (including data collection)",
    "15110": "Public sector policy and administrative management",
    "15111": "Public finance management (PFM)",
    "21011": "Transport policy, planning and administration",
    "21023": "National road construction",
    "21030": "Rail transport",
    "23230": "Solar energy for centralised grids",
    "23630": "Electric power transmission and distribution (centralised grids)",
    "24010": "Financial policy and administrative management",
    "31130": "Agricultural land resources",
    "31140": "Agricultural water resources",
    "31161": "Food crop production",
    "31163": "Livestock",
    "43060": "Disaster Risk Reduction",
}


@dataclass(frozen=True)
class Row:
    source_ref: str
    funder: str
    title: str
    status: str
    status_source: str
    approved_on: date | None = None
    closing_on: date | None = None
    start_planned: date | None = None
    start_actual: date | None = None
    end_planned: date | None = None
    end_actual: date | None = None
    amount_usd: Decimal | None = None
    amount_basis: str | None = None
    disbursed_usd: Decimal | None = None
    last_disbursed_on: date | None = None
    instrument: str | None = None
    sectors: tuple[str, ...] = ()
    sector_codes: tuple[str, ...] = ()
    agency: str | None = None
    url: str | None = None


CONTENT = tuple(f.name for f in fields(Row))
STORED = ("project_key", "dataset_id", "version_id") + CONTENT


class Problems:
    """What a list says that the loader cannot use, gathered per kind so that one finding names them all."""

    def __init__(self) -> None:
        self.found: dict[str, list[str]] = {}

    def add(self, what: str, ref: str) -> None:
        self.found.setdefault(what, []).append(ref)

    def report(self, ctx: Ctx) -> None:
        for what, refs in self.found.items():
            ctx.finding("anomaly", "warning", f"{ctx.dataset_id}: {len(refs)} record(s) with {what}",
                        check="unusable_field", what=what, count=len(refs), records=refs[:SHOWN])


def _text(v: object) -> str | None:
    s = re.sub(r"\s+", " ", v).strip() if isinstance(v, str) else ""
    return s or None


def _day(v: object) -> date | None:
    """A day written as 2024-12-12, 2024-12-12T00:00:00Z, 2026-08-26T13:23:28+08:00 (the day as the text says it)
    or 6/30/2025 12:00:00 AM. Anything else is no date."""
    s = _text(v)
    if not s:
        return None
    try:
        if m := ISO_DAY.fullmatch(s):
            return date(int(m[1]), int(m[2]), int(m[3]))
        if m := US_DAY.fullmatch(s):
            return date(int(m[3]), int(m[1]), int(m[2]))
    except ValueError:
        return None
    return None


def _usd(v: object) -> Decimal | None:
    """An amount as the lists write it: '70,000,000', '14500000', '13136004.13'. Not a number is no amount."""
    s = (_text(v) or "").replace(",", "")
    if not re.fullmatch(r"-?\d+(\.\d+)?", s):
        return None
    try:
        return Decimal(s).quantize(CENTS)
    except InvalidOperation:
        return None


def _month(as_of: date) -> tuple[str, date, date]:
    return f"{as_of:%Y-%m}", as_of.replace(day=1), as_of.replace(day=calendar.monthrange(as_of.year, as_of.month)[1])


def _snapshot(listed: dict, dest: Path, url: str) -> Fetched:
    """Write the snapshot, unless the one on disk lists the very same records: then that one stands, date and all."""
    if dest.exists():
        try:
            kept = json.loads(dest.read_text())
        except (OSError, ValueError):
            kept = None
        if isinstance(kept, dict) and {**kept, "as_of": None} == {**listed, "as_of": None}:
            return Fetched(path=dest, sha256=sha256_file(dest), url=url)
    written = snapshot_json(listed, dest)
    return Fetched(path=written.path, sha256=written.sha256, url=url)


# ------------------------------------------------------------ fetching

def fetch_wb(ctx: Ctx) -> list[Fetched]:
    answer = get_json(WB_API, params=WB_QUERY)
    projects = answer.get("projects") if isinstance(answer, dict) else None
    if not isinstance(projects, dict) or str(answer.get("total")) != str(len(projects)):
        raise RuntimeError("the World Bank answer is not the whole list: "
                           f"{len(projects) if isinstance(projects, dict) else 'no'} records, total "
                           f"{answer.get('total') if isinstance(answer, dict) else 'not given'}")
    # Only the fields the loader reads are kept. The answer carries others unasked (a long abstract among them).
    listed = {str(key): {f: p[f] for f in WB_FIELDS if f in p} for key, p in sorted(projects.items())
              if isinstance(p, dict)}
    return [_snapshot(dict(as_of=date.today().isoformat(), projects=listed),
                      raw_path("worldbank", "projects_af.json"), ctx.dataset["url"])]


def fetch_adb(ctx: Ctx) -> list[Fetched]:
    url = ctx.dataset["url"]
    download_to = raw_path("adb", "iati-activities-af.xml")
    try:
        download(url, download_to, refresh=True)
        listed = read_iati(download_to)
    finally:
        download_to.unlink(missing_ok=True)     # the file names staff as contacts: it is not kept
    return [_snapshot(listed, raw_path("adb", "activities_af.json"), url)]


def _narrative(el: ET.Element | None) -> str | None:
    return _text(el.findtext("narrative")) if el is not None else None


def _code(el: ET.Element | None) -> str | None:
    return _text(el.get("code")) if el is not None else None


def read_iati(path: Path) -> dict:
    """What the loader reads of an IATI activity file, and nothing else of it.

    The file comes from the network, so it is read as data only: UTF-8, no document type and no entity
    declaration (the two ways an XML file can pull in other files or grow without end)."""
    if path.stat().st_size > MAX_XML_BYTES:
        raise ValueError("the activity file is larger than this loader reads")
    raw = path.read_bytes()
    declared = XML_ENCODING.match(raw.lstrip(b"\xef\xbb\xbf \t\r\n"))
    if declared and declared[1].lower() not in (b"utf-8", b"utf8"):
        raise ValueError("the activity file does not declare UTF-8")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("the activity file is not UTF-8") from exc
    if re.search(r"<!\s*(DOCTYPE|ENTITY)", text, re.IGNORECASE):
        raise ValueError("the activity file declares a document type or an entity; it is not read")
    root = ET.fromstring(raw)
    if root.tag != "iati-activities" or not (root.get("version") or "").startswith("2."):
        raise ValueError("not an IATI 2 activity file")
    generated = _day(root.get("generated-datetime"))
    if not generated:
        raise ValueError("the activity file does not say when it was generated")
    return dict(as_of=generated.isoformat(), activities=[_activity(a) for a in root.findall("iati-activity")])


def _activity(a: ET.Element) -> dict:
    """One activity, reduced. Contacts, places, results and documents are not read."""
    default = _text(a.get("default-currency"))
    committed, disbursed, last_paid, currencies = Decimal(0), None, None, set()
    commitments = unread = 0
    for tx in a.findall("transaction"):
        kind, value = _code(tx.find("transaction-type")), tx.find("value")
        if kind not in (TX_COMMITMENT, TX_DISBURSEMENT):
            continue                                # interest and repayments are not read
        amount = _usd(value.text) if value is not None else None
        if amount is None:
            unread += 1
            continue
        currencies.add(_text(value.get("currency")) or default or "")
        if kind == TX_COMMITMENT:
            committed, commitments = committed + amount, commitments + 1
            continue
        disbursed = (disbursed or Decimal(0)) + amount
        paid_on = tx.find("transaction-date")
        day = _day(paid_on.get("iso-date")) if paid_on is not None else None
        if amount != 0 and day and (last_paid is None or day > last_paid):
            last_paid = day
    pages = sorted({m[0] for d in a.findall("document-link") if (m := ADB_PAGE.match(d.get("url") or ""))})
    return dict(
        ref=_text(a.findtext("iati-identifier")), title=_narrative(a.find("title")),
        status=_code(a.find("activity-status")),
        dates={d.get("type"): d.get("iso-date") for d in a.findall("activity-date") if d.get("type")},
        finance=_code(a.find("default-finance-type")),
        sectors=[dict(code=s.get("code"), vocabulary=s.get("vocabulary")) for s in a.findall("sector")],
        agencies=[n for o in a.findall("participating-org") if o.get("role") == ROLE_IMPLEMENTING
                  if (n := _narrative(o))],
        currencies=sorted(currencies), commitments=commitments, committed=str(committed),
        disbursed=None if disbursed is None else str(disbursed),
        last_disbursed_on=last_paid.isoformat() if last_paid else None,
        unread_amounts=unread, page=pages[0] if len(pages) == 1 else None)


# ------------------------------------------------------------ reading the snapshots

def _listed(ctx: Ctx, name: str, part: str, of: type) -> tuple[date, object] | None:
    try:
        snap = json.loads(ctx.file(name).read_text())
    except ValueError:
        snap = None
    as_of = _day(snap.get("as_of")) if isinstance(snap, dict) else None
    if not as_of or not isinstance(snap.get(part), of):
        ctx.finding("anomaly", "critical", f"{ctx.dataset_id}: the fetched list cannot be read", check="unreadable_list")
        return None
    return as_of, snap[part]


def wb_rows(ctx: Ctx, projects: dict) -> list[Row]:
    rows, bad = [], Problems()
    for key, p in projects.items():
        ref, title = _text(p.get("id")), _text(p.get("project_name"))
        if not ref or ref != key or not WB_ID.fullmatch(ref) or not title:
            bad.add("no usable identifier or name (left out)", str(key)[:40])
            continue
        said = _text(p.get("status")) or "not stated"
        status = WB_STATUS.get(said, "unknown")
        amount = _usd(p.get("totalcommamt"))
        if p.get("totalcommamt") not in (None, "") and amount is None:
            bad.add("an amount that is not a number (stored without an amount)", ref)
        if status == "unknown":
            bad.add(f"a status this loader does not know, {said!r} (stored as unknown, without an amount)", ref)
            amount = None
        if amount is not None and amount <= 0:
            amount = None                           # the list writes 0 where it has no amount
        approved, closing = _day(p.get("boardapprovaldate")), _day(p.get("closingdate"))
        for field_name, got in (("boardapprovaldate", approved), ("closingdate", closing)):
            if _text(p.get(field_name)) and not got:
                bad.add(f"a {field_name} that is not a date (stored without it)", ref)
        sectors = tuple(dict.fromkeys(n for s in (p.get("mjsector") or []) if isinstance(s, dict)
                                      if (n := _text(s.get("Name")))))
        page = _text(p.get("url"))
        rows.append(Row(source_ref=ref, funder=WB_FUNDER, title=title, status=status, status_source=said,
                        approved_on=approved, closing_on=closing, amount_usd=amount,
                        amount_basis=None if amount is None else "commitment" if status in WB_COMMITTED else "proposed",
                        instrument=_text(p.get("lendinginstr")), sectors=sectors, agency=_text(p.get("impagency")),
                        url=page if page and WB_PAGE.fullmatch(page) else None))
    bad.report(ctx)
    return rows


def adb_rows(ctx: Ctx, activities: list) -> list[Row]:
    rows, bad, seen = [], Problems(), set()
    for a in activities:
        ref, title = (_text(a.get("ref")), _text(a.get("title"))) if isinstance(a, dict) else (None, None)
        if not ref or not title or ref in seen:
            bad.add("no usable identifier or title, or an identifier listed twice (left out)", str(ref)[:60])
            continue
        seen.add(ref)
        status, said = IATI_STATUS.get(a.get("status"), ("unknown", f"code {a.get('status')}"))
        if status == "unknown":
            bad.add(f"a status code this loader does not know, {a.get('status')!r} (stored as unknown)", ref)
        dates = {}
        for code, day in (a.get("dates") or {}).items():
            if code in IATI_DATES and _day(day):
                dates[IATI_DATES[code]] = _day(day)
            else:
                bad.add("a date this loader cannot read (stored without it)", ref)
        amount = disbursed = last_paid = None
        if a.get("currencies") not in ([], [USD]):
            bad.add("amounts in a currency other than US dollars (stored without amounts)", ref)
        else:
            amount = _usd(a.get("committed")) if a.get("commitments") else None
            disbursed, last_paid = _usd(a.get("disbursed")), _day(a.get("last_disbursed_on"))
            if a.get("unread_amounts"):
                bad.add("a commitment or disbursement that is not a number (left out of its sum)", ref)
        if amount is not None and amount <= 0:
            amount = None
        names, codes = [], []
        for s in a.get("sectors") or []:
            code = _text(s.get("code")) if isinstance(s, dict) else None
            if not code or s.get("vocabulary") not in (None, DAC_5_DIGIT):
                continue                            # the funder's own sector lists are not read
            codes.append(code)
            if code in DAC_SECTORS:
                names.append(DAC_SECTORS[code])
            else:
                bad.add(f"sector code {code}, which has no name in this loader (the code is kept)", ref)
        finance = a.get("finance")
        page = _text(a.get("page"))
        rows.append(Row(source_ref=ref, funder=ADB_FUNDER, title=title, status=status, status_source=said,
                        amount_usd=amount, amount_basis=None if amount is None else "commitment",
                        disbursed_usd=disbursed, last_disbursed_on=last_paid if disbursed is not None else None,
                        instrument=IATI_FINANCE.get(finance), sectors=tuple(dict.fromkeys(names)),
                        sector_codes=tuple(dict.fromkeys(codes)),
                        agency="; ".join(dict.fromkeys(n for n in (a.get("agencies") or []) if _text(n))) or None,
                        url=page if page and ADB_PAGE.fullmatch(page) else None, **dates))
    bad.report(ctx)
    return rows


# ------------------------------------------------------------ storing

def _amount_words(basis: str | None, amount: Decimal | None) -> str:
    return f"{basis} of US$ {amount:,.2f}" if amount is not None else "no amount"


def _report_changes(ctx: Ctx, rows: list[Row]) -> None:
    """Tell the reviewer what a new list changes: which records are new, gone, or have another status or amount."""
    was = {r["source_ref"]: r for r in ctx.conn.execute(
        "SELECT source_ref, title, status, status_source, amount_usd, amount_basis FROM org.project WHERE dataset_id=%s",
        (ctx.dataset_id,)).fetchall()}
    if not was:
        return
    now = {r.source_ref: r for r in rows}
    new = [f"{r.source_ref}: {r.title} ({r.status_source})" for ref, r in now.items() if ref not in was]
    gone = [f"{ref}: {r['title']} ({r['status_source']})" for ref, r in was.items() if ref not in now]
    status = [f"{ref}: {r.title}: {was[ref]['status_source']} to {r.status_source}" for ref, r in now.items()
              if ref in was and (was[ref]["status"], was[ref]["status_source"]) != (r.status, r.status_source)]
    amount = [f"{ref}: {r.title}: {_amount_words(was[ref]['amount_basis'], was[ref]['amount_usd'])} to "
              f"{_amount_words(r.amount_basis, r.amount_usd)}" for ref, r in now.items()
              if ref in was and (was[ref]["amount_usd"], was[ref]["amount_basis"]) != (r.amount_usd, r.amount_basis)]
    for what, severity, found in (("changed status", "warning", status), ("have another amount", "warning", amount),
                                  ("are new in the list", "info", new), ("left the list", "warning", gone)):
        if found:
            ctx.finding("changed_dataset", severity, f"{ctx.dataset_id}: {len(found)} record(s) {what}",
                        check="project_changes", what=what, count=len(found), records=found[:SHOWN])


def store(ctx: Ctx, rows: list[Row]) -> None:
    """Replace the dataset's records with the list's. A changed or dropped row goes to meta.row_history first."""
    _report_changes(ctx, rows)
    with ctx.conn.cursor() as cur:
        before = cur.execute("SELECT count(*) n FROM org.project WHERE dataset_id=%s", (ctx.dataset_id,)).fetchone()["n"]
        check_shrink(ctx, "project records", before, len(rows))
        cur.execute("CREATE TEMP TABLE _project_in (LIKE org.project) ON COMMIT DROP")
        with cur.copy(f"COPY _project_in ({', '.join(STORED)}) FROM STDIN") as cp:
            for row in rows:
                cp.write_row([f"{ctx.dataset_id}|{row.source_ref}", ctx.dataset_id, ctx.version_id]
                             + [list(v) if isinstance(v, tuple) else v for v in astuple(row)])
        dropped = cur.execute("DELETE FROM org.project t WHERE t.dataset_id=%s AND NOT EXISTS "
                              "(SELECT 1 FROM _project_in i WHERE i.project_key=t.project_key)", (ctx.dataset_id,)).rowcount
        same = cur.execute(f"""SELECT count(*) n FROM org.project t JOIN _project_in i USING (project_key)
                               WHERE ({', '.join('t.' + c for c in CONTENT)}) IS NOT DISTINCT FROM
                                     ({', '.join('i.' + c for c in CONTENT)})""").fetchone()["n"]
        cur.execute(f"""INSERT INTO org.project ({', '.join(STORED)}) SELECT {', '.join(STORED)} FROM _project_in
                        ON CONFLICT (project_key) DO UPDATE SET {', '.join(f'{c}=EXCLUDED.{c}' for c in STORED[2:])}
                        WHERE ({', '.join('org.project.' + c for c in CONTENT)}) IS DISTINCT FROM
                              ({', '.join('EXCLUDED.' + c for c in CONTENT)})""")
        cur.execute("DROP TABLE _project_in")
    kept_before = before - dropped
    ctx.stats.update(project_rows=len(rows), project_rows_unchanged=same,
                     project_rows_changed=kept_before - same, project_rows_new=len(rows) - kept_before,
                     project_rows_dropped=dropped)


def _count(ctx: Ctx, indicator: str, rows: list[Row], as_of: date, what: str) -> None:
    """How many records the list has, and how many in each status. A count of records, never a sum of money."""
    pl, ps, pe = _month(as_of)
    note = f"{what} in the funder's list as it stood on {as_of.isoformat()}, whatever their status."
    by_status: dict[str, int] = {}
    for r in rows:
        by_status[r.status] = by_status.get(r.status, 0) + 1
    ctx.obs(indicator, "AF", len(rows), period_label=pl, period_start=ps, period_end=pe, notes=note, **COMMON)
    for status, n in sorted(by_status.items()):
        ctx.obs(indicator, "AF", n, period_label=pl, period_start=ps, period_end=pe, disagg=status, notes=note, **COMMON)


@connector("wb_projects", fetch_wb)
def load_wb_projects(ctx: Ctx) -> None:
    ensure_indicators(ctx.conn, [i for i in INDICATORS if i["indicator_id"] == WB_INDICATOR])
    listed = _listed(ctx, "projects_af.json", "projects", dict)
    if not listed:
        return
    rows = wb_rows(ctx, listed[1])
    _count(ctx, WB_INDICATOR, rows, listed[0], "Projects")
    store(ctx, rows)


@connector("adb_iati", fetch_adb)
def load_adb_activities(ctx: Ctx) -> None:
    ensure_indicators(ctx.conn, [i for i in INDICATORS if i["indicator_id"] == ADB_INDICATOR])
    listed = _listed(ctx, "activities_af.json", "activities", list)
    if not listed:
        return
    rows = adb_rows(ctx, listed[1])
    _count(ctx, ADB_INDICATOR, rows, listed[0], "Grants and loans")
    store(ctx, rows)
