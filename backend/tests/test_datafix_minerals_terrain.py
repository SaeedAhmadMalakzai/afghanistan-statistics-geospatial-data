"""Data fixes of 30 November 2026 for the mineral records, the GeoNames landforms and the river network.

Pure tests: no database. The tests that read the archived source files skip when those files are not on this
machine.
"""
from __future__ import annotations

import json
import shutil
import struct
from pathlib import Path

import pandas as pd
import pytest
from shapely.geometry import Point

from naqsha.ingest import registry
from naqsha.ingest.connectors import minerals, terrain
from naqsha.ingest.sensitive import sensitive

RAW = Path(__file__).resolve().parents[2] / "data" / "raw" / "_versions"
MINERALS_V65 = RAW / "usgs.minerals" / "ca8259e1ae45fc6b6c824136"
GEONAMES_V88 = RAW / "geonames.af" / "80c3258b949eae889bc49478" / "0" / "landforms_af.json"
RIVERS_V94 = RAW / "hydroatlas.rivers" / "1dc342ea7ef581e628ccb065" / "0" / "rivers_af.json"
ZARKASHAN = (67.6862, 32.8993)


def _dataset(dataset_id: str) -> dict:
    return next(d for d in registry.DATASETS if d["dataset_id"] == dataset_id)


def _record(unid: int, name: str, dep_type: str, major: str, at: tuple[float, float]) -> dict:
    return dict(UNID=unid, NAME=name, PROVINCE="Ghazni", DEP_TYPE=dep_type, MAJOR_COM=major, MINOR_COM=None,
                DEP_SIZE="small", ORE_AGE="_", REFERENCE="[1]", geometry=Point(*at))


def _quoted(unid: int, name: str, dep_type: str, resource: str, at: tuple[float, float]) -> dict:
    return dict(UNID=unid, NAME=name, DEP_TYPE=dep_type, RESOURCE=resource, geometry=Point(*at))


def _rows(non_fuel: list[dict], known: list[dict], width: int | None = None) -> tuple[dict, dict]:
    energy = pd.DataFrame(columns=list(_record(0, "x", "x", "x", (0, 0))))
    rows, stats = minerals.mineral_rows("t", pd.DataFrame(non_fuel), energy, pd.DataFrame(known), resource_width=width)
    return {r[0]: json.loads(r[4]) for r in rows}, stats


# ---------------------------------------------------------------- usgs.minerals: which record a figure belongs to

def test_a_record_takes_its_own_figure_before_an_id0_row_of_the_same_name_that_comes_first():
    known = [_quoted(0, "Zarkashan", "placer gold", "116 kg Au", ZARKASHAN),
             _quoted(634, "Zarkashan", "skarn Cu", "22,775 t at 0.1-10.16 g/t", ZARKASHAN)]
    rows, stats = _rows([_record(634, "Zarkashan", "skarn Cu", "Au", ZARKASHAN)], known)

    assert rows["t:nf:634"]["quoted_resource"] == "22,775 t at 0.1-10.16 g/t"
    assert stats["resource_rows_unmatched"] == ["zarkashan (0)"]


def test_an_id0_row_is_never_given_to_a_record_of_another_deposit_type():
    known = [_quoted(0, "Zarkashan", "placer gold", "116 kg Au", ZARKASHAN)]
    rows, stats = _rows([_record(634, "Zarkashan", "skarn Cu", "Au", ZARKASHAN)], known)

    assert "quoted_resource" not in rows["t:nf:634"]
    assert stats["resource_rows_unmatched"] == ["zarkashan (0)"]


def test_an_id0_row_still_joins_a_record_of_the_same_name_place_and_type():
    known = [_quoted(0, "Test Gravel", "placer gold", "50 kg Au", (65.0, 33.0))]
    rows, stats = _rows([_record(9, "Test Gravel", "placer gold", "Au", (65.01, 33.01))], known)

    assert rows["t:nf:9"]["quoted_resource"] == "50 kg Au"
    assert stats["resource_rows_unmatched"] == []


