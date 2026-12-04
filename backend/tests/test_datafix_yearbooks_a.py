"""Data fixes for the GSIA health and education yearbooks (package yearbooks_a). Pure tests: no database."""
from __future__ import annotations

import inspect

from naqsha.ingest.connectors import yearbooks as yb
from naqsha.ingest.connectors.yearbooks import Col, TableSpec
from naqsha.ingest.framework import Ctx
from naqsha.ingest.registry import DATASETS
from naqsha.stats import derive
from naqsha.stats.indicators import INDICATORS

IND = {i["indicator_id"]: i for i in INDICATORS}
DS = {d["dataset_id"]: d for d in DATASETS}
MOPH = ("Ministry of Public Health", "وزارت صحت عامه", "د عامې روغتیا وزارت")


def _ctx() -> Ctx:
    return Ctx(conn=None, dataset={"dataset_id": "gsia.health", "methodology": "method", "url": "https://example"},
               run_id=0)


def _spec(sheet: str) -> TableSpec:
    return next(s for s in yb.HEALTH + yb.EDUCATION if s.sheet == sheet)


# ------------------------------------------------------------------ education


def test_education_reads_private_teachers_by_sex_and_private_schools_by_level():
    teachers = {c.col: (c.indicator, c.disagg) for c in _spec("4-9").cols}
    schools = {c.col: (c.indicator, c.disagg) for c in _spec("4-11").cols}

    assert teachers[9] == ("edu.teachers", "private_f") and teachers[10] == ("edu.teachers", "private_m")
    assert schools[6] == ("edu.schools", "private_primary")
    assert schools[7] == ("edu.schools", "private_lower_secondary")
    assert schools[8] == ("edu.schools", "private_upper_secondary")
    # The columns read before keep their meaning.
    assert teachers[8] == ("edu.teachers", "public") and teachers[11] == ("edu.teachers", "private")
    assert teachers[12] == ("edu.teachers", "total") and schools[10] == ("edu.schools", "total")


def test_totals_of_government_and_private_schools_are_named_so_in_three_languages():
    for iid in ("edu.students", "edu.teachers", "edu.schools"):
        ind = IND[iid]
        assert "(government and private)" in ind["name_en"], iid
        assert "دولتی و خصوصی" in ind["name_prs"] and "دولتي او خصوصي" in ind["name_ps"], iid
        assert "government" in ind["description"] and "private" in ind["description"]


def test_ratios_on_government_schools_say_government_schools():
    for iid in ("edu.pupil_teacher", "edu.students_female_share"):
        ind = IND[iid]
        assert ind["name_en"].endswith(", government schools"), iid
        assert "دولتی" in ind["name_prs"] and "دولتي" in ind["name_ps"], iid
        assert ind["is_derived"] and "government school" in ind["derivation"].lower(), iid
        assert "Private schools are not counted." in ind["derivation"]
    src = inspect.getsource(derive.derive_all)
    assert src.count("Private schools are not counted.") == 2


# ------------------------------------------------------------------ health: labels


def test_ministry_of_public_health_figures_say_so_in_three_languages():
    for iid in ("health.hospitals", "health.beds", "health.labs", "health.chc", "health.bhc", "health.shc",
                "health.pharmacies", "health.public_facilities", "health.beds_per_10k", "health.facilities_per_100k",
                "health.doctors", "health.doctors_per_100k"):
        ind = IND[iid]
        for name, words in zip((ind["name_en"], ind["name_prs"], ind["name_ps"]), MOPH):
            assert name and words in name, (iid, name)
    for iid in ("health.public_facilities", "health.beds_per_10k", "health.facilities_per_100k",
                "health.doctors_per_100k"):
        assert "Ministry of Public Health" in IND[iid]["derivation"], iid
    assert IND["health.beds_per_10k"]["unit_type"] == "rate"           # not 'per_100k': it is per 10,000
    src = inspect.getsource(derive.derive_all)
    assert "Beds in Ministry of Public Health hospitals" in src and "Ministry of Public Health doctors" in src
    assert "MoPH" not in src


