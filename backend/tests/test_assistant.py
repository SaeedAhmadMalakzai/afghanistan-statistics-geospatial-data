"""The question box (assistant/engine.py) and the search keys it shares with search, against the local database.

Read-only. Most tests call the engine directly, so they do not count against /api/ask's limit of 40 questions a minute
from one address (the API tests already ask about 25). Skipped when NAQSHA_DB_URL is not set.
"""
import json
import os
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("NAQSHA_DB_URL"), reason="needs the local database")

WEB = Path(__file__).resolve().parents[2] / "web"
FA_DIGIT = "[۰-۹]"


def ask(q: str, lang: str) -> dict:
    from naqsha.assistant.engine import answer
    return answer(q, lang)


def cited(a: dict) -> bool:
    """Every fact names a dataset, and every such dataset is in the citations."""
    ids = {c["dataset_id"] for c in a["citations"]}
    return bool(a["facts"]) and all(f["dataset_id"] in ids for f in a["facts"])


# ------------------------------------------------------------------ comparisons and rankings

@pytest.mark.parametrize("q, lang", [("Compare Kabul and Kandahar", "en"), ("مقایسه کابل و قندهار", "prs"),
                                     ("کابل او کندهار پرتله کړئ", "ps")])
def test_two_places_without_a_topic_are_compared_not_just_the_first(q, lang):
    a = ask(q, lang)
    assert a["kind"] == "compare", a["answer"]
    assert a["action"]["type"] == "compare" and a["action"]["ids"] == ["AF01", "AF27"]
    assert {f["entity_id"] for f in a["facts"]} == {"AF01", "AF27"} and cited(a)


def test_largest_earthquakes_in_a_province_are_that_provinces_own():
    from naqsha.api import db
    a = ask("Largest earthquakes in Badakhshan", "en")
    top = db.rows("SELECT magnitude::float8 m FROM geo.event WHERE kind='earthquake' AND adm1_id='AF17' "
                  "ORDER BY magnitude DESC, occurred_at DESC LIMIT 5")
    assert a["kind"] == "rank", a["answer"]
    assert [f["value"] for f in a["facts"]] == [r["m"] for r in top]
    assert all(f["entity_id"].startswith("AF17") for f in a["facts"]) and cited(a)
    assert a["action"]["entity_id"] == "AF17" and a["action"]["overlay"] == "earthquakes"
    assert "Badakhshan" in a["answer"] and f"M{top[0]['m']:.1f}" in a["answer"]


def test_a_ranking_in_a_named_province_ranks_that_provinces_districts():
    a = ask("Highest population in Herat", "en")
    assert a["kind"] == "rank", a["answer"]
    assert a["action"]["level"] == 2 and a["action"]["focus"] == "AF32"
    assert all(len(f["entity_id"]) == 6 and f["entity_id"].startswith("AF32") for f in a["facts"])
    assert "Herat" in a["answer"]


def test_a_ranking_in_a_province_without_district_figures_gives_the_provinces_own_figure():
    a = ask("most schools in Herat", "en")
    assert a["kind"] == "value" and [f["entity_id"] for f in a["facts"]] == ["AF32"], a["answer"]


@pytest.mark.parametrize("q", ["کوم ولایت ډېر ډاکټران لري؟", "کوم ولایت ډیر ډاکټران لري؟", "کوم ولایت تر ټولو ډېر ډاکټران لري؟"])
def test_the_pashto_word_for_most_asks_for_a_ranking(q):
    a = ask(q, "ps")
    assert a["kind"] == "rank", a["answer"]
    assert a["action"]["indicator"] == "health.doctors" and a["action"]["level"] == 1


# ------------------------------------------------------------------ Dari and Pashto words

@pytest.mark.parametrize("q, lang", [("ناامنی غذایی در غور", "prs"), ("په غور کې د خوړو ناامني", "ps")])
def test_food_insecurity_is_understood_in_dari_and_pashto(q, lang):
    a = ask(q, lang)
    assert a["kind"] == "value", a["answer"]
    assert a["action"]["indicator"] == "food.ipc_phase" and [f["entity_id"] for f in a["facts"]] == ["AF23"]


