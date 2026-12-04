"""Population data fixes (GSIA 1405, DWG 2027, WorldPop). Pure tests: no database, no source files.

The rows below copy the layout and the figures of GSIA's 'Estimated Population of Afghanistan 1405' workbook
(Tables 2, 3, 4 and 76), so the parsing is checked against what the real file holds."""
from __future__ import annotations

from naqsha.ingest import registry
from naqsha.ingest.connectors import population as pop
from naqsha.ingest.framework import Ctx
from naqsha.stats.indicators import INDICATORS

PAIRS = (("Guldara", "Kabul"), ("Rukha", "Panjsher"), ("Goshta", "Nangarhar"), ("Sarkani", "Kunar"),
         ("Darah", "Panjsher"), ("Eshkashem", "Badakhshan"), ("Abshar", "Panjsher"), ("Wama", "Nuristan"),
         ("Yakawlang Dowm", "Bamyan"), ("Dand-e-Patan", "Paktya"), ("Raghestan", "Badakhshan"),
         ("Shortepa", "Balkh"), ("Chesht-e-Sharif", "Herat"), ("Chakhansur", "Nimroz"))

# Table 4, national rows: label in column B, then female, male, both sexes for 1403, 1404 and 1405.
T4_TOTAL = (None, "Total Population", 17489350.80123599, 18206176.19876401, 35695527, 17852697.80123599,
            18582499.19876401, 36435197, 18223912.80123599, 18966954.19876401, 37190867, " ټول نفوس/ مجموع نفوس")
T4_NOMADIC = (None, "Nomadic", 707716.8012359885, 792283.1987640115, 1500000.0000000002, 707716.8012359885,
              792283.1987640115, 1500000.0000000002, 707716.8012359885, 792283.1987640115, 1500000.0000000002, "کوچی")
T4_SETTLED = (None, "Total ", 16781634, 17413893, 34195527, 17144981, 17790216, 34935197, 17516196, 18174671,
              35690867, " ټول/ مجموع")
YEARS = {"2024-25": (2, 3, 4), "2025-26": (5, 6, 7), "2026-27": (8, 9, 10)}

# Table 2 header and total rows (columns A..J).
T2_ROWS = [
    (None, None, None, None, None, None, None, None, None, " ۲جدول"),
    ("Table 2: Afghanistan Population by Age Group and Sex in the Last Three Years (Person)  ",),
    (None, 1403, None, None, 1404, None, None, 1405, None, "د عمرګروپ"),
    (None, "2024-25", None, None, "2025-26", None, None, "2026-27"),
    ("Total Population", None, None, "Total Population", None, None, "Total Population", None, None, "گروپ سن"),
    ("Female", "Male", "Both Sexes", "Female", "Male", "Both sexes", "Female", "Male", "Both sexes"),
    (17489352, 18206175, 35695527, 17852698, 18582499, 36435197, 18223913, 18966954, 37190867, "مجموع/Total"),
    (3071630, 3345454, 6417084, 3132509, 3410946, 6543455, 3194633, 3477763, 6672396, "0-4"),
]

# Table 3 ('زونها'): header rows, the three national rows and a zone with two provinces.
T3_ROWS = [
    (None,) * 14 + (" ۳جدول",),
    ("Table 3: Population of Afghanistan by Zone, Sex and Residence in 2026-27 (Person)\n",),
    (None, None, None, "  دهاتی/ کليوالي/ Rural ", None, None, "  ښاري/ شهری/  Urban", None, None, " ټول/ مجموع/ Total "),
    ("S.No", "Zone", "Province ", "ښځينه", "نارينه", "دواړه جنسونه", "ښځينه", "نارينه", "دواړه جنسونه"),
    (None, None, None, "Female", "Male", "Both sexes", "Female", "Male", "Both sexes", "Female", "Male", "Both sexes"),
    ("Total Population", None, None, 12680746, 13222604, 25903350, 4835450, 4952067, 9787517, 18223913, 18966954,
     37190867),
    ("Nomadic", None, None, 0, 0, 0, 0, 0, 0, 707717, 792283, 1500000.0000000002),
    ("Total of Zone", None, None, 12680746, 13222604, 25903350, 4835450, 4952067, 9787517, 17516196, 18174671,
     35690867),
    (1, "Capital", "Total ", 1485556, 1538783, 3024339, 2777799, 2868237, 5646036, 4263355, 4407020, 8670375),
    (None, None, "Kabul ", 403476, 422643, 826119, 2735387, 2826196, 5561583, 3138863, 3248839, 6387702),
    (None, None, "Panjsher", 92000, 96377, 188377, 0, 0, 0, 92000, 96377, 188377),
]