def test_deposit_types_agree_when_one_is_the_cut_form_of_the_other_or_one_is_missing():
    assert minerals.types_agree("serpentine-hosted asbest", "serpentine-hosted asbestos")
    assert minerals.types_agree(None, "skarn Cu") and minerals.types_agree("placer gold", "")
    assert not minerals.types_agree("placer gold", "skarn Cu")


# ---------------------------------------------------------------- usgs.minerals: figures cut at 26 characters

def test_a_figure_that_fills_its_field_is_flagged_and_keeps_the_source_text_exactly():
    cut, short = "240 Mt @2.3 wt. percent co", "1,300 tonnes lazurite"
    known = [_quoted(168, "Aynak", "sediment-hosted Cu", cut, (69.3118, 34.2684)),
             _quoted(855, "Sary-Sang", "skarn lazurite", short, (70.8214, 36.1717))]
    rows, stats = _rows([_record(168, "Aynak", "sediment-hosted Cu", "Cu", (69.3118, 34.2684)),
                         _record(855, "Sary-Sang", "skarn lazurite", "lapis lazuli", (70.8214, 36.1717))], known, width=26)

    aynak, sary = rows["t:nf:168"], rows["t:nf:855"]
    assert aynak["quoted_resource"] == cut and aynak["quoted_resource_cut"] is True       # repair round 2: no mark added
    assert sary["quoted_resource"] == short and "quoted_resource_cut" not in sary
    assert stats["resource_marked_cut"] == ["t:nf:168"]


def test_a_text_one_character_short_of_the_field_may_be_cut_but_shorter_ones_are_whole():
    assert minerals.may_be_cut("x" * 26, 26) and minerals.may_be_cut("x" * 25 + "   ", 26)
    assert not minerals.may_be_cut("x" * 24, 26)
    assert not minerals.may_be_cut("x" * 26, None) and not minerals.may_be_cut(None, 26)


def test_no_figure_is_marked_when_the_field_width_is_unknown():
    known = [_quoted(168, "Aynak", "sediment-hosted Cu", "240 Mt @2.3 wt. percent co", (69.3118, 34.2684))]
    rows, _ = _rows([_record(168, "Aynak", "sediment-hosted Cu", "Cu", (69.3118, 34.2684))], known)
    assert rows["t:nf:168"]["quoted_resource"] == "240 Mt @2.3 wt. percent co"


def _dbf_header(fields: list[tuple[str, str, int]]) -> bytes:
    head_len = 32 + 32 * len(fields) + 1
    rec_len = 1 + sum(w for _, _, w in fields)
    out = struct.pack("<B3BIHH20x", 3, 107, 1, 1, 0, head_len, rec_len)
    for name, kind, width in fields:
        out += struct.pack("<11sc4xBB14x", name.encode(), kind.encode(), width, 0)
    return out + b"\r\x1a"


def test_the_width_of_a_text_field_is_read_from_the_dbf_header(tmp_path):
    path = tmp_path / "k.dbf"
    path.write_bytes(_dbf_header([("UNID", "N", 7), ("NAME", "C", 18), ("RESOURCE", "C", 26)]))
    assert minerals.field_width(path, "RESOURCE") == 26 and minerals.field_width(path, "resource") == 26
    assert minerals.field_width(path, "UNID") is None              # a number, not text
    assert minerals.field_width(path, "MISSING") is None
    (tmp_path / "short.dbf").write_bytes(b"\x03\x00")
    assert minerals.field_width(tmp_path / "short.dbf", "RESOURCE") is None


def test_the_new_attributes_do_not_change_what_the_sensitive_site_rule_decides():
    base = {"status": "deposit_large", "deposit_type": "sediment-hosted Cu", "quoted_resource": "240 Mt @2.3 wt. p"}
    marked = {**base, "quoted_resource_cut": True}
    assert minerals.left_out("Aynak", base, "mineral") is minerals.left_out("Aynak", marked, "mineral") is False
    assert minerals.left_out("Police Checkpoint Quarry", marked, "mineral") is True


