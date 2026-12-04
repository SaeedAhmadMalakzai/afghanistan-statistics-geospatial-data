"""Unit tests: pure helpers, no database needed."""
from datetime import date

import pytest

from naqsha.api.security import hash_password, verify_password
from naqsha.assistant.engine import _fmt, _lang, _mid_sentence, find_indicator
from naqsha.ingest.connectors import minerals
from naqsha.ingest.connectors.osm import _infra_subtype
from naqsha.ingest.sensitive import names_a_site, sensitive, stored_tags
from naqsha.ingest.framework import fold, parse_number, solar_year_period, squash


@pytest.mark.parametrize("raw, expected", [
    (" 1,660,781 ", 1660781.0),
    ("۱۲۳٬۴۵۶", 123456.0),          # Persian digits and thousands separator
    ("٣٫٥".replace("٫", "."), 3.5),  # Arabic-Indic digits
    (42, 42.0),
    ("-", None), ("", None), ("..", None), ("n/a", None), (None, None), ("abc", None),
])
def test_parse_number_reads_published_spreadsheet_values(raw, expected):
    assert parse_number(raw) == expected


def test_solar_year_runs_from_21_march_to_20_march():
    label, start, end = solar_year_period("2024-25")
    assert (label, start, end) == ("2024-25", date(2024, 3, 21), date(2025, 3, 20))


def test_solar_year_rejects_other_labels():
    with pytest.raises(ValueError):
        solar_year_period("FY2024")


def test_fold_unifies_arabic_and_persian_letter_forms():
    # Arabic yeh/kaf and Persian yeh/keheh must match, diacritics and tatweel ignored.
    assert fold("كابل") == fold("کابل")
    assert fold("هرات") == fold("هـرات")
    assert squash("Mazar-e Sharif") == squash("mazar e sharif") == "mazaresharif"


def test_sensitive_infrastructure_is_never_kept():
    assert _infra_subtype({"power": "substation", "name": "X"}) is None
    assert _infra_subtype({"man_made": "mast"}) is None
    assert _infra_subtype({"military": "barracks", "name": "Y"}) is None
    assert _infra_subtype({"amenity": "embassy"}) is None
    assert _infra_subtype({"amenity": "police"}) is None


def test_public_infrastructure_is_classified():
    assert _infra_subtype({"waterway": "dam", "name": "Kajaki"}) == "dam"
    assert _infra_subtype({"amenity": "courthouse"}) == "court"


def test_number_formatting_in_answers():
    assert _fmt(2434811) == "2.43 million"
    assert _fmt(7.71, 1) == "7.7"
    assert _fmt(None) == "-"
    # Dari and Pashto answers use their own word, not the English one, and their own digits and separators (as the
    # web's format.ts writes fa-AF numbers).
    assert _fmt(2434811, 0, "prs") == "۲٫۴۳ میلیون"
    assert _fmt(44_500_000_000, 0, "ps") == "۴۴٫۵۰ میلیارده"


def test_answer_language_follows_script():
    assert _lang("Population of Herat", None) == "en"
    assert _lang("نفوس هرات", None) == "prs"
    assert _lang("د هرات نفوس څومره دی؟", None) == "ps"   # Pashto letters (ټ ډ ړ ږ ښ ګ ڼ ...)
    assert _lang("د هرات نفوس", None) == "ps"             # the particle "د" alone marks Pashto
    assert _lang("نفوس هرات", "en") == "en"               # an explicit choice wins


def test_indicator_synonyms():
    assert find_indicator("How many people live in Herat?") == "pop.total"
    assert find_indicator("tell me a joke") is None


def test_indicator_names_read_naturally_mid_sentence():
    assert _mid_sentence("Hospital beds per 10,000") == "hospital beds per 10,000"
    assert _mid_sentence("IPC phase") == "IPC phase"


def test_password_hash_round_trip():
    stored = hash_password("correct horse battery staple")
    assert stored.startswith("scrypt$")
    assert verify_password("correct horse battery staple", stored)
    assert not verify_password("wrong", stored)
    assert not verify_password("anything", "")         # no hash configured: nobody gets in


def test_incident_dates_in_mixed_formats_never_land_in_the_future():
    from naqsha.ingest.connectors.humanitarian import _parse_date
    today = date(2026, 11, 28)
    assert _parse_date("1/22/2026", latest=today) == date(2026, 1, 22)      # month first, unambiguous
    assert _parse_date("22/04/2026", latest=today) == date(2026, 4, 22)     # day first, unambiguous
    # "12/05/2026" reads as 5 December (future) or 12 May: the future reading is impossible.
    assert _parse_date("12/05/2026", near=date(2026, 5, 1), latest=today) == date(2026, 5, 12)
    # Both readings in the past: the one nearest the previous row wins.
    assert _parse_date("03/04/2026", near=date(2026, 4, 1), latest=today) == date(2026, 4, 3)
    assert _parse_date("03/04/2026", near=date(2026, 3, 2), latest=today) == date(2026, 3, 4)
    assert _parse_date("#cause +date") is None


def test_version_files_are_archived_and_survive_a_new_download(tmp_path, monkeypatch):
    # Arrange: a working copy that a later download would overwrite.
    from naqsha.ingest import framework as fw
    monkeypatch.setattr(fw, "RAW", tmp_path)
    monkeypatch.setattr(fw, "VERSIONS", tmp_path / "_versions")
    work = tmp_path / "gsia" / "yearbook.xlsx"
    work.parent.mkdir()
    work.write_bytes(b"version one")
    files = [fw.Fetched(path=work, sha256=fw.sha256_file(work))]

    # Act: archive, overwrite the working copy as the next download would, archive again.
    first, working = fw._archive("gsia.yearbook", files[0].sha256, files)
    work.write_bytes(b"version two")
    again, _ = fw._archive("gsia.yearbook", files[0].sha256, files)

    # Assert: one copy per version, under the original file name, with the original bytes, and a note of
    # where the working copy lives so the reviewed bytes can be put back before loading.
    assert first == again and first.startswith("_versions/gsia.yearbook/")
    assert working == "gsia/yearbook.xlsx"
    kept = tmp_path / first
    assert kept.name == "yearbook.xlsx" and kept.read_bytes() == b"version one"


def test_a_file_outside_the_raw_folder_is_archived_but_never_restored(tmp_path, monkeypatch):
    from naqsha.ingest import framework as fw
    raw = tmp_path / "raw"
    raw.mkdir()
    monkeypatch.setattr(fw, "RAW", raw)
    monkeypatch.setattr(fw, "VERSIONS", raw / "_versions")
    outside = tmp_path / "downloads" / "boundaries.zip"
    outside.parent.mkdir()
    outside.write_bytes(b"zip")

    kept, working = fw._archive("dhs.sdr", "a" * 64, [fw.Fetched(path=outside, sha256="a" * 64)])

    assert (raw / kept).read_bytes() == b"zip" and working is None


@pytest.mark.parametrize("tagged,display", [
    ("کونړ ولايت", "کونړ"), ("د بهارک ولسوالۍ", "بهارک"), ("کابل", "کابل"), ("  ننګرهار   ولایت ", "ننګرهار"),
    ("ولایت جاغوری", "جاغوری"), ("کابل ښاروالۍ", "کابل"), ("روزگان ولايت", "روزگان"), ("ولسوالۍ", None), ("ولایت", None),
    ("Kunar Province", None), ("", None), (None, None), ("کونړ (Kunar)", None)])
def test_pashto_display_names_drop_the_type_word_and_refuse_mixed_script(tagged, display):
    from naqsha.ingest.connectors.osm import _bare_pashto
    assert _bare_pashto(tagged) == display