# Table 76 ('اندازه خانوار').
T76_ROWS = [
    (None, None, None, None, None, None, " ۷۶ جدول"),
    (" Table76: Population, Household and Average Household size by Province in 2026-27\n",),
    ("S.No", "Residence", "اندازه متوسط خانوار", "کهول", "وګړي", "د اوسېدلو ځای/ محل اقامت "),
    (None, None, "Average Household Size", "Household", "Population"),
    (None, "Total Population", 7.762402976238273, 4791153.8622571, 37190867),
    (None, "Nomadic", 7.543149393732478, 198855.93161476214, 1500000.0000000002),
    (None, "Total of provinces ", 7.772312685691026, 4592052.384318963, 35690867),
    (1, "Kabul ", 6.939697442233881, 920458.2841213616, 6387702),
    (8, "Panjsher", 8.146601345231076, 23123.38508011978, 188377),
    (99, "Atlantis", 5.0, 100.0, 500),
]

PROVINCES = {"Kabul": "AF01", "Panjsher": "AF08"}


def _province(name: str) -> str | None:
    return PROVINCES.get(name.strip())


def _ctx() -> Ctx:
    return Ctx(conn=None, dataset={"dataset_id": "gsia.pop1405", "methodology": "m", "url": "u"}, run_id=0)


def _obs(ctx: Ctx) -> dict[tuple[str, str, str], dict]:
    return {(o["indicator_id"], o["entity_id"], o["period_label"]): o for o in ctx._obs}


# ------------------------------------------------------------------ number cleaning

def test_whole_returns_the_published_integer_for_a_float_artefact():
    assert pop._whole(1500000.0000000002) == 1500000
    assert isinstance(pop._whole(1500000.0000000002), int)


def test_whole_leaves_real_fractions_and_missing_values_alone():
    assert pop._whole(18223912.80123599) == 18223912.80123599
    assert pop._whole(7.762402976238273) == 7.762402976238273
    assert pop._whole(None) is None


def test_round_keeps_missing_values_missing_instead_of_zero():
    assert pop._round(None) is None
    assert pop._round(4791153.8622571) == 4791154


# ------------------------------------------------------------------ national rows (finding 1, 4, 7, 8)

def test_national_female_and_male_include_the_nomads_and_add_up_to_the_total():
    ctx = _ctx()
    nat = {"pop.total": T4_TOTAL, "pop.nomadic": T4_NOMADIC, "pop.settled": T4_SETTLED}
    pop._gsia_national(ctx, nat, YEARS, pop.table2_sex_totals(T2_ROWS), {"estimate_type": "official_estimate",
                       "confidence": "medium", "verification_status": "verified", "boundary_basis": "b"})
    got = _obs(ctx)
    for year, total in (("2024-25", 35695527), ("2025-26", 36435197), ("2026-27", 37190867)):
        f, m = got[("pop.female", "AF", year)]["value"], got[("pop.male", "AF", year)]["value"]
        assert got[("pop.total", "AF", year)]["value"] == total
        assert f + m == total
    assert got[("pop.female", "AF", "2026-27")]["value"] == 18223913
    assert got[("pop.male", "AF", "2026-27")]["value"] == 18966954
    assert got[("pop.settled", "AF", "2026-27")]["value"] == 35690867


def test_national_sex_rows_say_what_they_include():
    ctx = _ctx()
    nat = {"pop.total": T4_TOTAL, "pop.nomadic": T4_NOMADIC, "pop.settled": T4_SETTLED}
    pop._gsia_national(ctx, nat, YEARS, pop.table2_sex_totals(T2_ROWS), {"estimate_type": "x", "confidence": "x",
                       "verification_status": "x"})
    got = _obs(ctx)
    note = got[("pop.female", "AF", "2026-27")]["notes"]
    assert "707,717 nomadic (Kuchi) women and girls" in note
    assert "17,516,196" in note
    assert "Table 2" not in note                       # Tables 2 and 4 agree for 2026-27
    assert "792,283 nomadic (Kuchi) men and boys" in got[("pop.male", "AF", "2026-27")]["notes"]
    assert "1,500,000" in got[("pop.total", "AF", "2026-27")]["notes"]