@pytest.mark.skipif(not MINERALS_V65.is_dir(), reason="the archived usgs.minerals version is not on this machine")
def test_the_archived_2007_files_give_zarkashan_its_own_figure_and_mark_57_figures(tmp_path):
    for f in MINERALS_V65.glob("*/*"):
        shutil.copyfile(f, tmp_path / f.name)                      # the archive keeps each part in its own folder
    frames = [minerals._read(tmp_path / f"{n}.shp") for n in minerals.MINERAL_SETS[:3]]
    width = minerals.field_width(tmp_path / minerals.RESOURCE_FILE, minerals.RESOURCE_FIELD)
    rows, stats = minerals.mineral_rows("usgs.minerals", *frames, resource_width=width)
    attrs = {r[0]: json.loads(r[4]) for r in rows}
    quoted = {k: a["quoted_resource"] for k, a in attrs.items() if "quoted_resource" in a}

    assert width == 26 and len(rows) == 988 and len(quoted) == 81           # Jawkhar's '?' is not a figure
    assert "usgs.minerals:nf:167" in attrs and "quoted_resource" not in attrs["usgs.minerals:nf:167"]
    assert stats["resource_rows_no_figure"] == ["jawkhar (167)"]
    assert quoted["usgs.minerals:nf:634"] == "22,775 t at 0.1-10.16 g/t"
    assert attrs["usgs.minerals:nf:634"]["quoted_resource_cut"] is True
    assert "116 kg Au" not in set(quoted.values())
    assert quoted["usgs.minerals:nf:168"] == "240 Mt @2.3 wt. percent co"
    assert quoted["usgs.minerals:nf:855"] == "1,300 tonnes lazurite"
    assert len(stats["resource_marked_cut"]) == 57
    assert sum(1 for a in attrs.values() if a.get("quoted_resource_cut")) == 57
    assert stats["resource_rows_unmatched"] == ["anjir (0)", "bini-kama (0)", "haji-alam (0)", "khasar (0)",
                                                "nooraba (0)", "unnamed (0)", "zarkashan (0)"]
    # The placer layer is not in this version: the caveats say so.
    assert not any("placer" in f.name for f in MINERALS_V65.glob("*/*"))


def test_the_mineral_caveats_tell_readers_about_cut_figures_and_the_missing_placer_layer():
    ds = _dataset("usgs.minerals")
    assert "26 characters" in ds["caveats"] and "possibly cut" in ds["caveats"]
    assert "7 placer stretches" in ds["caveats"] and "not shown" in ds["caveats"]
    assert "same deposit type" in ds["methodology"]
    assert "—" not in ds["caveats"] + ds["methodology"]


# ---------------------------------------------------------------- repair round 1 (30 November 2026)

def test_the_caveat_says_a_marked_figure_may_stop_one_place_short_of_the_26_characters():
    caveats = _dataset("usgs.minerals")["caveats"]
    assert "filled all 26 characters" not in caveats
    assert "reaches the end of the 26 characters, or stops one place short of it" in caveats
    assert "may be missing" in caveats and "with nothing added" in caveats
    assert "fills its whole field" not in (minerals.__doc__ or "")


def test_the_caveat_describes_the_placer_layer_as_the_source_rates_it():
    caveats = _dataset("usgs.minerals")["caveats"]
    assert "7 placer deposits" not in caveats and "four placers" not in caveats
    assert "(5 gold, 2 tin)" in caveats and "4 of them as deposits and 3 as occurrences" in caveats
    assert "Anjir, Nooraba and Khasar are one stretch" in caveats


def test_the_caveat_names_all_seven_figures_that_have_no_id_and_are_not_shown():
    caveats = _dataset("usgs.minerals")["caveats"]
    assert "Seven figures in the table have no id" in caveats
    for name in ("Zarkashan placer", "Anjir", "Nooraba", "Khasar", "Bini-Kama", "Haji-alam", "unnamed chromite"):
        assert name in caveats
    assert "Six of the seven also have no position" in caveats