@pytest.mark.parametrize("q, lang, indicator", [
    ("کدام ولایت کمترین مراکز صحی در هر ۱۰۰ هزار نفر را دارد؟", "prs", "health.facilities_per_100k"),
    ("کوم ولایت په هرو ۱۰۰ زرو تنو کې تر ټولو لږ روغتیايي مرکزونه لري؟", "ps", "health.facilities_per_100k"),
    ("داکتران در هر ۱۰۰٬۰۰۰ نفر در کابل", "prs", "health.doctors_per_100k"),
    ("په هرات کې په هرو سلو زرو تنو کې د ښوونځیو شمېر", "ps", "edu.schools_per_100k"),
    ("Which province has the most hospital beds per 10,000 people?", "en", "health.beds_per_10k"),
])
def test_rates_per_100000_people_are_understood_in_every_language(q, lang, indicator):
    a = ask(q, lang)
    assert a["action"] and a["action"]["indicator"] == indicator, a["answer"]


def test_dari_and_pashto_answers_use_their_own_digits_and_unit_words():
    assert "۲٫۴۳ میلیون" in ask("نفوس هرات", "prs")["answer"]
    assert "۲٫۴۳ میلیونه" in ask("د هرات نفوس", "ps")["answer"]
    a = ask("تعداد داکتران در کابل", "prs")
    assert a["kind"] == "value" and re.search(f"{FA_DIGIT}[۰-۹٬]* داکتر", a["answer"]), a["answer"]
    a = ask("د کابل ډاکټران", "ps")
    assert re.search(f"{FA_DIGIT}[۰-۹٬]* ډاکټران", a["answer"]), a["answer"]


def test_rankings_keep_their_units():
    assert re.search(r"\d+\.\d%", ask("Which province has the highest share of girls among students?", "en")["answer"])
    assert re.search(r"[\d,]+ doctors", ask("Which province has the most doctors?", "en")["answer"])
    a = ask("کدام ولایت بیشترین داکتر را دارد؟", "prs")
    assert re.search(f"{FA_DIGIT}[۰-۹٬]* داکتر", a["answer"]) and "۳۴" in a["answer"], a["answer"]


# ------------------------------------------------------------------ places it does not hold

@pytest.mark.parametrize("q, lang, name", [
    ("Population of Paris", "en", "Paris"),
    ("نفوس در پاریس", "prs", "پاریس"),
    ("ولایت پاریس چند نفر نفوس دارد؟", "prs", "پاریس"),
    ("په پاریس کې نفوس", "ps", "پاریس"),
    ("د پاریس ښار نفوس", "ps", "پاریس"),
])
def test_a_place_the_site_does_not_hold_is_named_and_never_becomes_afghanistan(q, lang, name):
    a = ask(q, lang)
    assert a["kind"] == "noplace", a["answer"]
    assert a["facts"] == [] and a["citations"] == [] and a["action"] is None
    assert name in a["answer"] and not re.search("[0-9۰-۹]", a["answer"])


@pytest.mark.parametrize("q, lang", [("نفوس افغانستان", "prs"), ("د افغانستان نفوس", "ps"), ("نفوس در کشور", "prs"),
                                     ("کدام ولایت بیشترین داکتر را دارد؟", "prs"),
                                     ("کدام ولایت کمترین مراکز صحی در هر ۱۰۰ هزار نفر را دارد؟", "prs"),
                                     ("په افغانستان کې بې ځایه شوي", "ps")])
def test_questions_about_the_whole_country_still_answer(q, lang):
    assert ask(q, lang)["kind"] in ("value", "rank"), q


# ------------------------------------------------------------------ the kind of answer

@pytest.mark.parametrize("q, kind", [
    ("Population of Herat", "value"), ("Which province has the most displaced people?", "rank"),
    ("Kandahar", "profile"), ("What is the population of Nawa?", "which"), ("exports of Herat", "none"),
    ("What colour is the sky", "unknown"),
])
def test_every_answer_says_what_kind_it_is(q, kind):
    assert ask(q, "en")["kind"] == kind