def test_national_sex_rows_report_gsia_table2_when_it_differs():
    ctx = _ctx()
    nat = {"pop.total": T4_TOTAL, "pop.nomadic": T4_NOMADIC, "pop.settled": T4_SETTLED}
    pop._gsia_national(ctx, nat, YEARS, pop.table2_sex_totals(T2_ROWS), {"estimate_type": "x", "confidence": "x",
                       "verification_status": "x"})
    got = _obs(ctx)
    assert got[("pop.female", "AF", "2024-25")]["value"] == 17489351
    assert "Table 2 gives 17,489,352" in got[("pop.female", "AF", "2024-25")]["notes"]
    assert "Table 2 gives 18,206,175" in got[("pop.male", "AF", "2024-25")]["notes"]


def test_nomadic_population_is_stored_as_the_published_whole_number():
    ctx = _ctx()
    pop._gsia_national(ctx, {"pop.nomadic": T4_NOMADIC}, YEARS, {}, {"estimate_type": "x", "confidence": "x",
                       "verification_status": "x"})
    values = [o["value"] for o in ctx._obs if o["indicator_id"] == "pop.nomadic"]
    assert values == [1500000, 1500000, 1500000]
    assert all(str(v) == "1500000" for v in values)


def test_table2_totals_are_read_by_year():
    t2 = pop.table2_sex_totals(T2_ROWS)
    assert t2["2024-25"] == {"pop.female": 17489352, "pop.male": 18206175}
    assert t2["2026-27"] == {"pop.female": 18223913, "pop.male": 18966954}


def test_table2_unknown_layout_gives_nothing():
    assert pop.table2_sex_totals([("Something else",)]) == {}


# ------------------------------------------------------------------ rural, urban and households (finding 2)

def test_table3_gives_national_and_province_rural_and_urban():
    residence, nomads = pop.table3_residence(T3_ROWS, _province)
    assert residence["AF"] == (25903350, 9787517)
    assert residence["AF01"] == (826119, 5561583)
    assert residence["AF08"] == (188377, 0)
    assert nomads == (0, 0)
    assert set(residence) == {"AF", "AF01", "AF08"}       # zone totals and headers are not places


def test_table3_unknown_layout_gives_nothing():
    assert pop.table3_residence([("no header",)], _province) == ({}, None)


def test_table76_gives_household_size_and_households():
    hh, nomads = pop.table76_households(T76_ROWS, _province)
    assert hh["AF"] == (7.762402976238273, 4791153.8622571)
    assert hh["AF01"] == (6.939697442233881, 920458.2841213616)
    assert round(nomads) == 198856
    assert set(hh) == {"AF", "AF01", "AF08"}               # 'Total of provinces' and unknown names are skipped


def test_table76_households_are_population_divided_by_size():
    for row in T76_ROWS[4:9]:
        assert abs(row[4] / row[2] - row[3]) < 1e-6


# ------------------------------------------------------------------ identical district rows (finding 3)

def test_identical_rows_pairs_districts_with_the_same_nine_figures():
    same = [13984, 14736, 28720, 0, 0, 0, 13984, 14736, 28720]
    recs = [("AF0111", list(same)), ("AF0802", list(same)), ("AF0101", [1, 2, 3, 0, 0, 0, 1, 2, 3]),
            ("AF0199", [0] * 9), ("AF0198", [0] * 9)]
    assert pop.identical_rows(recs) == {"AF0111": ["AF0802"], "AF0802": ["AF0111"]}


def test_twin_note_names_the_other_district_and_province():
    note = pop.twin_note(["AF0802"], {"AF0802": ("Rukha", "Panjsher")})
    assert "Rukha (Panjsher)" in note
    assert "copying error" in note


# ------------------------------------------------------------------ WorldPop (finding 5)

def test_worldpop_national_note_states_the_gap_to_the_provinces():
    note = pop.worldpop_national_note(150520)
    assert note.startswith("Sum of every cell of the WorldPop grid")
    assert "150,520 fewer people" in note
    assert "COD-AB" in note


def test_worldpop_national_note_without_a_gap():
    assert "fewer" not in pop.worldpop_national_note(0)


def test_worldpop_national_basis_is_not_cod_ab():
    assert "COD-AB" not in pop.WP_NATIONAL_BASIS


# ------------------------------------------------------------------ DWG notes (finding 6)

class _StubConn:
    """Answers the one query load_codps makes (known entity ids); nothing else is read."""

    def execute(self, sql, *args):
        return [{"entity_id": e} for e in ("AF", "AF01", "AF0101")]