def test_a_resource_cell_with_no_letter_or_digit_is_not_a_figure():
    assert minerals.figure_text("?") is None and minerals.figure_text(" ? ") is None
    assert minerals.figure_text("_") is None and minerals.figure_text(None) is None
    assert minerals.figure_text("116 kg Au") == "116 kg Au"
    assert minerals.figure_text("1.3 billion t coarsely chr") == "1.3 billion t coarsely chr"


def test_jawkhar_shows_no_figure_and_its_question_mark_row_is_listed_apart():
    known = [_quoted(167, "Jawkhar", "sediment-hosted Cu", "?", (69.3126, 34.3179))]
    rows, stats = _rows([_record(167, "Jawkhar", "sediment-hosted Cu", "Cu", (69.3126, 34.3179))], known, width=26)

    assert "quoted_resource" not in rows["t:nf:167"] and "quoted_resource_cut" not in rows["t:nf:167"]
    assert stats["resource_rows_no_figure"] == ["jawkhar (167)"]
    assert stats["resource_rows_unmatched"] == [] and stats["resource_marked_cut"] == []


@pytest.mark.skipif(not MINERALS_V65.is_dir(), reason="the archived usgs.minerals version is not on this machine")
def test_in_the_archive_marked_figures_have_26_or_25_characters_and_every_unshown_row_has_id_0(tmp_path):
    for f in MINERALS_V65.glob("*/*"):
        shutil.copyfile(f, tmp_path / f.name)
    frames = [minerals._read(tmp_path / f"{n}.shp") for n in minerals.MINERAL_SETS[:3]]
    rows, stats = minerals.mineral_rows("usgs.minerals", *frames, resource_width=26)
    marked = [json.loads(r[4])["quoted_resource"] for r in rows if json.loads(r[4]).get("quoted_resource_cut")]
    lengths = sorted(len(q) for q in marked)

    assert lengths.count(26) == 45 and lengths.count(25) == 12 and len(lengths) == 57
    assert "7,200,000 tonnes iron ore" in marked          # 25 characters, may be whole
    assert all(entry.endswith("(0)") for entry in stats["resource_rows_unmatched"])
    assert len(stats["resource_rows_unmatched"]) == 7


# ---------------------------------------------------------------- repair round 2: the quoted text is the source's text

def test_a_possibly_cut_figure_is_stored_without_any_added_mark():
    known = [_quoted(931, "Bamyan", "unk stone", "1,040,000 tonnes dolomite", (67.8, 34.8))]
    rows, stats = _rows([_record(931, "Bamyan", "unk stone", "Fluxstone", (67.8, 34.8))], known, width=26)

    bamyan = rows["t:nf:931"]
    assert bamyan["quoted_resource"] == "1,040,000 tonnes dolomite" and bamyan["quoted_resource_cut"] is True
    assert "…" not in bamyan["quoted_resource"] and not bamyan["quoted_resource"].endswith("...")
    assert stats["resource_marked_cut"] == ["t:nf:931"]
    assert not hasattr(minerals, "CUT_MARK")                    # the loader no longer writes a mark of its own


def test_the_mineral_caveat_no_longer_says_a_mark_is_added_to_the_figure():
    caveats = _dataset("usgs.minerals")["caveats"]
    assert "…" not in caveats and "added here" not in caveats
    assert "kept exactly as the file gives it" in caveats and "marked in the data as possibly cut" in caveats
    assert "—" not in caveats


def _dbf_text_cells(path: Path, field: str) -> list[str]:
    """Every value of one text field of a .dbf file, as the bytes stand, right padding removed."""
    data = path.read_bytes()
    n_rec, head_len, rec_len = struct.unpack("<IHH", data[4:12])
    offset, start, width = 1, None, None
    for pos in range(32, head_len - 1, 32):
        if data[pos] == 0x0D:
            break
        name = data[pos:pos + 11].split(b"\0")[0].decode("ascii")
        size = data[pos + 16]
        if name.upper() == field.upper():
            start, width = offset, size
        offset += size
    assert start is not None
    cells = (data[head_len + i * rec_len + start: head_len + i * rec_len + start + width] for i in range(n_rec))
    return [c.decode("latin-1").rstrip() for c in cells]


