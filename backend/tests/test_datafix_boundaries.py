"""Boundary and name rules (COD-AB, COD-PS gazetteer, DHS SDR): pure tests, no database.

The rows below copy the cells of the 2026 files they are named after (afg_gazetteer_202608.xlsx, sheet afg_admin2,
and the same columns in COD-AB v04's afg_admin2_gzt.csv)."""
from __future__ import annotations

import math
import unicodedata
from pathlib import Path

import pytest

from naqsha.ingest.connectors import boundaries as b


def row(pcode, name, old_name=None, old_pcode=None, gsia=None, gsia_pcode=None, arazi=None, arazi_pcode=None,
        ref=None, ref1=None, province=None):
    return {"adm2_pcode": pcode, "adm2_name": name, "adm2_name_old": old_name, "adm2_pcode_old": old_pcode or pcode,
            "adm2_name_gsia": gsia, "adm2_pcode_gsia": gsia_pcode, "adm2_name_arazi": arazi,
            "adm2_pcode_arazi": arazi_pcode, "adm2_ref_name": ref, "adm2_ref_name1": ref1, "adm1_name": province}


ROWS = [
    row("AF3214", "Shindand", "Shindand", "AF3214", "Shindand", "AF3214", "Shendand", "AF3214"),
    row("AF3217", "Zerekoh", "Shindand", "AF3214", "Zerekoh", "AF3217", "Shendand", "AF3214"),
    row("AF2506", "Gizab", "Gizab", "AF2507", "Gizab", "AF2506", "Gezab", "AF2506"),
    row("AF2507", "Chinarto", "Chinarto", "AF2506", "Chinarto", "AF2507", "Chora", "AF2503"),
    row("AF2503", "Chorah", "Chora", "AF2503", "Chorah", "AF2503", "Chora", "AF2503"),
    row("AF2409", "Pato", "Patoo", "AF2409", "Pato", "AF2409", "Gezab", "AF2506"),
    row("AF2109", "Dawlat Abad", "Dawlat Abad", "AF2109", "Dawlat Abad", "AF2109", "Dawlatabad", "AF2109"),
    row("AF2116", "Chahi", "Dawlat Abad", "AF2109", "Chahi", "AF2115", "Chahe", "AF2117"),
    row("AF2117", "Kohi-e-Alborz", "Chemtal", "AF2108", "Kohi-e-Alborz", "AF2116", "Kohe alburz", "AF2118"),
    row("AF2108", "Chemtal", "Chemtal", "AF2108", "Chemtal", "AF2108", "Chimtal", "AF2108"),
    row("AF1506", "Shigal", "Shigal", "AF1506", "Shigal", "AF1506", "Shigal Wa Sheltan", "AF1506"),
    row("AF1516", "Sheltan", "Shigal", "AF1506", "Sheltan", "AF1516", "Shigal Wa Sheltan", "AF1506"),
    row("AF3004", "Gereshk", "Nahr-e-Saraj", "AF3004", "Gereshk", "AF3004", "Grishk", "AF3004"),
    row("AF3014", "Nahr-e-Saraj", "Nahr-e-Saraj", "AF3004", "Nahr-e-Saraj", "AF3019", "Nahr-e-saraj", "AF3014"),
    row("AF0307", "Ghorband", "Ghorband", "AF0307", "Ghorband", "AF0307", "Ghorband", "AF0307", ref="#REF!"),
    row("AF0201", "Mahmood-e-Raqi", "Mahmood-e-Raqi", "AF0201", "Kapisa Center (Mahmood Raqi)", "AF0201",
        "Mahmood Raqi", "AF0201", ref="Kapisa Centre", province="Kapisa"),
    row("AF1213", "Neka", "Nika", "AF1213", "Neka", "AF1213", "Neka\u200c\u200e\u200c\u200e", "AF1213", ref="Nika"),
    row("AF0701", "Mehtarlam", "Mehtarlam", "AF0701", "Provincial Capital (Mehtarlam)", "AF0701", "Mihtarlam", "AF0701",
        ref="Laghman Centre", province="Laghman"),
    row("AF0409", "Markaz-e-Behsud", "Markaz-e-Behsud", "AF0409", "Markaz-e- Behsood", "AF0409", "Markaz-e-Bihsod",
        "AF0409", ref="Behsud Centre", province="Maidan Wardak"),
    row("AF1401", "Matun", "Matun", "AF1401", 'Provincial Capital (Khost "Matun")', "AF1401", "Maton", "AF1401",
        ref="Khost", province="Khost"),
    row("AF2211", "Sayed Abad", "Sayed Abad", "AF2211", "Sayed abad", "AF2211", "Sayedabad", "AF2211"),
]
UNITS = {r["adm2_pcode"]: r for r in ROWS}
LINEAGE = b.read_lineage(ROWS)