def test_doctors_are_defined_once_so_a_yearbook_load_cannot_undo_the_catalogue():
    assert "health.doctors" not in {i["indicator_id"] for i in yb.EXTRA_INDICATORS}
    ids = [i["indicator_id"] for i in INDICATORS]
    assert len(ids) == len(set(ids))


def test_national_health_indicators_are_named_in_three_languages():
    for iid in ("health.hospitals_all", "health.labs_all", "health.pharmacies_all", "health.beds_gov",
                "health.doctors_gov"):
        ind = IND[iid]
        assert ind["name_en"] and ind["name_prs"] and ind["name_ps"] and "6-2" in ind["description"], iid
        assert iid in {v[1] for v in yb.HEALTH_NATIONAL_ROWS.values()}
        assert iid in yb.HEALTH_NATIONAL_NOTES


def test_dataset_texts_name_the_scope_and_use_no_em_dash():
    health, education = DS["gsia.health"], DS["gsia.education"]
    assert "Ministry of Public Health only" in health["caveats"]
    assert "2022-23" in health["caveats"] and "4,748" in health["caveats"] and "8,078" in health["caveats"]
    assert "government and private" in education["caveats"]
    texts = [health["caveats"], health["methodology"], education["caveats"], *yb.HEALTH_NATIONAL_NOTES.values()]
    for iid in ("health.hospitals", "health.pharmacies", "health.doctors", "edu.students", "edu.teachers",
                "edu.schools", "health.hospitals_all", "health.doctors_gov"):
        texts += [IND[iid]["name_en"], IND[iid]["description"] or ""]
    assert not any("—" in t for t in texts)


# ------------------------------------------------------------------ health: table 6-8's repeated year


def test_the_doctors_table_is_checked_for_its_repeated_year():
    assert _spec("6-8").repeats == (("2022-23", "2023-24"),)


def _doctor_cells(changed: float | None = None) -> list[tuple[Col, str, float]]:
    cells = []
    for year in ("2024-25", "2023-24", "2022-23"):
        for eid, (f, m) in {"AF": (12, 30), "AF01": (5, 10), "AF02": (7, 20)}.items():
            if year == "2024-25":
                f, m = f + 1, m + 2
            for disagg, v in (("f", f), ("m", m), ("total", f + m)):
                cells.append((Col(0, "health.doctors", year, disagg), eid, float(v)))
    if changed is not None:
        cells[-1] = (cells[-1][0], cells[-1][1], changed)
    return cells


def test_a_year_that_repeats_another_keeps_its_values_and_both_years_say_so():
    ctx = _ctx()
    spec = TableSpec("6-8", 3, (1, 0), (), repeats=(("2022-23", "2023-24"),))

    notes = yb._repeated_years(ctx, spec, _doctor_cells())

    assert set(notes) == {"2022-23", "2023-24"}
    assert "look like a copy of 2023-24" in notes["2022-23"]
    assert notes["2023-24"] == "Table 6-8 prints exactly the same figures for 2022-23, in every row."
    assert [(f["kind"], f["payload"]["check"], f["payload"]["cells"]) for f in ctx.findings] == [
        ("anomaly", "repeated_year", 9)]


def test_a_year_with_figures_of_its_own_gets_no_note():
    ctx = _ctx()
    spec = TableSpec("6-8", 3, (1, 0), (), repeats=(("2022-23", "2023-24"),))

    assert yb._repeated_years(ctx, spec, _doctor_cells(changed=31.0)) == {}
    assert ctx.findings == []
    assert yb._join(None, None) is None and yb._join("a.", None, "b.") == "a. b."


# ------------------------------------------------------------------ health: national table 6-2