@pytest.mark.skipif(not MINERALS_V65.is_dir(), reason="the archived usgs.minerals version is not on this machine")
def test_in_the_archive_every_stored_figure_is_a_cell_of_the_2007_table_as_it_stands(tmp_path):
    for f in MINERALS_V65.glob("*/*"):
        shutil.copyfile(f, tmp_path / f.name)
    frames = [minerals._read(tmp_path / f"{n}.shp") for n in minerals.MINERAL_SETS[:3]]
    rows, stats = minerals.mineral_rows("usgs.minerals", *frames, resource_width=26)
    attrs = {r[0]: json.loads(r[4]) for r in rows}
    quoted = {k: a["quoted_resource"] for k, a in attrs.items() if "quoted_resource" in a}
    cells = {" ".join(c.split()) for c in _dbf_text_cells(tmp_path / minerals.RESOURCE_FILE, minerals.RESOURCE_FIELD)}

    assert len(quoted) == 81 and set(quoted.values()) <= cells
    assert not any(q.endswith("…") for q in quoted.values())
    assert sum(1 for a in attrs.values() if a.get("quoted_resource_cut")) == 57 == len(stats["resource_marked_cut"])
    assert quoted["usgs.minerals:nf:931"] == "1,040,000 tonnes dolomite"
    assert quoted["usgs.minerals:nf:1035"] == "7,200,000 tonnes iron ore"


# ---------------------------------------------------------------- geonames.af: an elevation no ground has

def test_an_elevation_below_any_ground_in_afghanistan_is_kept_apart_with_a_note():
    shin_ghar = terrain.elevation_attrs(3)
    assert "elevation_m" not in shin_ghar and shin_ghar["elevation_doubtful_m"] == 3
    assert "3 m" in shin_ghar["elevation_doubtful_note"] and "low" in shin_ghar["elevation_doubtful_note"]
    assert "high" in terrain.elevation_attrs(9000)["elevation_doubtful_note"]
    assert terrain.elevation_attrs(1495) == {"elevation_m": 1495}
    assert terrain.elevation_attrs(150) == {"elevation_m": 150} and terrain.elevation_attrs(7600) == {"elevation_m": 7600}
    assert terrain.elevation_attrs(None) == {}


def test_the_doubtful_elevation_note_is_not_read_as_a_site_name():
    attrs = {"feature_code": "T.MTS", "geonames_id": 1125140, **terrain.elevation_attrs(3), "dem_m": 1495}
    assert sensitive({**attrs, "name": "Shin Ghar"}, "landform") is None


@pytest.mark.skipif(not GEONAMES_V88.is_file(), reason="the archived geonames.af version is not on this machine")
def test_in_the_archived_gazetteer_only_shin_ghar_has_an_elevation_no_ground_has():
    records = json.loads(GEONAMES_V88.read_text(encoding="utf-8"))["records"]
    doubtful = [(r["id"], r["elevation"]) for r in records if "elevation_doubtful_m" in terrain.elevation_attrs(r["elevation"])]
    assert doubtful == [(1125140, 3)]


def test_the_gazetteer_caveats_say_such_an_elevation_is_not_shown():
    caveats = _dataset("geonames.af")["caveats"]
    assert "150 m" in caveats and "7,600 m" in caveats and "Shin Ghar" in caveats and "3 m" in caveats


def test_the_doubtful_elevation_note_writes_thousands_with_a_comma():
    assert "9,000 m" in terrain.elevation_attrs(9000)["elevation_doubtful_note"]
    assert "gives 3 m." in terrain.elevation_attrs(3)["elevation_doubtful_note"]       # Shin Ghar's note is unchanged


def test_every_record_the_code_knows_as_doubtful_is_named_in_the_caveats():
    caveats = _dataset("geonames.af")["caveats"]
    assert all(name in caveats for name in terrain.DOUBTFUL_NAMED.values())