def test_dwg_age_sex_and_urban_rows_carry_their_notes(tmp_path, monkeypatch):
    monkeypatch.setattr(pop, "register_indicators", lambda ctx: None)
    cols = ["Total Estimated Population 2027", "Urban Total", "Rural Total"]
    for g in pop.AGE_GROUPS:
        young = g in pop.AGE_GROUPS[:4]
        cols += [f"Total {'Girls' if young else 'Women'} ({g})", f"Total {'Boys' if young else 'Men'} ({g})"]
    files = []
    for lvl, pcode in ((0, "AF"), (1, "AF01"), (2, "AF0101")):
        path = tmp_path / f"afg_estimated_population_2027_dwg_202607_admin{lvl}.csv"
        header = [f"adm{lvl}_pcode"] + cols
        row = [pcode, "120", "20", "100"] + ["10"] * (2 * len(pop.AGE_GROUPS))
        path.write_text(",".join(header) + "\n" + ",".join(row) + "\n", encoding="utf-8")
        files.append(type("F", (), {"path": path})())
    ctx = Ctx(conn=_StubConn(), dataset={"dataset_id": "codps.pop2027"}, run_id=0, files=files)
    pop.load_codps(ctx)
    for o in ctx._obs:
        if o["indicator_id"] in ("pop.female", "pop.male", "pop.age_0_17", "pop.age_60p", "pop.by_age_sex"):
            assert o["notes"] == pop.DWG_AGE_SEX_NOTE
        elif o["indicator_id"] == "pop.urban":
            assert o["notes"] == pop.DWG_URBAN_NOTE
        elif o["indicator_id"] == "pop.rural":           # finding 10 (round 2): rural is the rest of DWG's towns
            assert o["notes"] == pop.DWG_RURAL_NOTE
        else:
            assert o["notes"] is None
    assert any(o["indicator_id"] == "pop.by_age_sex" for o in ctx._obs)
    assert any(o["indicator_id"] == "pop.rural" for o in ctx._obs)


# ------------------------------------------------------------------ labels and metadata

def _dataset(dataset_id: str) -> dict:
    return next(d for d in registry.DATASETS if d["dataset_id"] == dataset_id)


def test_gsia_caveats_name_every_identical_pair():
    caveats = _dataset("gsia.pop1405")["caveats"]
    for district, province in PAIRS:
        assert f"{district} ({province})" in caveats


def test_caveats_explain_nomads_dwg_method_and_worldpop_base():
    assert "nomadic (Kuchi)" in _dataset("gsia.pop1405")["caveats"]
    dwg = _dataset("codps.pop2027")["caveats"]
    assert "8 regions" in dwg and "66 towns" in dwg
    assert "whole WorldPop grid" in _dataset("worldpop.pop")["caveats"]


def test_population_indicators_describe_scope():
    ind = {i["indicator_id"]: i for i in INDICATORS}
    for iid in ("pop.female", "pop.male", "pop.urban", "pop.households", "pop.hh_size"):
        assert ind[iid]["description"], iid
    assert ind["pop.female"]["name_prs"] and ind["pop.female"]["name_ps"]


def test_user_facing_text_has_no_em_dashes():
    texts = [pop.DWG_AGE_SEX_NOTE, pop.DWG_URBAN_NOTE, pop.GSIA_PROVINCE_NOTE, pop.GSIA_DISTRICT_NOTE,
             pop.GSIA_HOUSEHOLD_METHOD, pop.WP_NATIONAL_BASIS, pop.worldpop_national_note(1),
             pop.twin_note(["x"], {}), pop.national_sex_notes(2.0, 1.0, 1.0, "women and girls", 3)]
    texts += [_dataset(d)["caveats"] for d in ("gsia.pop1405", "codps.pop2027", "worldpop.pop")]
    ind = {i["indicator_id"]: i for i in INDICATORS}
    texts += [ind[i]["description"] for i in ("pop.female", "pop.male", "pop.urban", "pop.households", "pop.hh_size")]
    for t in texts:
        assert "—" not in t and "–" not in t, t


# ================================================================== repair round 1
# Numbers below are those of the real file (sheet 'اندازه خانوار', Table 76) unless said otherwise.

from naqsha.stats import derive  # noqa: E402

# ------------------------------------------------------------------ rounding as the table shows it (finding 11)

def test_round_rounds_halves_up_like_the_spreadsheet_format():
    assert pop._round(2.5) == 3                # Python's round() gives 2; Excel's '#,##0' shows 3
    assert pop._round(3.5) == 4
    assert pop._round(4791153.5) == 4791154
    assert pop._round(2.4999999) == 2
    assert pop._round(-2.5) == -3
    assert isinstance(pop._round(4791153.8622571), int)


# ------------------------------------------------------------------ national female/male wording (finding 7)

def test_national_sex_note_does_not_reuse_the_settled_only_label():
    note = pop.national_sex_notes(18223912.80123599, 707716.8012359885, 17516196, "women and girls", None)
    assert note == "Includes 707,717 nomadic (Kuchi) women and girls. Without the nomads, the figure is 17,516,196."
    assert "Settled population only" not in note