def names(pcode):
    return b.gazetteer_names(UNITS[pcode], UNITS, LINEAGE)


# ---------------------------------------------------------------- lineage

def test_an_older_pcode_held_by_another_current_district_means_the_unit_was_split_from_it():
    assert LINEAGE.split_from["AF3217"] == ("AF3214", "Shindand")
    assert LINEAGE.split_from["AF1516"] == ("AF1506", "Shigal")
    assert LINEAGE.split_from["AF3014"] == ("AF3004", "Nahr-e-Saraj")    # Gereshk kept the old code


def test_two_units_that_give_each_other_s_pcode_were_renumbered_not_split():
    assert LINEAGE.former_pcode == {"AF2506": "AF2507", "AF2507": "AF2506"}
    assert "AF2506" not in LINEAGE.split_from and "AF2507" not in LINEAGE.split_from
    assert b.lineage_attrs("AF2506", LINEAGE) == {"former_pcode": "AF2507"}
    assert b.lineage_attrs("AF3217", LINEAGE) == {"split_from": "AF3214", "split_from_name": "Shindand"}
    assert b.lineage_attrs("AF3214", LINEAGE) == {}


def test_an_older_pcode_no_current_unit_holds_is_a_renumbering():
    lin = b.read_lineage([row("AF9902", "Somewhere", "Somewhere", "AF9901")])
    assert lin.former_pcode == {"AF9902": "AF9901"} and lin.split_from == {}


# ---------------------------------------------------------------- gazetteer names

def test_the_district_a_unit_was_split_from_is_not_stored_as_its_name():
    assert names("AF3217") == []                       # neither 'Shindand' (old) nor 'Shendand' (ARAZI)
    assert ("Shendand", "source_variant") in names("AF3214")
    assert names("AF1516") == []                       # 'Shigal' and ARAZI 'Shigal Wa Sheltan' are Shigal's
    assert ("Shigal Wa Sheltan", "source_variant") in names("AF1506")


def test_an_arazi_name_with_another_district_s_pcode_is_kept_only_when_it_spells_this_unit():
    assert ("Chahe", "source_variant") in names("AF2116")          # ARAZI numbering offset, own spelling
    assert ("Kohe alburz", "source_variant") in names("AF2117")    # its pcode is no current unit
    assert ("Gezab", "source_variant") not in names("AF2409")      # Gizab's name on Pato
    assert ("Chora", "source_variant") not in names("AF2507")      # Chorah's name on Chinarto


def test_the_split_units_older_names_and_arazi_parents_are_left_but_their_own_variants_stay():
    assert ("Chemtal", "former") not in names("AF2117")
    assert names("AF2116") == [("Chahe", "source_variant")]


def test_a_real_former_name_of_the_same_pcode_is_kept():
    assert ("Nahr-e-Saraj", "former") in names("AF3004")
    assert ("Grishk", "source_variant") in names("AF3004")
    assert ("Nika", "former") in names("AF1213")


def test_a_name_that_repeats_the_official_one_is_not_stored_again():
    assert all(n != "Shindand" for n, _ in names("AF3214"))
    assert all(n != "Gizab" for n, _ in names("AF2506"))
    assert names("AF3014") == []                    # ARAZI's 'Nahr-e-saraj' differs only in one capital letter


def test_spreadsheet_errors_and_hidden_characters_are_not_names():
    assert names("AF0307") == []                                    # '#REF!' is gone
    assert names("AF1213") == [("Nika", "former")]                  # 'Neka' + ZWNJ/LRM is the official name
    assert ("Mahmood Raqi", "source_variant") in names("AF0201")
    assert ("Kapisa Centre", "alternative") not in names("AF0201")  # a label for Kapisa's centre, not a name
    assert all("Center (" not in n for n, _ in names("AF0201"))


def test_cod_ab_ref_name_of_a_split_unit_is_the_parent_s_name():
    assert b.is_parent_name("AF3217", "Shindand", LINEAGE)
    assert not b.is_parent_name("AF3214", "Shindand", LINEAGE)
    assert not b.is_parent_name("AF3004", "Nahr-e-Saraj", LINEAGE)    # Gereshk's own older name
    assert not b.is_parent_name("AF2506", "Gizab", LINEAGE)


# ---------------------------------------------------------------- cleaning