def test_a_change_in_the_records_with_a_doubtful_elevation_is_described():
    assert terrain.doubtful_change([1125140]) is None
    assert terrain.doubtful_change([1125140, 77]) == {"new": [77], "gone": []}
    assert terrain.doubtful_change([]) == {"new": [], "gone": [1125140]}


class _FakeCtx:
    """Just what load_geonames reads and writes when _store_points is replaced: no database."""
    dataset_id = "geonames.af"

    def __init__(self, path: Path):
        self.path, self.stats, self.findings = path, {}, []

    def file(self, name: str) -> Path:
        return self.path

    def finding(self, kind: str, severity: str, title: str, **payload) -> None:
        self.findings.append(dict(kind=kind, severity=severity, title=title, payload=payload))


def _load_geonames(monkeypatch, path: Path) -> tuple[_FakeCtx, dict]:
    stored: dict = {}
    monkeypatch.setattr(terrain, "_store_points",
                        lambda ctx, layer, rows, hidden, **kw: stored.update({layer: rows}))
    ctx = _FakeCtx(path)
    terrain.load_geonames(ctx)
    return ctx, stored


def _gazetteer(tmp_path: Path, elevations: dict[int, int]) -> Path:
    records = [dict(id=gid, code="T.MTS", name=f"Range {gid}", ascii=None, local=None, lat=31.0, lon=66.0,
                    elevation=elev, dem=1495, modified="2026-11-01") for gid, elev in elevations.items()]
    path = tmp_path / "landforms_af.json"
    path.write_text(json.dumps({"as_of": "2026-11-01", "records": records, "unreadable_lines": 0}), encoding="utf-8")
    return path


def test_a_load_counts_the_doubtful_elevations_and_reports_one_the_caveats_do_not_name(tmp_path, monkeypatch):
    ctx, stored = _load_geonames(monkeypatch, _gazetteer(tmp_path, {1125140: 3, 900001: 9000, 900002: 2400}))

    assert ctx.stats["elevation_doubtful"] == [900001, 1125140]
    found = [f for f in ctx.findings if f["payload"].get("check") == "elevation_doubtful_changed"]
    assert len(found) == 1 and found[0]["kind"] == "anomaly" and found[0]["severity"] == "warning"
    assert found[0]["payload"]["new"] == [900001] and found[0]["payload"]["gone"] == []
    assert len(stored["landform"]) == 3                                   # the record is still stored


def test_a_load_with_only_the_named_record_reports_nothing(tmp_path, monkeypatch):
    ctx, _ = _load_geonames(monkeypatch, _gazetteer(tmp_path, {1125140: 3, 900002: 2400}))
    assert ctx.stats["elevation_doubtful"] == [1125140] and ctx.findings == []


@pytest.mark.skipif(not GEONAMES_V88.is_file(), reason="the archived geonames.af version is not on this machine")
def test_the_archived_gazetteer_loads_without_a_doubtful_elevation_finding(monkeypatch):
    ctx, stored = _load_geonames(monkeypatch, GEONAMES_V88)
    assert ctx.stats["elevation_doubtful"] == [1125140]
    assert not [f for f in ctx.findings if f["payload"].get("check") == "elevation_doubtful_changed"]
    assert len(stored["landform"]) == 17931 and len(stored["waterbody"]) == 77


# ---------------------------------------------------------------- hydroatlas.rivers: which streams are in the network

def test_the_river_caveat_states_both_parts_of_the_source_rule():
    caveats = _dataset("hydroatlas.rivers")["caveats"]
    assert "Reaches with less than 10 km2 upstream are not in the network" not in caveats
    assert "10 km2" in caveats and "0.1 m3/s" in caveats


@pytest.mark.skipif(not RIVERS_V94.is_file(), reason="the archived hydroatlas.rivers version is not on this machine")
def test_every_archived_reach_has_10_km2_upstream_or_an_average_flow_of_0_1_m3s():
    reaches = json.loads(RIVERS_V94.read_text(encoding="utf-8"))["reaches"]
    small = [r for r in reaches if r["UPLAND_SKM"] < 10]
    assert len(small) == 257 and all(r["DIS_AV_CMS"] >= 0.1 for r in small)