HEAD = [("Table 6-2: Emirate and Private Hospitals, Doctors ... by Year",), (None, None, "2022-23", "2023-24", "2024-25")]
BODY = [
    ("1", "Total number of hospitals      ", 732, 768, 792), ("1-1", "   Emirate Hospitals ", 203, 204, 208),
    ("1-2", "   Private hospitals", 529, 564, 584), (2, "Bed in public hospitals", 14541, 14615, 14808),
    ("2-1", "Bed per ten thousand person", 4.2, 4, 3.9), ("3", "Doctors ", 8984, 9122, 9296),
    ("3-1", "Male ", 6575, 6651, 6852), ("3-2", "Female ", 2409, 2471, 2444),
    ("4", "Dentists  ", 287, 500, 362), ("4-1", "Male ", 209, 376, 279), ("4-2", "Female ", 78, 124, 83),
    ("8", "Comprehensive health centers", 456, 455, 457), ("11", "Pharmacies", 15092, 15232, 14405),
    ("11-1", "Emirate pharmacies", 295, 351, 347), ("11-2", "Private pharmacies", 14797, 14881, 14058),
    ("12", "Total laboratories   ", 2760, 3417, 3622), ("12-1", "Emirate laboratories", 1216, 1269, 1272),
    ("12-2", "Private laboratories ", 1544, 2148, 2350),
    ("Source: Ministry of Public Health, other Ministries & Administrations",),
    ("Graph 6-1: No of Emirate and Private Hospitals by year",), (None, None, None, "2022-23"),
    ("1", "Total number of hospitals", 1, 1, 1),
]


def test_the_national_health_table_is_read_by_row_number_for_afghanistan_only():
    ctx = _ctx()

    yb.load_health_national(ctx, HEAD + BODY)

    got = {(o["indicator_id"], o["disagg"], o["period_label"]): o for o in ctx._obs}
    assert len(got) == 13 * 3 and {o["entity_id"] for o in ctx._obs} == {"AF"}
    assert {o["boundary_basis"] for o in ctx._obs} == {"National"}
    assert got[("health.hospitals_all", "total", "2024-25")]["value"] == 792
    assert got[("health.hospitals_all", "government", "2024-25")]["value"] == 208
    assert got[("health.hospitals_all", "private", "2022-23")]["value"] == 529
    assert got[("health.beds_gov", "total", "2024-25")]["value"] == 14808          # its row number is a number
    assert got[("health.doctors_gov", "m", "2024-25")]["value"] == 6852             # not the dentists' 'Male' row
    assert got[("health.doctors_gov", "f", "2023-24")]["value"] == 2471
    assert got[("health.labs_all", "total", "2024-25")]["value"] == 3622
    assert got[("health.pharmacies_all", "government", "2024-25")]["value"] == 347
    assert got[("health.labs_all", "total", "2024-25")]["notes"] == yb.HEALTH_NATIONAL_NOTES["health.labs_all"]
    assert not any(o["indicator_id"].startswith("health.") and o["value"] in (4.2, 3.9, 456) for o in ctx._obs)
    assert ctx.findings == []                                   # every total is the sum of its parts


def test_the_national_health_table_reports_a_moved_row_and_a_total_that_does_not_add_up():
    ctx = _ctx()
    body = [("1-2", "Private clinics", 1, 1, 1) if r[0] == "1-2"
            else ("12-2", "Private laboratories ", 1544, 2148, 9999) if r[0] == "12-2" else r for r in BODY]

    yb.load_health_national(ctx, HEAD + body)

    assert {f["payload"]["check"] for f in ctx.findings} == {"row_label", "series_rows", "total_mismatch"}
    assert not any(o["indicator_id"] == "health.hospitals_all" and o["disagg"] == "private" for o in ctx._obs)
    mismatches = {(f["payload"]["indicator_id"], f["payload"]["period"]) for f in ctx.findings
                  if f["payload"]["check"] == "total_mismatch"}
    assert ("health.labs_all", "2024-25") in mismatches and ("health.labs_all", "2023-24") not in mismatches
    # Both figures stay as printed.
    assert any(o["indicator_id"] == "health.labs_all" and o["disagg"] == "private" and o["value"] == 9999
               for o in ctx._obs)


def test_the_national_health_table_without_its_year_header_stores_nothing():
    ctx = _ctx()

    yb.load_health_national(ctx, [("Table 6-2",), (None, None, "Year one", "Year two")] + BODY)

    assert ctx._obs == [] and [f["payload"]["check"] for f in ctx.findings] == ["header"]