def test_clean_name_strips_marks_at_the_ends_but_keeps_a_zwnj_inside_a_dari_word():
    assert b.clean_name("\u200c\u200cZerok\u200c\u200e\u200c\u200e\u200c\u200e") == "Zerok"
    assert b.clean_name("Neka\u200c\u200e\u200c\u200e") == "Neka"
    assert b.clean_name("می\u200cخواهم") == "می\u200cخواهم"
    assert b.clean_name("کابل\u200f") == "کابل"
    assert b.clean_name("#REF!") == "" and b.clean_name("#N/A") == ""
    assert b.clean_name(None) == "" and b.clean_name(math.nan) == "" and b.clean_name("  ") == ""


@pytest.mark.parametrize("label,expected", [
    ("Provincial Capital (Herat)", "Herat"),
    ("provincial Capital (Charikar )", "Charikar"),
    ("Province Center (Maydanshahr)", "Maydanshahr"),
    ("Province Centre (Bazarak)", "Bazarak"),
    ("Kapisa Center (Mahmood Raqi)", "Mahmood Raqi"),
    ("Provincial Capital", ""),
    ("Behsud Centre", "Behsud Centre"),
    ("Herat", "Herat"),
])
def test_capital_labels_give_the_name_in_brackets(label, expected):
    assert b.strip_centre_label(label) == expected


# ---------------------------------------------------------------- COD-AB

def test_pul_e_khumri_does_not_get_its_neighbour_s_dari_name():
    wrong = "بغلان مرکزی"
    assert b.dari_name("AF0901", wrong) is None
    assert b.dari_name("AF0905", wrong) == wrong                     # Baghlan-e-Markazi keeps it
    assert b.dari_name("AF0901", "پلخمری") == "پلخمری"               # a corrected file is used as given
    assert b.dari_name("AF3201", "هرات") == "هرات"


def test_area_unit_is_told_from_the_measured_area_and_the_value_is_kept():
    assert b.source_area_attr(40960411556.15374, 40960.41) == {"source_area_m2": 40960411556.15374}
    assert b.source_area_attr(3589.3749799, 3589.37) == {"source_area_sqkm": 3589.3749799}
    assert b.source_area_attr(641926.158, 641926.2) == {"source_area_sqkm": 641926.158}
    assert b.source_area_attr(12.0, 3589.37) == {"source_area_unit_unclear": 12.0}
    assert b.source_area_attr(None, 10.0) == {} and b.source_area_attr(math.nan, 10.0) == {}


def test_admin_centre_levels():
    assert b.capital_subtype(0) == "national_capital"
    assert b.capital_subtype(1) == "province_capital"
    assert b.capital_subtype(2) == "district_center"
    assert b.capital_subtype(2.0) == "district_center"


# ---------------------------------------------------------------- DHS SDR

def test_a_province_the_survey_left_out_is_recognised_by_its_note():
    assert b.excluded_from_survey("This province was excluded from the Survey.")
    assert not b.excluded_from_survey("phil test 1091")
    assert not b.excluded_from_survey(None) and not b.excluded_from_survey(math.nan)


def test_outline_differences_are_counted_per_survey_not_twice():
    ious = {"AFDHS2015A": 0.99, "AFDHS2015B": 0.80, "AFDHS2015C": 0.40, "AFSPA2018B": 0.80, "AFAMS2010Z": 0.10}
    groups = {"AFDHS2015A": "DHS 2015", "AFDHS2015B": "DHS 2015", "AFDHS2015C": "DHS 2015", "AFSPA2018B": "SPA 2018",
              "AFSPA2018X": "SPA 2018"}
    per = b.match_counts(ious, groups)
    assert per == {"DHS 2015": {"n": 3, "same": 1, "differs": 1, "unmatched": 1},
                   "SPA 2018": {"n": 1, "same": 0, "differs": 1, "unmatched": 0}}
    title = b.match_title("dhs.sdr", 1, per)
    assert "DHS 2015: 1 of 3 units differ and 1 have no COD-AB v04 counterpart" in title
    assert "SPA 2018: 1 of 1 units differ" in title
    assert "—" not in title


# ---------------------------------------------------------------- the real 2026 gazetteer, when it is on disk