# ------------------------------------------------------------------ period from the table title (finding 9)

def test_title_period_reads_the_year_from_gsia_titles():
    assert pop.title_period(T3_ROWS) == "2026-27"
    assert pop.title_period(T76_ROWS) == "2026-27"
    assert pop.period_in("Table 39: Settled Population of Badakhshan Province by Administrative Unit, Residence and "
                         "Sex in 2026 -27 (Person)\n") == "2026-27"


def test_title_period_gives_nothing_when_no_year_can_be_read():
    assert pop.title_period(T2_ROWS) is None          # 'in the Last Three Years'
    assert pop.title_period([("no title",)]) is None
    assert pop.period_in("Table 3: ... in 2026-29") is None   # not one solar year


# ------------------------------------------------------------------ Table 76 does not add up (findings 1 and 4)

def test_table76_check_adds_up_the_provinces_and_reads_gsias_own_total():
    check = pop.table76_check(T76_ROWS, _province)
    assert check == {"provinces": 2, "households": 920458 + 23123, "total_households": 4592052,
                     "total_size": 7.772312685691026, "population": 6387702 + 188377}


def test_table76_check_needs_the_total_of_provinces_row():
    assert pop.table76_check([r for r in T76_ROWS if r[1:2] != ("Total of provinces ",)], _province) is None
    assert pop.table76_check([("no header",)], _province) is None


def test_household_notes_say_the_national_figure_is_not_the_sum_of_the_provinces():
    check = dict(provinces=34, households=4901216, total_households=4592052, total_size=7.772312685691026,
                 population=35690867)
    hh, size = pop.household_notes(check, 198855.93161476214)
    assert hh == ("Includes 198,856 nomadic (Kuchi) households. GSIA's national figure is not the sum of its "
                  "provinces: the 34 province figures add up to 4,901,216 households, while GSIA's own total for "
                  "the provinces is 4,592,052.")
    assert size == ("Includes nomadic (Kuchi) households. It does not follow from GSIA's provinces: their figures "
                    "give 7.28 people per household, while GSIA's own total for the provinces gives 7.77.")
    assert pop.households_mismatch(check)


def test_household_notes_stay_short_when_the_provinces_add_up():
    check = dict(provinces=34, households=4592060, total_households=4592052, total_size=7.77, population=35690867)
    assert not pop.households_mismatch(check)
    assert pop.household_notes(check, 198855.9) == ("Includes 198,856 nomadic (Kuchi) households.",
                                                    "Includes nomadic (Kuchi) households.")
    assert pop.household_notes(None, None) == (None, "Includes nomadic (Kuchi) households.")


def test_gsia_caveats_explain_the_household_mismatch_and_the_shared_sizes():
    caveats = _dataset("gsia.pop1405")["caveats"]
    for text in ("4,901,216", "4,592,052", "4,791,154", "not the sum of its provinces", "1.0058",
                 "Badakhshan has the same size as the nomads", "Faryab and Farah"):
        assert text in caveats, text


# ------------------------------------------------------------------ urban 0 that is not a true 0 (finding 3)

def test_gsia_note_on_missing_urban_areas_is_recognised():
    assert pop.NO_URBAN_SOURCE_NOTE.search("Note: GSIA has not offcially receied the urban areas yet.")
    assert not pop.NO_URBAN_SOURCE_NOTE.search("Note: Abshar District  is temporary.")


def test_district_and_province_notes_where_gsia_has_no_urban_areas():
    assert pop.district_note("pop.urban", None, True) == pop.GSIA_NO_URBAN[("pop.urban", 2)]
    assert pop.district_note("pop.rural", "Twin.", True) == pop.GSIA_NO_URBAN[("pop.rural", 2)] + " Twin."
    assert pop.district_note("pop.total", None, True) == pop.GSIA_DISTRICT_NOTE
    assert pop.district_note("pop.urban", None, False) is None
    assert pop.province_residence_note("pop.urban", True) == ("Sum of GSIA district rows for the province. "
                                                               + pop.GSIA_NO_URBAN[("pop.urban", 1)])
    assert pop.province_residence_note("pop.rural", False) == "Sum of GSIA district rows for the province."


def test_derive_recognises_the_loaders_no_urban_note():
    for note in pop.GSIA_NO_URBAN.values():
        assert derive.GSIA_NO_URBAN_MARK in note


# ------------------------------------------------------------------ national urban share (findings 3 and 6)

