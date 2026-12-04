"""Data fixes for OCHA 3W, OCHA disaster incidents and IOM DTM. Pure tests: no database, no archived files.

The small CSV files below copy the layout of the real source files (HXL rows included) and real rows from them:
IOM's Chinarto/Gizab codes, Khulm's older code AF2110, OCHA's Sharak-e-Hayratan (AF2116), the Darwaz rows, the
blank flood row and the month-first/day-first date blocks of the 2026 disaster file."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from naqsha.ingest import registry
from naqsha.ingest.connectors import humanitarian as h
from naqsha.ingest.framework import Ctx, Fetched
from naqsha.stats.indicators import INDICATORS

# A slice of geo.entity (COD-AB v04): entity_id -> (parent_id, name_en, level).
UNITS: h.Units = {
    "AF": (None, "Afghanistan", 0),
    "AF17": ("AF", "Badakhshan", 1), "AF1722": ("AF17", "Darwaz", 2), "AF1727": ("AF17", "Darwaz-e-Balla", 2),
    "AF20": ("AF", "Samangan", 1), "AF2008": ("AF20", "Khulm", 2),
    "AF21": ("AF", "Balkh", 1), "AF2101": ("AF21", "Mazar-e-Sharif", 2), "AF2109": ("AF21", "Dawlat Abad", 2),
    "AF2116": ("AF21", "Chahi", 2),
    "AF25": ("AF", "Uruzgan", 1), "AF2503": ("AF25", "Chorah", 2), "AF2506": ("AF25", "Gizab", 2),
    "AF2507": ("AF25", "Chinarto", 2),
    "AF30": ("AF", "Helmand", 1), "AF3004": ("AF30", "Gereshk", 2), "AF3014": ("AF30", "Nahr-e-Saraj", 2),
    "AF3015": ("AF30", "Babaji", 2),
    "AF32": ("AF", "Herat", 1), "AF3214": ("AF32", "Shindand", 2), "AF3217": ("AF32", "Zerekoh", 2),
    "AF3218": ("AF32", "Pusht-e-koh", 2), "AF3219": ("AF32", "Kohezor", 2), "AF3220": ("AF32", "Zawal", 2),
}
DASHES = ("—", "–")


# ------------------------------------------------------------ the crosswalk

def test_crosswalk_has_every_old_district_and_every_renumbered_unit():
    assert len(h.PRE_V04_DISTRICTS) == 400
    assert len(h._V04_FROM_OLD) == 59
    assert set(h._V04_FROM_OLD.values()) <= set(h.PRE_V04_DISTRICTS)
    split = [c for c in h.PRE_V04_DISTRICTS if len(h.pre_v04_parts(c)) > 1]
    assert len(split) == 44
    assert len(set(h._V04_FROM_OLD.values())) == 46          # the 44 split districts and the AF2506/AF2507 swap


def test_every_old_district_has_one_carrier_and_no_two_share_it():
    carriers = {c: h.pre_v04_carrier(c) for c in h.PRE_V04_DISTRICTS}
    assert None not in carriers.values()
    assert len(set(carriers.values())) == len(carriers)


def test_uruzgan_swap_and_split_parts():
    assert h.PRE_V04_DISTRICTS["AF2506"] == "Chinarto" and h.PRE_V04_DISTRICTS["AF2507"] == "Gizab"
    assert h.pre_v04_carrier("AF2506") == "AF2507"
    assert h.pre_v04_carrier("AF2507") == "AF2506"
    assert h.pre_v04_parts("AF3214") == ("AF3214", "AF3217", "AF3218", "AF3219", "AF3220")
    assert h.pre_v04_parts("AF3004") == ("AF3004", "AF3014", "AF3015")
    assert h.pre_v04_parts("AF2109") == ("AF2109", "AF2116")      # v04 Chahi was carved out of Dawlat Abad
    assert h.pre_v04_carrier("AF2116") is None                    # OCHA's Sharak-e-Hayratan is not on the list
    assert h.pre_v04_carrier("AF2110") is None


def test_names_fit_spelling_variants_but_not_other_districts():
    assert h._fits("Chorah", ["Chora"])
    assert h._fits("Chora / Chinarto", ["Chora"])
    assert not h._fits("Darwaz-e-Payin", ["Darwaz-e-Balla"])
    assert not h._fits("Gizab", ["Chinarto"])


def test_coded_on_v04_needs_a_code_that_exists_only_in_v04():
    assert not h.coded_on_v04({("AF2506", "Chinarto"), ("AF2506", "Gizab"), ("AF3214", "Shindand")}, UNITS)
    assert h.coded_on_v04({("AF3217", "Zerekoh")}, UNITS)
    assert not h.coded_on_v04({("AF2116", "Sharak-e-Hayratan")}, UNITS)


# ------------------------------------------------------------ placing one row

@pytest.mark.parametrize("code,name,prov,district,province,kind", [
    ("AF2506", "Chinarto", "AF25", "AF2507", "AF25", "renumbered"),
    ("AF2507", "Gizab", "AF25", "AF2506", "AF25", "renumbered"),
    ("AF2506", "Gizab", "AF25", "AF2506", "AF25", "v04"),
    ("AF2110", "Khulm", "AF21", "AF2008", "AF20", "renumbered"),
    ("AF2008", "Khulm", "AF20", "AF2008", "AF20", "same"),
    ("AF2116", "Sharak-e-Hayratan", "AF21", None, "AF21", "no_district"),
    ("AF1722", "Darwaz-e-Payin", "AF17", "AF1722", "AF17", "same"),
    ("AF1727", "Darwaz-e-Payin", "AF17", "AF1727", "AF17", "name_conflict"),
    ("AF2503", "Chorah", "AF25", "AF2503", "AF25", "same"),
    ("AF2503", "Qala-e-Kah", "AF25", "AF2503", "AF25", "name_conflict"),
    ("AF3214", "Shindand", "AF32", "AF3214", "AF32", "split"),
    ("AF3004", "Nahr-e-Saraj", "AF30", "AF3004", "AF30", "split"),
    ("AF9999", "Nowhere", "AF25", None, "AF25", "unknown"),
    ("AF2110", "Mazar", "AF21", None, "AF21", "unknown"),
    ("", "", "", None, None, "no_code"),
])
def test_place_district(code, name, prov, district, province, kind):
    p = h.place_district(code, name, prov, UNITS)
    assert (p.district, p.province, p.kind) == (district, province, kind)


def test_v04_coded_rows_stay_on_their_code():
    p = h.place_district("AF2116", "Chahi", "AF21", UNITS, v04=True)
    assert (p.district, p.kind) == ("AF2116", "v04")
    # In a v04 file the code of a split district names only the part that kept it, so it is not a 'split' value.
    p = h.place_district("AF3214", "Shindand", "AF32", UNITS, v04=True)
    assert (p.district, p.kind, p.parts) == ("AF3214", "v04", ())
    assert h.place_note(p, "IOM", UNITS) is None


def test_split_value_stays_on_the_carrier_with_its_parts_named():
    p = h.place_district("AF3214", "Shindand", "AF32", UNITS)
    assert p.district == "AF3214" and p.parts == ("AF3214", "AF3217", "AF3218", "AF3219", "AF3220")
    note = h.place_note(p, "IOM", UNITS)
    assert note == ("IOM reports the former district of Shindand (code AF3214, from before COD-AB v04). COD-AB v04 "
                    "split it into Shindand, Zerekoh, Pusht-e-koh, Kohezor and Zawal. The figure covers all of them.")
    assert h.place_note(p, "OCHA", UNITS, incident=True).endswith(
        "The incident may be in any of them; the map shows it in Shindand.")
    assert h.place_basis(p, "IOM") == ("Former district from before COD-AB v04, as published by IOM; "
                                       "it covers several v04 districts")


def test_notes_and_labels_say_where_the_figure_comes_from():
    khulm = h.place_district("AF2110", "Khulm", "AF21", UNITS)
    assert h.place_note(khulm, "IOM", UNITS) == ("IOM lists Khulm under Balkh with an older code, AF2110. "
                                                 "In COD-AB v04 it is Khulm (AF2008), in Samangan.")
    chinarto = h.place_district("AF2506", "Chinarto", "AF25", UNITS)
    assert h.place_note(chinarto, "OCHA", UNITS) == (
        "OCHA lists Chinarto with code AF2506, its code before COD-AB v04. In COD-AB v04 it is Chinarto (AF2507).")
    darwaz = h.place_district("AF1722", "Darwaz-e-Balla", "AF17", UNITS)
    assert h.place_note(darwaz, "IOM", UNITS) == (
        "IOM names this district 'Darwaz-e-Balla', but on the district list it uses, code AF1722 is "
        "Darwaz-e-Payin (Darwaz in COD-AB v04). The figure stays on the code IOM gives.")
    same = h.place_district("AF2008", "Khulm", "AF20", UNITS)
    assert h.place_note(same, "IOM", UNITS) is None
    assert h.place_basis(same, "IOM") == "District list from before COD-AB v04, as published by IOM; same district in v04"
    assert h.place_basis(h.place_district("AF2506", "Gizab", "AF25", UNITS), "IOM") == \
        "COD-AB v04 district code, as published by IOM"
    for p in (khulm, chinarto, darwaz, same):
        assert h.place_basis(p, "OCHA") != "COD-AB v04"


def test_two_source_codes_on_one_district_are_held_back():
    rows = [dict(DIST_CODE="AF2008", DISTRICT="Khulm", PROV_CODE="AF20"),
            dict(DIST_CODE="AF2110", DISTRICT="Khulm", PROV_CODE="AF21"),
            dict(DIST_CODE="AF2506", DISTRICT="Chinarto", PROV_CODE="AF25")]
    places = h._place_rows(rows, "DIST_CODE", "DISTRICT", UNITS, False)
    assert [(p.district, p.province, p.kind) for p in places] == [
        (None, "AF20", "clash"), (None, "AF21", "clash"), ("AF2507", "AF25", "renumbered")]


# ------------------------------------------------------------ 3W sector labels

@pytest.mark.parametrize("name,code,label", [
    ("Operatioanl Presence: Water, Sanitation & Hygiene", "WASH_OP", "Water, Sanitation & Hygiene"),
    ("Operational Presence: Health", "HEALTH_OP", "Health"),
    ("Education in Emergencies", "EDUCATION_OP", "Education in Emergencies"),
    ("", "FSAC_OP", "FSAC_OP"),
])
def test_sector_label(name, code, label):
    assert h.sector_label(name, code) == label


# ------------------------------------------------------------ incident dates

LATEST = date(2026, 8, 31)


def test_dates_follow_the_block_they_are_written_in():
    values = ["1/22/2026", "4/29/2026", "1/2/2026", "1/3/2026", "31/03/2026", "01/04/2026", "05/04/2026",
              "22/04/2026", "5/5/2026", "03-11-2025"]
    dates, unsure = h.parse_incident_dates(values, latest=LATEST)
    assert dates == [date(2026, 1, 22), date(2026, 4, 29), date(2026, 1, 2), date(2026, 1, 3), date(2026, 3, 31),
                     date(2026, 4, 1), date(2026, 4, 5), date(2026, 4, 22), date(2026, 5, 5), date(2025, 11, 3)]
    assert unsure == []


def test_an_ambiguous_date_looks_ahead_when_nothing_before_is_sure():
    dates, unsure = h.parse_incident_dates(["1/2/2026", "1/22/2026"], latest=LATEST)
    assert dates == [date(2026, 1, 2), date(2026, 1, 22)] and unsure == []
    dates, _ = h.parse_incident_dates(["01/02/2026", "22/04/2026"], latest=LATEST)
    assert dates[0] == date(2026, 2, 1)


def test_a_date_never_lands_in_the_future():
    dates, unsure = h.parse_incident_dates(["4/29/2026", "9/8/2026"], latest=LATEST)
    assert dates == [date(2026, 4, 29), date(2026, 8, 9)] and unsure == [1]
    dates, unsure = h.parse_incident_dates(["09/08/2026"], latest=LATEST)
    assert dates == [date(2026, 8, 9)] and unsure == [0]


def test_disaster_note_wording():
    n = h.disaster_notes
    assert n(("renumbered", "AF2110", "Khulm", "AF2008"), 1, UNITS) == \
        "Includes 1 incident OCHA lists as Khulm with an older code, AF2110."
    assert n(("moved_out", "AF2110", "Khulm", "AF20"), 1, UNITS) == (
        "OCHA lists 1 more incident under this province: Khulm (code AF2110). "
        "It is counted in Samangan, where COD-AB v04 places Khulm.")
    assert n(("moved_in", "AF2110", "Khulm", "AF21"), 2, UNITS) == (
        "Includes 2 incidents OCHA lists as Khulm under Balkh (code AF2110). COD-AB v04 places Khulm in this province.")
    assert n(("no_code", "province or district", "flood / flash flood on 5 April 2026, 91 people affected"), 1,
             UNITS) == ("Includes 1 incident OCHA gives without a province or district: "
                        "flood / flash flood on 5 April 2026, 91 people affected.")
    assert n(("name_conflict", "AF1722", "Darwaz-e-Balla", "Darwaz-e-Payin", "AF1722"), 1, UNITS) == (
        "Includes 1 incident OCHA names 'Darwaz-e-Balla' but codes AF1722, which is Darwaz-e-Payin (Darwaz in "
        "COD-AB v04) on the district list OCHA uses. Counted here by the code, as published.")


# ------------------------------------------------------------ the loaders, on small copies of the real files

class _Cur:
    def __init__(self, log: list):
        self.log = log

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql: str, params=None):
        self.log.append((" ".join(sql.split()), params))
        return self


class _Conn:
    """Records the SQL a loader sends. Reading from it fails: the loaders here must not need the database."""

    def __init__(self):
        self.log: list = []

    def cursor(self):
        return _Cur(self.log)

    def execute(self, sql, params=None):
        raise AssertionError("no database in these tests")


@pytest.fixture()
def offline(monkeypatch):
    monkeypatch.setattr(h, "_v04_units", lambda ctx: UNITS)
    monkeypatch.setattr(h, "_indicators", lambda ctx, *d: None)


def _run(loader, dataset_id: str, paths: list[Path]) -> tuple[Ctx, list]:
    conn = _Conn()
    ctx = Ctx(conn=conn, dataset=dict(dataset_id=dataset_id, url="https://example.invalid", methodology=None),
              run_id=0, files=[Fetched(path=p, sha256="x") for p in paths], version_id=0)
    loader(ctx)
    return ctx, conn.log


def _obs(ctx: Ctx) -> dict:
    out = {}
    for o in ctx._obs:
        key = (o["indicator_id"], o["entity_id"], o["disagg"], o["period_label"])
        assert key not in out, key
        out[key] = o
    return out


def _text(o: dict) -> str:
    return f"{o['boundary_basis']} {o['notes'] or ''}"


DTM_HEAD = ("id,operation,admin0Name,admin0Pcode,admin1Name,admin1Pcode,admin2Name,admin2Pcode,adminLevel,"
            "numPresentIdpInd,reportingDate,yearReportingDate,monthReportingDate,roundNumber,displacementReason,"
            "numberMales,numberFemales,idpOriginAdmin1Name,idpOriginAdmin1Pcode,assessmentType,operationStatus")


def _dtm_row(op, a1, p1, a2, p2, level, n, day, reason="Conflict"):
    return f",{op},Afghanistan,AFG,{a1},{p1},{a2},{p2},{level},{n},{day}T00:00:00,{day[:4]},1,1,{reason},,,,,BA,Active"


def test_dtm_puts_each_figure_on_its_v04_district(tmp_path, offline):
    ret, cma = "Returns and displacement in Afghanistan", "Climate and mobility in Afghanistan"
    rows = [DTM_HEAD,
            _dtm_row(ret, "", "", "", "", 0, 900, "2022-12-31"),
            _dtm_row(ret, "Balkh", "AF21", "", "", 1, 500, "2022-12-31"),
            _dtm_row(ret, "Uruzgan", "AF25", "", "", 1, 400, "2022-12-31"),
            _dtm_row(ret, "Uruzgan", "AF25", "Chinarto", "AF2506", 2, 300, "2022-12-31"),
            _dtm_row(ret, "Uruzgan", "AF25", "Chinarto", "AF2506", 2, 81, "2022-12-31", "Natural disaster"),
            _dtm_row(ret, "Uruzgan", "AF25", "Gizab", "AF2507", 2, 19, "2022-12-31"),
            _dtm_row(ret, "Balkh", "AF21", "Khulm", "AF2110", 2, 70, "2022-12-31"),
            _dtm_row(ret, "Balkh", "AF21", "Sharak-e-Hayratan", "AF2116", 2, 30, "2022-12-31"),
            _dtm_row(ret, "Herat", "AF32", "Shindand", "AF3214", 2, 12, "2022-12-31"),
            _dtm_row(cma, "", "", "", "", 0, 2101357, "2026-01-31", "No reason for displacement reported"),
            _dtm_row(cma, "", "", "", "", 0, 960565, "2026-01-31", "Natural Disaster"),
            _dtm_row(cma, "Samangan", "AF20", "Khulm", "AF2008", 2, 44, "2026-01-31")]
    path = tmp_path / "dtm_admin0-2.csv"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    ctx, _ = _run(h.load_dtm, "iom.dtm", [path])
    obs = _obs(ctx)
    get = lambda i, e, p: obs[(i, e, "total", p)]["value"]          # noqa: E731
    assert get("disp.idps", "AF2507", "2022-12") == 381               # IOM's Chinarto (AF2506) on v04 Chinarto
    assert get("disp.idps", "AF2506", "2022-12") == 19                # IOM's Gizab (AF2507) on v04 Gizab
    assert get("disp.idps", "AF2008", "2022-12") == 70                # Khulm's older code AF2110
    assert ("disp.idps", "AF2116", "total", "2022-12") not in obs     # Sharak-e-Hayratan is not Chahi
    assert get("disp.idps", "AF21", "2022-12") == 500                 # IOM's own province figure, unchanged
    assert get("disp.idps", "AF", "2022-12") == 900
    assert "Sharak-e-Hayratan (code AF2116)" in obs[("disp.idps", "AF21", "total", "2022-12")]["notes"]
    assert "includes Khulm (IOM code AF2110)" in obs[("disp.idps", "AF21", "total", "2022-12")]["notes"]
    shindand = obs[("disp.idps", "AF3214", "total", "2022-12")]
    assert shindand["value"] == 12 and "Zerekoh, Pusht-e-koh, Kohezor and Zawal" in shindand["notes"]
    # The Climate and Mobility rounds are their own indicator, as a total readers can reach.
    assert get("disp.idps_cma", "AF", "2026-01") == 3061922
    assert get("disp.idps_cma", "AF2008", "2026-01") == 44
    assert not [k for k in obs if k[2] != "total"]
    assert not [k for k in obs if k[0] == "disp.idps" and k[3] == "2026-01"]
    for o in obs.values():
        assert o["boundary_basis"] != "COD-AB v04"
        assert not any(d in _text(o) for d in DASHES)


def test_dtm_round_with_two_codes_on_one_district_leaves_it_out(tmp_path, offline):
    ret = "Returns and displacement in Afghanistan"
    rows = [DTM_HEAD,
            _dtm_row(ret, "Samangan", "AF20", "Khulm", "AF2008", 2, 10, "2021-06-30"),
            _dtm_row(ret, "Balkh", "AF21", "Khulm", "AF2110", 2, 20, "2021-06-30")]
    path = tmp_path / "dtm_admin0-2.csv"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    ctx, _ = _run(h.load_dtm, "iom.dtm", [path])
    assert not [k for k in _obs(ctx) if k[1] == "AF2008"]
    assert any("left out" in f["title"] for f in ctx.findings)


THREE_W_HEAD = ("REGION,PROVINCE,PROV_CODE,DISTRICT,DIST_CODE,ORG_ACRONYM,ORG_NAME,ORG_TYPE,CLUSTER_SECTOR_CODE,"
                "CLUSTER_SECTOR_NAME,Question\n"
                "#region+name,#adm1+name,#adm1+code,#adm2+name,#adm2+code,#org +acronym,#org +name,#org +type +name,"
                "#sector +cluster +code,#sector +cluster +name,\n")


def _3w_row(prov, pcode, dist, dcode, org, sector_code, sector):
    return f"Region,{prov},{pcode},{dist},{dcode},{org},{org} Org,National NGO,{sector_code},\"{sector}\",OP\n"


def test_3w_partners_and_presence_follow_the_crosswalk(tmp_path, offline):
    wash = "Operatioanl Presence: Water, Sanitation & Hygiene"
    body = (_3w_row("Uruzgan", "AF25", "Chinarto", "AF2506", "AAA", "WASH_OP", wash)
            + _3w_row("Uruzgan", "AF25", "Gizab", "AF2507", "BBB", "HEALTH_OP", "Operational Presence: Health")
            + _3w_row("Uruzgan", "AF25", "Gizab", "AF2507", "CCC", "HEALTH_OP", "Operational Presence: Health")
            + _3w_row("Balkh", "AF21", "Sharak-e-Hayratan", "AF2116", "DDD", "HEALTH_OP",
                      "Operational Presence: Health")
            + _3w_row("Balkh", "AF21", "Mazar-e-Sharif", "AF2101", "EEE", "HEALTH_OP", "Operational Presence: Health"))
    path = tmp_path / "3w_presence_2026q2.csv"
    path.write_text(THREE_W_HEAD + body, encoding="utf-8")
    ctx, log = _run(h.load_3w, "ocha.3w", [path])
    obs = _obs(ctx)
    get = lambda e, d="total": obs[("org.partners", e, d, "2026-Q2")]["value"]     # noqa: E731
    assert get("AF2507") == 1 and get("AF2506") == 2
    assert ("org.partners", "AF2116", "total", "2026-Q2") not in obs
    assert get("AF21") == 2 and get("AF") == 5
    assert get("AF2507", "sector:Water, Sanitation & Hygiene") == 1
    assert not [k for k in obs if "Operat" in k[2]]
    assert "Sharak-e-Hayratan (code AF2116)" in obs[("org.partners", "AF21", "total", "2026-Q2")]["notes"]
    assert "In COD-AB v04 it is Chinarto (AF2507)" in obs[("org.partners", "AF2507", "total", "2026-Q2")]["notes"]
    presence = {(p[0], p[1], p[2]): json.loads(p[5]) for sql, p in log if sql.startswith("INSERT INTO org.presence")}
    assert set(presence) == {("aaa", "AF2507", "Water, Sanitation & Hygiene"), ("bbb", "AF2506", "Health"),
                             ("ccc", "AF2506", "Health"), ("ddd", "AF21", "Health"), ("eee", "AF2101", "Health")}
    assert presence[("ddd", "AF21", "Health")]["source_code"] == "AF2116"
    assert presence[("eee", "AF2101", "Health")] == {}
    for o in obs.values():
        assert o["boundary_basis"] != "COD-AB v04"


DIS_HEAD = ("REGION,PROV_CODE,PROV_NAME,DIST_CODE,DIST_NAME,INC_DATE,INC_TYPE,Persons_killed,Persons_injured,"
            "Families_affected,Individuals_affected,Houses_damaged,Houses_destroyed\n"
            "#adm1 +name +en,#adm2 +code,#adm2 +name +en,#adm3 +code,#adm3 +name +en,#cause +date,#cause +type,"
            "#affected +killed +num,#affected +injured +num,#affected +families +num,#affected +individuals +num,"
            "#damaged+houses+num,#destroyed+houses+num\n")


def test_disasters_count_every_incident_and_read_dates_by_block(tmp_path, offline):
    y2025 = tmp_path / "disasters_2025.csv"
    y2025.write_text(DIS_HEAD
                     + "Northern,AF21,Balkh,AF2110,Khulm,03-11-2025,Earthquake,0,0,678,4746,503,175\n"
                     + "Northern,AF21,Balkh,AF2101,Mazar-e-Sharif,05-11-2025,Flood / flash flood,1,0,2,14,1,0\n",
                     encoding="utf-8")
    y2026 = tmp_path / "disasters_2026.csv"
    y2026.write_text(DIS_HEAD
                     + "Western,AF32,Herat,AF3214,Shindand,1/22/2026,Flood / flash flood,0,0,1,7,1,0\n"
                     + "Western,AF32,Herat,AF3214,Shindand,4/29/2026,Flood / flash flood,0,0,1,7,1,0\n"
                     + "Eastern,AF25,Uruzgan,AF2506,Chinarto,1/2/2026,Flood / flash flood,0,0,3,21,3,0\n"
                     + "North Eastern,AF17,Badakhshan,AF1727,Darwaz-e-Payin,29/03/2026,Flood / flash flood,0,0,19,"
                       "133,13,6\n"
                     + "Northern,,,,,05/04/2026,Flood / flash flood,0,0,13,91,3,10\n",
                     encoding="utf-8")
    ctx, log = _run(h.load_disasters, "ocha.disasters", [y2026, y2025])
    obs = _obs(ctx)
    get = lambda i, e, y, d="total": obs[(i, e, d, y)]["value"]          # noqa: E731
    # The Khulm earthquake counts in Khulm, Samangan and the country; Balkh keeps only its own incident.
    assert get("hazard.disaster_incidents", "AF2008", "2025") == 1
    assert get("hazard.disaster_affected", "AF2008", "2025") == 4746
    assert get("hazard.disaster_incidents", "AF20", "2025") == 1
    assert get("hazard.disaster_incidents", "AF21", "2025") == 1
    assert get("hazard.disaster_affected", "AF", "2025") == 4760
    assert "counted in Samangan" in obs[("hazard.disaster_incidents", "AF21", "total", "2025")]["notes"]
    # The flood with no province or district counts in the country total only.
    assert get("hazard.disaster_incidents", "AF", "2026") == 5
    assert get("hazard.disaster_affected", "AF", "2026") == 7 + 7 + 21 + 133 + 91
    assert "without a province or district" in obs[("hazard.disaster_incidents", "AF", "total", "2026")]["notes"]
    # Chinarto (old AF2506) is v04 AF2507; Darwaz stays on the code OCHA gives, with a note.
    assert get("hazard.disaster_incidents", "AF2507", "2026") == 1
    assert ("hazard.disaster_incidents", "AF2506", "total", "2026") not in obs
    assert "names 'Darwaz-e-Payin' but codes AF1727" in obs[("hazard.disaster_incidents", "AF1727", "total",
                                                              "2026")]["notes"]
    events = {p[0]: p for sql, p in log if sql.startswith("INSERT INTO geo.event")}
    assert len(events) == 6                                          # the blank flood has no place on the map
    assert events["ocha:disasters_2026:2"][1] == date(2026, 1, 2)    # not 1 February
    assert events["ocha:disasters_2025:0"][4:6] == ("AF20", "AF2008")
    assert json.loads(events["ocha:disasters_2025:0"][3])["source_code"] == "AF2110"
    assert "may be in any of them" in json.loads(events["ocha:disasters_2026:0"][3])["note"]
    for o in obs.values():
        assert o["boundary_basis"] != "COD-AB v04"
        assert not any(d in _text(o) for d in DASHES)


# ------------------------------------------------------------ catalogue entries

def test_climate_and_mobility_indicator():
    assert h.DTM_OPERATIONS["Climate and mobility in Afghanistan"][0] == "disp.idps_cma"
    assert h.DTM_OPERATIONS["Returns and displacement in Afghanistan"][0] == "disp.idps"
    ind = {i["indicator_id"]: i for i in INDICATORS}
    cma = ind["disp.idps_cma"]
    assert cma["domain"] == "displacement" and cma["aggregation"] == "sum" and cma["preferred"] == ["iom.dtm"]
    assert cma["name_prs"] and cma["name_ps"]
    assert "not a count of people displaced by climate" in cma["description"]
    # IOM DTM and UNHCR both publish under disp.idps, so its name credits neither (test_datafix_international_b).
    assert ind["disp.idps"]["name_en"] == "Internally displaced persons"


def test_dataset_entries_say_which_district_list_the_sources_use():
    ds = {d["dataset_id"]: d for d in registry.DATASETS}
    for did in ("ocha.3w", "iom.dtm", "ocha.disasters"):
        text = f"{ds[did].get('methodology') or ''} {ds[did].get('caveats') or ''}"
        assert "before COD-AB v04" in text
        assert not any(d in text for d in DASHES)
        # The method text is stored on every value, so it also reaches values whose figure does not change.
        assert "code from before COD-AB v04" in ds[did]["methodology"]
    assert "Climate and Mobility" in ds["iom.dtm"]["methodology"]
