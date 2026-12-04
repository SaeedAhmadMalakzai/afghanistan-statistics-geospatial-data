"""API tests against the local database (read-only: nothing here writes data).

Skipped when NAQSHA_DB_URL is not set. Run from backend/ with the .env loaded:
    set -a; . ../.env; set +a; ../.venv/bin/python -m pytest
"""
import os
import re

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("NAQSHA_DB_URL"), reason="needs the local database")

if os.environ.get("NAQSHA_DB_URL"):
    from fastapi.testclient import TestClient

    from naqsha.api.app import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


AF = (60.4, 29.3, 75.0, 38.6)  # Afghanistan bounding box, lon/lat


def test_meta_lists_indicators_and_counts(client):
    r = client.get("/api/meta")
    assert r.status_code == 200
    body = r.json()
    assert body["counts"]["observations"] > 1000
    assert any(i["indicator_id"] == "pop.total" for i in body["indicators"])


def test_province_choropleth_covers_34_provinces_with_provenance(client):
    r = client.get("/api/choropleth", params={"indicator": "pop.total", "level": 1})
    assert r.status_code == 200
    body = r.json()
    assert len(body["values"]) == 34
    assert all(re.fullmatch(r"AF\d{2}", k) for k in body["values"])
    prov = body["provenance"]
    assert prov["dataset_id"] and prov["source"] and prov["tier"] in (1, 2, 3, 4, 5)
    assert prov["status"] in ("verified", "provisional", "unverified")


def test_population_sources_are_kept_side_by_side_not_merged(client):
    # GSIA and the Data Working Group disagree; both must stay visible for Herat.
    r = client.get("/api/entity/AF32")
    assert r.status_code == 200
    sources = {row["dataset_id"] for row in r.json()["population"]}
    assert {"gsia.pop1405", "codps.pop2027"} <= sources


@pytest.mark.parametrize("indicator", ["land.cover_moss_pct", "pop.total"])
def test_a_place_rank_counts_the_places_that_share_its_value(client, indicator):
    # Competition ranking: places with the same value share a rank, and `tied` says how many others share it. Many
    # districts have no moss or lichen at all, so Spin Boldak's 0 % is shared by most of them.
    stat, = [s for s in client.get("/api/entity/AF2711").json()["stats"] if s["indicator_id"] == indicator]
    values = client.get("/api/choropleth", params={"indicator": indicator, "level": 2, "dataset": stat["dataset_id"],
                                                   "period": stat["period"]}).json()["values"].values()
    assert stat["of"] == len(values)
    assert stat["rank"] == 1 + sum(1 for v in values if v > stat["value"])
    assert stat["tied"] == sum(1 for v in values if v == stat["value"]) - 1
    if indicator == "land.cover_moss_pct":
        assert stat["tied"] > 100


def test_a_place_area_names_the_boundary_file_it_is_measured_from(client):
    body = client.get("/api/entity/AF30").json()
    src = body["area_source"]
    assert body["entity"]["area_km2"] > 0
    assert src["dataset_id"] == body["entity"]["dataset_id"] == "codab.afg"
    assert src["dataset"] and src["source"] and src["tier"] == 2
    assert src["estimate_type"] == "derived"          # measured here from the outlines, as the dataset's method says
    assert src["period"] == ""                        # the file gives no reference period, so none is made up
    assert "measured from the boundaries" in src["methodology"]


def test_a_place_gives_its_organisation_total_not_only_the_listed_ones(client):
    # The list stops at 12; the total counts every organisation present, so it is at least the largest sector's count.
    body = client.get("/api/entity/AF30").json()
    listed, total = body["organizations"], body["organizations_total"]
    assert len(listed) <= 12
    assert total >= len(listed)
    assert total >= max(s["orgs"] for s in body["sectors"])
    assert total > len(listed)                        # Helmand has more partners than the list holds


@pytest.mark.parametrize("bad", ["../etc", "AF1", "XX01", "AF01;drop"])
def test_entity_ids_are_validated(client, bad):
    assert client.get(f"/api/entity/{bad}").status_code in (400, 404, 422)


def test_unknown_indicator_is_rejected(client):
    assert client.get("/api/choropleth", params={"indicator": "nope.nothing"}).status_code == 404


def test_district_without_breakdown_returns_empty_parts(client):
    r = client.get("/api/entity/AF0401/breakdown", params={"indicator": "pop.by_age_sex"})
    assert r.status_code == 200 and r.json()["parts"] == []


def test_assistant_cites_every_number(client):
    r = client.post("/api/ask", json={"q": "How many people live in Herat?", "lang": "en"}, headers={"x-naqsha": "1"})
    assert r.status_code == 200
    a = r.json()
    assert "2.43 million" in a["answer"]
    assert a["citations"] and all(c["dataset_id"] for c in a["citations"])
    cited = {c["dataset_id"] for c in a["citations"]}
    assert all(f["dataset_id"] in cited for f in a["facts"])


def test_assistant_ranking_uses_the_database(client):
    r = client.post("/api/ask", json={"q": "Which province has the most hospital beds per 10,000 people?", "lang": "en"},
                    headers={"x-naqsha": "1"})
    a = r.json()
    assert a["answer"].startswith("Highest hospital beds")
    assert a["action"]["type"] == "choropleth"


def test_assistant_does_not_invent_numbers_for_unknown_questions(client):
    r = client.post("/api/ask", json={"q": "What is the GDP of Atlantis?", "lang": "en"}, headers={"x-naqsha": "1"})
    a = r.json()
    assert a["facts"] == [] and a["citations"] == []
    assert "Atlantis" in a["answer"] and not re.search(r"\d", a["answer"]), a["answer"]


def test_national_questions_still_answer(client):
    r = client.post("/api/ask", json={"q": "What is the population of Afghanistan?", "lang": "en"}, headers={"x-naqsha": "1"})
    assert r.json()["facts"], r.json()["answer"]


# Tests that sign in (and so write a session row) live in test_review_flow.py, in the scratch database.


def test_admin_endpoints_need_a_session(client):
    for path in ("/api/admin/reviews", "/api/admin/runs", "/api/admin/audit"):
        assert client.get(path).status_code == 401
    assert client.post("/api/admin/ingest/usgs.quakes", headers={"x-naqsha": "1"}).status_code == 401


def test_wrong_admin_password_is_refused(client):
    r = client.post("/api/admin/login", json={"password": "definitely-not-it"}, headers={"x-naqsha": "1"})
    assert r.status_code == 401


def test_security_headers(client):
    h = client.get("/api/meta").headers
    assert "default-src 'self'" in h["content-security-policy"]
    assert "frame-ancestors 'none'" in h["content-security-policy"]
    assert h["x-content-type-options"] == "nosniff"