def _overpass_servers(monkeypatch, answers: dict[str, object]) -> tuple[list[str], list[tuple[str, str]]]:
    """Stand-in Overpass servers: host -> a JSON body to answer with, or an HTTP status to fail with."""
    import httpx

    from naqsha.ingest.connectors import osm
    asked: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append((request.url.host, request.content.decode()))
        answer = answers[request.url.host]
        return httpx.Response(answer) if isinstance(answer, int) else httpx.Response(200, json=answer)

    real_client = httpx.Client
    servers = [f"https://{host}/api/interpreter" for host in answers]
    monkeypatch.setattr(osm, "OVERPASS_MIRRORS", servers)
    monkeypatch.setattr(osm.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    return servers, asked


def test_overpass_falls_back_to_the_next_server_and_asks_it_first_afterwards(monkeypatch):
    from naqsha.ingest.connectors import osm
    servers, asked = _overpass_servers(monkeypatch, {"down.example": 504, "up.example": {"elements": [{"id": 1}]}})

    assert osm._overpass("q") == {"elements": [{"id": 1}]}
    assert [host for host, _ in asked] == ["down.example", "up.example"]
    assert servers[0] == "https://up.example/api/interpreter"       # the server that answered is asked first now

    asked.clear()
    osm._overpass("q")
    assert [host for host, _ in asked] == ["up.example"]


def test_overpass_gives_up_with_a_clear_error_when_no_server_answers(monkeypatch):
    from naqsha.ingest.connectors import osm
    _, asked = _overpass_servers(monkeypatch, {"a.example": 502, "b.example": 504})

    with pytest.raises(RuntimeError, match="Overpass unavailable"):
        osm._overpass("q")
    assert [host for host, _ in asked] == ["a.example", "b.example"] * 2    # two rounds, every server each time


def test_infrastructure_queries_name_the_country_by_area_id_and_merge_double_matches(monkeypatch, tmp_path):
    import json
    from urllib.parse import parse_qs

    from naqsha.ingest import framework as fw
    from naqsha.ingest.connectors import osm
    both = {"type": "way", "id": 7, "tags": {"amenity": "townhall", "office": "government"}}
    _, asked = _overpass_servers(monkeypatch, {"up.example": {"elements": [both, {"type": "node", "id": 3, "tags": {}}]}})
    monkeypatch.setattr(fw, "RAW", tmp_path)        # the answer is saved under the raw folder
    monkeypatch.setattr(osm, "CACHE", tmp_path / "cache")

    class FakeCtx:
        dataset = {"refresh": True}

    [fetched] = osm.fetch_infra(FakeCtx())

    queries = [parse_qs(body)["data"][0] for _, body in asked]
    assert len(queries) == len(osm.INFRA_FILTERS)
    assert all("area(3600303427)->.af;" in q and "ISO3166" not in q for q in queries)
    # Every query returned the same two objects: each is kept once, in a stable order.
    assert [(e["type"], e["id"]) for e in json.loads(fetched.path.read_text())["elements"]] == [("node", 3), ("way", 7)]


def _infra_server(monkeypatch, tmp_path, refuses) -> list[int]:
    """One stand-in Overpass server for the infrastructure queries. refuses(n) says whether query n
    gets a 504 right now. Returns the list of query numbers asked, in order."""
    from urllib.parse import parse_qs

    import httpx

    from naqsha.ingest import framework as fw
    from naqsha.ingest.connectors import osm
    monkeypatch.setattr(fw, "RAW", tmp_path)
    monkeypatch.setattr(osm, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(osm, "OVERPASS_MIRRORS", ["https://only.example/api/interpreter"])
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    asked: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        query = parse_qs(request.content.decode())["data"][0]
        nth = next(i for i, flt in enumerate(osm.INFRA_FILTERS) if flt + "(area.af)" in query)
        asked.append(nth)
        if refuses(nth):
            return httpx.Response(504)
        return httpx.Response(200, json={"elements": [{"type": "node", "id": nth, "tags": {}}]})

    real_client = httpx.Client
    monkeypatch.setattr(osm.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    return asked


class _Refresh:
    dataset = {"refresh": True}


def test_a_failed_infrastructure_fetch_is_continued_not_repeated(monkeypatch, tmp_path):
    import json

    from naqsha.ingest.connectors import osm
    down = {1, 5}                                             # two of the nine queries get no answer
    asked = _infra_server(monkeypatch, tmp_path, lambda nth: nth in down)

    with pytest.raises(RuntimeError, match="Overpass unavailable for 2 of 9"):
        osm.fetch_infra(_Refresh())
    assert not (tmp_path / "osm" / "infra.json").exists()     # nothing incomplete is saved as the dataset
    assert sorted(asked) == list(range(9))                    # the others were still collected

    down.clear()
    asked.clear()
    [fetched] = osm.fetch_infra(_Refresh())

    assert asked == [1, 5]                                    # only what was still missing
    assert [e["id"] for e in json.loads(fetched.path.read_text())["elements"]] == list(range(9))
    assert list((tmp_path / "cache" / "overpass").iterdir()) == []         # the parts are gone once it is complete


def test_an_infrastructure_fetch_stops_asking_when_nobody_answers(monkeypatch, tmp_path):
    from naqsha.ingest.connectors import osm
    asked = _infra_server(monkeypatch, tmp_path, lambda nth: True)

    with pytest.raises(RuntimeError, match="Overpass unavailable for 9 of 9"):
        osm.fetch_infra(_Refresh())

    assert asked == [0, 1, 2]                                 # three in a row unanswered: the rest wait for the next run


def test_an_overpass_error_reply_is_not_taken_for_data(monkeypatch):
    from naqsha.ingest.connectors import osm
    timed_out = {"elements": [], "remark": "runtime error: Query timed out in \"query\" at line 3 after 121 seconds."}
    _, asked = _overpass_servers(monkeypatch, {"slow.example": timed_out, "up.example": {"elements": [{"id": 1}]}})

    assert osm._overpass("q") == {"elements": [{"id": 1}]}
    assert [host for host, _ in asked] == ["slow.example", "up.example"]


def test_overpass_fails_when_every_server_sends_an_error_reply(monkeypatch):
    from naqsha.ingest.connectors import osm
    cut_short = {"elements": [{"id": 1}], "remark": "runtime error: Query run out of memory using about 2048 MB of RAM."}
    _overpass_servers(monkeypatch, {"a.example": cut_short, "b.example": {"no": "elements"}})

    with pytest.raises(RuntimeError, match="Overpass unavailable"):
        osm._overpass("q")


def test_a_cookie_with_non_ascii_text_is_refused_not_an_error(monkeypatch):
    from naqsha.api import security
    monkeypatch.setattr(security, "SESSION_SECRET", "a secret, so the signature is really compared")
    assert security._session_id("abc.d\u00e9f") is None
    assert security._session_id("\u00e9.\u00e9") is None


def test_an_indicator_two_sources_report_has_one_definition():
    """Two loaders that each wrote their own definition of a shared indicator would replace each
    other's on every load (found by the indicator history, 29 Nov 2026)."""
    from naqsha.stats.indicators import DHS_INDICATORS, INDICATORS, WB_INDICATORS
    central = {i["indicator_id"] for i in INDICATORS}
    from_dhs = {spec[0] for spec in DHS_INDICATORS.values()}
    from_world_bank = {spec[0] for spec in WB_INDICATORS.values()}

    assert (from_dhs & from_world_bank) - central == set()
    assert len(central) == len(INDICATORS)                    # and no id is defined twice in the central list


# ------------------------------------------------------------ sites that are never shown

@pytest.mark.parametrize("tags", [
    {"office": "government", "name": "National Directorate of Security", "name:fa": "ریاست امنیت ملی"},
    {"office": "government", "name": "Helmand Central Intelligence Department"},
    {"office": "government", "name": "قوماندانی امنیه"},
    {"office": "government", "name": "د ډنډ امنيه قومندانۍ"},                 # Arabic yeh, Pashto ending
    {"office": "government", "name": "Panjshir Provincial Prison"},
    {"office": "government", "name": "مرکز اصلاح طفل"},
    {"office": "government", "name": "Russian consulate"},
    {"office": "government", "name": "Panjshir Gate + CP"},
    {"office": "government", "landuse": "military", "name": "Office"},
    {"amenity": "university", "name": "اکادمی ملی پولیس", "name:en": "Kabul Police Academy"},
    {"amenity": "hospital", "name_ps": "د داود خان نظامي روغتون"},
    {"amenity": "hospital", "name_fa": "شفاخانه عسکری"},
    {"amenity": "college", "name": "حربی شونزی"},
    {"amenity": "school", "name_en": "Republican Guard Training Compound"},
    {"amenity": "clinic", "operator_type": "military", "name": "Clinic"},
    {"amenity": "prison"},
    {"diplomatic": "embassy", "name": "X"},
])
def test_a_security_site_is_recognised_by_tag_or_by_name(tags):
    assert sensitive(tags, "infrastructure")


@pytest.mark.parametrize("tags", [
    {"amenity": "school", "name": "Nazo Ana Girls High School"},            # "Ana" is a name, not the army
    {"amenity": "place_of_worship", "name": "مسجد امام حسن عسکری"},          # named after the imam
    {"amenity": "school", "name": "لیسه نظامی گنجوی"},                       # named after the poet
    {"office": "government", "name": "Food Security and Agriculture Department"},
    {"office": "government", "name": "Ministry of Foreign Affairs"},
    {"office": "government", "name": "ریاست پاسپورت", "name:en": "Passport Office"},
    {"amenity": "clinic", "name": "Mercy Corps Clinic"},
    {"amenity": "school", "name": "اردوگاه مهاجرین"},                        # a camp for displaced people
    {"barrier": "border_control", "name": "Torkham Border"},
    {"amenity": "hospital", "military": "no", "name": "Provincial Hospital"},
    {"amenity": "clinic", "name": "IDP Camp Clinic"},                       # "camp" marks a base only on airfields
])
def test_a_civil_site_with_a_similar_name_is_kept(tags):
    assert sensitive(tags, "infrastructure") is None


# Found by the independent review of the rule (29 Nov 2026): each of these was stored or would have been.
@pytest.mark.parametrize("tags", [
    {"office": "government", "government": "police"},                       # three such offices were on the map
    {"office": "government", "government": "Police"},                       # values are compared in lower case
    {"Amenity": "Prison"},                                                  # and so are keys
    {"amenity": "townhall;police", "name": "X"},                            # one value of several
    {"abandoned:military": "base", "name": "Old site"},                     # a former base is left out as well
    {"disused:amenity": "prison"},
    {"office": "government", "name": "قول‌اردوی ۲۰۱"},                  # zero-width non-joiner inside the compound
    {"office": "government", "name": "قومندانۍ"},                            # Pashto letter shapes: ۍ
    {"office": "government", "name": "سرحدي کنډک"},                          # ډ
    {"office": "government", "name": "سرحدي ټاڼه"},                          # ټ and ڼ: a post
    {"office": "government", "name": "تھانہ صدر"},                           # Urdu letter shapes
    {"office": "government", "name": "پوسته عسکری امام صاحب"},               # "امام" alone exempts nothing
    {"office": "government", "alt_name": "NDS office"},
    {"office": "government", "official_name:en": "Provincial Police Headquarters"},
    {"office": "government", "old_name": "Police HQ"},
    {"office": "government", "operator": "Ministry of Interior"},
    {"office": "government", "description": "former army barracks"},
    {"office": "government", "name": "CP 4"},
    {"office": "government", "name": "ANP Post"},
    {"office": "government", "name": "Juvenile Rehabilitation Center"},
    {"office": "government", "name": "EU Delegation"},
    {"office": "government", "name": "PRT Compound"},
])
def test_the_rule_reads_every_spelling_of_a_tag_and_every_name_key(tags):
    assert sensitive(tags, "infrastructure")


@pytest.mark.parametrize("tags", [
    {"amenity": "school", "name": "لیسه فرزندان افغان"},                     # "زندان" inside "فرزندان" (children)
    {"office": "government", "name": "ریاست امنیت غذایی"},                   # food security
    {"amenity": "school", "name": "Artificial Intelligence Institute"},
    {"amenity": "clinic", "name": "Fire Brigade Clinic"},
    {"amenity": "school", "name": "مدرسه حوزه علمیه"},                       # a seminary, not a police district
    {"amenity": "post_office", "name": "پوسته خانه"},                        # a post office, not a post
    {"amenity": "marketplace", "name": "اردو بازار"},
    {"amenity": "place_of_worship", "name": "Imam Hasan Askari Mosque"},
    {"amenity": "school", "name": "School", "source": "police survey", "ref": "CP1"},   # not keys that name the site
    {"amenity": "clinic", "name": "Clinic", "operator_type": "ngo", "operator:type": "ngo"},
])
def test_words_that_only_look_like_a_security_word_are_kept(tags):
    assert sensitive(tags, "infrastructure") is None


def test_an_address_counts_only_when_it_names_a_base():
    in_a_zone = {"amenity": "school", "name": "Lycee", "addr_city": "Police Station Zone # 5"}
    assert sensitive(in_a_zone, "education") is None                        # the school stays; the loader drops the address
    assert names_a_site(in_a_zone["addr_city"], "place")
    assert sensitive({"amenity": "school", "addr:city": "Kandak Camp"}, "education") == "address"
    assert sensitive({"amenity": "school", "is_in": "قرارگاه شاهین"}, "education") == "address"


def test_a_single_name_can_be_judged_on_its_own():
    assert names_a_site("Mahbas Street") and names_a_site("Qomandani Amniya Street")
    assert names_a_site("د امنیه قومنداني لار")
    assert not names_a_site("Darulaman Road")
    assert not names_a_site(None) and not names_a_site("") and not names_a_site(float("nan"))


def test_a_stored_row_is_judged_by_its_attributes_and_all_its_names():
    row = {"name": None, "name_local": None, "names": {}, "attrs": {"government": "police", "osm_id": "way/1"}}
    assert sensitive(stored_tags(row), "infrastructure") == "tag government"
    row = {"name": "Office", "name_local": None, "names": {"name_fa": "قوماندانی امنیه"}, "attrs": {}}
    assert sensitive(stored_tags(row), "infrastructure") == "name"
    row = {"name": "Kabul Customs", "name_local": "گمرک کابل", "names": {"name": "Kabul Customs"},
           "attrs": {"government": "customs", "osm_id": "way/2"}}
    assert sensitive(stored_tags(row), "infrastructure") is None


def test_an_airfield_is_also_judged_by_base_names():
    assert sensitive({"aeroway": "aerodrome", "name": "Camp Shorabak"}, "airport")
    assert sensitive({"aeroway": "aerodrome", "name": "Salerno Landing Zone Airport"}, "airport")
    assert sensitive({"aeroway": "aerodrome", "name_fa": "فرودگاه نظامی شیندند"}, "airport")
    assert sensitive({"aeroway": "aerodrome", "name": "Bamyan Airport", "name_ps": "د بامیان هوايي ډګر"}, "airport") is None


def test_a_settlement_is_judged_by_a_shorter_word_list():
    assert sensitive({"place": "village", "name": "Zandan", "name_fa": "زندان"}, "place") is None    # a real village
    assert sensitive({"place": "village", "name": "Qala-e-Askar", "name_fa": "قلعه عسکری"}, "place") is None
    assert sensitive({"place": "village", "name": "Police Station Zone # 4"}, "place")           # a station tagged as a village
    assert sensitive({"place": "village", "name_fa": "قوماندانی امنیه"}, "place")
    assert sensitive({"place": "village", "name_fa": "کندک سرحدی"}, "place")                         # a battalion
    assert sensitive({"place": "village", "name": "کندکلی"}, "place") is None                        # the word is only part of the name
    for name in ("Camp Bastion", "زندان پلچرخی", "وزارت دفاع", "Peshawar Cantonment", "Quetta Cantt", "کلانتری ۱۲"):
        assert sensitive({"place": "suburb", "name": name}, "place"), name
    assert sensitive({"place": "village", "name": "قلعه زندان"}, "place") is None                    # "prison fort", a village


# ------------------------------------------------------------------ the basemap that is served

def _tile(*layers: tuple[str, list[dict]]) -> bytes:
    """A vector tile with the given layers; each feature is a dict of properties plus "_type" (1 point,
    2 line, 3 area). Written with the module's own helpers, so the test stays free of a second encoder."""
    from naqsha.ingest import basemap as bm
    tile = bytearray()
    for name, features in layers:
        keys: list[str] = []
        values: list[object] = []
        layer = bytearray()
        bm._put_bytes(layer, 1, name.encode())
        for number, props in enumerate(features):
            tags = bytearray()
            for k, v in props.items():
                if k == "_type":
                    continue
                if k not in keys:
                    keys.append(k)
                if v not in values:
                    values.append(v)
                bm._put_varint(tags, keys.index(k))
                bm._put_varint(tags, values.index(v))
            feature = bytearray()
            bm._put_bytes(feature, 2, bytes(tags))
            feature += bytes([3 << 3, props.get("_type", 1)])
            bm._put_bytes(feature, 4, bytes([9, 2 * number, 2 * number]))      # MoveTo, one point per feature
            bm._put_bytes(layer, 2, bytes(feature))
        for k in keys:
            bm._put_bytes(layer, 3, k.encode())
        for v in values:
            value = bytearray()
            if isinstance(v, str):
                bm._put_bytes(value, 1, v.encode())
            else:
                value += bytes([4 << 3, v])                                    # int64
            bm._put_bytes(layer, 4, bytes(value))
        layer += bytes([15 << 3, 2])                                           # version 2
        bm._put_bytes(tile, 3, bytes(layer))
    return bytes(tile)


def _read(tile: bytes) -> dict[str, list[dict]]:
    """Layer name -> the properties of its features, with "_geometry" as the raw geometry bytes."""
    from naqsha.ingest import basemap as bm
    out: dict[str, list[dict]] = {}
    for field, _, layer, _ in bm._fields(tile):
        assert field == 3
        name, keys, values, features = "", [], [], []
        for f, _, v, _ in bm._fields(layer):
            if f == 1:
                name = bytes(v).decode()
            elif f == 3:
                keys.append(bytes(v).decode())
            elif f == 4:
                text = bm._string_value(bytes(v))
                values.append(text if text is not None else list(bm._fields(bytes(v)))[0][2])
            elif f == 2:
                features.append(bytes(v))
        rows = []
        for feature in features:
            props: dict = {}
            for f, _, v, _ in bm._fields(feature):
                if f == 2:
                    tags = bm._packed(v)
                    props.update({keys[k]: values[x] for k, x in zip(tags[::2], tags[1::2])})
                elif f == 4:
                    props["_geometry"] = bytes(v)
            rows.append(props)
        out[name] = rows
        out[f"{name} values"] = values
    return out


def test_the_served_basemap_leaves_out_points_of_interest_and_military_and_airfield_areas():
    from collections import Counter
    from naqsha.ingest import basemap as bm
    tile = _tile(
        ("pois", [{"kind": "police", "name": "District 4 Police HQ"}, {"kind": "hospital", "name": "City Hospital"}]),
        ("landuse", [{"kind": "military", "_type": 3}, {"kind": "park", "_type": 3}, {"kind": "aerodrome", "_type": 3},
                     {"kind": "runway", "_type": 3}, {"kind": "residential", "_type": 3}]),
        ("roads", [{"kind": "aeroway", "kind_detail": "runway", "name": "08/26", "_type": 2},
                   {"kind": "major_road", "kind_detail": "primary", "name": "Darulaman Road", "_type": 2}]))
    counts: Counter = Counter()

    out = _read(bm.filter_tile(tile, bm._Judge(), counts))

    assert "pois" not in out
    assert [f["kind"] for f in out["landuse"]] == ["park", "residential"]
    assert [f["_geometry"] for f in out["landuse"]] == [bytes([9, 2, 2]), bytes([9, 8, 8])]   # each kept its own shape
    assert [f["name"] for f in out["roads"]] == ["Darulaman Road"]
    # Nothing of a dropped feature stays behind in the tables of the layer.
    assert sorted(out["landuse values"]) == ["park", "residential"] and "08/26" not in out["roads values"]
    assert counts["landuse: left out by kind"] == 3 and counts["roads: left out by kind"] == 1
    assert b"Police" not in bm.filter_tile(tile, bm._Judge(), Counter())


def test_the_served_basemap_drops_a_label_and_blanks_a_road_named_after_a_security_site():
    from collections import Counter
    from naqsha.ingest import basemap as bm
    tile = _tile(
        ("places", [{"kind": "locality", "name": "Police Station Zone # 3", "population_rank": 3},
                    {"kind": "locality", "name": "ناحیه", "name:en": "Army Camp"},        # only its English name tells
                    {"kind": "locality", "name": "زندان", "name:en": "Zandan"},            # a village called Zandan
                    {"kind": "locality", "name": "جلال آباد", "name:en": "Jalalabad", "population_rank": 9}]),
        ("roads", [{"kind": "minor_road", "name": "Mahbas Street", "name:fa": "خیابان محبس", "name:de": "Hauptstrasse",
                    "ref": "A1", "_type": 2},                                # every name of the road goes, not only the two that tell
                   {"kind": "minor_road", "name": "Chicken Street", "_type": 2},
                   # free text from OpenStreetMap in a field that is not a name
                   {"kind": "minor_road", "kind_detail": "Way To Halipad(ARMY)", "name": "Link Road", "_type": 2}]),
        ("water", [{"kind": "river", "name": "Kabul River", "_type": 2}]))
    counts: Counter = Counter()

    filtered = bm.filter_tile(tile, bm._Judge(), counts)
    out = _read(filtered)

    assert [f["name:en"] for f in out["places"]] == ["Zandan", "Jalalabad"]
    assert out["places"][1]["population_rank"] == 9                              # numbers survive the new tables
    assert [{k: v for k, v in f.items() if k != "_geometry"} for f in out["roads"]] == [
        {"kind": "minor_road", "ref": "A1"}, {"kind": "minor_road", "name": "Chicken Street"},
        {"kind": "minor_road", "name": "Link Road"}]
    assert [f["_geometry"] for f in out["roads"]] == [bytes([9, 0, 0]), bytes([9, 2, 2]), bytes([9, 4, 4])]   # the lines stay
    assert out["water"] == [{"kind": "river", "name": "Kabul River", "_geometry": bytes([9, 0, 0])}]
    assert counts == {"places: left out by name": 2, "roads: names removed": 2}
    for gone in ("Police Station", "Army Camp", "Mahbas", "محبس", "Hauptstrasse", "ARMY"):
        assert gone.encode() not in filtered


def test_a_tile_with_nothing_to_remove_comes_back_as_the_same_bytes():
    from collections import Counter
    from naqsha.ingest import basemap as bm
    tile = _tile(("places", [{"kind": "locality", "name": "Jalalabad"}]), ("earth", [{"kind": "earth", "_type": 3}]))

    assert bm.filter_tile(tile, bm._Judge(), Counter()) is tile


def test_the_archive_is_built_again_when_the_download_or_the_rule_changes(tmp_path, monkeypatch):
    """A whole build on a two-tile archive: what is written, what is recorded, and when it counts as outdated."""
    import gzip

    from pmtiles.reader import MmapSource, Reader
    from pmtiles.tile import Compression, TileType, zxy_to_tileid
    from pmtiles.writer import Writer

    from naqsha.ingest import basemap as bm
    from naqsha.ingest import reapply
    download, served = tmp_path / "raw" / "download.pmtiles", tmp_path / "build" / "public.pmtiles"
    monkeypatch.setattr(bm, "BASEMAP", download)
    monkeypatch.setattr(bm, "BASEMAP_PUBLIC", served)
    monkeypatch.setattr(bm, "BUILD_INFO", served.with_suffix(".json"))
    assert reapply.rebuild_basemap() == "no_download"

    def write_download(*place_names: str) -> None:
        tiles = {(0, 0, 0): _tile(("earth", [{"kind": "earth", "_type": 3}])),
                 (1, 1, 0): _tile(("pois", [{"kind": "military", "name": "Garrison"}]),
                                  ("places", [{"kind": "locality", "name": n} for n in place_names]))}
        download.parent.mkdir(exist_ok=True)
        with download.open("wb") as f:
            writer = Writer(f)
            for zxy in sorted(tiles, key=lambda t: zxy_to_tileid(*t)):
                writer.write_tile(zxy_to_tileid(*zxy), gzip.compress(tiles[zxy]))
            writer.finalize({"tile_type": TileType.MVT, "tile_compression": Compression.GZIP, "min_lon_e7": 0,
                             "min_lat_e7": 0, "max_lon_e7": 10, "max_lat_e7": 10, "center_zoom": 0,
                             "center_lon_e7": 5, "center_lat_e7": 5},
                            {"vector_layers": [{"id": "earth"}, {"id": "pois"}, {"id": "places"}]})

    def served_tile(z: int, x: int, y: int) -> dict:
        with served.open("rb") as f:
            return _read(gzip.decompress(Reader(MmapSource(f)).get(z, x, y)))

    write_download("Jalalabad", "Police Lines")
    assert reapply.rebuild_basemap() == "built"
    assert served_tile(1, 1, 0) == {"places": [{"kind": "locality", "name": "Jalalabad", "_geometry": bytes([9, 0, 0])}],
                                    "places values": ["locality", "Jalalabad"]}
    assert "earth" in served_tile(0, 0, 0)                       # an untouched tile is still there
    with served.open("rb") as f:
        assert [v["id"] for v in Reader(MmapSource(f)).metadata()["vector_layers"]] == ["earth", "places"]
    info = bm.build_info()
    assert (info["rule"], info["tiles"], info["source_sha256"]) == (bm.RULE_ID, 2, bm.sha256(download))
    assert info["left_out"]["places: left out by name"] == 1 and info["left_out"]["pois: layer left out"] == 1
    assert bm.is_current() and reapply.rebuild_basemap() == "current"

    monkeypatch.setattr(bm, "RULE_ID", "another-rule")           # the rule changed
    assert not bm.is_current() and reapply.rebuild_basemap() == "built" and bm.is_current()

    write_download("Jalalabad", "Kabul")                         # the download was replaced
    assert not bm.is_current()
    assert reapply.rebuild_basemap() == "built"
    assert [f["name"] for f in served_tile(1, 1, 0)["places"]] == ["Jalalabad", "Kabul"]


def test_cached_tiles_of_an_earlier_version_are_removed_when_a_new_one_is_written(tmp_path, monkeypatch):
    """A tile cached before a reload can hold a name the rule has since hidden."""
    from naqsha.api import tiles
    monkeypatch.setattr(tiles, "TILE_CACHE", tmp_path)
    monkeypatch.setattr(tiles, "_render", lambda layer, z, x, y: b"tile")
    old = tmp_path / "roads" / "olderversion" / "10" / "1" / "2.mvt"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"a tile with the earlier names")
    other_layer = tmp_path / "adm1" / "olderversion" / "5" / "1" / "2.mvt"
    other_layer.parent.mkdir(parents=True)
    other_layer.write_bytes(b"x")

    assert tiles.tile_bytes("roads", 10, 1, 2, "newversion") == b"tile"

    assert not old.exists() and (tmp_path / "roads" / "newversion" / "10" / "1" / "2.mvt").exists()
    assert other_layer.exists()                                # another layer's cache is not touched


# ---------------------------------------------------------------- the public copy (deploy/vercel)

def _request(headers: dict[str, str], path: str = "/api/meta", peer: str = "10.0.0.9"):
    from starlette.requests import Request
    return Request({"type": "http", "method": "GET", "path": path, "query_string": b"", "client": (peer, 4321),
                    "headers": [(k.encode(), v.encode()) for k, v in headers.items()]})


def test_the_public_copy_loads_no_admin_pages_no_tile_drawing_and_no_ingestion():
    import json
    import os
    import subprocess
    import sys
    from pathlib import Path

    code = """
import json, sys
from starlette.testclient import TestClient
from naqsha.api.app import app
client = TestClient(app)          # no lifespan: nothing here may need the database
print(json.dumps({
    "paths": sorted(app.openapi()["paths"]),
    "modules": sorted(m for m in sys.modules if m.startswith("naqsha")),
    "status": {p: client.get(p).status_code for p in ("/api/admin/session", "/tiles/roads/6/42/25.mvt", "/basemap.pmtiles",
                                                      "/", "/index.html", "/api/docs", "/api/openapi.json")},
    "login": client.post("/api/admin/login", json={"password": "x"}).status_code,
}))
"""
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True,
                         cwd=Path(__file__).resolve().parents[1], env={**os.environ, "NAQSHA_PUBLIC": "1"})
    report = json.loads(out.stdout)
    assert {"/api/meta", "/api/search", "/api/ask", "/terrain/{z}/{x}/{y}.png"} <= set(report["paths"])
    assert not [p for p in report["paths"] if p.startswith(("/api/admin", "/tiles"))]
    loaded = [m for m in report["modules"] if m.startswith(("naqsha.ingest", "naqsha.publish", "naqsha.api.admin", "naqsha.api.tiles"))]
    assert loaded == []
    assert set(report["status"].values()) == {404}, report["status"]
    assert report["login"] in (404, 405)


def test_the_caller_address_comes_from_the_proxy_header_only_in_the_public_copy(monkeypatch):
    from naqsha.api import security

    claimed = _request({"x-real-ip": "203.0.113.7"})
    assert security.client_ip(claimed) == "10.0.0.9"        # locally any client could write that header itself
    monkeypatch.setattr(security, "PUBLIC", True)
    assert security.client_ip(claimed) == "203.0.113.7"
    assert security.client_ip(_request({})) == "10.0.0.9"


def test_the_rate_limit_table_forgets_quiet_callers_but_not_busy_ones(monkeypatch):
    import asyncio

    from naqsha.api import security

    clock = [0.0]
    monkeypatch.setattr(security.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(security, "MAX_TRACKED", 3)
    monkeypatch.setattr(security, "LIMITS", [("/api/", 2, 60)])
    limiter = security.RateLimit(lambda *a: None)

    async def passed(request):
        return "passed"

    def call(peer: str):
        return asyncio.run(limiter.dispatch(_request({}, peer=peer), passed))

    for peer in ("1.1.1.1", "2.2.2.2", "3.3.3.3"):
        assert call(peer) == "passed"
    clock[0] = 1000.0
    assert call("4.4.4.4") == "passed" and call("4.4.4.4") == "passed"
    clock[0] = 1010.0
    assert call("5.5.5.5") == "passed"                       # the table is full: the three quiet callers go
    assert {ip for _, ip in limiter.hits} == {"4.4.4.4", "5.5.5.5"}
    assert call("4.4.4.4").status_code == 429                # the busy caller's count survived the clean-up


@pytest.fixture(scope="module")
def client():
    """The application without its start-up step: nothing asked through it may need the database."""
    from starlette.testclient import TestClient

    from naqsha.api.app import app
    return TestClient(app)


def test_a_flood_of_new_addresses_buys_one_pass_over_the_table_not_one_per_request(monkeypatch):
    from naqsha.api import security

    monkeypatch.setattr(security, "MAX_TRACKED", 3)
    limiter = security.RateLimit(lambda *a: None)
    passes = []
    prune = limiter._prune
    monkeypatch.setattr(limiter, "_prune", lambda now: (passes.append(now), prune(now))[1])

    for n in range(40):                                       # forty new callers within one second
        assert limiter.allow("/api/", 5, 60, f"198.51.100.{n}", 100.0 + n / 40)
    assert len(passes) == 1                                   # the table was read once, however many arrived
    assert limiter.allow("/api/", 5, 60, "203.0.113.1", 106.0)   # five seconds on, the next pass:
    assert len(passes) == 2
    # nobody has gone quiet yet, so the callers seen longest ago go until the table is back at its cap
    assert {ip for _, ip in limiter.hits} == {"198.51.100.38", "198.51.100.39", "203.0.113.1", "198.51.100.37"}


def test_ipv6_callers_are_counted_by_their_64():
    from naqsha.api import security

    assert security.caller_key("2001:db8:1:2:aaaa::1") == security.caller_key("2001:db8:1:2:ffff:ffff:ffff:ffff") == "2001:db8:1:2::/64"
    assert security.caller_key("2001:db8:1:3::1") != security.caller_key("2001:db8:1:2::1")
    assert security.caller_key("::ffff:203.0.113.7") == security.caller_key("203.0.113.7") == "203.0.113.7"
    assert security.caller_key("?") == "?"                    # no address at all still counts as one caller

    limiter = security.RateLimit(lambda *a: None)
    assert limiter.allow("/api/", 2, 60, "2001:db8:1:2::1", 0.0) and limiter.allow("/api/", 2, 60, "2001:db8:1:2::2", 1.0)
    assert not limiter.allow("/api/", 2, 60, "2001:db8:1:2::3", 2.0)   # a third address of the same line
    assert limiter.allow("/api/", 2, 60, "2001:db8:9:9::1", 2.0)


@pytest.mark.parametrize("path", ["/api/search?q=kab%00ul", "/api/feature/osm%00node", "/glyphs/Noto%0ASans/0-255.pbf",
                                  "/api/entity/AF01%0d", "/api/choropleth?indicator=pop.total&level=1%7f"])
def test_a_control_character_in_a_path_or_query_is_a_bad_request_not_a_server_error(client, path):
    r = client.get(path)                                      # this client has no database: the answer comes before one is needed
    assert r.status_code == 400 and r.json()["title"] == "Invalid request"
    assert r.headers["x-content-type-options"] == "nosniff"   # refused inside the header and rate-limit layers


def test_the_assistant_refuses_a_question_with_a_control_character(client):
    r = client.post("/api/ask", json={"q": "population of Herat\u0000", "lang": "en"})
    assert r.status_code == 422


def test_a_pasted_tab_or_line_break_in_a_question_is_a_space_and_dari_and_pashto_text_is_not_a_control_character():
    from naqsha.api.app import Ask
    from naqsha.api.security import has_control_characters

    assert Ask(q="population\tof Herat\r\n").q == "population of Herat  "
    # The zero-width non-joiner of Dari and Pashto spelling, and the marks that set a number's direction, are
    # format characters far above the control range.
    for text in ("نفوس ولایت‌های افغانستان", "د هرات نفوس څومره دی؟", "صادرات \u200e2025-26\u200f", "۱۴۰۴ کال"):
        assert not has_control_characters(text) and Ask(q=text).q == text
    assert has_control_characters("Herat\x1b[31m") and has_control_characters("Herat\x7f")


def test_a_database_that_has_no_free_connection_is_a_503_with_a_retry_hint(client, monkeypatch):
    from psycopg_pool import PoolTimeout

    from naqsha.api import db

    def busy(*a, **k):
        raise PoolTimeout("couldn't get a connection after 5.00 sec")
    monkeypatch.setattr(db, "one", busy)
    r = client.get("/api/health")
    assert r.status_code == 503 and r.headers["retry-after"] == "5" and "busy" in r.json()["title"]


def test_terrain_is_served_for_the_country_and_its_surroundings_only(client):
    from naqsha.api import proxy
    from naqsha.publish.tile_archives import _tile_xy

    kabul, london, quetta = (69.17, 34.53), (-0.12, 51.5), (67.0, 30.2)
    assert all(proxy.terrain_served(z, *_tile_xy(*kabul, z)) for z in range(0, 13))
    assert all(proxy.terrain_served(z, *_tile_xy(*quetta, z)) for z in (6, 9, 12))        # across the border, in view
    assert all(proxy.terrain_served(z, *_tile_xy(*london, z)) for z in range(0, 6))       # the whole world, coarse
    assert not any(proxy.terrain_served(z, *_tile_xy(*london, z)) for z in range(6, 13))
    assert not proxy.terrain_served(13, *_tile_xy(*kabul, 13))                             # deeper than the page asks
    assert not proxy.terrain_served(3, 8, 0) and not proxy.terrain_served(-1, 0, 0)
    assert client.get("/terrain/13/{}/{}.png".format(*_tile_xy(*kabul, 13))).status_code == 404
    assert client.get("/terrain/10/{}/{}.png".format(*_tile_xy(*london, 10))).status_code == 404


class _Upstream:
    """Stands in for the asset hosts: counts the calls and answers with fixed bytes."""
    def __init__(self, status: int = 200, error: Exception | None = None):
        self.status, self.error, self.calls = status, error, 0

    def get(self, url: str):
        self.calls += 1
        if self.error:
            raise self.error
        return type("R", (), {"status_code": self.status, "content": b"asset bytes"})()


def test_the_public_copy_keeps_no_proxied_file_on_disk(client, monkeypatch, tmp_path):
    from naqsha.api import proxy

    upstream = _Upstream()
    monkeypatch.setattr(proxy, "_client", upstream)
    monkeypatch.setattr(proxy, "CACHE", tmp_path)
    monkeypatch.setattr(proxy, "PUBLIC", True)
    for _ in range(2):
        r = client.get("/sprites/light.png")
        assert r.status_code == 200 and r.content == b"asset bytes" and "s-maxage=2592000" in r.headers["cache-control"]
    assert upstream.calls == 2 and list(tmp_path.iterdir()) == []   # the CDN keeps the answer; the function's disk stays empty


def test_the_working_copy_keeps_a_proxied_file_and_survives_a_disk_it_cannot_write(client, monkeypatch, tmp_path):
    import httpx

    from naqsha.api import proxy

    upstream = _Upstream()
    monkeypatch.setattr(proxy, "_client", upstream)
    monkeypatch.setattr(proxy, "PUBLIC", False)
    monkeypatch.setattr(proxy, "CACHE", tmp_path / "cache")
    assert client.get("/sprites/light.png").content == b"asset bytes" and client.get("/sprites/light.png").status_code == 200
    assert upstream.calls == 1 and (tmp_path / "cache" / "sprites" / "light.png").read_bytes() == b"asset bytes"

    (tmp_path / "blocked").write_text("a file where the cache folder should be")
    monkeypatch.setattr(proxy, "CACHE", tmp_path / "blocked")
    r = client.get("/sprites/dark.png")
    assert r.status_code == 200 and r.content == b"asset bytes"   # the write failed; the caller still got the file

    monkeypatch.setattr(proxy, "_client", _Upstream(error=httpx.InvalidURL("Invalid non-printable ASCII character in URL")))
    assert client.get("/sprites/white.png").status_code == 504
    assert client.get("/sprites/light.png%0a").status_code == 400 and client.get("/sprites/light.pngx").status_code == 404
    assert client.get("/glyphs/" + "a" * 121 + "/0-255.pbf").status_code == 404
    assert client.get("/glyphs/Noto Sans Regular/٠-٢٥٥.pbf").status_code == 404      # digits of another script are not a range


def test_a_map_asset_has_one_address_and_nothing_else_reaches_the_upstream_host(client, monkeypatch, tmp_path):
    from naqsha.api import proxy

    upstream = _Upstream()
    monkeypatch.setattr(proxy, "_client", upstream)
    monkeypatch.setattr(proxy, "CACHE", tmp_path)
    monkeypatch.setattr(proxy, "PUBLIC", True)      # nothing is kept on disk there, so every answer is an upstream call
    served = ["/terrain/9/354/203.png", "/glyphs/Noto%20Sans%20Regular/0-255.pbf", "/glyphs/Noto%20Sans%20Medium/65280-65535.pbf",
              "/glyphs/Noto%20Sans%20Italic/1536-1791.pbf", "/glyphs/Noto%20Sans%20Devanagari%20Regular%20v1/2304-2559.pbf",
              "/sprites/light@2x.png", "/sprites/light.json"]
    assert [client.get(path).status_code for path in served] == [200] * len(served)
    assert upstream.calls == len(served)

    not_found = ["/terrain/09/354/203.png", "/terrain/+9/354/203.png", "/terrain/9.0/354/203.png", "/terrain/%39/354/203.png",
                 "/terrain/9/354/0203.png", "/terrain/9/354/203%2Epng",
                 "/glyphs/Noto%20Sans%20Bold/0-255.pbf", "/glyphs/Noto%20Sans%20Regular,Noto%20Sans%20Medium/0-255.pbf",
                 "/glyphs/Noto+Sans+Regular/0-255.pbf", "/glyphs/Noto%20Sans%20%52egular/0-255.pbf", "/glyphs/noto%20sans%20regular/0-255.pbf",
                 "/glyphs/Noto%20Sans%20Regular/1-256.pbf", "/glyphs/Noto%20Sans%20Regular/0-511.pbf", "/glyphs/Noto%20Sans%20Regular/00-255.pbf",
                 "/glyphs/Noto%20Sans%20Regular/65536-65791.pbf", "/glyphs/Noto%20Sans%20Regular/255-0.pbf",
                 "/sprites/light%2Ejson", "/sprites/light%402x.png", "/sprites/blue.png"]
    assert {path: client.get(path).status_code for path in not_found} == {path: 404 for path in not_found}
    with_query = [served[0] + "?v=1", served[1] + "?v=1", served[5] + "?v", "/terrain/9/354/203.png?path=9/354/203.png"]
    assert {path: client.get(path).status_code for path in with_query} == {path: 400 for path in with_query}
    assert upstream.calls == len(served) and list(tmp_path.iterdir()) == []      # none of them left this process


def test_the_glyph_proxy_serves_the_fonts_the_map_style_names_and_no_others():
    import re
    from pathlib import Path

    from naqsha.api import proxy

    web = Path(__file__).resolve().parents[2] / "web"
    font = re.compile(r"Noto Sans[A-Za-z0-9 ]*")
    named = set(font.findall((web / "src/map/style.ts").read_text()))
    library = web / "node_modules/@protomaps/basemaps/dist"
    for built in library.glob("*.js"):
        named |= set(font.findall(built.read_text()))
    assert named and named <= proxy.STACKS, named - proxy.STACKS      # a font the style asks for must be served
    if library.is_dir():
        assert named == proxy.STACKS                                    # and one it no longer asks for should go
    assert all(proxy.glyph_range_served(f"{n}-{n + 255}") for n in (0, 256, 1536, 64256, 65280))
    assert not any(proxy.glyph_range_served(r) for r in ("0-256", "1-256", "128-383", "65536-65791", "-255", "0-", "0", "٠-٢٥٥"))


def test_a_query_parameter_no_route_reads_is_refused_and_the_platforms_own_is_let_through_once(monkeypatch):
    import json
    from pathlib import Path

    from fastapi import APIRouter, Depends, FastAPI, Query
    from starlette.testclient import TestClient

    from naqsha.api import security

    router = APIRouter(dependencies=[Depends(security.declared_query_only)])

    def paging(limit: int = Query(5, ge=1)) -> int:
        return limit

    @router.get("/api/things")
    def things(q: str = "x", limit: int = Depends(paging)) -> dict:
        return {"q": q, "limit": limit}

    app = FastAPI()
    app.include_router(router)
    asked = TestClient(app)
    monkeypatch.setattr(security, "PUBLIC", False)
    assert asked.get("/api/things?q=a&limit=2").json() == {"q": "a", "limit": 2}       # a dependency's parameter counts as read
    assert asked.get("/api/things?q=a&again=1").status_code == 400
    assert asked.get("/api/things?path=things").status_code == 400                     # no platform stands before the working copy
    monkeypatch.setattr(security, "PUBLIC", True)
    assert asked.get("/api/things?path=things").status_code == 200
    assert asked.get("/api/things?q=a&path=things").json() == {"q": "a", "limit": 5}
    assert asked.get("/api/things?path=things&path=other").status_code == 400          # the second one is the caller's
    assert asked.get("/api/things?path=things&again=1").status_code == 400

    # The name is the one the routing file gives every request it hands to the function.
    cfg = json.loads((Path(__file__).resolve().parents[2] / "deploy/vercel/vercel.template.json").read_text())
    to_function = [r["source"] for r in cfg["rewrites"] if r["destination"] == "/api/index"]
    assert to_function and all(source.endswith(f"/:{security.PLATFORM_QUERY}*") for source in to_function), to_function


def test_the_public_copy_lets_the_cdn_keep_api_answers_for_a_few_minutes():
    from naqsha.api import security

    keep = security.public_cache_header
    assert keep("GET", "/api/meta", 200, None) == security.PUBLIC_API_CACHE
    assert "s-maxage=300" in security.PUBLIC_API_CACHE and "max-age=0" in security.PUBLIC_API_CACHE
    assert keep("GET", "/api/health", 200, None) == "no-store"                     # must say what is true now
    assert keep("GET", "/api/layer/health.geojson", 200, "public, max-age=300") is None   # a route's own choice stands
    assert keep("POST", "/api/ask", 200, None) is None and keep("GET", "/api/meta", 404, None) is None
    assert keep("GET", "/api/meta", 500, None) is None and keep("GET", "/terrain/1/1/1.png", 200, None) is None


def test_the_cache_header_is_added_on_the_public_copy_only(monkeypatch):
    from starlette.applications import Starlette
    from starlette.responses import JSONResponse
    from starlette.routing import Route

    from naqsha.api import security

    inner = Starlette(routes=[Route("/api/meta", lambda request: JSONResponse({"ok": True}))])
    inner.add_middleware(security.SecurityHeaders)
    from starlette.testclient import TestClient
    answers = TestClient(inner)
    assert "cache-control" not in answers.get("/api/meta").headers
    monkeypatch.setattr(security, "PUBLIC", True)
    assert answers.get("/api/meta").headers["cache-control"] == security.PUBLIC_API_CACHE


def test_the_public_sites_static_pages_carry_the_api_s_security_headers():
    import json
    from pathlib import Path

    from naqsha.api import security

    cfg = json.loads((Path(__file__).resolve().parents[2] / "deploy/vercel/vercel.template.json").read_text())
    everywhere = {h["key"]: h["value"] for rule in cfg["headers"] if rule["source"] == "/(.*)" for h in rule["headers"]}
    assert everywhere == security.SECURITY_HEADERS
    # Only the tile archives come from another host, and the page's own files never ride inside the function.
    # The host is this installation's own: scripts/publish.sh fills it in, the source names none.
    elsewhere = {r["source"]: r["destination"] for r in cfg["rewrites"] if not r["destination"].startswith("/")}
    assert elsewhere == {"/tiles/:file": "__TILE_STORE_URL__/tiles/:file"}
    assert "public/**" in cfg["functions"]["api/index.py"]["excludeFiles"]


def test_builds_made_under_another_rule_or_at_another_time_may_not_be_sent():
    from naqsha.publish.guard import NEWEST_MIGRATION, build_problems, count_differences

    tiles = {"sensitive_rule": "rule-b", "archives": {"basemap": {"content": "base-1"}}}
    dump = {"sensitive_rule": "rule-b", "sha256": "dump-1", "counts": {NEWEST_MIGRATION: "010_trade_flow.sql"}}
    assert build_problems("rule-b", tiles, dump, "dump-1", "base-1") == []
    assert build_problems("rule-b", tiles, dump, "dump-1", "base-1", "010_trade_flow.sql") == []

    def said(*args) -> str:
        return " | ".join(build_problems(*args))
    assert "tile archives were drawn under another rule than the present one, rule-c: basemap (rule-b)" in said(
        "rule-c", tiles, dump, "dump-1", "base-1")
    assert "database dump was made under rule rule-b" in said("rule-c", tiles, dump, "dump-1", "base-1")
    assert "basemap was built again after the tile manifest" in said("rule-b", tiles, dump, "dump-1", "base-2")
    assert "not the file its record describes" in said("rule-b", tiles, dump, "dump-2", "base-1")
    assert "no tile manifest" in said("rule-b", None, dump, "dump-1", "base-1")
    assert "no database dump with its record" in said("rule-b", tiles, None, "dump-1", "base-1")
    assert "no database dump with its record" in said("rule-b", tiles, dump, None, "base-1")
    assert "no served basemap" in said("rule-b", tiles, dump, "dump-1", None)

    # A dump made before a migration is not the database the code expects, whatever its rule.
    assert "dump was made at migration 010_trade_flow.sql, the code is at 011_project.sql" in said(
        "rule-b", tiles, dump, "dump-1", "base-1", "011_project.sql")
    unrecorded = {"sensitive_rule": "rule-b", "sha256": "dump-1", "counts": {"geo.entity": 492}}
    assert "dump was made at migration None" in said("rule-b", tiles, unrecorded, "dump-1", "base-1", "010_trade_flow.sql")

    assert count_differences({"geo.entity": 492, "stat.price": 10}, {"geo.entity": 492, "stat.price": 10}) == []
    assert count_differences({"geo.entity": 492, "stat.price": 10}, {"geo.entity": 492, "stat.price": 9, "geo.area": 1}) == [
        "geo.area: the dump has None, the loaded copy has 1", "stat.price: the dump has 10, the loaded copy has 9"]
    assert count_differences({"geo.entity": 492, NEWEST_MIGRATION: "010_trade_flow.sql"},
                             {"geo.entity": 492, NEWEST_MIGRATION: "009_site_name_in_notes.sql"}) == [
        "newest migration: the dump has 010_trade_flow.sql, the loaded copy has 009_site_name_in_notes.sql"]


def test_an_archive_drawn_under_an_older_rule_is_named_even_when_the_manifest_carries_the_new_rule():
    """Drawing one layer again after a rule change must not vouch for the layers that were not drawn again."""
    from naqsha.publish.guard import archive_rules, build_problems

    dump = {"sensitive_rule": "rule-c", "sha256": "dump-1"}
    partly = {"sensitive_rule": "rule-c", "archives": {
        "basemap": {"content": "base-1", "sensitive_rule": "rule-c"},
        "health": {"sensitive_rule": "rule-c"}, "roads": {"sensitive_rule": "rule-b"}, "water": {"sensitive_rule": None}}}
    assert build_problems("rule-c", partly, dump, "dump-1", "base-1") == [
        "tile archives were drawn under another rule than the present one, rule-c: roads (rule-b), water (None): "
        "run scripts/publish.sh tiles"]
    whole = {"sensitive_rule": "rule-c", "archives": {name: {**entry, "sensitive_rule": "rule-c"}
                                                      for name, entry in partly["archives"].items()}}
    assert build_problems("rule-c", whole, dump, "dump-1", "base-1") == []
    # A manifest written before archives carried their own rule has one rule for all of them.
    assert archive_rules({"sensitive_rule": "rule-b", "archives": {"roads": {}, "basemap": {"content": "x"}}}) == {
        "roads": "rule-b", "basemap": "rule-b"}


def test_drawing_one_layer_again_leaves_the_others_under_the_rule_they_were_drawn_under(tmp_path, monkeypatch):
    import json

    from naqsha.ingest import basemap
    from naqsha.publish import guard
    from naqsha.publish import tile_archives as ta

    (tmp_path / ta.MANIFEST).write_text(json.dumps({"sensitive_rule": "rule-b", "archives": {
        "roads": {"file": "roads-1.pmtiles"}, "water": {"file": "water-1.pmtiles", "sensitive_rule": "rule-a"},
        "basemap": {"file": "basemap-1.pmtiles", "content": "old"}}}))
    monkeypatch.setattr(ta, "_refuse_if_stale", lambda: "rule-c")
    monkeypatch.setattr(ta, "_outline_box", lambda: (60.0, 29.0, 75.0, 39.0))
    monkeypatch.setattr(ta, "draw_layer", lambda layer: {})
    monkeypatch.setattr(ta, "write_archive", lambda layer, tiles, out_dir, box: {"file": f"{layer}-2.pmtiles", "tiles": 0, "bytes": 0})
    monkeypatch.setattr(basemap, "build_info", lambda: {"sha256": "b" * 64, "bytes": 1, "tiles": 1})

    manifest = ta.build_all(tmp_path, ["roads"])

    assert json.loads((tmp_path / ta.MANIFEST).read_text()) == manifest
    assert {layer: entry["sensitive_rule"] for layer, entry in manifest["archives"].items()} == {
        "basemap": "rule-c", "roads": "rule-c", "water": "rule-a"}
    assert manifest["archives"]["water"]["file"] == "water-1.pmtiles"          # not drawn again, not renamed
    said = " | ".join(guard.build_problems("rule-c", manifest, None, None, "b" * 64))
    assert "another rule than the present one, rule-c: water (rule-a): run scripts/publish.sh tiles" in said


def test_the_publishing_script_guards_every_step_that_sends_something():
    import re
    from pathlib import Path

    script = (Path(__file__).resolve().parents[2] / "scripts/publish.sh").read_text()

    def body(step: str) -> list[str]:
        text = script[script.index(f"step_{step}() {{"):]
        return [line.strip() for line in text[:text.index("\n}\n")].splitlines()[1:] if line.strip() and not line.strip().startswith("#")]
    for step in ("upload", "restore", "site", "prune"):
        assert body(step)[0].startswith("guard"), step        # asked before anything else happens
    assert body("deploy")[0] == "step_site"                    # what is deployed was assembled in the same run
    order = re.search(r"all\) for s in ([a-z ]+); do", script).group(1).split()
    assert order == ["tiles", "database", "upload", "restore", "site", "deploy", "check", "prune"]   # pruned only after the check
    # No connection string or password is handed to a program as an argument.
    assert not re.search(r'-v pw=|"\$admin"|exec "\$@" "\$URL"|-w "\$pw"', script)


def _shell_function(script: str, name: str) -> str:
    """The body of one function of the publishing script, comments left out."""
    text = script[script.index(f"\n{name}() {{"):]
    return "\n".join(line for line in text[:text.index("\n}\n")].splitlines()[1:] if not line.strip().startswith("#"))


def test_the_publishing_script_never_invents_or_resets_the_live_logins_password():
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    script = (root / "scripts/publish.sh").read_text()
    role = (root / "db/public/reader_role.sql").read_text()

    # The login's password is set when the login is made and at no other time.
    assert "CREATE ROLE" in role and not re.search(r"ALTER\s+ROLE[^;]*PASSWORD", role, re.I)
    assert role.index("\\if :is_new") < role.index("CREATE ROLE") < role.rindex("\\endif")
    # Reading the password makes nothing. Making one happens in one place, only for a login the server lacks,
    # and only after the Keychain answered "no such item".
    assert "openssl" not in _shell_function(script, "reader_password").replace('"$REHEARSAL_PASSWORD"', "")
    assert "add-generic-password" not in _shell_function(script, "reader_password")
    made = _shell_function(script, "make_reader_password")
    assert made.index('"$KEYCHAIN_NO_ITEM"') < made.index("openssl rand") < made.index("add-generic-password")
    assert '[ "$back" = "$pw" ]' in made                         # read back before the server hears of it
    assert script.count("make_reader_password ||") == 1
    assert 'if [ "$has_login" = "0" ] && [ -z "${REHEARSAL_PASSWORD:-}" ]; then make_reader_password || exit 1; fi' in script
    # A failure to read the password or to build the address stops the step: neither is taken inside an
    # assignment that prefixes a command, where the failure would be lost.
    assert not re.search(r'READER_(URL|PASSWORD)="\$\(', script)
    assert "unset REHEARSAL_PASSWORD SWAP_ADMIN" in _shell_function(script, "target_hosted")
    assert "REQUIRE_DATABASE_CHECKS=1" in _shell_function(script, "step_check")


def test_the_swap_never_closes_the_live_database_and_changes_both_names_in_one_message():
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    swap = (root / "db/public/swap.sql").read_text()
    statements = "\n".join(line for line in swap.splitlines() if not line.lstrip().startswith("--"))
    assert not re.search(r"ALLOW_CONNECTIONS|datallowconn", statements, re.I)
    # With a live copy: ending the sessions and the two renames are one cell, so one message and one transaction.
    live_case = statements[statements.index("\\if :has_live"):statements.index("\\else")]
    assert live_case.count("\\gexec") == 1 and live_case.count("RENAME TO") == 2 and "pg_terminate_backend" in live_case
    assert "backend_type" not in statements                      # empty for sessions the login may not inspect
    script = (root / "scripts/publish.sh").read_text()
    body = _shell_function(script, "swap")
    assert "ALLOW_CONNECTIONS" not in script and '-v reader="$READER"' in body and "$SWAP_TRIES" in body
    assert body.rstrip().endswith("exit 1")                      # a swap that never completed stops the run


def test_deploy_and_prune_first_ask_what_the_hosted_side_holds():
    from pathlib import Path

    script = (Path(__file__).resolve().parents[2] / "scripts/publish.sh").read_text()
    deploy = _shell_function(script, "step_deploy")
    # The hosted copy is compared with the dump, and each archive is looked for in the store, before the deploy.
    assert deploy.index("publish-guard --match-dump") < deploy.index('curl -sfI -m 30 "$STORE_URL/tiles/$file"') < deploy.index("vercel deploy --prod")
    assert deploy.index("reader_url") < deploy.index("vercel env add") < deploy.index("vercel deploy --prod")
    prune = _shell_function(script, "step_prune")
    # Archives go by what the live page says it reads, and only when that is what was built here.
    assert prune.index('"$SITE_URL/archives.json"') < prune.index('[ "$live_names" = "$keep" ]') < prune.index("vercel blob del")
    assert "archives.json" in _shell_function(script, "step_site")
    restore = _shell_function(script, "restore_into_target")
    assert restore.index("HOSTED_ROOM_MB") < restore.index("DROP DATABASE IF EXISTS $next")   # room is measured before anything is dropped
    for step in ("step_restore", "step_rollback"):
        assert "stale_answers" in _shell_function(script, step), step


def test_prune_reads_the_store_listing_from_both_streams_and_stops_when_it_lacks_a_live_archive():
    from pathlib import Path

    script = (Path(__file__).resolve().parents[2] / "scripts/publish.sh").read_text()
    prune = _shell_function(script, "step_prune")
    # vercel 53 prints the table of `blob list` on stderr: read from stdout alone, nothing was ever deleted.
    assert 'vercel blob list --prefix tiles/ --limit 1000 2>&1' in prune and "blob list --prefix tiles/ --limit 1000 2>/dev/null" not in prune
    assert prune.index("which the live page reads. Nothing was deleted.") < prune.index("vercel blob del")


def test_the_live_search_check_passes_a_fuzzy_neighbour_and_catches_a_site():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "scripts/check_public.py"
    spec = importlib.util.spec_from_file_location("check_public_sites", path)
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    puli = {"feature_id": "geonames.af:1439347", "layer": "landform", "name": "Puli", "name_local": "پولی"}
    post = {"feature_id": "a", "layer": "infrastructure", "name": "Police post", "name_local": None}
    hq = {"feature_id": "b", "layer": "landform", "name": "Ghar", "name_local": "قوماندانی امنیه"}
    assert checker.sites_found("پولیس", [puli]) == []            # what the live search returned on 30 Nov 2026
    assert checker.sites_found("police", [puli, post]) == ["a"]   # the word itself
    assert checker.sites_found("police", [hq]) == ["b"]           # a name the rule leaves out, without the word


def test_the_live_site_checker_asks_with_parameters_the_routes_read_and_fails_when_its_database_part_cannot_run(monkeypatch, capsys):
    import importlib.util
    import re
    from pathlib import Path

    from naqsha.api.app import app
    from naqsha.api.security import declared_query_names

    path = Path(__file__).resolve().parents[2] / "scripts/check_public.py"
    source = path.read_text()
    routes = {r.path: r for r in app.routes if hasattr(r, "dependant")}
    for included in (r for r in app.routes if hasattr(r, "original_router")):
        routes.update({r.path: r for r in included.original_router.routes if hasattr(r, "dependant")})
    asked = re.findall(r'c\.get\("(/api/[a-z/]+)", params=\{([^}]*)\}', source)
    assert len(asked) >= 2                                       # the search and the export
    for address, params in asked:
        sent = set(re.findall(r'"(\w+)":', params))
        assert sent <= declared_query_names(routes[address]), (address, sent)

    spec = importlib.util.spec_from_file_location("check_public", path)
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    monkeypatch.setattr(checker, "http_checks", lambda site: None)
    monkeypatch.delenv("READER_URL", raising=False)
    monkeypatch.setattr(checker.sys, "argv", ["check_public.py", "https://example.org"])
    monkeypatch.delenv("REQUIRE_DATABASE_CHECKS", raising=False)
    assert checker.main() == 0 and "skipped the database login checks" in capsys.readouterr().out
    monkeypatch.setenv("REQUIRE_DATABASE_CHECKS", "1")
    assert checker.main() == 1 and "FAIL  the database login checks ran" in capsys.readouterr().out


def test_the_deploy_folder_gets_the_files_the_read_only_api_is_made_of_and_no_others():
    import json
    import os
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    listed = set((root / "deploy/vercel/package.txt").read_text().split())
    assert all((root / "backend/naqsha" / name).is_file() for name in listed)
    code = ("import json, sys\nfrom naqsha.api.app import app\nfrom naqsha.assistant import engine\n"
            "print(json.dumps(sorted(m.__file__ for n, m in sys.modules.items() if n.split('.')[0] == 'naqsha' and m.__file__)))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True, cwd=root / "backend",
                         env={**os.environ, "NAQSHA_PUBLIC": "1"})
    loaded = {str(Path(f).relative_to(root / "backend/naqsha")) for f in json.loads(out.stdout)}
    assert loaded <= listed, loaded - listed                   # everything the public API imports is copied
    assert not [name for name in listed if name.startswith(("ingest", "publish", "stats")) or name in ("cli.py", "api/admin.py", "api/tiles.py", "core/migrate.py")]
    assert listed == loaded, listed ^ loaded                   # and nothing it does not import


def test_tile_numbers_follow_the_web_mercator_grid():
    from naqsha.publish.tile_archives import _tile_xy

    kabul = (69.17, 34.53)
    assert [_tile_xy(*kabul, z) for z in (0, 1, 2)] == [(0, 0), (1, 0), (2, 1)]
    assert _tile_xy(180.0, 89.9, 3) == (7, 0) and _tile_xy(-180.0, -89.9, 3) == (0, 7)   # clamped to the grid


def test_the_page_and_the_tile_archives_agree_on_each_layers_zooms():
    import re
    from pathlib import Path

    from naqsha.api.tiles import LAYERS
    from naqsha.publish.tile_archives import ARCHIVE_ZOOMS

    style = (Path(__file__).resolve().parents[2] / "web/src/map/style.ts").read_text()
    in_page = {m[1]: (int(m[2]), int(m[3])) for m in re.finditer(r'layerSource\("(\w+)", (\d+), (\d+)', style)}
    assert in_page == ARCHIVE_ZOOMS
    assert set(ARCHIVE_ZOOMS) == set(LAYERS)
    for layer, (low, high) in ARCHIVE_ZOOMS.items():
        assert LAYERS[layer][0] <= low <= high <= LAYERS[layer][1], layer


def test_a_tile_archive_is_named_after_its_tiles_and_replaces_the_layers_earlier_file(tmp_path):
    import gzip

    from pmtiles.reader import MmapSource, Reader
    from pmtiles.tile import zxy_to_tileid

    from naqsha.publish import tile_archives as ta

    box = (60.0, 29.0, 75.5, 39.0)
    tiles = {zxy_to_tileid(5, 21, 12): gzip.compress(b"five", mtime=0),
             zxy_to_tileid(13, 5500, 3300): gzip.compress(b"thirteen", mtime=0)}
    first = ta.write_archive("roads", tiles, tmp_path, box)
    again = ta.write_archive("roads", dict(reversed(tiles.items())), tmp_path, box)
    assert (again["file"], again["content"]) == (first["file"], first["content"])
    assert first["file"] == f"roads-{first['content'][:12]}.pmtiles"

    more = ta.write_archive("roads", {**tiles, zxy_to_tileid(6, 42, 25): gzip.compress(b"six", mtime=0)}, tmp_path, box)
    assert more["file"] != first["file"] and more["tiles"] == 3
    ta.write_archive("water", tiles, tmp_path, box)
    assert sorted(p.name for p in tmp_path.glob("*.pmtiles")) == sorted([more["file"], f"water-{first['content'][:12]}.pmtiles"])

    with (tmp_path / more["file"]).open("rb") as f:
        reader = Reader(MmapSource(f))
        assert (reader.header()["min_zoom"], reader.header()["max_zoom"]) == (5, 13)
        assert gzip.decompress(reader.get(13, 5500, 3300)) == b"thirteen"
        assert reader.get(7, 1, 1) is None
    with pytest.raises(RuntimeError, match="no tiles"):
        ta.write_archive("ipc", {}, tmp_path, box)


def _hand_tile(features: list[tuple[int, dict[str, str], list[int]]], layer: str = "adm1") -> bytes:
    """A vector tile written by hand: (id, attributes, drawing commands) per feature, in the order given."""
    from naqsha.ingest.basemap import _put_bytes, _put_varint

    def packed(numbers: list[int]) -> bytes:
        out = bytearray()
        for n in numbers:
            _put_varint(out, n)
        return bytes(out)

    keys: list[str] = []
    values: list[str] = []
    body = bytearray()
    _put_bytes(body, 1, layer.encode())
    for fid, attrs, commands in features:
        tags = []
        for k, v in attrs.items():
            if k not in keys:
                keys.append(k)
            if v not in values:
                values.append(v)
            tags += [keys.index(k), values.index(v)]
        feature = bytearray()
        _put_varint(feature, (1 << 3) | 0)
        _put_varint(feature, fid)
        _put_bytes(feature, 2, packed(tags))
        _put_varint(feature, (3 << 3) | 0)
        _put_varint(feature, 3)
        _put_bytes(feature, 4, packed(commands))
        _put_bytes(body, 2, bytes(feature))
    for k in keys:
        _put_bytes(body, 3, k.encode())
    for v in values:
        string = bytearray()
        _put_bytes(string, 1, v.encode())
        _put_bytes(body, 4, bytes(string))
    tile = bytearray()
    _put_bytes(tile, 3, bytes(body))
    return bytes(tile)


def test_two_drawings_of_the_same_tile_compare_equal_whatever_order_the_features_came_in():
    from naqsha.publish.tile_archives import tile_contents

    kabul = (1, {"entity_id": "AF01", "name_en": "Kabul"}, [9, 10, 10, 26, 20, 0, 0, 20, 19, 0, 15])
    herat = (2, {"entity_id": "AF32", "name_en": "Herat"}, [9, 50, 50, 26, 8, 0, 0, 8, 7, 0, 15])
    one, other = _hand_tile([kabul, herat]), _hand_tile([herat, kabul])
    assert one != other                                   # the attribute tables follow the feature order
    assert tile_contents(one) == tile_contents(other)
    assert len(tile_contents(one)) == 2

    renamed = (2, {"entity_id": "AF32", "name_en": "Hirat"}, herat[2])
    moved = (2, herat[1], [9, 51, 50, 26, 8, 0, 0, 8, 7, 0, 15])
    assert tile_contents(_hand_tile([kabul, renamed])) != tile_contents(one)
    assert tile_contents(_hand_tile([kabul, moved])) != tile_contents(one)
    assert tile_contents(_hand_tile([kabul])) != tile_contents(one)
    assert tile_contents(_hand_tile([kabul, herat], layer="adm2")) != tile_contents(one)
    assert tile_contents(b"") == []


# ------------------------------------------------- mineral records (USGS Open-File Report 2007-1214)

@pytest.mark.parametrize("major, dep_type, group", [
    ("Cu", "sediment-hosted Cu", "copper"), ("Au Cu", "vein Au", "gold"), ("Pb Zn", None, "lead_zinc"),
    ("Li Ta Sn", "pegmatite", "rare_metals"), ("GEM (lapiz lazuli)", "skarn lazurite", "gemstones"),
    ("Sand and gravel", "aggregate", "construction"), ("Brick clay", None, "construction"),
    ("China clay", None, "industrial"), ("Bri Hal", "lacustrine halite", "industrial"),
    ("Hard coal", "coal", "coal"), ("Gas", "petroleum, gas", "oil_gas"), ("Peat", "peat", "peat"),
    ("COLL Ca", "vein Cu", "copper"),          # a code the table does not know: the deposit type decides
    ("Rb", "metamorphic ruby", "gemstones"),   # the source's code for ruby here; rubidium in a pegmatite
    ("Cs Rb", "pegmatite", "rare_metals"),
    ("Xx", "unclassified", None), (None, None, None),
])
def test_a_mineral_record_takes_the_group_of_its_first_commodity(major, dep_type, group):
    assert minerals.commodity_group(major, dep_type) == group
    assert group is None or group in minerals.GROUPS


@pytest.mark.parametrize("codes, written", [
    ("Cu Pb Zn", "copper, lead, zinc"), ("Li", "lithium"), ("REE U", "rare earths, uranium"),
    ("Ku tourmaline Be", "kunzite, tourmaline, beryllium"),        # an unknown word stays as the source wrote it
    ("Brick clay", "Brick clay"), ("GEM (lapiz lazuli)", "GEM (lapiz lazuli)"), ("Sand and gravel", "Sand and gravel"),
    (None, None),
])
def test_commodity_codes_are_written_out_and_other_words_are_kept(codes, written):
    assert minerals.commodity_names(codes) == written
    assert minerals.commodity_names("Rb", "metamorphic ruby") == "ruby" and minerals.commodity_names("Cs Rb", "pegmatite") == "caesium, rubidium"
    assert minerals.commodity_names("Ta,Sn") == "tantalum, tin"


def test_the_size_class_of_the_source_is_kept_and_nothing_is_called_a_reserve():
    assert [minerals.status_class(s) for s in ("occurrence", "Mineral occurrence", "showing", "small", "Small deposit",
                                               "medium", "Middle deposit", "large", None, "", "huge")] == [
        "occurrence", "occurrence", "showing", "deposit_small", "deposit_small", "deposit_medium", "deposit_medium",
        "deposit_large", "not_stated", "not_stated", "not_stated"]
    words = " ".join([*minerals.STATUS.values(), *minerals.GROUPS, *(" ".join(v) for v in minerals.GROUPS.values())])
    assert "reserve" not in words.lower()


def test_empty_cells_of_the_mineral_tables_are_empty():
    assert [minerals.text(v) for v in ("_", "Not data", " nan ", None, "  Early   Cretaceous ")] == [
        None, None, None, None, "Early Cretaceous"]
    assert minerals.pass_name("Mazari, Kowtal-e") == "Kowtal-e Mazari" and minerals.pass_name("Salang") == "Salang"


# ------------------------------------------------- funders' lists (World Bank projects, ADB activity file)

IATI_ACTIVITY = """<iati-activity default-currency="{currency}" last-updated-datetime="2026-08-26T13:30:01+08:00">
  <iati-identifier>{ref}</iati-identifier>
  <title><narrative>{title}</narrative></title>
  <description><narrative>The project builds a line from Somewhere to Elsewhere.</narrative></description>
  <participating-org role="2" type="40"><narrative>Asian Development Bank</narrative></participating-org>
  <participating-org role="4" type="10"><narrative>Ministry of Public Works</narrative></participating-org>
  <participating-org role="4" type="10"><narrative>Ministry of Finance</narrative></participating-org>
  <activity-status code="{status}"/>
  <activity-date iso-date="2006-03-09" type="1"/><activity-date iso-date="2006-04-01" type="2"/>
  <activity-date iso-date="2013-09-30" type="3"/>
  <contact-info type="1"><person-name><narrative>Jane Example</narrative></person-name>
    <email>jane.example@adb.example</email></contact-info>
  <location><point srsName="http://www.opengis.net/def/crs/EPSG/0/4326"><pos>34.5167 69.1833</pos></point></location>
  <sector code="21023" vocabulary="1"/><sector code="99999" vocabulary="1"/><sector code="TRA" vocabulary="99"/>
  <default-finance-type code="110"/>
  <transaction><transaction-type code="2"/><transaction-date iso-date="2006-03-09"/><value value-date="2006-03-09">14500000</value></transaction>
  <transaction><transaction-type code="3"/><transaction-date iso-date="2013-12-31"/><value value-date="2013-12-31">13000000.50</value></transaction>
  <transaction><transaction-type code="3"/><transaction-date iso-date="2019-11-30"/><value value-date="2019-11-30">-1000000.25</value></transaction>
  <transaction><transaction-type code="3"/><transaction-date iso-date="2026-07-31"/><value value-date="2026-07-31">0.00</value></transaction>
  <transaction><transaction-type code="5"/><transaction-date iso-date="2020-01-31"/><value value-date="2020-01-31">777</value></transaction>
  <document-link url="https://www.adb.org/projects/36252-013/main#project-documents" format="application/pdf"/>
  <document-link url="https://www.adb.org/sites/default/files/project-document/1/36252-afg.pdf" format="application/pdf"/>
</iati-activity>"""


def iati_file(path, *activities, head='<?xml version="1.0" encoding="UTF-8"?>', generated="2026-08-26T13:23:28+08:00"):
    """A small activity file in the shape of ADB's. Each activity is (ref, title, status code, currency)."""
    body = "\n".join(IATI_ACTIVITY.format(ref=r, title=t, status=s, currency=c) for r, t, s, c in activities)
    path.write_text(f'{head}\n<iati-activities generated-datetime="{generated}" version="2.03">\n{body}\n</iati-activities>',
                    encoding="utf-8")
    return path


def test_an_activity_file_is_reduced_to_what_the_loader_reads_and_names_no_contact_and_no_place(tmp_path):
    import json
    from naqsha.ingest.connectors import projects
    listed = projects.read_iati(iati_file(tmp_path / "af.xml", ("XM-DAC-46004-36252-013-GRNT0033", "Western  Basins\n Project", "3", "USD")))
    assert listed["as_of"] == "2026-08-26"
    a, = listed["activities"]
    assert a == dict(ref="XM-DAC-46004-36252-013-GRNT0033", title="Western Basins Project", status="3",
                     dates={"1": "2006-03-09", "2": "2006-04-01", "3": "2013-09-30"}, finance="110",
                     sectors=[dict(code="21023", vocabulary="1"), dict(code="99999", vocabulary="1"), dict(code="TRA", vocabulary="99")],
                     agencies=["Ministry of Public Works", "Ministry of Finance"], currencies=["USD"], commitments=1,
                     committed="14500000.00",
                     disbursed="12000000.25",                 # a refund is taken off; interest (type 5) is not read
                     last_disbursed_on="2019-11-30",          # the monthly zero of 2026 is not a disbursement
                     unread_amounts=0, page="https://www.adb.org/projects/36252-013/main")
    kept = json.dumps(listed)
    for never in ("Jane", "adb.example", "34.5167", "Somewhere", "Asian Development Bank"):
        assert never not in kept, never


@pytest.mark.parametrize("head, why", [
    ('<?xml version="1.0"?>\n<!DOCTYPE iati-activities SYSTEM "http://example.org/x.dtd">', "document type"),
    ('<?xml version="1.0"?>\n<!DOCTYPE a [<!ENTITY big "aaaaaaaaaa">]>', "document type"),
    ('<?xml version="1.0"?>\n<!-- x --><!doctype a>', "document type"),
    ('<?xml version="1.0" encoding="ISO-8859-1"?>', "UTF-8"),
    ("<?xml version='1.0' encoding='cp037'?>", "UTF-8"),
])
def test_an_activity_file_with_a_document_type_an_entity_or_another_encoding_is_not_read(tmp_path, head, why):
    from naqsha.ingest.connectors import projects
    with pytest.raises(ValueError, match=why):
        projects.read_iati(iati_file(tmp_path / "af.xml", ("X-1", "A project", "2", "USD"), head=head))


def test_an_activity_file_in_another_byte_order_or_of_another_kind_is_not_read(tmp_path):
    from naqsha.ingest.connectors import projects
    good = iati_file(tmp_path / "af.xml", ("X-1", "A project", "2", "USD")).read_text(encoding="utf-8")
    wide = tmp_path / "wide.xml"
    wide.write_bytes(good.replace("UTF-8", "UTF-16").encode("utf-16"))       # a document type could hide in these bytes
    with pytest.raises(ValueError, match="UTF-8"):
        projects.read_iati(wide)
    other = tmp_path / "other.xml"
    other.write_text('<?xml version="1.0"?><rss version="2.0"/>')
    with pytest.raises(ValueError, match="IATI 2"):
        projects.read_iati(other)
    old = tmp_path / "old.xml"
    old.write_text(good.replace('version="2.03"', 'version="1.05"'))
    with pytest.raises(ValueError, match="IATI 2"):
        projects.read_iati(old)
    undated = tmp_path / "undated.xml"
    undated.write_text(good.replace(' generated-datetime="2026-08-26T13:23:28+08:00"', ""))
    with pytest.raises(ValueError, match="generated"):
        projects.read_iati(undated)


def test_an_activity_file_larger_than_the_limit_is_not_opened(tmp_path, monkeypatch):
    from naqsha.ingest.connectors import projects
    path = iati_file(tmp_path / "af.xml", ("X-1", "A project", "2", "USD"))
    assert projects.read_iati(path)["activities"]                              # read at the real limit
    monkeypatch.setattr(projects, "MAX_XML_BYTES", path.stat().st_size - 1)
    with pytest.raises(ValueError, match="larger"):
        projects.read_iati(path)


def test_the_downloaded_activity_file_is_deleted_whether_or_not_it_could_be_read(tmp_path, monkeypatch):
    from naqsha.ingest import framework as fw
    from naqsha.ingest.connectors import projects
    monkeypatch.setattr(fw, "RAW", tmp_path)
    served = {"activities": [("X-1", "A project", "2", "USD")], "head": '<?xml version="1.0" encoding="UTF-8"?>'}

    def download(url, dest, *, refresh=False, params=None):
        assert refresh and url == "https://funder.example/af.xml"
        dest.parent.mkdir(parents=True, exist_ok=True)
        iati_file(dest, *served["activities"], head=served["head"])
        return fw.Fetched(path=dest, sha256="-")
    monkeypatch.setattr(projects, "download", download)
    ctx = fw.Ctx(conn=None, dataset={"dataset_id": "adb.iati", "url": "https://funder.example/af.xml"}, run_id=0)

    got, = projects.fetch_adb(ctx)

    assert got.path == tmp_path / "adb" / "activities_af.json" and got.url == "https://funder.example/af.xml"
    assert [p.name for p in (tmp_path / "adb").iterdir()] == ["activities_af.json"]       # the XML with its contacts is gone
    assert "Jane" not in got.path.read_text()
    served["head"] = '<?xml version="1.0"?><!DOCTYPE x>'
    with pytest.raises(ValueError):
        projects.fetch_adb(ctx)
    assert [p.name for p in (tmp_path / "adb").iterdir()] == ["activities_af.json"]


def test_a_funders_list_becomes_a_new_version_only_when_a_record_changed(tmp_path, monkeypatch):
    """The day of the answer alone changes nothing: the snapshot on disk stands, with its hash and its date."""
    import json
    from naqsha.ingest import framework as fw
    from naqsha.ingest.connectors import projects
    monkeypatch.setattr(fw, "RAW", tmp_path)
    answer = {"total": "2", "projects": {
        "P000002": {"id": "P000002", "project_name": "Second", "status": "Active", "totalcommamt": "5", "teamleadname": "A Person",
                    "project_abstract": {"cdata!": "long text"}},
        "P000001": {"id": "P000001", "project_name": "First", "status": "Closed", "totalcommamt": "0"}}}
    asked = []
    monkeypatch.setattr(projects, "get_json", lambda url, params=None: asked.append((url, params)) or answer)
    ctx = fw.Ctx(conn=None, dataset={"dataset_id": "wb.projects", "url": "https://bank.example/list?country=AF"}, run_id=0)

    first, = projects.fetch_wb(ctx)

    (url, params), = asked
    assert url == projects.WB_API and params["countrycode_exact"] == "AF" and params["rows"] == projects.WB_ROWS
    assert "teamlead" not in params["fl"] and "abstract" not in params["fl"]              # no names of staff are asked for
    kept = json.loads(first.path.read_text())
    assert list(kept["projects"]) == ["P000001", "P000002"]
    assert kept["projects"]["P000002"] == {"id": "P000002", "project_name": "Second", "status": "Active", "totalcommamt": "5"}
    # The same records on a later day: the file is not rewritten, so its hash and its date stay.
    stamped = {**kept, "as_of": "2020-01-01"}
    first.path.write_text(json.dumps(stamped, sort_keys=True))
    again, = projects.fetch_wb(ctx)
    assert json.loads(again.path.read_text())["as_of"] == "2020-01-01" and again.sha256 == fw.sha256_file(first.path)
    # A record changes: a new snapshot, dated today.
    answer["projects"]["P000002"]["status"] = "Closed"
    changed, = projects.fetch_wb(ctx)
    assert changed.sha256 != again.sha256 and json.loads(changed.path.read_text())["as_of"] == date.today().isoformat()
    # An answer that is not the whole list is refused: loading it would drop every record it left out.
    answer["total"] = "3"
    with pytest.raises(RuntimeError, match="not the whole list"):
        projects.fetch_wb(ctx)
    monkeypatch.setattr(projects, "get_json", lambda url, params=None: ["unexpected"])
    with pytest.raises(RuntimeError, match="not the whole list"):
        projects.fetch_wb(ctx)


@pytest.mark.parametrize("written, day", [
    ("2024-12-12T00:00:00Z", date(2024, 12, 12)), ("2006-03-09", date(2006, 3, 9)),
    ("2026-08-26T13:23:28+08:00", date(2026, 8, 26)), ("2026-08-26T13:23:28 08", None),
    ("6/30/2025 12:00:00 AM", date(2025, 6, 30)), ("10/1/2024 12:00:00 AM", date(2024, 10, 1)),
    ("30/6/2025", None), ("2024-13-01", None), ("soon", None), ("", None), (None, None), (20240101, None),
])
def test_a_funders_date_is_read_in_the_two_ways_the_lists_write_it_and_no_other(written, day):
    from naqsha.ingest.connectors import projects
    assert projects._day(written) == day


@pytest.mark.parametrize("written, amount", [
    ("70,000,000", "70000000.00"), ("14500000", "14500000.00"), ("13136004.13", "13136004.13"), ("-1000000.25", "-1000000.25"),
    ("0", "0.00"), ("", None), (None, None), ("12 million", None), ("1e9", None), ("NaN", None), ("Infinity", None),
])
def test_a_funders_amount_is_a_plain_number_or_nothing(written, amount):
    from decimal import Decimal
    from naqsha.ingest.connectors import projects
    assert projects._usd(written) == (Decimal(amount) if amount else None)


# ------------------------------------------------- GeoNames gazetteer

def geonames_line(gid, name, code, lat=34.5, lon=67.5, alt="", elev="", dem="-9999", modified="2024-05-01",
                  country="AF", ascii_name=None) -> str:
    """One record of a GeoNames country file: 19 tab-separated columns."""
    cls, fcode = code.split(".")
    return "\t".join([str(gid), name, name if ascii_name is None else ascii_name, alt, str(lat), str(lon), cls, fcode,
                      country, "", "", "", "", "", "0", elev, dem, "Asia/Kabul", modified])


def geonames_zip(*lines: str, member: str = "AF.txt") -> bytes:
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(member, "\n".join(lines) + "\n")
    return buf.getvalue()


def test_the_gazetteer_keeps_landforms_and_water_bodies_and_nothing_else():
    from naqsha.ingest.connectors import terrain
    listed = terrain.read_country_file(geonames_zip(
        geonames_line(3, "Kuh-e Baba", "T.MTS", alt="Koh-i-Baba,kwh bابا,کوه بابا,سلسله کوه بابا", dem="3900"),
        geonames_line(1, "Shah Fuladi", "T.PK", elev="5048", dem="4950", modified="2025-01-02"),
        geonames_line(2, "Band-e Amir", "H.LK", alt="بند امیر"),
        geonames_line(4, "Kabul", "P.PPLC"),                      # a city
        geonames_line(5, "Kowtal-e Salang", "T.PASS"),            # passes come from the USGS list
        geonames_line(6, "Peak across the border", "T.PK", country="PK"),
        "a line that is not a record",
        geonames_line(7, "Unreadable Mountain", "T.MT", lat="north"),
    ))
    by_id = {r["id"]: r for r in listed["records"]}
    assert sorted(by_id) == [1, 2, 3] and [r["id"] for r in listed["records"]] == [1, 2, 3]
    assert (by_id[1]["elevation"], by_id[1]["dem"]) == (5048, 4950)
    assert (by_id[3]["elevation"], by_id[3]["dem"], by_id[3]["local"]) == (None, 3900, "کوه بابا")
    assert (by_id[2]["code"], by_id[2]["dem"], by_id[2]["local"]) == ("H.LK", None, "بند امیر")
    assert listed["unreadable_lines"] == 2 and listed["as_of"] == "2025-01-02"


def test_a_gazetteer_download_that_is_not_the_country_file_is_refused(monkeypatch):
    from naqsha.ingest.connectors import terrain
    with pytest.raises(ValueError, match="not a zip"):
        terrain.read_country_file(b"<html>try again later</html>")
    with pytest.raises(ValueError, match="no AF.txt"):
        terrain.read_country_file(geonames_zip(geonames_line(1, "Shah Fuladi", "T.PK"), member="readme.txt"))
    with pytest.raises(ValueError, match="none of the records"):
        terrain.read_country_file(geonames_zip(geonames_line(4, "Kabul", "P.PPLC")))
    data = geonames_zip(geonames_line(1, "Shah Fuladi", "T.PK"))
    assert terrain.read_country_file(data)["records"]
    monkeypatch.setattr(terrain, "MAX_MEMBER_BYTES", 10)
    with pytest.raises(ValueError, match="larger"):
        terrain.read_country_file(data)


# ------------------------------------------------- elevation from the terrain tiles

def test_terrarium_cells_decode_to_metres_and_a_point_finds_its_tile():
    import math

    import numpy as np
    from naqsha.ingest.connectors import elevation as el
    assert el.decode(np.array([[[128]], [[0]], [[0]]], dtype="uint8"))[0, 0] == 0
    assert el.decode(np.array([[[135]], [[164]], [[128]]], dtype="uint8"))[0, 0] == 1956.5
    x, y = el.tile_of(69.17, 34.53)                   # Kabul
    n = 2 ** el.ZOOM
    lat = lambda row: math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * row / n))))
    assert x / n * 360 - 180 <= 69.17 < (x + 1) / n * 360 - 180
    assert lat(y + 1) < 34.53 <= lat(y)


def test_a_cell_counts_for_its_ground_area_and_a_cell_without_a_value_is_left_out():
    import math

    import numpy as np
    from naqsha.ingest.connectors import elevation as el
    top, cell = 6_000_000.0, 1_000_000.0             # large cells, so their latitudes differ a lot
    z = el.zonal(np.array([[1000.0], [3000.0], [np.nan]]), np.array([[1], [1], [1]]), top, cell, 1)
    w = [math.cos(math.atan(math.sinh((top - (k + 0.5) * cell) / el.EARTH_RADIUS_M))) ** 2 for k in (0, 1)]
    assert w[1] > w[0]                                # the southern cell covers more ground
    assert z["esum"][1] / z["wsum"][1] == pytest.approx((1000 * w[0] + 3000 * w[1]) / (w[0] + w[1]))
    assert (z["cells"][1], z["missing"][1], z["low"][1], z["high"][1]) == (2, 1, 1000, 3000)