def test_urban_share_notes_give_the_national_base_and_the_unrecorded_provinces():
    urban_notes = {"AF": "Settled population only. GSIA counts the nomadic (Kuchi) population as neither rural nor urban.",
                   "AF08": pop.province_residence_note("pop.urban", True),
                   "AF0802": pop.district_note("pop.urban", None, True),
                   "AF01": "Sum of GSIA district rows for the province.", "AF0102": None}
    notes = derive.gsia_urban_share_notes(urban_notes, {"pop.urban": 9787517.0, "pop.settled": 35690867.0,
                                                        "pop.nomadic": 1500000.0})
    assert set(notes) == {"AF", "AF08", "AF0802"}
    assert notes["AF"] == ("Urban population divided by the whole population, including the 1,500,000 nomadic (Kuchi) "
                           "people, whom GSIA counts as neither rural nor urban. Of the settled population, 27.4 "
                           "percent is urban.")
    assert "for this province yet" in notes["AF08"]
    assert "for this district's province yet" in notes["AF0802"]


def test_urban_share_notes_without_inputs_are_empty():
    assert derive.gsia_urban_share_notes({}, {}) == {}


# ------------------------------------------------------------------ DWG rural (finding 10)

def test_rural_indicator_describes_each_sources_definition():
    rural = next(i for i in INDICATORS if i["indicator_id"] == "pop.rural")
    assert "66 towns" in rural["description"] and "settled population only" in rural["description"]


# ------------------------------------------------------------------ Pashto name agreement (finding 8)

def test_household_size_pashto_name_uses_the_feminine_adjective_like_gsia():
    hh_size = next(i for i in INDICATORS if i["indicator_id"] == "pop.hh_size")
    assert hh_size["name_ps"] == "د کورنۍ منځنۍ کچه"     # GSIA Table 76 header: 'کهول د غړو منځنۍ کچه'


# ------------------------------------------------------------------ the whole GSIA loader on stub sheets

class _FakeMatcher:
    PROVINCES = {"Kabul": "AF01", "Panjsher": "AF08"}
    DISTRICTS = {("Bazarak", "AF08"): "AF0801", ("Rukha", "AF08"): "AF0802", ("Paghman", "AF01"): "AF0102"}

    def __init__(self, conn):
        pass

    def province(self, name):
        return self.PROVINCES.get((name or "").strip())

    def district(self, name, province_id=None):
        return self.DISTRICTS.get(((name or "").strip(), province_id))


class _EmptyConn:
    def execute(self, sql, *args):
        return []


def _t4_row(label, f, m):
    return (None, label, f, m, f + m, f, m, f + m, f, m, f + m, "")


DISTRICT_ROWS = [
    (None, "Table 8: Settled Population of Panjsher Province by Administrative Unit, Residence and Sex in 2026 -27 "
           "(Person)\n"),
    (None, None, "Total", 25466, 26820, 52286, 0, 0, 0, 25466, 26820, 52286, "ټول / مجموع"),
    (None, 1, " Province  Center (Bazarak)", 11482, 12084, 23566, 0, 0, 0, 11482, 12084, 23566,
     " د ولایت مرکز/ مرکز ولایت( بازارک)", 1),
    (None, 2, "Rukha", 13984, 14736, 28720, 0, 0, 0, 13984, 14736, 28720, "   رخه", 2),
    (None, "Note: GSIA has not offcially receied the urban areas yet.") + (None,) * 11 + ("یاددښت",),
    (None, "Table 6: Settled Population of Kabul Province by Administrative Unit, Residence and Sex in 2026-27 (Person)"),
    (None, 1, "Paghman", 100, 110, 210, 50, 60, 110, 150, 170, 320, "پغمان", 1),
]


def _sheets(**drop):
    sheets = {"نفوس سه ساله ولایات": [(None,) * 12] * 9 + [T4_TOTAL, T4_NOMADIC, T4_SETTLED,
                                                         _t4_row("Kabul ", 150, 170), _t4_row("Panjsher", 25466, 26820)],
              "گروپ های سه ساله": T2_ROWS, "نفوس ولایات": DISTRICT_ROWS, "زونها": T3_ROWS, "اندازه خانوار": T76_ROWS}
    sheets.update(drop)
    return {k: v for k, v in sheets.items() if v is not None}