def test_point_layers_stay_inside_afghanistan(client):
    feats = client.get("/api/layer/health.geojson").json()["features"]
    assert len(feats) > 100
    for f in feats:
        lon, lat = f["geometry"]["coordinates"]
        assert AF[0] - 0.5 <= lon <= AF[2] + 0.5 and AF[1] - 0.5 <= lat <= AF[3] + 0.5
        assert f["properties"]["adm1"]


def test_counts_and_search_cover_only_the_points_the_map_draws(client):
    """The OpenStreetMap extract reaches a little past the border. A point outside every province is stored
    but never drawn, so it is not counted and search does not return it."""
    from naqsha.core.db import connect
    meta = client.get("/api/meta").json()
    with connect() as c:
        placed = c.execute("SELECT count(*) n FROM geo.feature WHERE is_current AND adm1_id IS NOT NULL").fetchone()["n"]
        stored = c.execute("SELECT count(*) n FROM geo.feature WHERE is_current").fetchone()["n"]
    assert placed < stored                                    # the case exists in the real data
    assert meta["counts"]["features"] == sum(row["n"] for row in meta["layers"]) == placed
    for name in ("airport", "health", "education", "market"):  # layers that draw every kind they hold
        drawn = len(client.get(f"/api/layer/{name}.geojson").json()["features"])
        assert sum(row["n"] for row in meta["layers"] if row["layer"] == name) == drawn, name
    for q in ("Khorog Airport", "Torkham", "Torkham Border"):   # the first is in Tajikistan
        found = client.get("/api/search", params={"q": q}).json()["features"]
        assert all(f["adm1_id"] for f in found), q


def test_border_crossings_on_the_boundary_line_are_drawn(client):
    """A border post stands on the border; the ones within a few metres of the line belong to a district."""
    from naqsha.core.db import connect
    from naqsha.ingest.connectors.osm import BORDER_POST_M
    with connect() as c:
        left_out = c.execute(
            """SELECT f.feature_id FROM geo.feature f
               WHERE f.is_current AND f.subtype = 'border_crossing' AND f.adm1_id IS NULL AND EXISTS (
                 SELECT 1 FROM geo.boundary b WHERE b.is_primary AND b.level = 2 AND b.geom && ST_Expand(f.geom, 0.01)
                   AND ST_DWithin(b.geom::geography, f.geom::geography, %s))""", (BORDER_POST_M,)).fetchall()
    assert left_out == []
    posts = [f for f in client.get("/api/layer/infrastructure.geojson").json()["features"]
             if f["properties"]["sub"] == "border_crossing"]
    assert any(f["properties"]["name"] == "Torkham Border" for f in posts)
    assert all(f["properties"]["adm1"] for f in posts)


# ------------------------------------------------------------------ crops (GSIA agriculture yearbook 2025-26)

def test_crop_figures_are_by_province_with_their_source(client):
    maize = client.get("/api/choropleth", params={"indicator": "agri.maize_prod", "level": 1}).json()
    assert len(maize["values"]) == 34 and maize["national"] == 398864
    assert (maize["provenance"]["dataset_id"], maize["provenance"]["period"]) == ("gsia.agriculture", "2025-26")
    # Cotton is listed for the 18 provinces that grow it. The other 16 have no figure, not a zero.
    cotton = client.get("/api/choropleth", params={"indicator": "agri.cotton_prod", "level": 1}).json()
    assert len(cotton["values"]) == 18 and cotton["national"] == 158205
    # A vegetable has its own figures under the group, and the group's total is the sum of the six listed.
    veg = client.get("/api/choropleth", params={"indicator": "agri.veg_prod", "level": 1, "disagg": "potato"}).json()
    assert set(veg["disaggs"]) == {"carrot", "eggplant", "okra", "onion", "potato", "tomato", "total"}
    assert veg["national"] == 863604


def test_earlier_crop_years_exist_for_the_country_only(client):
    """The yearbook gives 2023-24 and 2024-25 in national tables. They are never spread over the provinces."""
    series, = client.get("/api/entity/AF/series", params={"indicator": "agri.wheat_prod"}).json()["series"]
    assert [(p["period"], p["value"]) for p in series["points"]] == [
        ("2023-24", 4350662), ("2024-25", 4826945), ("2025-26", 4539951)]
    earlier = client.get("/api/choropleth", params={"indicator": "agri.maize_prod", "level": 1, "dataset": "gsia.agriculture",
                                                    "period": "2024-25"})
    assert earlier.status_code == 404
    kabul, = client.get("/api/entity/AF01/series", params={"indicator": "agri.maize_prod"}).json()["series"]
    assert [p["period"] for p in kabul["points"]] == ["2025-26"]


def test_a_blank_cell_of_the_yearbook_is_not_a_zero(client):
    """Kandahar has no apple figure in the fruit table. The breakdown shows four fruits, not five with a zero."""
    parts = {p["disagg"]: p["value"] for p in client.get(
        "/api/entity/AF27/breakdown", params={"indicator": "agri.fruit_prod"}).json()["parts"]}
    assert "apple" not in parts and set(parts) == {"almond", "grape", "peach", "pomegranate", "total"}
    assert parts["total"] == sum(v for k, v in parts.items() if k != "total")


# ------------------------------------------------------------------ industry and mining (GSIA industry yearbook 2025-26)

def test_mining_and_industry_figures_are_national_only(client):
    """The yearbook's tables are for the whole country. No province or district gets a share of them."""
    catalogue = {i["indicator_id"]: i for i in client.get("/api/meta").json()["indicators"]}
    ours = [i for k, i in catalogue.items() if k.startswith(("mining.", "industry."))]
    assert len(ours) == 21 and {i["domain"] for i in ours} == {"industry"}
    assert all(set(i["coverage"]) == {"0"} for i in ours)
    assert client.get("/api/choropleth", params={"indicator": "mining.value", "level": 1}).status_code == 404
    assert client.get("/api/entity/AF01/series", params={"indicator": "mining.coal"}).json()["series"] == []
    assert not [s for s in client.get("/api/entity/AF27").json()["stats"] if s["domain"] == "industry"]


def test_mining_value_is_the_tables_total_and_its_parts_add_up_to_it(client):
    series, = client.get("/api/entity/AF/series", params={"indicator": "mining.value"}).json()["series"]
    assert [(p["period"], p["value"]) for p in series["points"]] == [("2023-24", 6051), ("2024-25", 23150), ("2025-26", 23601)]
    assert series["dataset_id"] == "gsia.industry"
    b = client.get("/api/entity/AF/breakdown", params={"indicator": "mining.value"}).json()
    parts = {p["disagg"]: p["value"] for p in b["parts"]}
    assert b["period"] == "2025-26" and len(parts) == 21
    assert parts["total"] == sum(v for k, v in parts.items() if k != "total") == 23601