# ------------------------------------------------------------------ search keys

def test_search_keys_fold_the_pashto_letters_and_none_is_stale():
    from naqsha.api import db
    r = db.one("SELECT geo.norm('ننګرهار') = geo.norm('ننگرهار') a, geo.norm('ګردېز') = geo.norm('گردیز') b, "
               "geo.norm('ډنډ') = geo.norm('دند') c, geo.norm('ولسوالۍ') = geo.norm('ولسوالی') d")
    assert all(r.values()), r
    # The stored keys and the expression index follow the function (migration 012 rewrote them).
    assert db.one("SELECT count(*) n FROM geo.entity_name WHERE norm IS DISTINCT FROM geo.norm(name) "
                  "OR tkey IS DISTINCT FROM geo.translit_key(name)")["n"] == 0
    assert db.one("SELECT count(*) n FROM org.organization "
                  "WHERE norm IS DISTINCT FROM geo.norm(coalesce(acronym,'') || ' ' || name)")["n"] == 0


def test_the_question_box_folds_each_letter_as_search_does():
    from naqsha.api import db
    from naqsha.assistant.engine import LETTER_FOLDS, fold
    rows = db.rows("SELECT ch, geo.norm(ch) n FROM unnest(%s::text[]) ch", (list(LETTER_FOLDS),))
    assert {r["ch"]: r["n"] for r in rows} == {ch: fold(ch) for ch in LETTER_FOLDS}


@pytest.mark.parametrize("q, name_en", [("ننګرهار", "Nangarhar"), ("ګردېز", "Gardez")])
def test_a_pashto_spelling_finds_the_place(q, name_en):
    from fastapi.testclient import TestClient

    from naqsha.api.app import app
    with TestClient(app) as client:
        places = client.get("/api/search", params={"q": q}).json()["places"]
    assert places and places[0]["name_en"] == name_en and places[0]["score"] >= 0.9, places[:3]


# ------------------------------------------------------------------ the web's example questions and words

def test_the_example_questions_each_answer_with_a_value_and_a_source(monkeypatch):
    from fastapi.testclient import TestClient

    from naqsha.api import security
    from naqsha.api.app import app
    # Nine questions in a row from one address: this test is about the answers, not about the limit.
    monkeypatch.setattr(security, "LIMITS", [])
    examples = json.loads((WEB / "src/examples.json").read_text())
    assert sorted(examples) == ["en", "prs", "ps"] and all(len(qs) == 3 for qs in examples.values())
    with TestClient(app) as client:
        for lang, qs in examples.items():
            for q in qs:
                r = client.post("/api/ask", json={"q": q, "lang": lang}, headers={"x-naqsha": "1"})
                assert r.status_code == 200, q
                a = r.json()
                assert a["kind"] in ("value", "rank", "profile", "compare"), (q, a["answer"])
                assert a["action"] and cited(a), (q, a["answer"])
                assert all(isinstance(f["value"], (int, float)) for f in a["facts"]), q


def test_the_answers_use_the_sites_own_unit_and_tier_words():
    from naqsha.assistant.engine import TIER_WORDS, UNIT_WORDS
    lib = (WEB / "src/lib.ts").read_text()
    block = lib[lib.index("const UNITS"):]
    block = block[:block.index("};")]
    web = {a or b: (prs, ps) for a, b, prs, ps in re.findall(r'(?:"([^"]+)"|(\w+)):\s*\["([^"]+)",\s*"([^"]+)"\]', block)}
    assert len(web) > 40 and UNIT_WORDS == web
    i18n = (WEB / "src/i18n.ts").read_text()
    tiers = re.findall(r'tier1: "([^"]+)", tier2: "([^"]+)", tier3: "([^"]+)", tier4: "([^"]+)"', i18n)
    assert [list(t) for t in tiers] == [[TIER_WORDS[lang][n] for n in (1, 2, 3, 4)] for lang in ("en", "prs", "ps")]