def _load_gsia(tmp_path, monkeypatch, sheets) -> Ctx:
    monkeypatch.setattr(pop, "register_indicators", lambda ctx: None)
    monkeypatch.setattr(pop, "Matcher", _FakeMatcher)
    monkeypatch.setattr(pop, "load_rows", lambda path, sheet, max_col=None: sheets[sheet])
    monkeypatch.setattr(pop, "sheet_names", lambda path: list(sheets))
    path = tmp_path / "Estimated-Population-of-Afghanistan-2026.xlsx"
    path.write_bytes(b"")
    ctx = Ctx(conn=_EmptyConn(), dataset={"dataset_id": "gsia.pop1405"}, run_id=0,
              files=[type("F", (), {"path": path})()])
    pop.load_gsia_pop(ctx)
    return ctx


def test_loader_notes_urban_zero_where_gsia_has_no_urban_areas(tmp_path, monkeypatch):
    ctx = _load_gsia(tmp_path, monkeypatch, _sheets())
    got = _obs(ctx)
    assert ctx.stats["provinces_no_urban_on_record"] == ["AF08"]
    for eid in ("AF0801", "AF0802"):
        assert got[("pop.urban", eid, "2026-27")]["value"] == 0
        assert got[("pop.urban", eid, "2026-27")]["notes"] == pop.GSIA_NO_URBAN[("pop.urban", 2)]
        assert got[("pop.rural", eid, "2026-27")]["notes"] == pop.GSIA_NO_URBAN[("pop.rural", 2)]
    assert got[("pop.urban", "AF08", "2026-27")]["notes"] == pop.province_residence_note("pop.urban", True)
    assert got[("pop.rural", "AF08", "2026-27")]["notes"] == pop.province_residence_note("pop.rural", True)
    assert got[("pop.urban", "AF01", "2026-27")]["notes"] == "Sum of GSIA district rows for the province."
    assert got[("pop.urban", "AF0102", "2026-27")]["notes"] is None


def test_loader_flags_table76_mismatch_on_the_national_rows(tmp_path, monkeypatch):
    ctx = _load_gsia(tmp_path, monkeypatch, _sheets())
    got = _obs(ctx)
    assert got[("pop.households", "AF", "2026-27")]["value"] == 4791154
    assert "not the sum of its provinces" in got[("pop.households", "AF", "2026-27")]["notes"]
    assert "does not follow from GSIA's provinces" in got[("pop.hh_size", "AF", "2026-27")]["notes"]
    assert got[("pop.households", "AF01", "2026-27")]["notes"] == pop.GSIA_PROVINCE_NOTE
    finding = next(f for f in ctx.findings if f["title"].startswith("GSIA Table 76"))
    assert finding["severity"] == "warning" and finding["kind"] == "anomaly"
    assert finding["payload"]["total_of_provinces"] == 4592052 and finding["payload"]["national"] == 4791154


def test_loader_skips_missing_optional_sheets_and_says_so(tmp_path, monkeypatch):
    ctx = _load_gsia(tmp_path, monkeypatch, _sheets(**{"زونها": None, "اندازه خانوار": None, "گروپ های سه ساله": None}))
    got = _obs(ctx)
    assert ("pop.urban", "AF0102", "2026-27") in got                  # districts still load
    assert got[("pop.female", "AF", "2026-27")]["value"] == 18223913   # Table 4 still loads
    assert not any(k[0] in ("pop.households", "pop.hh_size") for k in got)
    assert ("pop.rural", "AF", "2026-27") not in got
    titles = [f["title"] for f in ctx.findings]
    for sheet in ("زونها", "اندازه خانوار", "گروپ های سه ساله"):
        assert any(sheet in t for t in titles), sheet


def test_loader_never_assumes_the_year_of_a_table(tmp_path, monkeypatch):
    t76 = [r if not (r and isinstance(r[0], str) and "Table76" in r[0]) else (" Table76: Households by Province",)
           for r in T76_ROWS]
    districts = [(None, DISTRICT_ROWS[5][1].replace("2026-27", "2027-28"))] + DISTRICT_ROWS[6:]
    ctx = _load_gsia(tmp_path, monkeypatch, _sheets(**{"اندازه خانوار": t76, "نفوس ولایات": districts}))
    got = _obs(ctx)
    assert not any(k[0] == "pop.households" for k in got)
    assert ("pop.urban", "AF0102", "2026-27") not in got and ("pop.urban", "AF0102", "2027-28") not in got
    titles = [f["title"] for f in ctx.findings]
    assert "GSIA Table 76 title gives no year, so the table was not loaded" in titles
    assert any("district table of AF01 is not for 2026-27" in t for t in titles)
    assert got[("pop.rural", "AF", "2026-27")]["value"] == 25903350   # Table 3 has its year