def test_coal_is_the_sum_of_the_tables_two_rows_and_says_so(client):
    series, = client.get("/api/entity/AF/series", params={"indicator": "mining.coal"}).json()["series"]
    assert [(p["period"], p["value"]) for p in series["points"]] == [("2023-24", 1238), ("2024-25", 2357), ("2025-26", 2696)]
    assert "two coal rows" in series["points"][-1]["notes"] and "only one" in series["points"][0]["notes"]
    parts = {p["disagg"]: p["value"] for p in client.get(
        "/api/entity/AF/breakdown", params={"indicator": "mining.coal"}).json()["parts"]}
    assert parts == {"coal": 250, "coal_north_companies": 2446, "total": 2696}


def test_a_mineral_the_table_has_no_figure_for_in_a_year_has_no_value_that_year(client):
    """Lead and zinc first appear in 2025-26. The dashes of the two earlier years are not zeros."""
    series, = client.get("/api/entity/AF/series", params={"indicator": "mining.lead_zinc"}).json()["series"]
    assert [(p["period"], p["value"]) for p in series["points"]] == [("2025-26", 5626)]


def test_private_industry_counts_reporting_companies_and_carries_the_tables_caution(client):
    series, = client.get("/api/entity/AF/series", params={"indicator": "industry.private_companies"}).json()["series"]
    assert [(p["period"], p["value"]) for p in series["points"]] == [("2023-24", 560), ("2024-25", 667), ("2025-26", 658)]
    assert all("companies that gave their figures" in p["notes"] for p in series["points"])
    parts = {p["disagg"]: p["value"] for p in client.get(
        "/api/entity/AF/breakdown", params={"indicator": "industry.private_companies"}).json()["parts"]}
    assert parts["food"] == 107 and parts["plastics_products"] == 117
    assert parts["total"] == sum(v for k, v in parts.items() if k != "total") == 658


# ------------------------------------------------------------------ agriculture: the yearbook's national-only tables

NATIONAL_ONLY_CROPS = ("cereals", "millet", "sugar", "oilseed", "walnut", "apricot")


def test_crops_without_a_province_table_are_shown_for_the_country_only(client):
    catalogue = {i["indicator_id"]: i for i in client.get("/api/meta").json()["indicators"]}
    ours = [f"agri.{crop}_{what}" for crop in NATIONAL_ONLY_CROPS for what in ("prod", "area")]
    ours += ["agri.land_area", "agri.permanent_crops_area", "agri.pasture_area", "agri.cereal_requirement",
             "agri.cereal_import_need", "agri.cereal_commercial_import", "agri.cereal_balance"]
    assert all(set(catalogue[i]["coverage"]) == {"0"} and catalogue[i]["domain"] == "agriculture" for i in ours)
    assert client.get("/api/choropleth", params={"indicator": "agri.walnut_prod", "level": 1}).status_code == 404
    assert client.get("/api/entity/AF24/series", params={"indicator": "agri.sugar_prod"}).json()["series"] == []
    series, = client.get("/api/entity/AF/series", params={"indicator": "agri.cereals_prod"}).json()["series"]
    assert [(p["period"], p["value"]) for p in series["points"]] == [
        ("2023-24", 5205665), ("2024-25", 5841255), ("2025-26", 5545716)]
    assert all("no province table" in p["notes"] for p in series["points"])
    # What the page says under "basis": the country, not the 34 provinces of the province tables.
    stats = {s["indicator_id"]: s for s in client.get("/api/entity/AF").json()["stats"]}
    assert {stats[i]["boundary_basis"] for i in ours} == {"National"}
    assert stats["agri.barley_prod"]["boundary_basis"] == "GSIA provinces (34)"


def test_a_crop_group_without_a_province_table_is_the_sum_of_its_listed_crops(client):
    series, = client.get("/api/entity/AF/series", params={"indicator": "agri.oilseed_prod"}).json()["series"]
    assert [(p["period"], p["value"]) for p in series["points"]] == [("2023-24", 43790), ("2024-25", 63734), ("2025-26", 52042)]
    assert series["points"][-1]["notes"].startswith("Sum of sesame, flax and mustard")
    parts = {p["disagg"]: p["value"] for p in client.get(
        "/api/entity/AF/breakdown", params={"indicator": "agri.oilseed_prod"}).json()["parts"]}
    assert parts == {"sesame": 14256, "flax": 35698, "mustard": 2088, "total": 52042}


def test_land_use_is_in_the_tables_own_thousand_hectares_and_its_parts_add_up(client):
    catalogue = {i["indicator_id"]: i for i in client.get("/api/meta").json()["indicators"]}
    assert catalogue["agri.land_area"]["unit"] == catalogue["agri.pasture_area"]["unit"] == "thousand hectares"
    b = client.get("/api/entity/AF/breakdown", params={"indicator": "agri.land_area"}).json()
    parts = {p["disagg"]: p["value"] for p in b["parts"]}
    assert b["period"] == "2025-26"
    assert parts == {"forests_and_woodland": 1800, "fallow_land": 5013, "rain_fed_cultivation": 700,
                     "irrigated_cultivation": 2097, "total": 9610}
    assert sum(v for k, v in parts.items() if k != "total") == parts["total"]


def test_the_cereal_balance_keeps_a_deficit_below_zero_and_is_not_added_up_here(client):
    """Barley ends the year short while the four cereals together end it in surplus. Both are the table's own figures."""
    series, = client.get("/api/entity/AF/series", params={"indicator": "agri.cereal_balance"}).json()["series"]
    assert [(p["period"], p["value"]) for p in series["points"]] == [("2025-26", 1224)]
    assert series["points"][0]["notes"].startswith("Cereal balance sheet of the yearbook")
    parts = {p["disagg"]: p["value"] for p in client.get(
        "/api/entity/AF/breakdown", params={"indicator": "agri.cereal_balance"}).json()["parts"]}
    assert parts == {"wheat": 925, "rice": 66, "maize": 256, "barley": -24, "total": 1224}
    need = {p["disagg"]: p["value"] for p in client.get(
        "/api/entity/AF/breakdown", params={"indicator": "agri.cereal_requirement"}).json()["parts"]}
    assert need == {"wheat": 6871, "rice": 719, "maize": 408, "barley": 184, "total": 8182}


# ------------------------------------------------------------------ funders' lists (World Bank, ADB)

PROJECT_LISTS = {"wb.projects": ("dev.wb_projects", "World Bank"), "adb.iati": ("dev.adb_activities", "Asian Development Bank")}
PROJECT_KEYS = {"source_ref", "title", "status", "status_source", "approved_on", "closing_on", "start_planned", "start_actual",
                "end_planned", "end_actual", "amount_usd", "amount_basis", "disbursed_usd", "last_disbursed_on", "instrument",
                "sectors", "sector_codes", "agency", "url"}