def test_the_aug_2026_gazetteer_gives_57_splits_2_renumberings_and_28_arazi_parent_names():
    from naqsha.core.config import RAW
    path = RAW / "cod_ps" / "afg_gazetteer_202608.xlsx"
    if not path.exists():
        pytest.skip("archived gazetteer not on this machine")
    import pandas as pd
    rows = pd.read_excel(path, sheet_name="afg_admin2").to_dict("records")
    units = {b.clean_name(r["adm2_pcode"]): r for r in rows}
    lin = b.read_lineage(rows)
    assert len(lin.split_from) == 57 and lin.former_pcode == {"AF2506": "AF2507", "AF2507": "AF2506"}
    arazi_parents = [p for p, r in units.items()
                     if b.names_other_unit(b.clean_name(r["adm2_name_arazi"]), r, b.clean_name(r["adm2_pcode_arazi"]),
                                           units, lin)]
    assert len(arazi_parents) == 28
    stored = {p: b.gazetteer_names(r, units, lin) for p, r in units.items()}
    for p, (parent, parent_name) in lin.split_from.items():
        if b.fold(units[p]["adm2_name"]) == b.fold(parent_name):
            continue                     # AF3014 Nahr-e-Saraj kept the old district's name; Gereshk kept its code
        assert all(b.fold(n) != b.fold(parent_name) for n, _ in stored[p]), p
    assert stored["AF3217"] == [] and ("Chahe", "source_variant") in stored["AF2116"]
    assert all(n != "#REF!" and n == b.clean_name(n) for v in stored.values() for n, _ in v)


# ---------------------------------------------------------------- round 2: labels, repeats, lineage fallback, rows

@pytest.mark.parametrize("cell,expected", [
    ('Provincial Capital (Khost "Matun")', ["Khost", "Matun"]),
    ("Provincial Capital (Khost “Matun”)", ["Khost", "Matun"]),
    ("Kapisa Center (Mahmood Raqi)", ["Mahmood Raqi"]),
    ("Provincial Capital", []),
    ("#REF!", []),
    (None, []),
    ("Herat", ["Herat"]),
])
def test_a_cell_gives_its_names_and_quote_marks_set_off_a_second_name(cell, expected):
    assert b.name_parts(cell) == expected


def test_a_two_name_capital_label_adds_only_what_no_other_column_gives():
    # 'Matun' is the official name and 'Khost' is the row's own adm2_ref_name, so the label adds nothing.
    assert names("AF1401") == [("Maton", "source_variant"), ("Khost", "alternative")]
    assert all('"' not in n for n, _ in names("AF1401"))


def test_a_label_for_the_province_s_centre_is_not_a_name_but_a_translated_name_is():
    assert all("Centre" not in n for n, _ in names("AF0201"))
    assert all("Centre" not in n for n, _ in names("AF0701"))
    assert ("Behsud Centre", "alternative") in names("AF0409")      # Markaz-e-Behsud in English, in Maidan Wardak
    assert b.is_province_centre_label("Kapisa Centre", "Kapisa")
    assert b.is_province_centre_label("laghman center", "Laghman")
    assert not b.is_province_centre_label("Behsud Centre", "Maidan Wardak")
    assert not b.is_province_centre_label("Kapisa Centre", "")
    assert not b.is_province_centre_label("Kapisa", "Kapisa")


def test_a_name_that_differs_from_the_official_one_only_in_capitals_or_spaces_is_left_out():
    assert ("Sayed abad", "source_variant") not in names("AF2211")
    assert ("Sayedabad", "source_variant") in names("AF2211")       # written as one word: search treats it apart
    assert ("Markaz-e- Behsood", "source_variant") in names("AF0409")
    assert ("Dawlatabad", "source_variant") in names("AF2109")


def test_cod_ab_ref_name_use_with_and_without_lineage():
    assert b.older_name_use("AF3217", "Shindand", "Zerekoh", LINEAGE) == "parent"
    assert b.older_name_use("AF3014", "Nahr-e-Saraj", "Nahr-e-Saraj", LINEAGE) == "skip"   # its own name: not counted
    assert b.older_name_use("AF3004", "Nahr-e-Saraj", "Gereshk", LINEAGE) == "store"
    assert b.older_name_use("AF1213", "Nika", "Neka", LINEAGE) == "store"
    assert b.older_name_use("AF1213", "", "Neka", LINEAGE) == "skip"
    assert b.older_name_use("AF1213", "Nika", "Neka", None) == "skip"                     # cannot tell without lineage
    assert b.older_name_use("AF0101", "Kabul", "Kabul", None) == "store"


def test_the_gazetteer_csv_is_found_when_a_later_zip_renames_or_moves_it():
    assert b.gazetteer_member(["afg_admin0.geojson", "afg_admin2_gzt.csv"]) == "afg_admin2_gzt.csv"
    assert b.gazetteer_member(["v05/AFG_ADMIN2_GZT_20270101.csv"]) == "v05/AFG_ADMIN2_GZT_20270101.csv"
    assert b.gazetteer_member(["afg_admin2_gzt_v05.csv", "afg_admin2_gzt.csv"]) == "afg_admin2_gzt.csv"
    assert b.gazetteer_member(["afg_admin2.geojson", "afg_admin2_gzt.xlsx", "readme.txt"]) is None