def test_new_user_facing_text_has_no_em_dashes():
    check = dict(provinces=34, households=4901216, total_households=4592052, total_size=7.77, population=35690867)
    texts = [*pop.GSIA_NO_URBAN.values(), pop.DWG_RURAL_NOTE, *pop.household_notes(check, 198855.9),
             pop.national_sex_notes(2.0, 1.0, 1.0, "women and girls", None),
             *derive.gsia_urban_share_notes({"AF08": pop.GSIA_NO_URBAN[("pop.urban", 1)]},
                                            {"pop.urban": 1.0, "pop.settled": 2.0, "pop.nomadic": 3.0}).values(),
             next(i for i in INDICATORS if i["indicator_id"] == "pop.rural")["description"]]
    for t in texts:
        assert t and "—" not in t and "–" not in t, t


# ================================================================== repair round 2
# The national WorldPop row: its method, boundary label and note must all say "whole grid", never "COD-AB zonal sum".

WP_DISTRICT_BASIS = "COD-AB v04 applied to the WorldPop grid"


def test_worldpop_national_labels_all_name_the_whole_grid():
    labels = pop.worldpop_national_labels(150520)
    model = _dataset("worldpop.pop")["methodology"].split(". ")[0] + "."
    assert labels["boundary_basis"] == pop.WP_NATIONAL_BASIS and "COD-AB" not in labels["boundary_basis"]
    assert labels["methodology"].startswith(model)                      # same model, as the other rows say
    assert "every cell of the WorldPop grid" in labels["methodology"]
    assert "zonal" not in labels["methodology"].lower() and "District sums" not in labels["methodology"]
    assert labels["methodology"] != _dataset("worldpop.pop")["methodology"]
    assert labels["notes"] == pop.worldpop_national_note(150520)
    for t in labels.values():
        assert "—" not in t and "–" not in t, t


class _Rows(list):
    def fetchall(self):
        return list(self)


class _BoundaryConn:
    """Answers the two queries load_worldpop makes: the district shapes and the parent of each place."""

    def __init__(self, shapes: dict):
        self.shapes = shapes

    def execute(self, sql, *args):
        if "geo.boundary" in sql:
            return _Rows({"entity_id": e, "g": g.wkb} for e, g in self.shapes.items())
        return _Rows({"entity_id": e, "parent_id": e[:4]} for e in self.shapes)


def test_loader_gives_the_national_row_its_own_method_and_boundary_label(tmp_path, monkeypatch):
    """A 4 x 2 grid: two districts cover three columns, the fourth column lies outside every district, as WorldPop
    cells beyond the COD-AB border do. The national row is the whole grid with whole-grid labels; the others keep theirs."""
    import numpy as np
    import rasterio
    from rasterio.transform import from_origin
    from shapely.geometry import box

    monkeypatch.setattr(pop, "register_indicators", lambda ctx: None)
    grid = np.array([[10, 10, 10, 5], [10, 10, 10, 5]], dtype="float32")
    files = []
    for y in pop.WP_YEARS:
        path = tmp_path / f"afg_ppp_{y}_1km_Aggregated_UNadj.tif"
        with rasterio.open(path, "w", driver="GTiff", width=4, height=2, count=1, dtype="float32", crs="EPSG:4326",
                           transform=from_origin(60, 35, 1, 1), nodata=-99999) as dst:
            dst.write(grid, 1)
        files.append(type("F", (), {"path": path})())
    shapes = {"AF0101": box(60, 33, 62, 35), "AF0201": box(62, 33, 63, 35)}
    ds = _dataset("worldpop.pop")
    ctx = Ctx(conn=_BoundaryConn(shapes), dataset=ds, run_id=0, files=files)

    pop.load_worldpop(ctx)

    got = {(o["entity_id"], o["period_label"]): o for o in ctx._obs}
    assert len(got) == 5 * 5                                  # 2 districts + 2 provinces + AF, for 5 years
    national = got[("AF", "2020")]
    assert national["value"] == 70                            # every cell, including the column outside the districts
    assert (national["methodology"], national["boundary_basis"], national["notes"]) == (
        pop.WP_NATIONAL_METHOD, pop.WP_NATIONAL_BASIS, pop.worldpop_national_note(10))
    assert "10 fewer people" in national["notes"]
    for eid, value in (("AF0101", 40), ("AF0201", 20), ("AF01", 40), ("AF02", 20)):
        o = got[(eid, "2020")]
        assert o["value"] == value
        assert (o["methodology"], o["boundary_basis"]) == (ds["methodology"], WP_DISTRICT_BASIS)
    assert {o["boundary_basis"] for o in ctx._obs if o["entity_id"] == "AF"} == {pop.WP_NATIONAL_BASIS}