def _projects(client, dataset_id, **params):
    r = client.get(f"/api/projects/{dataset_id}", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def _all_projects(client, dataset_id, **params):
    out, offset = [], 0
    while True:
        page = _projects(client, dataset_id, limit=200, offset=offset, **params)
        out += page["rows"]
        offset += 200
        if offset >= page["total_rows"]:
            return out


def test_each_funders_list_is_counted_for_the_country_only_and_its_statuses_add_up(client):
    lists = {x["dataset_id"]: x for x in client.get("/api/projects").json()["lists"]}
    assert set(lists) == set(PROJECT_LISTS)
    catalogue = {i["indicator_id"]: i for i in client.get("/api/meta").json()["indicators"]}
    for dataset_id, (indicator, funder) in PROJECT_LISTS.items():
        x = lists[dataset_id]
        assert (x["indicator_id"], x["funder"], x["boundary_basis"], x["status"]) == (indicator, funder, "National", "verified")
        assert re.fullmatch(r"\d{4}-\d{2}", x["period"]) and x["methodology"] and x["url"].startswith("https://")
        rows = _all_projects(client, dataset_id)
        assert x["records"] == len(rows) == sum(s["records"] for s in x["statuses"]) > 10
        # The figure in the catalogue is this count, with the same count per status under it.
        parts = {p["disagg"]: p["value"] for p in client.get("/api/entity/AF/breakdown", params={"indicator": indicator}).json()["parts"]}
        assert parts == {"total": x["records"], **{s["status"]: s["records"] for s in x["statuses"]}}
        # A list is national: no province has it, and it is not on the map.
        assert set(catalogue[indicator]["coverage"]) == {"0"} and catalogue[indicator]["unit_type"] == "count"
        assert client.get("/api/choropleth", params={"indicator": indicator, "level": 1}).status_code == 404
        assert client.get("/api/entity/AF01/series", params={"indicator": indicator}).json()["series"] == []


def test_a_record_carries_what_its_funder_reports_and_nothing_that_places_or_names_a_person(client):
    for dataset_id, (_, funder) in PROJECT_LISTS.items():
        rows = _all_projects(client, dataset_id)
        assert len({r["source_ref"] for r in rows}) == len(rows)
        for r in rows:
            assert set(r) == PROJECT_KEYS, r["source_ref"]                # no coordinates, no place, no contact, no description
            assert r["title"] and r["status_source"] and r["status"] in ("pipeline", "active", "finalisation", "closed", "cancelled",
                                                                         "suspended", "unknown")
            assert (r["amount_usd"] is None) == (r["amount_basis"] is None)
            assert r["amount_usd"] is None or r["amount_usd"] > 0          # a zero in a list is "not given"
            assert r["url"] is None or r["url"].startswith(("https://projects.worldbank.org/", "https://www.adb.org/projects/"))
            for d in ("approved_on", "closing_on", "start_planned", "start_actual", "end_planned", "end_actual", "last_disbursed_on"):
                assert r[d] is None or re.fullmatch(r"\d{4}-\d{2}-\d{2}", r[d])
            assert r["last_disbursed_on"] is None or r["disbursed_usd"] is not None
    bank = _all_projects(client, "wb.projects")
    # Only an approved World Bank record has a commitment: a pipeline or dropped project's amount was proposed.
    assert {(r["status"], r["amount_basis"]) for r in bank if r["amount_basis"]} <= {
        ("active", "commitment"), ("closed", "commitment"), ("pipeline", "proposed"), ("cancelled", "proposed")}
    assert {r["status_source"] for r in bank if r["status"] == "cancelled"} == {"Dropped"}
    assert all(re.fullmatch(r"P\d{6}", r["source_ref"]) and r["disbursed_usd"] is None and r["start_actual"] is None for r in bank)
    adb = _all_projects(client, "adb.iati")
    assert all(r["approved_on"] is None and r["closing_on"] is None and len(r["sector_codes"]) >= len(r["sectors"]) for r in adb)
    assert {r["status_source"] for r in adb} <= {"Pipeline/identification", "Implementation", "Finalisation", "Closed", "Cancelled", "Suspended"}
    assert {r["instrument"] for r in adb} <= {"Standard grant", "Standard loan", None}


def test_records_come_newest_first_and_can_be_narrowed_by_status_or_by_words(client):
    page = _projects(client, "wb.projects")
    assert len(page["rows"]) == 20 and page["total_rows"] > 20 and page["status"] is None
    dated = [r["approved_on"] for r in _all_projects(client, "wb.projects") if r["approved_on"]]
    assert dated == sorted(dated, reverse=True)
    lists = {x["dataset_id"]: x for x in client.get("/api/projects").json()["lists"]}
    for s in lists["wb.projects"]["statuses"]:
        got = _all_projects(client, "wb.projects", status=s["status"])
        assert len(got) == s["records"] and {r["status"] for r in got} == {s["status"]}
    assert _projects(client, "wb.projects", status="suspended")["total_rows"] == 0          # a status no record has is an empty list
    one = _projects(client, "wb.projects", limit=1)["rows"][0]
    assert one["source_ref"] in {r["source_ref"] for r in _projects(client, "wb.projects", q=one["source_ref"].lower())["rows"]}
    roads = _all_projects(client, "adb.iati", q="road")
    assert roads and all("road" in " ".join([r["title"], r["agency"] or "", *r["sectors"]]).lower() for r in roads)
    assert _projects(client, "adb.iati", q="%")["total_rows"] == 0 and _projects(client, "adb.iati", q="_")["total_rows"] == 0
    # Pages do not overlap.
    first, second = _projects(client, "adb.iati", limit=5), _projects(client, "adb.iati", limit=5, offset=5)
    assert not {r["source_ref"] for r in first["rows"]} & {r["source_ref"] for r in second["rows"]}


def test_an_unknown_list_or_status_is_not_found_and_a_parameter_the_route_does_not_read_is_refused(client):
    for path, params in (("/api/projects/gsia.exports", {}), ("/api/projects/wb.projects'--", {}),
                         ("/api/projects/wb.projects", {"status": "finished"}), ("/api/projects/wb.projects", {"status": "active;DROP"})):
        assert client.get(path, params=params).status_code == 404, (path, params)
    assert client.get("/api/projects/wb.projects", params={"limit": 100000}).status_code == 422
    assert client.get("/api/projects/wb.projects", params={"q": "x" * 500}).status_code == 422
    assert client.get("/api/projects/wb.projects", params={"province": "AF01"}).status_code == 400     # there is no list by province
    assert client.get("/api/projects", params={"funder": "x"}).status_code == 400
    # The sources page counts a list's records with the dataset.
    datasets = {d["dataset_id"]: d for d in client.get("/api/sources").json()["datasets"]}
    lists = {x["dataset_id"]: x for x in client.get("/api/projects").json()["lists"]}
    for dataset_id in PROJECT_LISTS:
        assert datasets[dataset_id]["project_rows"] == lists[dataset_id]["records"] and datasets[dataset_id]["version_status"] == "published"
    assert datasets["gsia.exports"]["project_rows"] == 0


# ------------------------------------------------------------------ trade and transit (GSIA tables for 2025-26)

TRADE_TOTALS = {"export": 1709466399, "import": 13431444071.02, "duty_free_import": 412701992, "reexport": 13555709,
                "transit": 421218.4323}


def _trade(client, flow, kind, **params):
    r = client.get(f"/api/trade/{flow}", params={"kind": kind, **params})
    assert r.status_code == 200, r.text
    return r.json()


def _all_trade_rows(client, flow, kind, **params):
    out, offset = [], 0
    while True:
        page = _trade(client, flow, kind, limit=200, offset=offset, **params)
        out += page["rows"]
        offset += 200
        if offset >= page["total_rows"]:
            return out


def test_each_trade_flow_has_its_tables_own_total_for_the_country_only(client):
    flows = {f["flow"]: f for f in client.get("/api/trade").json()["flows"]}
    assert {k: f["value"] for k, f in flows.items()} == TRADE_TOTALS
    assert {f["period"] for f in flows.values()} == {"2025-26"} and {f["boundary_basis"] for f in flows.values()} == {"National"}
    assert flows["transit"]["unit"] == "tonnes" and flows["import"]["unit"] == "US$"
    assert flows["import"]["dataset_id"] == "gsia.imports" and flows["duty_free_import"]["dataset_id"] == "gsia.duty_free_imports"
    # The totals are indicator values like any other: for the country, never for a province, never on the map.
    catalogue = {i["indicator_id"]: i for i in client.get("/api/meta").json()["indicators"]}
    for f in flows.values():
        assert set(catalogue[f["indicator_id"]]["coverage"]) == {"0"}
        assert client.get("/api/choropleth", params={"indicator": f["indicator_id"], "level": 1}).status_code == 404
        assert client.get("/api/entity/AF01/series", params={"indicator": f["indicator_id"]}).json()["series"] == []
    # GSIA's exports of goods and the World Bank's exports of goods and services are two statistics, side by side.
    assert catalogue["econ.exports_usd"]["name_en"] != catalogue["trade.exports"]["name_en"]


def test_every_table_of_a_flow_adds_up_to_the_flows_total(client):
    """Nothing is dropped and nothing is counted twice: each table, read whole, gives the grand total again."""
    views = {f["flow"]: f["views"] for f in client.get("/api/trade").json()["flows"]}
    for flow, total in TRADE_TOTALS.items():
        assert views[flow], flow
        for view in views[flow]:
            rows = _all_trade_rows(client, flow, view["kind"])
            assert len(rows) == view["rows"]
            measure = "quantity" if flow == "transit" else "value_usd"
            assert abs(sum(r[measure] for r in rows) - total) <= 0.01 * len(rows) ** 0.5 + 0.02, (flow, view)


def test_trade_rows_come_largest_first_with_the_tables_own_words(client):
    top = _trade(client, "export", "commodity", limit=3)
    assert top["table"] == "Table 11" and top["measure"] == "value_usd" and top["total_rows"] == 288
    assert top["dataset"]["dataset_id"] == "gsia.exports"
    values = [r["value_usd"] for r in top["rows"]]
    assert values == sorted(values, reverse=True) and top["top"] == values[0]
    assert all(r["hs_code"].isdigit() and len(r["hs_code"]) == 8 and r["sector"] for r in top["rows"])
    sectors = _trade(client, "import", "sector")
    assert sectors["total_rows"] == 5 and abs(sum(r["value_usd"] for r in sectors["rows"]) - TRADE_TOTALS["import"]) < 0.02
    # A country and the commodities under it: the commodities add up to the country's own row.
    partners = {r["partner"]: r for r in _all_trade_rows(client, "export", "partner")}
    assert partners["Pakistan"]["partner_code"] == "586"
    under = _all_trade_rows(client, "export", "partner_commodity", partner="Pakistan")
    assert under and {r["partner"] for r in under} == {"Pakistan"}
    assert abs(sum(r["value_usd"] for r in under) - partners["Pakistan"]["value_usd"]) < 1


def test_transit_is_in_tonnes_by_the_posts_and_countries_the_tables_name(client):
    pairs = _all_trade_rows(client, "transit", "post_pair")
    assert all(r["unit"] == "Ton" and r["value_usd"] is None for r in pairs)
    biggest = pairs[0]
    assert (biggest["post_in"], biggest["post_out"]) == ("Torkham", "Hairatan") and round(biggest["quantity"]) == 120723
    # Potatoes from Pakistan to Uzbekistan are the largest single movement in the country table.
    od = _trade(client, "transit", "origin_partner_commodity", origin="Pakistan", partner="Uzbekistan", limit=1)["rows"][0]
    assert od["commodity"].strip() == "Potato" and round(od["quantity"]) == 168268
    entering = _trade(client, "transit", "post_pair", post_in="Torkham")
    assert entering["total_rows"] == 7 and {r["post_in"] for r in entering["rows"]} == {"Torkham"}
    # Re-exports name the producing country and the destination, each with the code the table gives.
    row = _trade(client, "reexport", "origin_partner", limit=1)["rows"][0]
    assert row["origin"] and row["partner"] and len(row["origin_code"]) == 3 and len(row["partner_code"]) == 3


def test_trade_search_takes_wildcards_literally_and_unknown_tables_are_not_found(client):
    saffron = _trade(client, "export", "commodity", q="saffron")
    assert 0 < saffron["total_rows"] < 10 and all("saffron" in r["commodity"].lower() for r in saffron["rows"])
    assert _trade(client, "export", "commodity", q="%")["total_rows"] == 0
    assert _trade(client, "export", "commodity", q="_")["total_rows"] == 0
    assert _trade(client, "export", "commodity", q="0806")["total_rows"] >= 1            # by HS code
    for path, params in (("/api/trade/smuggling", {"kind": "commodity"}), ("/api/trade/export", {"kind": "province"}),
                         ("/api/trade/export", {"kind": "commodity", "period": "2025;DROP"})):
        assert client.get(path, params=params).status_code == 404
    assert client.get("/api/trade/export").status_code == 422                            # the table must be named
    assert client.get("/api/trade/export", params={"kind": "commodity", "limit": 100000}).status_code == 422
    assert client.get("/api/trade/export", params={"kind": "commodity", "partner": "x" * 500}).status_code == 422
    assert _trade(client, "export", "partner_commodity", partner="Atlantis") == {
        "flow": "export", "kind": "partner_commodity", "period": "2025-26", "measure": "value_usd", "total_rows": 0,
        "top": None, "table": None, "dataset": None, "rows": []}
    # No table is by province: a province name finds nothing, because the source has no such table.
    assert _trade(client, "import", "partner", q="Kandahar")["total_rows"] == 0


# ------------------------------------------------------------------ geology (USGS Open-File Report 2007-1214)
MINERAL_CLASSES = {"occurrence", "showing", "deposit_small", "deposit_medium", "deposit_large", "not_stated"}
MINERAL_FAMILIES = {"energy", "metal", "industrial", "precious", "stone", "rare"}


def test_mineral_records_carry_the_class_and_family_the_map_draws(client):
    feats = client.get("/api/layer/mineral.geojson").json()["features"]
    assert len(feats) > 900
    for f in feats:
        lon, lat = f["geometry"]["coordinates"]
        assert AF[0] <= lon <= AF[2] and AF[1] <= lat <= AF[3]
        p = f["properties"]
        assert p["adm1"] and p["cls"] in MINERAL_CLASSES and p["fam"] in MINERAL_FAMILIES and p["st"] == "verified", p["fid"]
    meta = client.get("/api/meta").json()
    assert sum(row["n"] for row in meta["layers"] if row["layer"] == "mineral") == len(feats)
    # Most records are occurrences and showings. The layer is not a list of deposits, and the page must not draw it as one.
    deposits = [f for f in feats if f["properties"]["cls"].startswith("deposit_")]
    assert 0 < len(deposits) < len(feats) / 4


def test_a_mineral_record_says_where_it_comes_from_and_claims_no_reserve(client):
    from naqsha.core.db import connect
    found = [f for f in client.get("/api/search", params={"q": "Aynak"}).json()["features"] if f["layer"] == "mineral"]
    assert found and found[0]["cls"] == "deposit_large"
    f = client.get(f"/api/feature/{found[0]['feature_id']}").json()
    assert f["dataset_id"] == "usgs.minerals" and f["tier"] == 2 and f["verification_status"] == "verified"
    assert f["observed_on"] == "2007-01-01" and "public domain" in f["license"].lower()
    assert f["attrs"]["status"] == "deposit_large" and f["attrs"]["quoted_resource"] and f["attrs"]["source_id"]
    with connect() as c:
        rows = c.execute("SELECT attrs FROM geo.feature WHERE layer = 'mineral' AND is_current").fetchall()
        caveats = c.execute("SELECT caveats FROM meta.dataset WHERE dataset_id = 'usgs.minerals'").fetchone()["caveats"]
    keys = {k for r in rows for k in r["attrs"]}
    assert not [k for k in keys if "reserve" in k or "active" in k or "operat" in k]   # nothing says a mine is worked
    assert {r["attrs"]["status"] for r in rows} <= MINERAL_CLASSES
    assert "not a list of working mines" in caveats and "reserve estimate" in caveats


@pytest.mark.parametrize("q", ["lithium", "coal", "مس", "طلا", "سره زر"])
def test_minerals_are_found_by_commodity_in_three_languages(client, q):
    found = [f for f in client.get("/api/search", params={"q": q}).json()["features"] if f["layer"] == "mineral"]
    assert found, q
    assert all(f["adm1_id"] and f["cls"] in MINERAL_CLASSES and f["com"] for f in found)


def test_commodity_search_lists_deposits_before_occurrences(client):
    found = [f["cls"] for f in client.get("/api/search", params={"q": "مس", "limit": 25}).json()["features"]]
    assert found[0].startswith("deposit_")
    first_other = next(i for i, cls in enumerate(found) if not cls.startswith("deposit_"))
    assert not [cls for cls in found[first_other:] if cls.startswith("deposit_")]


def test_pegmatite_fields_are_areas_and_passes_are_points(client):
    meta = client.get("/api/meta").json()
    areas = client.get("/api/layer/pegmatite.geojson").json()["features"]
    assert len(areas) > 10 and {"layer": "pegmatite", "n": len(areas)} in meta["areas"]
    assert {f["geometry"]["type"] for f in areas} <= {"Polygon", "MultiPolygon"}
    assert all(f["properties"]["name"] and f["properties"]["ds"] == "usgs.minerals" for f in areas)
    passes = client.get("/api/layer/terrain.geojson").json()["features"]
    assert len(passes) > 150
    assert len(passes) == sum(row["n"] for row in meta["layers"] if row["layer"] == "terrain")
    assert all(f["properties"]["sub"] == "pass" and f["properties"]["name"] and f["properties"]["adm1"] for f in passes)
    assert any("Salang" in f["properties"]["name"] for f in passes)


def test_a_profile_counts_its_mineral_records_by_the_class_of_the_source(client):
    aynak = [f for f in client.get("/api/search", params={"q": "Aynak"}).json()["features"] if f["layer"] == "mineral"][0]
    for entity in ("AF", aynak["adm1_id"]):
        profile = client.get(f"/api/entity/{entity}").json()
        records = sum(row["n"] for row in profile["layers"] if row["layer"] == "mineral")
        assert records > 0 and sum(row["n"] for row in profile["mineral_classes"]) == records, entity
        assert {row["cls"] for row in profile["mineral_classes"]} <= MINERAL_CLASSES
        assert any(row["cls"] == "deposit_large" for row in profile["mineral_classes"]), entity


def test_no_sensitive_infrastructure_is_published(client):
    feats = client.get("/api/layer/infrastructure.geojson").json()["features"]
    banned = {"substation", "power_line", "tower", "mast", "military", "police", "embassy"}
    assert not [f for f in feats if f["properties"]["sub"] in banned]


def test_search_finds_places_in_english_and_dari(client):
    for q in ("Herat", "هرات"):
        places = client.get("/api/search", params={"q": q}).json()["places"]
        assert places and places[0]["entity_id"] == "AF32", q


def test_vector_tiles(client):
    r = client.get("/tiles/adm1/5/22/12.mvt")
    assert r.status_code == 200 and len(r.content) > 100
    assert client.get("/tiles/secret/5/22/12.mvt").status_code == 404
    assert client.get("/tiles/adm1/40/0/0.mvt").status_code == 404


def test_csv_export_carries_attribution(client):
    r = client.get("/api/export", params={"indicator": "pop.total", "level": 1, "fmt": "csv"})
    assert r.status_code == 200
    head = r.text.splitlines()[0].lower()
    assert "source" in head or "dataset" in head


def _ask(client, q):
    r = client.post("/api/ask", json={"q": q, "lang": "en"}, headers={"x-naqsha": "1"})
    assert r.status_code == 200
    return r.json()


def test_assistant_asks_which_district_when_two_share_a_name(client):
    # Nawa is a district in Ghazni (AF1119) and in Helmand (AF3003): never guess one of them.
    a = _ask(client, "What is the population of Nawa?")
    assert a["facts"] == [] and a["citations"] == []
    assert "Nawa, Ghazni" in a["answer"] and "Nawa, Helmand" in a["answer"]


@pytest.mark.parametrize("q, expected", [
    ("What is the population of Nawa, Helmand?", "AF3003"),
    ("Population of Nawa district in Ghazni", "AF1119"),
    ("Kandahar district population", "AF2701"),   # not Dand, whose former name was Kandahar
])
def test_assistant_uses_the_province_to_pick_the_district(client, q, expected):
    a = _ask(client, q)
    assert [f["entity_id"] for f in a["facts"]] == [expected], a["answer"]


def test_assistant_ranking_without_data_says_so_without_numbers(client):
    a = _ask(client, "Which district of Ghazni has the most schools?")
    assert a["facts"] == [] and a["citations"] == [] and a["action"] is None
    assert "Ghazni" in a["answer"] and not re.search(r"\d", a["answer"]), a["answer"]


def test_district_ranking_names_the_province(client):
    a = _ask(client, "Which district has the highest population?")
    assert a["facts"] and "Kabul, Kabul" in a["answer"]


def test_a_kept_answer_has_one_address(client):
    """The CDN keeps one answer per address, so an address nobody needs is refused before the database is asked."""
    assert client.get("/api/meta?again=1").status_code == 400
    r = client.get("/api/entities", params={"level": 1, "again": 1})
    assert r.status_code == 400 and r.json()["title"] == "Unknown query parameter"
    assert client.get("/api/export", params={"indicator": "pop.total", "level": 1, "format": "csv"}).status_code == 400
    assert client.get("/api/entities", params={"level": 1}).status_code == 200
    for path, seconds in (("/api/layer/health.geojson", 300), ("/api/mask.geojson", 86400)):
        assert f"s-maxage={seconds}" in client.get(path).headers["cache-control"]


def test_a_question_pasted_with_a_tab_or_written_with_a_half_space_is_answered(client):
    assert client.post("/api/ask", json={"q": "population\tof Herat\n", "lang": "en"}).status_code == 200
    assert client.post("/api/ask", json={"q": "نفوس ولایت‌ هرات", "lang": "prs"}).status_code == 200


@pytest.mark.parametrize("stack", ["%2E%2E", "Noto Sans..Regular", "a.b"])   # encoded, so the client keeps ".."
def test_glyph_proxy_refuses_dotted_font_stacks(client, stack):
    assert client.get(f"/glyphs/{stack}/0-255.pbf").status_code == 404


def test_a_point_outside_the_boundaries_has_no_record_page_either(client):
    """Such a point is not drawn, counted or searched (see /api/meta); asking for it by its id finds nothing too."""
    from naqsha.api import db
    outside = db.one("SELECT feature_id FROM geo.feature WHERE is_current AND adm1_id IS NULL ORDER BY feature_id LIMIT 1")
    inside = db.one("SELECT feature_id FROM geo.feature WHERE is_current AND adm1_id IS NOT NULL ORDER BY feature_id LIMIT 1")
    assert client.get(f"/api/feature/{inside['feature_id']}").status_code == 200
    if outside is None:
        pytest.skip("this copy stores no point outside the boundaries")
    assert client.get(f"/api/feature/{outside['feature_id']}").status_code == 404


def test_no_value_served_carries_the_projects_working_name(client):
    from naqsha.api import db
    named = db.one("""SELECT count(*) n FROM stat.observation
                      WHERE is_current AND (methodology ILIKE '%%naqsha%%' OR notes ILIKE '%%naqsha%%')""")["n"]
    assert named == 0
    assert "naqsha" not in client.get("/api/sources").text.lower()


def test_conflicts_only_describe_published_data(client):
    from naqsha.api import db
    ids = [c["review_id"] for c in client.get("/api/conflicts").json()]
    if ids:
        held = db.rows("""SELECT r.review_id FROM meta.review_item r JOIN meta.dataset_version v USING (version_id)
                          WHERE r.review_id = ANY(%s) AND v.status <> 'published'""", (ids,))
        assert held == []


# ------------------------------------------------------------------ sites the atlas never shows
def test_no_stored_feature_is_a_sensitive_site():
    """Every stored row, current or not, judged by its attributes and all its names."""
    from naqsha.core.db import connect
    from naqsha.ingest.sensitive import names_a_site, sensitive, stored_tags
    with connect() as c:
        rows = c.execute("SELECT feature_id, dataset_id, layer, subtype, name, name_local, names, attrs FROM geo.feature").fetchall()
    assert rows
    assert [r["feature_id"] for r in rows if sensitive(stored_tags(r), r["layer"])] == []
    assert [r["feature_id"] for r in rows if names_a_site((r["attrs"] or {}).get("addr_city"), "place")] == []
    # A mapped office with neither a name nor a stated kind cannot be judged, so none is stored.
    assert [r["feature_id"] for r in rows if r["dataset_id"] == "osm.infra" and r["subtype"] == "government"
            and not (r["name"] or r["name_local"]) and "government" not in (r["attrs"] or {})] == []


@pytest.mark.parametrize("word", ["police", "prison", "embassy", "military", "checkpoint", "پولیس", "قوماندانی", "سفارت"])
def test_search_finds_no_security_site(client, word):
    # The search is fuzzy, so a word can find an unrelated name ("پولی", a mountain, for "پولیس"). What must never
    # come back is a feature that carries the word, or any name the sensitive-site rule would leave out.
    from naqsha.ingest.sensitive import names_a_site
    found = client.get("/api/search", params={"q": word}).json()["features"]
    assert [f["feature_id"] for f in found if word in f"{f['name'] or ''} {f['name_local'] or ''}".lower()] == []
    assert [f["feature_id"] for f in found
            if names_a_site(f["name"], f["layer"]) or names_a_site(f["name_local"], f["layer"])] == []


def test_no_road_or_river_carries_the_name_of_a_security_site_or_an_empty_cell_as_text():
    from naqsha.core.db import connect
    from naqsha.ingest.sensitive import names_a_site
    with connect() as c:
        rows = c.execute("SELECT segment_id, name, name_local FROM geo.network "
                         "WHERE name IS NOT NULL OR name_local IS NOT NULL").fetchall()
    assert rows
    assert [r["segment_id"] for r in rows if "nan" in (r["name"], r["name_local"])] == []
    assert [r["segment_id"] for r in rows if names_a_site(r["name"]) or names_a_site(r["name_local"])] == []


def test_stored_openstreetmap_data_was_loaded_under_the_present_rule(client):
    """A changed rule must reach data that is already stored (ingest/reapply.py)."""
    from naqsha.ingest.reapply import outdated
    assert outdated() == [], "restart the scheduler or run: python -m naqsha.cli reapply-rule"


def test_every_loader_that_applies_the_rule_is_run_again_when_the_rule_changes():
    """A loader that records the rule's id is one whose data a new word must reach, so reapply has to list it."""
    from naqsha.core.db import connect
    from naqsha.ingest.reapply import RULED_CONNECTORS
    with connect() as c:
        judged = {r["connector"] for r in c.execute(
            "SELECT DISTINCT d.connector FROM meta.dataset d JOIN meta.dataset_version v USING (dataset_id) "
            "WHERE v.validation ? 'sensitive_rule'").fetchall()}
    assert judged and judged <= set(RULED_CONNECTORS), sorted(judged - set(RULED_CONNECTORS))


def test_no_stored_area_is_named_after_a_sensitive_site():
    """Basins, pegmatite fields and IPC areas, judged by their label and attributes as a loader judges a record."""
    from naqsha.core.db import connect
    from naqsha.ingest.sensitive import sensitive
    with connect() as c:
        rows = c.execute("SELECT area_id, layer, label, attrs FROM geo.area").fetchall()
    assert rows
    assert [r["area_id"] for r in rows if sensitive({**(r["attrs"] or {}), "name": r["label"] or ""}, r["layer"])] == []


def test_the_served_basemap_was_built_from_the_download_under_the_present_rule():
    from naqsha.core.config import BASEMAP
    from naqsha.ingest import basemap
    if not BASEMAP.exists():
        pytest.skip("no basemap archive on this machine")
    assert basemap.is_current(), "run: python -m naqsha.cli basemap"


def test_the_served_basemap_holds_nothing_the_atlas_never_shows(client):
    """Every tile of the archive behind /basemap.pmtiles: no points of interest, no military or airfield
    area, no runway, and no label or road name that the sensitive-site rule matches."""
    import gzip

    from pmtiles.reader import MmapSource, all_tiles

    from naqsha.core.config import BASEMAP_PUBLIC
    from naqsha.ingest import basemap as bm
    from naqsha.ingest.sensitive import names_a_site
    if not BASEMAP_PUBLIC.exists():
        pytest.skip("no basemap archive on this machine")
    served = client.get("/basemap.pmtiles", headers={"Range": "bytes=0-126"})
    assert served.status_code == 206 and served.content == BASEMAP_PUBLIC.read_bytes()[:127]

    layers, kinds, names = set(), set(), {}
    with BASEMAP_PUBLIC.open("rb") as f:
        for _, data in all_tiles(MmapSource(f)):
            for field, _, layer, _ in bm._fields(gzip.decompress(data)):
                if field != 3:
                    continue
                name, keys, values = "", [], []
                for n, _, v, _ in bm._fields(layer):
                    if n == 1:
                        name = bytes(v).decode()
                    elif n == 3:
                        keys.append(bytes(v).decode())
                    elif n == 4:
                        values.append(bm._string_value(bytes(v)))
                layers.add(name)
                texts = {v for v in values if v}
                if name in bm.DROPPED_KINDS:
                    kinds |= texts & set().union(*bm.DROPPED_KINDS[name].values())
                if any(bm.NAME_KEY.match(k) for k in keys):
                    names.setdefault(name, set()).update(texts)
    assert "places" in layers and "roads" in layers and "pois" not in layers
    assert kinds == set()
    # A layer's value table holds kinds as well as names; a kind such as "military" would be caught too.
    assert {n for n in names["places"] if names_a_site(n, "place")} == set()
    assert {n for layer, found in names.items() if layer != "places" for n in found if names_a_site(n)} == set()


def test_the_question_box_answers_trade_from_the_national_tables_and_keeps_the_wider_figure_apart(client):
    a = _ask(client, "What does Afghanistan export?")          # once answered with the exchange rate: "afghani"
    assert a["action"]["indicator"] == "trade.exports" and a["facts"][0]["value"] == TRADE_TOTALS["export"]
    assert a["facts"][0]["dataset_id"] == "gsia.exports" and a["facts"][0]["period"] == "2025-26"
    for q, indicator in (("Imports of Afghanistan?", "trade.imports"), ("re-exports of Afghanistan", "trade.reexports"),
                         ("duty free imports of Afghanistan", "trade.duty_free_imports"),
                         ("goods in transit, Afghanistan", "trade.transit"),
                         ("exports of goods and services of Afghanistan", "econ.exports_usd"),
                         ("imports of goods and services of Afghanistan", "econ.imports_usd"),
                         ("exchange rate of the afghani in Afghanistan", "econ.fx_afn_usd")):
        assert _ask(client, q)["action"]["indicator"] == indicator, q
    # Words that only contain a trade word are not trade questions.
    for q in ("important roads in Herat", "transport in Herat", "transition in Afghanistan"):
        a = _ask(client, q)
        assert not (a["action"] or {}).get("indicator", "").startswith("trade."), q
    # A province has no trade figure, and none is made up from the national one.
    a = _ask(client, "exports of Herat")
    assert a["facts"] == [] and "no value" in a["answer"]


def test_coverage_counts_agree_with_the_place_profile(client):
    r = client.get("/api/coverage")
    assert r.status_code == 200
    cov = r.json()
    assert cov["totals"]["1"] == 34
    kabul = next(p for p in cov["places"] if p["entity_id"] == "AF01")
    prof = client.get("/api/entity/AF01").json()
    by_layer: dict[str, int] = {}
    for row in prof["layers"]:
        by_layer[row["layer"]] = by_layer.get(row["layer"], 0) + row["n"]
    assert kabul["layers"] == by_layer
    by_domain: dict[str, int] = {}
    for s in prof["stats"]:
        by_domain[s["domain"]] = by_domain.get(s["domain"], 0) + 1
    assert kabul["domains"] == by_domain
    # Every level of every statistic says how many places it covers out of how many there are.
    for i in cov["indicators"]:
        for lv, c in i["levels"].items():
            assert 0 < c["units"] <= c["of"] == cov["totals"][lv]
            assert len(c["missing"]) == (c["of"] - c["units"] if c["of"] - c["units"] <= cov["missing_listed"] else 0)
    assert client.get("/api/coverage", params={"x": "1"}).status_code == 400


def test_each_period_of_a_source_carries_its_dates_for_the_time_slider(client):
    ch = client.get("/api/choropleth", params={"indicator": "disp.idps", "level": 1}).json()
    alts = [a for a in ch["alternatives"] if a["dataset_id"] == ch["provenance"]["dataset_id"]]
    assert len(alts) > 2
    for a in alts:
        assert a["period_start"] <= a["period_end"]
    starts = sorted(a["period_start"] for a in alts)
    assert len(set(starts)) == len(starts)          # one entry per period, so the slider has one stop per period