def test_lineage_recorded_by_the_gazetteer_load_is_the_fallback():
    lin = b.lineage_from_attrs([
        {"entity_id": "AF3217", "split_from": "AF3214", "split_from_name": "Shindand", "former_pcode": None},
        {"entity_id": "AF3014", "split_from": "AF3004", "split_from_name": "Nahr-e-Saraj", "former_pcode": None},
        {"entity_id": "AF2506", "split_from": None, "split_from_name": None, "former_pcode": "AF2507"},
    ])
    assert lin.split_from == {"AF3217": ("AF3214", "Shindand"), "AF3014": ("AF3004", "Nahr-e-Saraj")}
    assert lin.former_pcode == {"AF2506": "AF2507"}
    assert b.older_name_use("AF3217", "Shindand", "Zerekoh", lin) == "parent"
    assert b.older_name_use("AF3214", "Shindand", "Shindand", lin) == "store"
    assert b.lineage_from_attrs([]) is None


def test_the_missing_gazetteer_csv_is_reported_in_plain_words():
    for from_gazetteer in (True, False):
        title = b.no_gazetteer_title("codab.afg", from_gazetteer)
        assert title.startswith("codab.afg: the zip has no afg_admin2_gzt.csv")
        assert "—" not in title
    assert "codps.gazetteer" in b.no_gazetteer_title("codab.afg", True)
    assert "unknown" in b.no_gazetteer_title("codab.afg", False)


def test_row_count_of_a_geographic_load_comes_from_its_count_stats():
    codab = {"adm0": 1, "adm1": 34, "adm2": 457, "capitals": 457, "capitals_placed_by_file_code": 4,
             "parent_name_left_out": 56}
    assert b.stored_rows(codab, ("adm0", "adm1", "adm2", "capitals")) == 949
    dhs = {"adm1": 41, "adm9": 10, "excluded_from_survey": 27, "adm1_match": {"n": 41}}
    assert b.stored_rows(dhs, ("adm1", "adm9")) == 51
    assert b.stored_rows({"adm1_match": {"n": 41}}, ("adm1_match", "adm2")) == 0


def test_direction_marks_are_written_as_escapes_and_still_removed():
    src = Path(b.__file__).read_text(encoding="utf-8")
    assert [hex(ord(c)) for c in src if unicodedata.category(c) == "Cf"] == []
    marks = [0x061C, 0x200E, 0x200F, *range(0x202A, 0x202F), *range(0x2066, 0x206A), 0xFEFF]
    for cp in marks:
        assert b.clean_name(f"He{chr(cp)}rat{chr(cp)}") == "Herat", hex(cp)
    assert b.clean_name("می\u200cخواهم") == "می\u200cخواهم"


def test_the_aug_2026_gazetteer_keeps_no_label_quote_or_case_only_repeat():
    from naqsha.core.config import RAW
    path = RAW / "cod_ps" / "afg_gazetteer_202608.xlsx"
    if not path.exists():
        pytest.skip("archived gazetteer not on this machine")
    import pandas as pd
    rows = pd.read_excel(path, sheet_name="afg_admin2").to_dict("records")
    units = {b.clean_name(r["adm2_pcode"]): r for r in rows}
    lin = b.read_lineage(rows)
    stored = {p: b.gazetteer_names(r, units, lin) for p, r in units.items()}
    assert sum(len(v) for v in stored.values()) == 391
    assert stored["AF1401"] == [("Maton", "source_variant"), ("Khost", "alternative")]
    assert all(n not in ("Kapisa Centre", "Laghman Centre") for v in stored.values() for n, _ in v)
    assert ("Behsud Centre", "alternative") in stored["AF0409"]
    for p, v in stored.items():
        official = b.fold(units[p]["adm2_name"])
        assert all(b.fold(n) != official and '"' not in n for n, _ in v), p


def test_the_cod_ab_zip_holds_the_gazetteer_csv_with_the_lineage_columns():
    from naqsha.core.config import RAW
    path = RAW / "cod_ab" / "afg_admin_boundaries.geojson.zip"
    if not path.exists():
        pytest.skip("archived COD-AB zip not on this machine")
    import zipfile
    with zipfile.ZipFile(path) as zf:
        assert b.gazetteer_member(zf.namelist()) == "afg_admin2_gzt.csv"
    lin = b._zip_lineage(path)
    assert lin is not None and len(lin.split_from) == 57
