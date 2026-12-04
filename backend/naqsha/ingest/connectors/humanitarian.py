"""Humanitarian datasets: OCHA 3W and disaster incidents, IOM DTM, WFP prices, FEWS NET IPC."""
from __future__ import annotations

import csv
import difflib
import json
import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from ...stats.indicators import INDICATORS
from ..framework import (Ctx, Fetched, Matcher, connector, download, ensure_indicators, fold, raw_path, squash,
                         year_period)
from .hdx import hdx_fetch


def _indicators(ctx: Ctx, *domains: str) -> None:
    ensure_indicators(ctx.conn, [i for i in INDICATORS if i["domain"] in domains])


def _known_entities(ctx: Ctx) -> dict[str, str]:
    return {r["entity_id"]: r["parent_id"] for r in ctx.conn.execute("SELECT entity_id, parent_id FROM geo.entity")}


def _csv_rows(path, skip_hxl: bool = True) -> list[dict]:
    with path.open(encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    if skip_hxl and rows and str(next(iter(rows[0].values()), "")).startswith("#"):
        rows = rows[1:]
    return rows


def _month_period(d: date) -> tuple[str, date, date]:
    nxt = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return f"{d.year}-{d.month:02d}", date(d.year, d.month, 1), date.fromordinal(nxt.toordinal() - 1)


# ------------------------------------------------------------ values a load now files under another name
#
# When a loader moves figures to another indicator or breakdown (IOM's Climate and Mobility rounds to
# disp.idps_cma, OCHA's misspelt WASH sector to its clean name), the values stored under the old name stay
# current: the framework's missing-value check looks only at (indicator, breakdown, period) slices that the new
# load still has. These helpers put such values to the reviewer as a missing-value question. Approving it on
# the published version withdraws them (admin review); nothing is withdrawn here.

ObsKey = tuple[str, str, str, str]     # (indicator_id, entity_id, disagg, period_label)


def replaced_values(current: Iterable[dict], loaded: Iterable[ObsKey]) -> list[dict]:
    """Current values whose period the load has, but whose (indicator, breakdown) pair the load no longer gives at
    all. A whole period that is gone is a rolling window and is left alone, as in the framework."""
    loaded = list(loaded)
    periods = {k[3] for k in loaded}
    pairs = {(k[0], k[2]) for k in loaded}
    return [r for r in current if r["period_label"] in periods and (r["indicator_id"], r["disagg"]) not in pairs]


def _ask_about_replaced(ctx: Ctx, why: str, what: str, successor: Callable[[dict], ObsKey | None]) -> None:
    """Put the values replaced_values finds to the reviewer, once. successor(row) gives the key the same figure
    is loaded under now (or None), so the reviewer sees old and new side by side.

    Only on a load of the published version again (cli reload). A held version that is being approved would be
    held again by any new missing-value finding, and its approval withdraws only what the framework found."""
    if ctx.version_id is None or ctx.version_id != ctx.dataset.get("current_version_id"):
        return
    current = ctx.conn.execute(
        "SELECT obs_id, indicator_id, entity_id, disagg, period_label, value::float8 AS value FROM stat.observation "
        "WHERE dataset_id=%s AND is_current ORDER BY indicator_id, disagg, period_label, entity_id",
        (ctx.dataset_id,)).fetchall()
    loaded = {(o["indicator_id"], o["entity_id"], o["disagg"], o["period_label"]): o for o in ctx._obs}
    rows = replaced_values(current, loaded)
    ctx.stats["obs_replaced"] = len(rows)
    if not rows:
        return
    # Asked already: the same rule as the framework's _check_missing.
    known = {i for r in ctx.conn.execute(
        "SELECT r.payload FROM meta.review_item r LEFT JOIN meta.dataset_version v USING (version_id) "
        "WHERE r.dataset_id=%s AND r.kind='missing_value' AND r.decided_by IS DISTINCT FROM 'pipeline' AND ("
        "r.status='acknowledged' OR (r.status='open' AND v.status IN ('published','superseded')) "
        "OR r.version_id=%s)", (ctx.dataset_id, ctx.version_id)).fetchall()
        for i in (r["payload"] or {}).get("obs_ids", [])}
    unasked = [r for r in rows if r["obs_id"] not in known]
    if not unasked:
        return

    def show(r: dict) -> dict:
        k = successor(r)
        now = loaded.get(k) if k else None
        return dict(indicator_id=r["indicator_id"], entity_id=r["entity_id"], disagg=r["disagg"],
                    period=r["period_label"], value=r["value"], now_indicator_id=k[0] if k else None,
                    now_disagg=k[2] if k else None, now_value=float(now["value"]) if now else None)

    shown = [show(r) for r in unasked]
    differ = [s for s in shown if s["now_value"] is None or s["now_value"] != s["value"]]
    pairs: dict[tuple, int] = defaultdict(int)
    for r in unasked:
        pairs[(r["indicator_id"], r["disagg"])] += 1
    n = len(unasked)
    ctx.finding("missing_value", "warning",
                f"{n} value{'s' if n != 1 else ''} of {ctx.dataset_id} published before {'are' if n != 1 else 'is'} "
                f"{what}",
                count=n, obs_ids=[r["obs_id"] for r in unasked], why=why, reason=what,
                breakdowns=[dict(indicator_id=i, disagg=d, values=c) for (i, d), c in sorted(pairs.items())],
                differ_count=len(differ), differ=differ[:50], sample=shown[:25])


# ------------------------------------------------------------ district codes from before COD-AB v04
#
# IOM DTM and the OCHA 3W and disaster files code districts on the list used before COD-AB v04 (400 districts,
# plus two codes of their own). The site's districts are COD-AB v04. This crosswalk is the one the COD-PS
# gazetteer of August 2026 records (sheet afg_admin2: adm2_pcode_old and adm2_name_old give, for each v04
# district, the district it comes from; the COD-AB v04 sheet afg_admin2_gzt holds the same columns):
# - 398 old codes still name their district in v04. 44 of those districts were split; the code stayed with one
#   part, which carries the old district's figures (the figure covers every part, and its note says so).
# - v04 swapped two codes: old AF2506 Chinarto is v04 AF2507, and old AF2507 Gizab is v04 AF2506.
# - Two codes the sources use are on neither list (_OTHER_OLD_CODES).
# A code is moved only when the source's own name for it is the old district's name. Nothing is ever split
# between districts or added to another district's figure.

_PRE_V04_LIST = """
AF0101 Kabul; AF0102 Paghman; AF0103 Chahar Asyab; AF0104 Bagrami; AF0105 Deh Sabz; AF0106 Shakar Dara;
AF0107 Musahi; AF0108 Mir Bacha Kot; AF0109 Khak-e-Jabbar; AF0110 Kalakan; AF0111 Guldara; AF0112 Farza;
AF0113 Estalef; AF0114 Qara Bagh; AF0115 Surobi; AF0201 Mahmood-e-Raqi; AF0202 Hisa-e-Duwum-e-Kohistan;
AF0203 Koh Band; AF0204 Hisa-e-Awal-e-Kohistan; AF0205 Nijrab; AF0206 Tagab; AF0207 Alasay; AF0301 Charikar;
AF0302 Bagram; AF0303 Shinwari; AF0304 Sayed Khel; AF0305 Jabal Saraj; AF0306 Salang; AF0307 Ghorband;
AF0308 Koh-e-Safi; AF0309 Surkh-e-Parsa; AF0310 Shekh Ali; AF0401 Maydan Shahr; AF0402 Nerkh; AF0403 Jalrez;
AF0404 Chak-e-Wardak; AF0405 Saydabad; AF0406 Daymirdad; AF0407 Hesa-e-Awal-e-Behsud; AF0408 Jaghatu;
AF0409 Markaz-e-Behsud; AF0501 Pul-e-Alam; AF0502 Baraki Barak; AF0503 Charkh; AF0504 Khoshi;
AF0505 Mohammad Agha; AF0506 Kharwar; AF0507 Azra; AF0601 Jalalabad; AF0602 Behsud; AF0603 Surkh Rod;
AF0604 Chaparhar; AF0605 Kama; AF0606 Kuz Kunar; AF0607 Rodat; AF0608 Khogyani; AF0609 Bati Kot; AF0610 Deh Bala;
AF0611 Pachir Wa Agam; AF0612 Dara-e-Nur; AF0613 Kot; AF0614 Goshta; AF0615 Achin; AF0616 Shinwar;
AF0617 Muhmand Dara; AF0618 Lalpur; AF0619 Sherzad; AF0620 Nazyan; AF0621 Hesarak; AF0622 Dur Baba;
AF0701 Mehtarlam; AF0702 Qarghayi; AF0703 Alishang; AF0704 Alingar; AF0705 Dawlatshah; AF0801 Bazarak;
AF0802 Rukha; AF0803 Dara; AF0804 Khenj; AF0805 Anawa; AF0806 Shutul; AF0807 Paryan; AF0901 Pul-e-Khumri;
AF0902 Dahana-e-Ghori; AF0903 Doshi; AF0904 Nahrin; AF0905 Baghlan-e-Jadid; AF0906 Khinjan; AF0907 Andarab;
AF0908 Deh Salah; AF0909 Khwaja Hejran; AF0910 Burka; AF0911 Tala Wa Barfak; AF0912 Pul-e-Hisar;
AF0913 Khost Wa Fereng; AF0914 Guzargah-e-Nur; AF0915 Fereng Wa Gharu; AF1001 Bamyan; AF1002 Shibar;
AF1003 Sayghan; AF1004 Kahmard; AF1005 Yakawlang; AF1006 Panjab; AF1007 Waras; AF1101 Ghazni;
AF1102 Wal-e-Muhammad-e-Shahid; AF1103 Khwaja Umari; AF1104 Waghaz; AF1105 Deh Yak; AF1106 Jaghatu; AF1107 Andar;
AF1108 Zanakhan; AF1109 Rashidan; AF1110 Nawur; AF1111 Qara Bagh; AF1112 Giro; AF1113 Ab Band; AF1114 Jaghuri;
AF1115 Muqur; AF1116 Malistan; AF1117 Gelan; AF1118 Ajristan; AF1119 Nawa; AF1201 Sharan; AF1202 Mata Khan;
AF1203 Yosuf Khel; AF1204 Yahya Khel; AF1205 Sar Rawzah; AF1206 Omna; AF1207 Zarghun Shahr; AF1208 Gomal;
AF1209 Jani Khel; AF1210 Surobi; AF1211 Urgun; AF1212 Ziruk; AF1213 Nika; AF1214 Barmal; AF1215 Giyan;
AF1216 Dila; AF1217 Wazakhah; AF1218 Wormamay; AF1219 Turwo; AF1301 Gardez; AF1302 Ahmadaba; AF1303 Zurmat;
AF1304 Shawak; AF1305 Zadran; AF1306 Sayed Karam; AF1307 Jaji; AF1308 Lija Ahmad Khel; AF1309 Jani Khel;
AF1310 Chamkani; AF1311 Dand Wa Patan; AF1401 Matun; AF1402 Mandozayi; AF1403 Gurbuz; AF1404 Tani;
AF1405 Musa Khel; AF1406 Nadir Shah Kot; AF1407 Sabari; AF1408 Terezayi; AF1409 Bak; AF1410 Qalandar;
AF1411 Spera; AF1412 Shamal; AF1413 Jaji Maydan; AF1501 Asad Abad; AF1502 Marawara; AF1503 Watapur;
AF1504 Narang; AF1505 Sar Kani; AF1506 Shigal; AF1507 Dara-e-Pech; AF1508 Bar Kunar; AF1509 Chawkay;
AF1510 Khas Kunar; AF1511 Ghazi Abad; AF1512 Dangam; AF1513 Chapa Dara; AF1514 Nurgal; AF1515 Nari; AF1601 Parun;
AF1602 Waygal; AF1603 Wama; AF1604 Nurgaram; AF1605 Duab; AF1606 Kamdesh; AF1607 Mandol; AF1608 Barg-e-Matal;
AF1701 Fayzabad; AF1702 Argo; AF1703 Arghanj Khwah; AF1704 Yaftal-e-Sufla; AF1705 Khash; AF1706 Baharak;
AF1707 Darayem; AF1708 Kohistan; AF1709 Yawan; AF1710 Jorm; AF1711 Teshkan; AF1712 Shuhada;
AF1713 Shahr-e-Buzorg; AF1714 Raghestan; AF1715 Keshem; AF1716 Warduj; AF1717 Tagab; AF1718 Yamgan;
AF1719 Shighnan; AF1720 Khwahan; AF1721 Kofab; AF1722 Darwaz-e-Payin; AF1723 Eshkashem; AF1724 Shaki;
AF1725 Zebak; AF1726 Koran Wa Monjan; AF1727 Darwaz-e-Balla; AF1728 Wakhan; AF1801 Taloqan; AF1802 Hazar Sumuch;
AF1803 Baharak; AF1804 Bangi; AF1805 Chal; AF1806 Namak Ab; AF1807 Kalafgan; AF1808 Farkhar; AF1809 Khwaja Ghar;
AF1810 Rostaq; AF1811 Eshkmesh; AF1812 Dasht-e-Qala; AF1813 Warsaj; AF1814 Khwaja Bahawuddin; AF1815 Darqad;
AF1816 Chahab; AF1817 Yangi Qala; AF1901 Kunduz; AF1902 Chahar Darah; AF1903 Ali Abad; AF1904 Khan Abad;
AF1905 Imam Sahib; AF1906 Dasht-e-Archi; AF1907 Qala-e-Zal; AF2001 Aybak; AF2002 Hazrat-e-Sultan;
AF2003 Khuram Wa Sarbagh; AF2004 Feroz Nakhchir; AF2005 Ruy-e-Duab; AF2006 Dara-e-Suf-e-Payin;
AF2007 Dara-e-Suf-e-Bala; AF2008 Khulm; AF2101 Mazar-e-Sharif; AF2102 Nahr-e-Shahi; AF2103 Dehdadi;
AF2104 Charkent; AF2105 Marmul; AF2106 Balkh; AF2107 Sholgareh; AF2108 Chemtal; AF2109 Dawlat Abad;
AF2111 Char Bolak; AF2112 Shortepa; AF2113 Kaldar; AF2114 Keshendeh; AF2115 Zari; AF2201 Sar-e-Pul; AF2202 Sayad;
AF2203 Kohestanat; AF2204 Sozmaqala; AF2205 Sancharak; AF2206 Gosfandi; AF2207 Balkhab; AF2301 Feroz Koh;
AF2302 DoLayna; AF2303 Dawlatyar; AF2304 Charsadra; AF2305 Pasaband; AF2306 Shahrak; AF2307 Lal Wa Sarjangal;
AF2308 Taywarah; AF2309 Tolak; AF2310 Saghar; AF2401 Nili; AF2402 Shahrestan; AF2403 Ashtarlay; AF2404 Khadir;
AF2405 Kiti; AF2406 Miramor; AF2407 Sang-e-Takht; AF2408 Kajran; AF2409 Patoo; AF2501 Tirinkot; AF2502 Dehrawud;
AF2503 Chora; AF2504 Shahid-e-Hassas; AF2505 Khas Uruzgan; AF2506 Chinarto; AF2507 Gizab; AF2601 Qalat;
AF2602 Tarnak Wa Jaldak; AF2603 Shinkay; AF2604 Mizan; AF2605 Arghandab; AF2606 Shah Joi; AF2607 Daychopan;
AF2608 Atghar; AF2609 Nawbahar; AF2610 Shamul Zayi; AF2611 Kakar; AF2701 Kandahar; AF2702 Arghandab;
AF2703 Daman; AF2704 Panjwayi; AF2705 Zheray; AF2706 Shah Wali Kot; AF2707 Khakrez; AF2708 Arghestan;
AF2709 Ghorak; AF2710 Maywand; AF2711 Spin Boldak; AF2712 Nesh; AF2713 Miyanshin; AF2714 Shorabak; AF2715 Maruf;
AF2716 Reg; AF2801 Shiberghan; AF2802 Khwaja Dukoh; AF2803 Khanaqa; AF2804 Mingajik; AF2805 Qush Tepa;
AF2806 Khamyab; AF2807 Aqcha; AF2808 Fayzabad; AF2809 Mardyan; AF2810 Qarqin; AF2811 Darzab; AF2901 Maymana;
AF2902 Pashtun Kot; AF2903 Khwaja Sabz Posh; AF2904 Almar; AF2905 Bilcheragh; AF2906 Shirin Tagab; AF2907 Qaysar;
AF2908 Garzewan; AF2909 Dawlat Abad; AF2910 Kohistan; AF2911 Qaram Qul; AF2912 Qurghan; AF2913 Andkhoy;
AF2914 Khan-e-Char Bagh; AF3001 Lashkargah; AF3002 Nad-e-Ali; AF3003 Nawa-e-Barakzaiy; AF3004 Nahr-e-Saraj;
AF3005 Washer; AF3006 Garmser; AF3007 Nawzad; AF3008 Sangin; AF3009 Musa Qala; AF3010 Kajaki;
AF3011 Reg-i-Khan Nishin; AF3012 Baghran; AF3013 Deh-e-Shu; AF3101 Qala-e-Naw; AF3102 Ab Kamari; AF3103 Muqur;
AF3104 Qadis; AF3105 Bala Murghab; AF3106 Jawand; AF3107 Ghormach; AF3201 Hirat; AF3202 Injil; AF3203 Guzara;
AF3204 Karukh; AF3205 Zindajan; AF3206 Pashtun Zarghun; AF3207 Kushk; AF3208 Gulran; AF3209 Adraskan;
AF3210 Kushk-e-Kuhna; AF3211 Ghoryan; AF3212 Obe; AF3213 Kohsan; AF3214 Shindand; AF3215 Farsi;
AF3216 Chisht-e-Sharif; AF3301 Farah; AF3302 Pushtrod; AF3303 Khak-e-Safed; AF3304 Qala-e-Kah; AF3305 Shibkoh;
AF3306 Bala Buluk; AF3307 Anar Dara; AF3308 Bakwa; AF3309 Lash-e-Juwayn; AF3310 Gulistan; AF3311 Pur Chaman;
AF3401 Zaranj; AF3402 Kang; AF3403 Chakhansur; AF3404 Char Burjak; AF3405 Khashrod"""


def _code_names(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in text.split(";"):
        item = " ".join(item.split())
        if item:
            code, name = item.split(" ", 1)
            out[code] = name
    return out


# The 400 pre-v04 district codes and their names on that list (gazetteer adm2_pcode_old, adm2_name_old).
PRE_V04_DISTRICTS = _code_names(_PRE_V04_LIST)

# COD-AB v04 districts whose old code is not their own (gazetteer adm2_pcode_old): the 57 parts carved out of a
# split district, and Gizab and Chinarto, whose codes v04 swapped.
_V04_FROM_OLD = {
    "AF0623": "AF0615", "AF0706": "AF0705", "AF0707": "AF0701", "AF0808": "AF0803", "AF0916": "AF0901",
    "AF1008": "AF1005", "AF1220": "AF1208", "AF1221": "AF1216", "AF1222": "AF1208", "AF1223": "AF1209",
    "AF1224": "AF1209", "AF1225": "AF1208", "AF1312": "AF1308", "AF1313": "AF1306", "AF1314": "AF1305",
    "AF1315": "AF1303", "AF1516": "AF1506", "AF1609": "AF1601", "AF1610": "AF1602", "AF1729": "AF1728",
    "AF1908": "AF1905", "AF1909": "AF1901", "AF1910": "AF1904", "AF2116": "AF2109", "AF2117": "AF2108",
    "AF2208": "AF2203", "AF2209": "AF2203", "AF2210": "AF2201", "AF2211": "AF2201", "AF2311": "AF2301",
    "AF2312": "AF2301", "AF2313": "AF2301", "AF2506": "AF2507", "AF2507": "AF2506", "AF2612": "AF2603",
    "AF2717": "AF2706", "AF2718": "AF2710", "AF2719": "AF2701", "AF2720": "AF2711", "AF2915": "AF2902",
    "AF2916": "AF2904", "AF2917": "AF2907", "AF2918": "AF2910", "AF2919": "AF2902", "AF3014": "AF3004",
    "AF3015": "AF3004", "AF3016": "AF3012", "AF3017": "AF3013", "AF3018": "AF3002", "AF3019": "AF3012",
    "AF3108": "AF3105", "AF3109": "AF3102", "AF3110": "AF3106", "AF3217": "AF3214", "AF3218": "AF3214",
    "AF3219": "AF3214", "AF3220": "AF3214", "AF3312": "AF3306", "AF3406": "AF3405"}

# Codes the sources use that the gazetteer does not list: (the source's name for it, the v04 district or None).
# AF2110 is Khulm's code from when Khulm was counted under Balkh (IOM rounds 2019-06 to 2025-05, the OCHA 2025
# disaster file). The gazetteer has one Khulm, v04 AF2008 in Samangan (old code AF2008 too), and IOM's own
# January 2026 round gives the same district as AF2008. AF2116 is OCHA's own unit Sharak-e-Hayratan: no v04
# district has it as its old district (v04 AF2116 is Chahi, carved out of Dawlat Abad), so its figures count in
# its province and the country only.
_OTHER_OLD_CODES: dict[str, tuple[str, str | None]] = {
    "AF2110": ("Khulm", "AF2008"), "AF2116": ("Sharak-e-Hayratan", None)}

NAME_FIT = 0.8   # a spelling variant ('Zanakhan', 'ZanAKAHn') fits; another district's name ('Darwaz') does not


def pre_v04_carrier(old: str) -> str | None:
    """The COD-AB v04 district that carries a pre-v04 district's figures: the one that kept the code, or, for a
    code v04 gave to another district, the single v04 district whose old code it is."""
    if old not in PRE_V04_DISTRICTS:
        return None
    if old not in _V04_FROM_OLD:
        return old
    moved = [v for v, o in _V04_FROM_OLD.items() if o == old]
    return moved[0] if len(moved) == 1 else None


def pre_v04_parts(old: str) -> tuple[str, ...]:
    """Every COD-AB v04 district that was part of a pre-v04 district, the carrier first."""
    carrier = pre_v04_carrier(old)
    if not carrier:
        return ()
    return (carrier, *sorted(v for v, o in _V04_FROM_OLD.items() if o == old and v != carrier))


def _fits(name: str, candidates: Iterable[str | None]) -> bool:
    """Whether a source's district name is one of the candidate names, allowing for spelling. A name written
    'A / B' fits when either part does."""
    keys = {squash(p) for p in (name or "", *re.split(r"\s*/\s*", name or ""))} - {""}
    cands = {squash(c) for c in candidates if c} - {""}
    return any(k == c or difflib.SequenceMatcher(None, k, c).ratio() >= NAME_FIT for k in keys for c in cands)


# units: entity_id -> (parent_id, name_en, level), from geo.entity (COD-AB v04).
Units = dict[str, tuple[str | None, str, int]]


def _v04_units(ctx: Ctx) -> Units:
    return {r["entity_id"]: (r["parent_id"], r["name_en"], r["level"])
            for r in ctx.conn.execute("SELECT entity_id, parent_id, name_en, level FROM geo.entity")}


def coded_on_v04(pairs: Iterable[tuple[str, str]], units: Units) -> bool:
    """True when a file (or one IOM round) uses a district code that exists only in COD-AB v04, under that
    district's v04 name. The source has then moved to v04 codes, and a code that v04 split names only its part."""
    for code, name in pairs:
        u = units.get(code)
        if u and u[2] == 2 and code not in PRE_V04_DISTRICTS and _fits(name, [u[1]]):
            return True
    return False


@dataclass(frozen=True)
class Place:
    """Where one source row's figure goes. With no district, it counts in its province (if known) and the
    country only. kind: same, split, renumbered, v04, name_conflict (kept on the code the source gives),
    no_district (the unit has no v04 district), unknown (code not on any list, or its name does not fit), no_code,
    clash (two source units fall on one v04 district, so neither is shown there)."""
    district: str | None
    province: str | None
    kind: str
    code: str = ""
    name: str = ""
    old_name: str | None = None
    parts: tuple[str, ...] = ()
    source_province: str | None = None


def place_district(code: str | None, name: str | None, prov: str | None, units: Units, *,
                   v04: bool = False) -> Place:
    """Place one source row (district code, district name, province code) on a COD-AB v04 district.

    v04: the file or round uses COD-AB v04 codes (coded_on_v04)."""
    code, name, prov = (code or "").strip(), (name or "").strip(), (prov or "").strip()
    province = prov if units.get(prov, (None, "", -1))[2] == 1 else None

    def at(d: str, kind: str, old: str | None = None, parts: tuple[str, ...] = ()) -> Place:
        return Place(d, units[d][0], kind, code, name, old, parts, province)

    def unplaced(kind: str, old: str | None = None) -> Place:
        return Place(None, province, kind, code, name, old, (), province)

    if not code:
        return unplaced("no_code")
    unit = units.get(code)
    v04_name = unit[1] if unit and unit[2] == 2 else None
    if v04 and v04_name and _fits(name, [v04_name]):
        return at(code, "v04")
    if code in _OTHER_OLD_CODES:
        old, target = _OTHER_OLD_CODES[code]
        if not _fits(name, [old]):
            return unplaced("unknown")
        if target is None or target not in units:
            return unplaced("no_district", old)
        return at(target, "renumbered", old)
    if code in PRE_V04_DISTRICTS:
        old = PRE_V04_DISTRICTS[code]
        carrier = pre_v04_carrier(code)
        if carrier not in units:
            return unplaced("unknown", old)
        parts = tuple(p for p in pre_v04_parts(code) if p in units)
        if _fits(name, [old, *(units[p][1] for p in parts)]):
            if carrier != code:
                return at(carrier, "renumbered", old)
            if len(parts) > 1 and not v04:
                return at(carrier, "split", old, parts)
            return at(carrier, "same", old)
        if v04_name and _fits(name, [v04_name]):
            return at(code, "v04")    # this row already uses the v04 code (for example AF2506 'Gizab')
        # The name is another district's. The file does not show which of the two is wrong, so the figure stays
        # on the code the source gives, and its note says so.
        return at(carrier, "name_conflict", old)
    if v04_name and _fits(name, [v04_name]):
        return at(code, "v04")
    return unplaced("unknown")


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def place_note(p: Place, publisher: str, units: Units, *, incident: bool = False) -> str | None:
    """What the source called this district and why its figure is shown where it is, in plain words.
    incident: the note of one incident on the map, not of a total."""
    def nm(e: str | None) -> str:
        return units[e][1] if e in units else (e or "")
    if p.kind == "split":
        parts = _join([nm(x) for x in p.parts])
        return (f"{publisher} reports the former district of {p.old_name} (code {p.code}, from before COD-AB v04). "
                f"COD-AB v04 split it into {parts}. "
                + (f"The incident may be in any of them; the map shows it in {nm(p.district)}." if incident
                   else "The figure covers all of them."))
    if p.kind == "renumbered":
        moved = p.source_province and p.source_province != p.province
        where = f" under {nm(p.source_province)}" if moved else ""
        code = f"code {p.code}, its code before COD-AB v04" if p.code in PRE_V04_DISTRICTS else f"an older code, {p.code}"
        return (f"{publisher} lists {p.old_name}{where} with {code}. "
                f"In COD-AB v04 it is {nm(p.district)} ({p.district})" + (f", in {nm(p.province)}." if moved else "."))
    if p.kind == "name_conflict":
        now = nm(p.district)
        also = f" ({now} in COD-AB v04)" if squash(now) != squash(p.old_name or "") else ""
        return (f"{publisher} names this district '{p.name}', but on the district list it uses, code {p.code} is "
                f"{p.old_name}{also}. The " + ("incident" if incident else "figure")
                + f" stays on the code {publisher} gives.")
    return None


def place_basis(p: Place, publisher: str) -> str:
    """The boundary_basis label of a district value."""
    return {"same": f"District list from before COD-AB v04, as published by {publisher}; same district in v04",
            "split": f"Former district from before COD-AB v04, as published by {publisher}; "
                     "it covers several v04 districts",
            "renumbered": f"Older district code, as published by {publisher}; matched to COD-AB v04 by name",
            "name_conflict": f"District code from before COD-AB v04, as published by {publisher}; "
                             "the source's name for it does not match the code",
            "v04": f"COD-AB v04 district code, as published by {publisher}"}[p.kind]


def _unplaced_text(p: Place) -> str:
    """How a source unit with no v04 district is described in its province's note."""
    if p.kind == "no_district":
        return f"{p.old_name} (code {p.code}), which has no district of its own in COD-AB v04"
    if p.kind == "no_code":
        return "a place given without a district"
    if p.kind == "clash":
        return f"'{p.name}' (code {p.code}), which falls on the same COD-AB v04 district as another unit of the source"
    return f"'{p.name}' (code {p.code or 'none'}), which matches no COD-AB district"


# ------------------------------------------------------------ OCHA 3W

def fetch_3w(ctx: Ctx) -> list[Fetched]:
    return [hdx_fetch(ctx, "afghanistan-operational-presence", "operational-presence-april-june-2026", "csv",
                      raw_path("ocha", "3w_presence_2026q2.csv"))]


def _org_id(acronym: str, name: str) -> str:
    key = fold(acronym or name).replace(" ", "-")
    return re.sub(r"[^a-z0-9-]", "", key)[:60] or "unknown"


def sector_label(name: str, code: str) -> str:
    """'Operational Presence: Health' -> 'Health'. The source misspells the prefix on one sector
    ('Operatioanl Presence: Water, Sanitation & Hygiene'), so any spelling of it is removed."""
    return re.sub(r"^\s*operat\w*\s+presence\s*:\s*", "", name or "", flags=re.I).strip() or (code or "").strip()


def _place_rows(rows: list[dict], code_col: str, name_col: str, units: Units, v04: bool) -> list[Place]:
    """Place every row, then hold back any v04 district that two different source codes would land on: adding
    two of the source's units together would make a figure the source never gave. Those rows count in their
    province and the country only."""
    places = [place_district(r[code_col], r[name_col], r["PROV_CODE"], units, v04=v04) for r in rows]
    codes: dict[str, set[str]] = defaultdict(set)
    for p in places:
        if p.district:
            codes[p.district].add(p.code)
    clash = {d for d, c in codes.items() if len(c) > 1}
    return [Place(None, p.source_province, "clash", p.code, p.name, p.old_name, (), p.source_province)
            if p.district in clash else p for p in places]


def _report_places(ctx: Ctx, places: Iterable[Place], publisher: str) -> None:
    """Count how rows were placed, and tell the reviewer about rows whose district is uncertain."""
    seen: dict[tuple, int] = defaultdict(int)
    for p in places:
        ctx.stat(f"placed_{p.kind}")
        if p.kind in ("name_conflict", "unknown", "clash"):
            seen[(p.kind, p.code, p.name, p.old_name, p.district or p.province or "AF")] += 1
    conflicts = [dict(code=k[1], name=k[2], code_is=k[3], shown_on=k[4], rows=n)
                 for k, n in sorted(seen.items()) if k[0] == "name_conflict"]
    unknown = [dict(code=k[1], name=k[2], why=k[0], counted_in=k[4], rows=n) for k, n in sorted(seen.items())
               if k[0] in ("unknown", "clash")]
    if conflicts:
        ctx.finding("boundary_discrepancy", "warning",
                    f"{publisher} gives {len(conflicts)} district code(s) a name that does not match the code",
                    rows=conflicts, rule="The figure stays on the code the source gives; its note says so.")
    if unknown:
        ctx.finding("boundary_discrepancy", "warning",
                    f"{len(unknown)} district code(s) in {ctx.dataset_id} have no COD-AB v04 district of their own",
                    rows=unknown, rule="Counted in the province (when given) and the country only.")


@connector("ocha_3w", fetch_3w)
def load_3w(ctx: Ctx) -> None:
    _indicators(ctx, "organizations")
    units = _v04_units(ctx)
    period = "2026-Q2"
    rows = _csv_rows(ctx.file(".csv"))
    v04 = coded_on_v04({(r["DIST_CODE"].strip(), r["DISTRICT"].strip()) for r in rows}, units)
    if v04:
        ctx.finding("boundary_discrepancy", "warning", "The 3W file uses COD-AB v04 district codes; check the crosswalk")
    places = _place_rows(rows, "DIST_CODE", "DISTRICT", units, v04)
    _report_places(ctx, places, "OCHA")
    orgs: dict[str, dict] = {}
    presence: dict[tuple, int] = defaultdict(int)
    # The entity each presence row is stored on: a v04 district, or for a row with no v04 district its province
    # (or the country). Several source units can share a province, so every placement is kept.
    unit_of: dict[str, dict[tuple, Place]] = defaultdict(dict)
    province_notes: dict[str, dict[str, None]] = defaultdict(dict)
    for r, p in zip(rows, places):
        eid = p.district or p.province or "AF"
        if not p.district:
            ctx.stat("unmatched_district")
            province_notes[eid][f"Includes organisations OCHA lists for {_unplaced_text(p)}."] = None
        elif p.source_province and p.source_province != p.province:
            province_notes[p.province][f"Includes organisations OCHA lists for {p.name} under "
                                       f"{units[p.source_province][1]}; COD-AB v04 places {p.name} here."] = None
            province_notes[p.source_province][f"OCHA lists {p.name} under this province; COD-AB v04 places it in "
                                              f"{units[p.province][1]}, where its organisations are counted."] = None
        unit_of[eid].setdefault((p.code, p.name), p)
        oid = _org_id(r["ORG_ACRONYM"].strip(), r["ORG_NAME"].strip())
        orgs.setdefault(oid, dict(name=r["ORG_NAME"].strip(), acronym=r["ORG_ACRONYM"].strip() or None,
                                  org_type=r["ORG_TYPE"].strip() or None))
        sector = sector_label(r["CLUSTER_SECTOR_NAME"], r["CLUSTER_SECTOR_CODE"])
        presence[(oid, eid, sector)] += 1

    def presence_attrs(eid: str) -> dict:
        ps = list(unit_of[eid].values())
        if ps[0].district:
            note = place_note(ps[0], "OCHA", units)
            return dict(source_code=ps[0].code, source_name=ps[0].name, note=note) if note else {}
        where = units.get(eid, (None, eid, 0))[1]
        return dict(source_code=", ".join(p.code for p in ps), source_name=", ".join(p.name for p in ps),
                    note=f"OCHA lists {_join([_unplaced_text(p) for p in ps])}. Counted in {where} only.")

    with ctx.conn.cursor() as cur:
        for oid, o in orgs.items():
            cur.execute("INSERT INTO org.organization (org_id, name, acronym, org_type, dataset_id) VALUES (%s,%s,%s,%s,%s) "
                        "ON CONFLICT (org_id) DO UPDATE SET name=EXCLUDED.name, acronym=EXCLUDED.acronym, "
                        "org_type=EXCLUDED.org_type", (oid, o["name"], o["acronym"], o["org_type"], ctx.dataset_id))
        cur.execute("DELETE FROM org.presence WHERE dataset_id=%s AND period_label=%s", (ctx.dataset_id, period))
        for (oid, eid, sector), n in presence.items():
            cur.execute("INSERT INTO org.presence (org_id, entity_id, sector, period_label, activities, attrs, dataset_id, "
                        "version_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                        (oid, eid, sector, period, n, json.dumps(presence_attrs(eid)), ctx.dataset_id, ctx.version_id))
    # Partner counts (distinct organisations) per district, province and country. A row with no v04 district
    # counts in its province and the country, as the source counts it.
    by_unit: dict[str, set] = defaultdict(set)
    by_sector: dict[tuple, set] = defaultdict(set)
    for (oid, eid, sector) in presence:
        level = units.get(eid, (None, "", 0))[2]
        for unit in dict.fromkeys(u for u in (eid, units[eid][0] if level == 2 else None, "AF") if u):
            by_unit[unit].add(oid)
            by_sector[(unit, sector)].add(oid)
    base = "Distinct organisations reporting operational presence (self-reported)."
    common = dict(period_label=period, period_start=date(2026, 4, 1), period_end=date(2026, 6, 30),
                  estimate_type="administrative", confidence="medium", verification_status="verified")

    def label(unit: str) -> dict:
        level = units[unit][2]
        if level == 2:
            p = next(iter(unit_of[unit].values()))     # one source code per district (_place_rows)
            return dict(boundary_basis=place_basis(p, "OCHA"),
                        notes=" ".join(x for x in (base, place_note(p, "OCHA", units)) if x))
        return dict(boundary_basis="COD-AB v04 province" if level == 1 else "Country",
                    notes=" ".join([base, *province_notes.get(unit, {})]))

    for unit, s in by_unit.items():
        ctx.obs("org.partners", unit, len(s), **common, **label(unit))
    for (unit, sector), s in by_sector.items():
        ctx.obs("org.partners", unit, len(s), disagg=f"sector:{sector}", **common, **label(unit))
    ctx.stats.update(organizations=len(orgs), presence_rows=len(presence))
    _ask_about_replaced(
        ctx, why="OCHA's sector names are now loaded without the 'Operational Presence:' prefix, whatever its "
                 "spelling (the file misspells it on one sector). These values still carry a sector name the load "
                 "no longer gives, so that sector is listed twice. The same counts are loaded under the clean name "
                 "(now_disagg, now_value).",
        what="filed under a sector name the loader no longer uses",
        successor=lambda r: ((r["indicator_id"], r["entity_id"], f"sector:{sector_label(r['disagg'][7:], '')}",
                              r["period_label"]) if r["disagg"].startswith("sector:") else None))


# ------------------------------------------------------------ OCHA disasters

DISASTER_FILES = (("january-to-August-2026", "disasters_2026.csv"), ("january-to-december-2025", "disasters_2025.csv"))


def fetch_disasters(ctx: Ctx) -> list[Fetched]:
    return [hdx_fetch(ctx, "afghanistan-natural-disaster-incidents", key, "csv", raw_path("ocha", name))
            for key, name in DISASTER_FILES]


def _parse_date(s: str, near: date | None = None, latest: date | None = None) -> date | None:
    """Incident dates as OCHA publishes them. One file can mix month-first ('1/22/2026') and day-first
    ('22/04/2026') rows, so a slash date that reads both ways takes the reading closest to the previous row
    (files are in rough date order) and never a date after `latest` (today by default)."""
    s = s.strip()
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m:
        a, b, y = (int(g) for g in m.groups())
        found: list[date] = []
        for month, day in ((a, b), (b, a)):
            try:
                found.append(date(y, month, day))
            except ValueError:
                pass
        cands = [c for c in dict.fromkeys(found) if c <= (latest or date.today())]
        if not cands:
            return None
        if len(cands) == 1 or near is None:
            return cands[0]
        return min(cands, key=lambda c: abs((c - near).days))
    for fmt in ("%d-%m-%Y", "%Y-%m-%d"):
        try:
            d = datetime.strptime(s, fmt).date()
        except ValueError:
            continue
        return d if d <= (latest or date.today()) else None
    return None


_SLASH_DATE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")


def _slash_readings(s: str) -> tuple[dict[str, date], str | None] | None:
    """The calendar-valid readings of 'a/b/yyyy' ('mdy': a is the month, 'dmy': a is the day), and how the
    date is written: 'zero' (a part with a leading zero, '03/04/2026'), 'plain' (a one-digit part, '1/2/2026')."""
    m = _SLASH_DATE.fullmatch((s or "").strip())
    if not m:
        return None
    a, b, y = m.groups()
    readings: dict[str, date] = {}
    for order, (month, day) in (("mdy", (a, b)), ("dmy", (b, a))):
        try:
            readings[order] = date(int(y), int(month), int(day))
        except ValueError:
            pass
    style = "zero" if any(len(g) == 2 and g[0] == "0" for g in (a, b)) else \
        "plain" if any(len(g) == 1 for g in (a, b)) else None
    return readings, style


def parse_incident_dates(values: list[str], latest: date | None = None) -> tuple[list[date | None], list[int]]:
    """Incident dates of one file, in file order, and the positions of dates read without evidence.

    OCHA's 2026 file writes its first part month first ('1/22/2026') and the rest day first ('22/04/2026').
    A date that reads both ways ('1/2/2026') takes the order of the nearest date that reads only one way and is
    written alike (with or without a leading zero): looking back first, then ahead; if none is written alike,
    the nearest such date of any kind. Never the date of the row before: the file is sorted by region, and a new
    region starts again in January. A date never lands after `latest` (today by default). Dates written
    22-04-2026 or 2026-04-22 are read as written."""
    latest = latest or date.today()
    parsed = [_slash_readings(v) for v in values]
    evidence = [(i, next(iter(r[0])), r[1]) for i, r in enumerate(parsed) if r and len(r[0]) == 1]
    out: list[date | None] = []
    unsure: list[int] = []
    prev: date | None = None
    for i, (v, r) in enumerate(zip(values, parsed)):
        if r is None:
            d = _parse_date(v or "", latest=latest)
        elif len(set(r[0].values())) <= 1:
            d = next(iter(r[0].values()), None)
        else:
            readings, style = r
            before = [e for e in reversed(evidence) if e[0] < i]
            after = [e for e in evidence if e[0] > i]
            alike = [e for e in before + after if style and e[2] == style]
            near = alike or before + after
            if near:
                d = readings[near[0][1]]
            else:
                d = _parse_date(v, near=prev, latest=latest)
                unsure.append(i)
        if d and d > latest:
            # The reading in the future cannot be right; take the other one if there is one.
            others = [x for x in (r[0].values() if r else ()) if x <= latest]
            d = others[0] if others else None
            unsure.append(i)
        out.append(d)
        prev = d or prev
    return out, sorted(set(unsure))


def _n(v: str) -> int:
    try:
        return int(float(str(v).replace(",", "") or 0))
    except ValueError:
        return 0


def _count(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def disaster_notes(key: tuple, n: int, units: Units) -> str:
    """One sentence for the note of a district, province or country total, about n incidents of one kind."""
    def nm(e: str | None) -> str:
        return units[e][1] if e in units else (e or "")
    kind = key[0]
    if kind == "split":
        _, code, old, parts = key
        return (f"Counts incidents OCHA reports for the former district of {old} (code {code}, from before "
                f"COD-AB v04). COD-AB v04 split it into {_join([nm(x) for x in parts])}.")
    if kind == "renumbered":
        _, code, old, district = key
        how = f"code {code}, its code before COD-AB v04" if code in PRE_V04_DISTRICTS else f"an older code, {code}"
        return f"Includes {_count(n, 'incident')} OCHA lists as {old} with {how}."
    if kind == "moved_in":
        _, code, name, src = key
        return (f"Includes {_count(n, 'incident')} OCHA lists as {name} under {nm(src)} (code {code}). "
                f"COD-AB v04 places {name} in this province.")
    if kind == "moved_out":
        _, code, name, dst = key
        return (f"OCHA lists {_count(n, 'more incident')} under this province: {name} (code {code}). "
                f"{'It is' if n == 1 else 'They are'} counted in {nm(dst)}, where COD-AB v04 places {name}.")
    if kind == "name_conflict":
        _, code, name, old, district = key
        also = f" ({nm(district)} in COD-AB v04)" if squash(nm(district)) != squash(old) else ""
        return (f"Includes {_count(n, 'incident')} OCHA names '{name}' but codes {code}, which is {old}{also} on the "
                f"district list OCHA uses. Counted here by the code, as published.")
    if kind == "multi_name":
        _, code, name, old = key
        return f"Includes {_count(n, 'incident')} OCHA gives as '{name}' with the code for {old}."
    if kind == "no_code":
        _, missing, detail = key
        return f"Includes {_count(n, 'incident')} OCHA gives without a {missing}" + (f": {detail}." if n == 1 else ".")
    if kind == "unplaced":
        _, text, _ = key
        return f"Includes {_count(n, 'incident')} OCHA lists for {text}."
    raise ValueError(kind)


def incident_title(kind: str, district: str, province: str, p: Place, units: dict) -> str:
    """'Flood in Khost, Khost'. When OCHA lists the district under another province than COD-AB v04 places it in,
    the title names the place the map shows; OCHA's own names stay in the event's attrs."""
    if p.source_province and p.source_province != p.province:
        district = units.get(p.district, (None, district))[1]
        province = units.get(p.province, (None, province))[1]
    return f"{kind} in {district}, {province}"


@connector("ocha_disasters", fetch_disasters)
def load_disasters(ctx: Ctx) -> None:
    _indicators(ctx, "hazards")
    units = _v04_units(ctx)
    agg: dict[tuple, list[int]] = defaultdict(lambda: [0, 0, 0])
    notes: dict[tuple, dict[tuple, int]] = defaultdict(lambda: defaultdict(int))
    kinds: dict[tuple, set[str]] = defaultdict(set)
    places: list[Place] = []
    unsure_dates: list[str] = []
    with ctx.conn.cursor() as cur:
        cur.execute("DELETE FROM geo.event WHERE dataset_id=%s", (ctx.dataset_id,))
        for f in ctx.files:
            rows = _csv_rows(f.path)
            dates, unsure = parse_incident_dates([r["INC_DATE"] for r in rows])
            unsure_dates += [f"{f.path.name} row {i + 1}: {rows[i]['INC_DATE']}" for i in unsure]
            v04 = coded_on_v04({(r["DIST_CODE"].strip(), r["DIST_NAME"].strip()) for r in rows}, units)
            if v04:
                ctx.finding("boundary_discrepancy", "warning",
                            f"{f.path.name} uses COD-AB v04 district codes; check the crosswalk")
            for i, (r, d) in enumerate(zip(rows, dates)):
                if not d:
                    ctx.stats.setdefault("unmatched", []).append(f"{r['DIST_CODE'].strip() or '?'}:{r['INC_DATE']}")
                    continue
                p = place_district(r["DIST_CODE"], r["DIST_NAME"], r["PROV_CODE"], units, v04=v04)
                places.append(p)
                killed, injured, people = _n(r["Persons_killed"]), _n(r["Persons_injured"]), _n(r["Individuals_affected"])
                attrs = dict(type=r["INC_TYPE"].strip(), killed=killed, injured=injured, families=_n(r["Families_affected"]),
                             people=people, houses_damaged=_n(r["Houses_damaged"]),
                             houses_destroyed=_n(r["Houses_destroyed"]), district=r["DIST_NAME"], province=r["PROV_NAME"])
                y = d.year
                if p.district:
                    note = place_note(p, "OCHA", units, incident=True)
                    if "/" in p.name and p.kind in ("same", "split"):
                        note = f"OCHA gives the district as '{p.name}' with the code for {p.old_name}."
                        notes[(p.district, y)][("multi_name", p.code, p.name, p.old_name)] += 1
                    if note:
                        attrs.update(source_code=p.code, note=note)
                    # Incidents are reported per district, not per point: the event sits on the district's
                    # interior point. For a former district that v04 split, that point is in the part that kept
                    # the code; the note says the incident may lie in any part.
                    title = incident_title(attrs["type"], r["DIST_NAME"], r["PROV_NAME"], p, units)
                    cur.execute(
                        """INSERT INTO geo.event (event_id, kind, occurred_at, title, attrs, geom, adm1_id, adm2_id,
                             dataset_id, version_id, source_url, verification_status)
                           SELECT %s, 'disaster', %s, %s, %s, ST_PointOnSurface(b.geom), %s, %s, %s, %s, %s, 'verified'
                           FROM geo.boundary b WHERE b.entity_id=%s AND b.is_primary""",
                        (f"ocha:{f.path.stem}:{i}", d, title,
                         json.dumps(attrs), p.province, p.district, ctx.dataset_id, ctx.version_id,
                         ctx.dataset["url"], p.district))
                    kinds[(p.district, y)].add(p.kind)
                    if p.kind == "split":
                        notes[(p.district, y)][("split", p.code, p.old_name, p.parts)] += 1
                    elif p.kind == "renumbered":
                        notes[(p.district, y)][("renumbered", p.code, p.old_name, p.district)] += 1
                    elif p.kind == "name_conflict":
                        notes[(p.district, y)][("name_conflict", p.code, p.name, p.old_name, p.district)] += 1
                    if p.source_province and p.source_province != p.province:
                        notes[(p.province, y)][("moved_in", p.code, p.name, p.source_province)] += 1
                        notes[(p.source_province, y)][("moved_out", p.code, p.name, p.province)] += 1
                else:
                    # No v04 district: no point on the map, but the incident still counts in its province (when
                    # the file gives one) and in the country, as the source counts it.
                    ctx.stat("incidents_without_district")
                    detail = f"{attrs['type'].lower()} on {d.day} {d:%B %Y}, {people:,} people affected"
                    key = (("no_code", "district" if p.province else "province or district", detail)
                           if p.kind == "no_code" else ("unplaced", _unplaced_text(p), None))
                    for unit in (p.province, "AF"):
                        if unit:
                            notes[(unit, y)][key] += 1
                for unit in dict.fromkeys(u for u in (p.district, p.province, "AF") if u):
                    a = agg[(unit, y)]
                    a[0] += 1
                    a[1] += people
                    a[2] += killed
                ctx.stat("incidents")
    _report_places(ctx, places, "OCHA")
    if unsure_dates:
        ctx.finding("anomaly", "warning", f"{len(unsure_dates)} incident date(s) could not be read with certainty",
                    dates=unsure_dates[:50])
    for (unit, year), (n, people, killed) in agg.items():
        pl, ps, pe = year_period(year)
        parts = ["January to August 2026 (partial year)."] if year == 2026 else []
        parts += [disaster_notes(k, c, units) for k, c in notes.get((unit, year), {}).items()]
        level = units[unit][2]
        if level == 2:
            ks = kinds[(unit, year)]
            kind = next(k for k in ("name_conflict", "split", "renumbered", "same", "v04") if k in ks)
            basis = place_basis(Place(unit, None, kind), "OCHA")
        else:
            basis = "COD-AB v04 province" if level == 1 else "Country"
        common = dict(period_label=pl, period_start=ps, period_end=pe, estimate_type="administrative",
                      confidence="medium", verification_status="verified", boundary_basis=basis,
                      notes=" ".join(parts) or None)
        ctx.obs("hazard.disaster_incidents", unit, n, **common)
        ctx.obs("hazard.disaster_affected", unit, people, **common)
        ctx.obs("hazard.disaster_affected", unit, killed, disagg="killed", **common)


# ------------------------------------------------------------ IOM DTM

def fetch_dtm(ctx: Ctx) -> list[Fetched]:
    return [hdx_fetch(ctx, "afg-iom-dtm-from-api", "admin", "csv", raw_path("iom", "dtm_admin0-2.csv"))]


# IOM runs two separate operations. Both count every IDP present, whatever the reason, but with different methods
# and rounds, so each is its own series: the baseline assessment (rounds to December 2022) stays disp.idps, and
# the Climate and Mobility assessment (rounds from January 2025) is disp.idps_cma. It is not a part of the
# baseline figure, and not a count of people displaced by climate.
DTM_OPERATIONS = {
    "Returns and displacement in Afghanistan": (
        "disp.idps", "IDPs present, all displacement reasons, IOM DTM baseline assessment."),
    "Climate and mobility in Afghanistan": (
        "disp.idps_cma", "IDPs present, all displacement reasons, IOM DTM Climate and Mobility assessment "
                         "(a separate operation from the baseline assessment)."),
}


@connector("iom_dtm", fetch_dtm)
def load_dtm(ctx: Ctx) -> None:
    _indicators(ctx, "displacement")
    units = _v04_units(ctx)
    rows = _csv_rows(ctx.file(".csv"), skip_hxl=False)
    rounds: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        if r["operation"] in DTM_OPERATIONS and r["numPresentIdpInd"]:
            rounds[(r["operation"], r["reportingDate"][:10])].append(r)
    sums: dict[tuple, float] = defaultdict(float)
    placed: dict[tuple, dict[str, Place]] = defaultdict(dict)        # district value -> source codes summed in it
    province_notes: dict[tuple, dict[str, None]] = defaultdict(dict)
    all_places: list[Place] = []
    for (op, day), rs in rounds.items():
        ind = DTM_OPERATIONS[op][0]
        d = date.fromisoformat(day)
        # Each round on its own: a later round may switch to COD-AB v04 codes.
        v04 = coded_on_v04({(r["admin2Pcode"], r["admin2Name"]) for r in rs if r["adminLevel"] == "2"}, units)
        if v04:
            ctx.finding("boundary_discrepancy", "warning",
                        f"IOM round {day} ({op}) uses COD-AB v04 district codes; check the crosswalk")
        for r in rs:
            lvl = r["adminLevel"]
            if lvl == "0":
                eid = "AF"
            elif lvl == "1":
                eid = r["admin1Pcode"] if units.get(r["admin1Pcode"], (None, "", -1))[2] == 1 else None
            elif lvl == "2":
                p = place_district(r["admin2Pcode"], r["admin2Name"], r["admin1Pcode"], units, v04=v04)
                all_places.append(p)
                eid = p.district
                src = p.source_province
                if not eid and src:
                    # IOM's own figure for the province includes this unit; it has no v04 district of its own.
                    province_notes[(ind, src, d)][f"IOM's figure for {units[src][1]} includes {_unplaced_text(p)}, "
                                                  "so it is counted only in this province figure."] = None
                elif eid and src and src != p.province:
                    province_notes[(ind, src, d)][
                        f"IOM's figure for {units[src][1]} in this round includes {p.name} (IOM code {p.code}). "
                        f"COD-AB v04 places {p.name} in {units[p.province][1]}, so the districts shown here add up "
                        "to less than this figure."] = None
                    province_notes[(ind, p.province, d)][
                        f"IOM counted {p.name} under {units[src][1]} in this round, so this figure for "
                        f"{units[p.province][1]} does not include it. {p.name} is shown in this province, where "
                        "COD-AB v04 places it."] = None
                if eid:
                    placed[(ind, eid, d)][p.code] = p
            else:
                eid = None
            if not eid:
                ctx.stat("unmatched_unit")
                continue
            sums[(ind, lvl, eid, d)] += float(r["numPresentIdpInd"])
    _report_places(ctx, all_places, "IOM")
    # A v04 district that two of IOM's units would land on in the same round gets no value: adding two of
    # IOM's figures together would make one IOM never gave. Both still count in IOM's own province figure.
    clash = sorted(k for k, ps in placed.items() if len(ps) > 1)
    if clash:
        ctx.finding("boundary_discrepancy", "warning",
                    f"{len(clash)} IOM district value(s) left out: two IOM districts fall on one COD-AB v04 district",
                    values=[dict(indicator_id=i, entity_id=e, round=str(d), codes=sorted(placed[(i, e, d)]))
                            for i, e, d in clash[:50]])
    # Keep every reporting round (history), labelled by month of the reporting date.
    for (ind, lvl, eid, d), v in sums.items():
        if lvl == "2" and (ind, eid, d) in clash:
            ctx.stat("district_value_held_back")
            continue
        base = next(text for i, text in DTM_OPERATIONS.values() if i == ind)
        if lvl == "2":
            p = next(iter(placed[(ind, eid, d)].values()))
            basis, extra = place_basis(p, "IOM"), [place_note(p, "IOM", units)]
        elif lvl == "1":
            # Sorted, so the note reads the same however IOM orders its rows: a new file with the same figures
            # in another row order then changes no note.
            basis, extra = "Province as published by IOM", sorted(province_notes.get((ind, eid, d), {}))
        else:
            basis, extra = "Country as published by IOM", []
        pl, ps, pe = _month_period(d)
        ctx.obs(ind, eid, round(v), period_label=pl, period_start=ps, period_end=pe,
                estimate_type="assessment", confidence="medium", verification_status="verified",
                boundary_basis=basis, notes=" ".join(x for x in (base, *extra) if x))
    ctx.stats["rounds"] = len(rounds)
    cma = DTM_OPERATIONS["Climate and mobility in Afghanistan"][0]
    _ask_about_replaced(
        ctx, why=f"IOM's Climate and Mobility rounds were stored before as the 'climate_mobility' breakdown of "
                 f"disp.idps, placed by IOM's district code alone. They are now their own indicator, {cma}, placed "
                 "with the district crosswalk (now_indicator_id, now_value). Old values whose place has another "
                 "figure now, or none, are listed under 'differ'.",
        what=f"now loaded as their own indicator, {cma} (IOM Climate and Mobility assessment)",
        successor=lambda r: ((cma, r["entity_id"], "total", r["period_label"])
                             if r["disagg"] == "climate_mobility" else None))


# ------------------------------------------------------------ WFP prices

def fetch_wfp(ctx: Ctx) -> list[Fetched]:
    return [hdx_fetch(ctx, "wfp-food-prices-for-afghanistan", "Markets", "csv", raw_path("wfp", "wfp_markets_afg.csv")),
            hdx_fetch(ctx, "wfp-food-prices-for-afghanistan", "Food Prices", "csv",
                      raw_path("wfp", "wfp_food_prices_afg.csv"))]


def _dec(v: str) -> Decimal | None:
    try:
        return Decimal(v) if v not in ("", None) else None
    except InvalidOperation:
        return None


# The afghani changed in 2002: one new afghani (AFN) replaced 1,000 old afghanis (ISO code AFA), and the old notes
# were exchanged until 2 January 2003. WFP's file labels every price AFN, but some of its series for 2000 to 2002
# are still in old afghanis: Kabul diesel is 14,800 a litre on 15 December 2002 and 14 on 15 January 2003. Those
# prices are stored exactly as published, with the currency AFA, so no chart, list or market panel (they all read
# AFN) shows them as new afghanis or beside them. Nothing is divided, multiplied or converted.
AFGHANI_CHANGE = date(2003, 1, 1)   # from this date every price in the file is in new afghanis
OLD_AFGHANI = "AFA"
OLD_SCALE_STEP = 100   # a fall of 100 times or more at the change is the change of currency, not a price movement
# Series that stop before the change, so the file shows no step for them, yet are on the old scale. The sheep
# (2000-05 to 2002-12, 187 rows) costs 168,889 to 5,833,333 'AFN' a head, which WFP's own dollar column, worked
# out at the new afghani's rate of about 47.5 to the dollar, turns into 3,556 to 122,807 US dollars a head.
# Each is given with its median in the file of November 2026; a series whose median has fallen OLD_SCALE_STEP
# times or more below it (WFP has rebased it) is left as AFN and goes to the reviewer.
OLD_SCALE_WITHOUT_SEQUEL = {("Livestock (sheep, one-year-old alive female)", "Unit", "Retail"): Decimal("1576666.75")}


def _median(xs: list[Decimal]) -> Decimal:
    s = sorted(xs)
    mid = len(s) // 2
    return s[mid] if len(s) % 2 else (s[mid - 1] + s[mid]) / 2


def _row_date(r: dict) -> date | None:
    try:
        return date.fromisoformat((r.get("date") or "")[:10])
    except ValueError:
        return None


@dataclass(frozen=True)
class OldScale:
    """One WFP series whose prices before the change are in old afghanis."""
    commodity: str
    unit: str
    pricetype: str
    rows: int
    low: Decimal
    high: Decimal
    evidence: str


def old_afghani_rows(rows: list[dict]) -> tuple[set[int], list[OldScale], list[str]]:
    """Which rows of WFP's price file are in old afghanis although the file labels them AFN.

    A series (commodity, unit, price type) is on the old scale before the change when its median price in its last
    month before the change is at least OLD_SCALE_STEP times its median in its first month after it, or when it
    is one of OLD_SCALE_WITHOUT_SEQUEL and has no row after the change. Within such a series a row before the
    change counts only if it is on the series' scale (at least 1/OLD_SCALE_STEP of its median before the change),
    so a row WFP has already given in new afghanis is never marked. Returns the indexes of the rows, one summary
    per series, and the problems a reviewer should look at."""
    series: dict[tuple[str, str, str], list[tuple[int, date, Decimal]]] = defaultdict(list)
    for i, r in enumerate(rows):
        d, p = _row_date(r), _dec(r.get("price", ""))
        if d is None or p is None or p < 0 or r.get("currency") != "AFN":
            continue
        series[(r["commodity"], r["unit"], r["pricetype"])].append((i, d, p))
    marked: set[int] = set()
    found: list[OldScale] = []
    problems: list[str] = []
    for key, pts in sorted(series.items()):
        before = [x for x in pts if x[1] < AFGHANI_CHANGE]
        after = [x for x in pts if x[1] >= AFGHANI_CHANGE]
        if not before:
            continue
        name = f"{key[0]} ({key[1]}, {key[2]})"
        if after:
            last = max(d for _, d, _ in before).strftime("%Y-%m")
            first = min(d for _, d, _ in after).strftime("%Y-%m")
            was = _median([p for _, d, p in before if d.strftime("%Y-%m") == last])
            now = _median([p for _, d, p in after if d.strftime("%Y-%m") == first])
            if now <= 0 or was < OLD_SCALE_STEP * now:
                if key in OLD_SCALE_WITHOUT_SEQUEL:
                    problems.append(f"{name} is listed as being in old afghanis but now continues after 2002 "
                                    f"without the 1,000-fold step; left as AFN")
                continue
            evidence = f"median {was:,} in {last}, {now:,} in {first}"
        elif key in OLD_SCALE_WITHOUT_SEQUEL:
            if _median([p for _, _, p in before]) * OLD_SCALE_STEP <= OLD_SCALE_WITHOUT_SEQUEL[key]:
                problems.append(f"{name} is listed as being in old afghanis but its prices are now about 1,000 "
                                f"times lower; left as AFN")
                continue
            evidence = "no price after 2002; listed as old afghanis (OLD_SCALE_WITHOUT_SEQUEL)"
        else:
            continue
        floor = _median([p for _, _, p in before]) / OLD_SCALE_STEP
        on_scale = [x for x in before if x[2] >= floor]
        if len(on_scale) < len(before):
            problems.append(f"{name}: {len(before) - len(on_scale)} price(s) before 2003 look like new afghanis; "
                            f"left as AFN")
        marked.update(i for i, _, _ in on_scale)
        found.append(OldScale(*key, rows=len(on_scale), low=min(p for _, _, p in on_scale),
                              high=max(p for _, _, p in on_scale), evidence=evidence))
    return marked, found, problems


@connector("wfp_prices", fetch_wfp)
def load_wfp(ctx: Ctx) -> None:
    markets = _csv_rows(ctx.file("markets_afg.csv"))
    with ctx.conn.cursor() as cur:
        for mk in markets:
            if not mk["latitude"]:
                continue
            cur.execute(
                """INSERT INTO geo.feature (feature_id, layer, subtype, name, attrs, geom, dataset_id, version_id,
                     verification_status) VALUES (%s,'market','wfp_market',%s,%s,ST_SetSRID(ST_MakePoint(%s,%s),4326),
                     %s,%s,'verified')
                   ON CONFLICT (feature_id) DO UPDATE SET name=EXCLUDED.name, attrs=EXCLUDED.attrs, geom=EXCLUDED.geom,
                     version_id=EXCLUDED.version_id, is_current=true""",
                (f"wfp:{mk['market_id']}", mk["market"], json.dumps({"admin1": mk["admin1"], "admin2": mk["admin2"]}),
                 float(mk["longitude"]), float(mk["latitude"]), ctx.dataset_id, ctx.version_id))
        cur.execute("""UPDATE geo.feature f SET adm2_id=b.entity_id, adm1_id=e.parent_id FROM geo.boundary b
                       JOIN geo.entity e USING (entity_id) WHERE f.dataset_id=%s AND b.is_primary AND b.level=2
                       AND ST_Intersects(b.geom, f.geom)""", (ctx.dataset_id,))
        valid = {r["feature_id"] for r in cur.execute("SELECT feature_id FROM geo.feature WHERE dataset_id=%s",
                                                       (ctx.dataset_id,))}
        cur.execute("CREATE TEMP TABLE _price_in (LIKE stat.price) ON COMMIT DROP")
        seen = set()
        price_rows = _csv_rows(ctx.file("food_prices_afg.csv"))
        old_rows, old_series, old_problems = old_afghani_rows(price_rows)
        with cur.copy("COPY _price_in (market_id, commodity, unit, pricetype, currency, price, usdprice, obs_date, "
                      "dataset_id, version_id) FROM STDIN") as cp:
            for i, r in enumerate(price_rows):
                mid = f"wfp:{r['market_id']}"
                price = _dec(r["price"])
                if mid not in valid or price is None or price < 0:
                    ctx.stat("skipped_price")
                    continue
                key = (mid, r["commodity"], r["unit"], r["pricetype"], r["date"])
                if key in seen:
                    ctx.stat("duplicate_price")
                    continue
                seen.add(key)
                currency = r["currency"]
                if i in old_rows:
                    currency = OLD_AFGHANI
                    ctx.stat("prices_old_afghani")
                cp.write_row([mid, r["commodity"], r["unit"], r["pricetype"], currency, price, _dec(r["usdprice"]),
                              r["date"], ctx.dataset_id, ctx.version_id])
        # New points are added. A point WFP has revised (the price, its currency or the US dollar figure)
        # is updated, and the trigger on stat.price keeps the earlier figure in meta.row_history;
        # unchanged points are not touched at all. The run records how many were revised.
        before = cur.execute("SELECT count(*) AS n FROM stat.price").fetchone()["n"]
        touched = cur.execute(
            """INSERT INTO stat.price SELECT * FROM _price_in
               ON CONFLICT (market_id, commodity, unit, pricetype, obs_date) DO UPDATE
                 SET price=EXCLUDED.price, usdprice=EXCLUDED.usdprice, currency=EXCLUDED.currency,
                     version_id=EXCLUDED.version_id
               WHERE (stat.price.price, stat.price.currency, stat.price.usdprice)
                     IS DISTINCT FROM (EXCLUDED.price, EXCLUDED.currency, EXCLUDED.usdprice)""").rowcount
        n = cur.execute("SELECT count(*) AS n FROM stat.price").fetchone()["n"] - before
    # 'rows' is the version's size on the Sources page: this dataset has prices, not observations.
    ctx.stats.update(markets=len(markets), prices_new=n, prices_revised=touched - n, prices_in_file=len(seen),
                     rows=len(seen))
    if old_series:
        n_old = sum(s.rows for s in old_series)
        title = f"WFP labels {n_old:,} prices from before 2003 AFN, but they are in old afghanis; stored as AFA"
        # This dataset publishes by itself, and often: the same finding is filed once, not with every version.
        # A different count is a different title, so a change in WFP's file is still filed.
        filed = ctx.conn.execute(
            "SELECT 1 FROM meta.review_item WHERE dataset_id=%s AND kind='anomaly' AND title=%s "
            "AND status IN ('open','acknowledged','approved') LIMIT 1", (ctx.dataset_id, title)).fetchone()
        if not filed:
            ctx.finding("anomaly", "warning", title,
                        series=[dict(commodity=s.commodity, unit=s.unit, pricetype=s.pricetype, rows=s.rows,
                                     lowest=str(s.low), highest=str(s.high), evidence=s.evidence) for s in old_series],
                        note="The prices are kept as published and marked with the old afghani's code. WFP's US "
                             "dollar figure for them uses the new afghani's rate, so it is about 1,000 times too high.")
    if old_problems:
        ctx.finding("anomaly", "warning", "Some WFP prices from before 2003 may be in either afghani; check them",
                    problems=old_problems)


# ------------------------------------------------------------ FEWS NET IPC
#
# A FEWS NET file holds one analysis in three parts (property 'scenario'): CS, the current situation, and two
# projections of the most likely outcome, ML1 (near term) and ML2 (medium term), each for a period of its own.
# Only the current situation is drawn on the 'ipc' map layer and used for the values. The projections are kept
# as published, on a layer of their own that the map does not draw, and are never averaged into anything.

IPC_CURRENT = "CS"
IPC_LAYER, IPC_PROJECTION_LAYER = "ipc", "ipc_projection"
IPC_PHASES = range(1, 6)   # IPC 3.1: 1 Minimal to 5 Famine. Any other code in a FEWS NET file is not a phase.
# A district's 'worst' is the highest phase that covers at least this share of it. FEWS NET's area outlines do not
# follow the COD-AB v04 boundaries exactly, so thin strips of a neighbouring area fall inside many districts.
# A province's 'worst' is the highest of its districts' values: a city district in Phase 3 (Herat, Mazar-e-Sharif,
# Jalalabad) covers less than 1 percent of its province, yet it is that province's worst phase.
IPC_WORST_SHARE = 0.01
# Those strips can still reach 1 percent of a small district (Want, Jabal Saraj, Mata Khan in October 2026). So for
# 'worst' a phase counts only with its parts that are at least this wide: the overlap is shrunk by half this width
# and grown back (a morphological opening), which drops every part a circle this wide cannot pass through. A solid
# area keeps nearly all of its size. The mean uses the whole overlap.
IPC_STRIP_WIDTH_M = 2000
IPC_METRIC_SRID = 32642        # WGS 84 / UTM zone 42N, in metres, for the strip test only (areas are geodesic)
IPC_SMALL_SHARE = 0.5          # a 'worst' note gives the area of the worst phase when it covers less than this share
IPC_NAMED_DISTRICTS = 3        # a province's note names the districts that set its 'worst' when there are this few


def ipc_layer(props: dict) -> str:
    return IPC_LAYER if props.get("scenario") == IPC_CURRENT else IPC_PROJECTION_LAYER


def ipc_label(props: dict) -> str:
    base = f"IPC Phase {props.get('value')}"
    if props.get("scenario") == IPC_CURRENT:
        return base
    return f"{base}, projection for {props.get('projection_start')} to {props.get('projection_end')}"


def ipc_current_period(features: list[dict]) -> tuple[str, date, date, date]:
    """(period label, start, end, analysis date) of the current-situation map. Raises if the file has no current
    situation or gives it more than one period."""
    periods = {(f["properties"].get("projection_start"), f["properties"].get("projection_end"),
                f["properties"].get("reporting_date"))
               for f in features if f["properties"].get("scenario") == IPC_CURRENT}
    if len(periods) != 1:
        raise ValueError(f"FEWS NET file: expected one current-situation period, found {sorted(map(str, periods))}")
    (s, e, rep), = periods
    ps, pe = date.fromisoformat(s), date.fromisoformat(e)
    label = f"{ps:%Y-%m}" if (ps.year, ps.month) == (pe.year, pe.month) else f"{ps:%Y-%m} to {pe:%Y-%m}"
    return label, ps, pe, date.fromisoformat(rep)


@dataclass(frozen=True)
class IpcPlace:
    """One place's phases on the current-situation map (ipc_place)."""
    mean: float
    worst: int
    left_out: tuple[int, ...]           # higher phases that reach the place but are not counted for 'worst'
    strips: tuple[int, ...]             # of those, phases that cover min_share or more, but only in thin strips
    area: Mapping[int, float]           # area of each phase in the place (whole overlap)
    total: float                        # mapped area of the place


def ipc_place(parts: Iterable[tuple[float, ...]], min_share: float = IPC_WORST_SHARE) -> IpcPlace | None:
    """One place's phases from (phase, area) or (phase, area, area without thin strips) rows of the
    current-situation map. The mean is weighted by the whole area. 'Worst' is the highest phase whose area without
    thin strips is at least min_share of the mapped part of the place; without that third figure, the whole area
    is used. A place too narrow for the strip test (no phase left) falls back to whole areas. None when the map
    does not cover the place."""
    area: dict[int, float] = defaultdict(float)
    solid: dict[int, float] = defaultdict(float)
    for phase, a, *rest in parts:
        if a and float(a) > 0 and float(phase) in IPC_PHASES:
            area[int(phase)] += float(a)
            solid[int(phase)] += float(rest[0] or 0) if rest else float(a)
    total = sum(area.values())
    if total <= 0:
        return None
    mean = sum(p * a for p, a in area.items()) / total
    counted = [p for p in area if solid[p] >= min_share * total] or [p for p in area if area[p] >= min_share * total]
    worst = max(counted)
    left_out = tuple(sorted(p for p in area if p > worst))
    strips = tuple(p for p in left_out if area[p] >= min_share * total)
    return IpcPlace(mean, worst, left_out, strips, dict(area), total)


def ipc_summary(parts: Iterable[tuple[float, ...]], min_share: float = IPC_WORST_SHARE
                ) -> tuple[float, int, list[int]] | None:
    """One place's phases from (phase, area) pairs of the current-situation map: the area-weighted mean, the
    highest phase that covers at least min_share of the mapped part of the place, and the higher phases left out
    because they cover less. None when the map does not cover the place. See ipc_place for the strip test."""
    s = ipc_place(parts, min_share)
    return (s.mean, s.worst, list(s.left_out)) if s else None


@dataclass(frozen=True)
class IpcValue:
    mean: float
    worst: int
    left_out: tuple[int, ...]   # higher phases that reach the place but are not counted for 'worst'
    from_districts: bool        # 'worst' is the highest of the province's districts
    # (phase, km2, share of the place) of each left-out phase that covers enough but only in thin strips. For a
    # province: phases that some district leaves out as strips, with their km2 there and no share.
    strips: tuple[tuple[int, float, float | None], ...] = ()
    worst_km2: float | None = None      # area of the worst phase in the place (whole overlap)
    worst_share: float | None = None    # ... as a share of the mapped part of the place
    # A province from its districts: (district, km2, share) of each district whose worst phase it takes, and the
    # number of its districts with a value.
    set_by: tuple[tuple[str, float | None, float | None], ...] = ()
    districts: int = 0


def ipc_values(rows: Iterable[tuple]) -> dict[str, IpcValue]:
    """Each province's and district's values from (entity_id, level, parent_id, phase, km2) rows of the
    current-situation map, optionally with a sixth figure, the km2 without thin strips (ipc_place). A district's
    'worst' comes from its own area; a province's is the highest of its districts' (its own area only when none of
    its districts has a value)."""
    parts: dict[str, list[tuple[float, ...]]] = defaultdict(list)
    where: dict[str, tuple[int, str | None]] = {}
    for eid, level, parent, phase, a, *rest in rows:
        parts[eid].append((phase, a, rest[0] if rest else a))
        where[eid] = (int(level), parent)

    def own(s: IpcPlace) -> IpcValue:
        return IpcValue(s.mean, s.worst, s.left_out, False,
                        strips=tuple((p, s.area[p], s.area[p] / s.total) for p in s.strips),
                        worst_km2=s.area[s.worst], worst_share=s.area[s.worst] / s.total)

    out: dict[str, IpcValue] = {}
    by_province: dict[str | None, list[tuple[str, IpcValue]]] = defaultdict(list)
    for eid, pp in parts.items():
        s = ipc_place(pp) if where[eid][0] == 2 else None
        if s:
            out[eid] = own(s)
            by_province[where[eid][1]].append((eid, out[eid]))
    for eid, pp in parts.items():
        s = ipc_place(pp) if where[eid][0] == 1 else None
        if not s:
            continue
        ds = sorted(by_province.get(eid, []))
        if not ds:
            out[eid] = own(s)
            continue
        worst = max(v.worst for _, v in ds)
        left_out = tuple(sorted(p for p in s.area if p > worst))
        strip_km2: dict[int, float] = defaultdict(float)
        for _, v in ds:
            for p, km2, _share in v.strips:
                if p in left_out:
                    strip_km2[p] += km2
        out[eid] = IpcValue(s.mean, worst, left_out, True,
                            strips=tuple((p, strip_km2[p], None) for p in sorted(strip_km2)),
                            set_by=tuple((d, v.worst_km2, v.worst_share) for d, v in ds if v.worst == worst),
                            districts=len(ds))
    return out


def _km2(x: float) -> str:
    return f"{x:,.0f}" if x >= 10 else f"{x:.1f}"


def _percent(share: float) -> str:
    """A share as a percentage that never reads higher than it is: 0.9996 is '99', 0.0487 is '4.8'."""
    v = share * 100
    return f"{int(v)}" if v >= 10 else f"{int(v * 10) / 10:.1f}"


def ipc_notes(ps: date, pe: date, analysis: date, v: IpcValue,
              names: Mapping[str, str] | None = None) -> tuple[str, str]:
    """The notes of a place's 'total' and 'worst' values. names: district names for a province's note."""
    when = f"{ps:%B %Y}" if (ps.year, ps.month) == (pe.year, pe.month) else f"{ps:%B %Y} to {pe:%B %Y}"
    src = f"FEWS NET's map of the current situation, {when} (analysis of {analysis.day} {analysis:%B %Y})"
    share = f"{IPC_WORST_SHARE * 100:g} percent"
    wide = f"{IPC_STRIP_WIDTH_M / 1000:g} km"
    total = f"Mean phase over this place in {src}, weighted by area, not by population. Projections are not included."

    def phases(ps_: list[int]) -> str:
        return f"Phase {_join([str(p) for p in ps_])}"

    in_strips = [p for p, _, _ in v.strips]
    under = [p for p in v.left_out if p not in in_strips]
    one = len(under) == 1
    if v.from_districts:
        worst = (f"Highest of the worst phases of this province's districts in {src}. A district's worst phase is "
                 f"the highest that covers at least {share} of it, not counting thin strips less than {wide} wide. "
                 "Projections are not included.")
        if v.set_by and len(v.set_by) < v.districts:
            if len(v.set_by) <= IPC_NAMED_DISTRICTS:
                worst += f" Phase {v.worst} comes from " + _join([
                    f"{(names or {}).get(d, d)} district ({_km2(km2)} km2, {_percent(sh)} percent of it)"
                    if km2 is not None and sh is not None else f"{(names or {}).get(d, d)} district"
                    for d, km2, sh in v.set_by]) + "."
            else:
                worst += f" Phase {v.worst} is the worst phase of {len(v.set_by)} of its {v.districts} districts."
        if in_strips:
            many = len(in_strips) > 1
            worst += (f" {phases(in_strips)} {'reach' if many else 'reaches'} this province only in thin strips or "
                      f"in areas under {share} of a district, and {'are' if many else 'is'} not counted.")
        if under:
            worst += (f" {phases(under)} {'reaches' if one else 'reach'} this province only in strips under {share} "
                      f"of a district and {'is' if one else 'are'} not counted.")
    else:
        worst = (f"Highest phase that covers at least {share} of this place in {src}. Thin strips less than {wide} "
                 "wide do not count. Projections are not included.")
        if v.worst_km2 is not None and v.worst_share is not None and v.worst_share < IPC_SMALL_SHARE:
            worst += (f" Phase {v.worst} covers {_km2(v.worst_km2)} km2 here, {_percent(v.worst_share)} percent of "
                      "this place.")
        for p, km2, sh in v.strips:
            part = f"{_km2(km2)} km2 here" + (f" ({_percent(sh)} percent of this place)" if sh is not None else "")
            worst += (f" Phase {p} covers {part}, but without thin strips less than {wide} wide it covers less than "
                      f"{share}, so it is not counted.")
        if under:
            worst += (f" {phases(under)} {'covers' if one else 'cover'} less than {share} of this place and "
                      f"{'is' if one else 'are'} not counted.")
    return total, worst


def fetch_ipc(ctx: Ctx) -> list[Fetched]:
    return [download(ctx.dataset["url"], raw_path("fews", "ipc_af_2026-10-01.geojson"),
                     refresh=bool(ctx.dataset.get("refresh")))]


@connector("fews_ipc", fetch_ipc)
def load_ipc(ctx: Ctx) -> None:
    _indicators(ctx, "food_security")
    data = json.loads(ctx.file(".geojson").read_text())
    label, ps, pe, analysis = ipc_current_period(data["features"])
    with ctx.conn.cursor() as cur:
        for i, f in enumerate(data["features"]):
            p = f["properties"]
            ctx.stat("areas_" + ("current" if ipc_layer(p) == IPC_LAYER else "projection"))
            # A projection keeps its own layer and label, so the map ('ipc') draws the current situation only.
            cur.execute(
                """INSERT INTO geo.area (area_id, layer, value, label, attrs, geom, valid_from, valid_to, dataset_id,
                     version_id, verification_status)
                   VALUES (%s,%s,%s,%s,%s,ST_Multi(ST_CollectionExtract(ST_MakeValid(ST_SetSRID(
                     ST_GeomFromGeoJSON(%s),4326)),3)),%s,%s,%s,%s,'verified')
                   ON CONFLICT (area_id) DO UPDATE SET layer=EXCLUDED.layer, value=EXCLUDED.value,
                     label=EXCLUDED.label, geom=EXCLUDED.geom, attrs=EXCLUDED.attrs,
                     version_id=EXCLUDED.version_id, is_current=true""",
                (f"fews:{p['reporting_date']}:{p.get('scenario')}:{i}", ipc_layer(p), p["value"], ipc_label(p),
                 json.dumps(p), json.dumps(f["geometry"]), p.get("projection_start"), p.get("projection_end"),
                 ctx.dataset_id, ctx.version_id))
        # Areas of an earlier analysis are marked not current, after the upsert and by version stamp, so an
        # area that is still in the file is touched once and, if unchanged, leaves no history.
        cur.execute("UPDATE geo.area SET is_current=false WHERE dataset_id=%s AND is_current AND version_id<>%s",
                    (ctx.dataset_id, ctx.version_id))
        # Area of each current-situation phase in each province and district (geography only, not population), and
        # the same area without thin strips (IPC_STRIP_WIDTH_M): opened in metres, measured on the ellipsoid.
        rows = cur.execute(
            """SELECT b.entity_id, b.level, e.parent_id, a.value AS phase,
                      sum(ST_Area(ST_Intersection(a.geom, b.geom)::geography)) AS m2,
                      ST_Area(ST_Transform(ST_Buffer(ST_Buffer(ST_Transform(ST_Union(ST_CollectionExtract(
                          ST_Intersection(a.geom, b.geom), 3)), %s::int), -%s::float8), %s::float8),
                          4326)::geography) AS solid_m2
               FROM geo.boundary b JOIN geo.entity e ON e.entity_id = b.entity_id
               JOIN geo.area a ON a.dataset_id=%s AND a.is_current AND a.layer=%s AND ST_Intersects(a.geom, b.geom)
               WHERE b.is_primary AND b.level IN (1,2) GROUP BY b.entity_id, b.level, e.parent_id, a.value
               ORDER BY b.entity_id, a.value""",
            (IPC_METRIC_SRID, IPC_STRIP_WIDTH_M / 2, IPC_STRIP_WIDTH_M / 2, ctx.dataset_id, IPC_LAYER)).fetchall()
    not_phases = sorted({str(f["properties"].get("value")) for f in data["features"]
                         if ipc_layer(f["properties"]) == IPC_LAYER
                         and not (isinstance(f["properties"].get("value"), (int, float))
                                  and f["properties"]["value"] in IPC_PHASES)})
    if not_phases:
        ctx.finding("anomaly", "warning", "FEWS NET areas whose value is not an IPC phase are left out of the values",
                    values=not_phases)
    values = ipc_values((r["entity_id"], r["level"], r["parent_id"], float(r["phase"]), float(r["m2"] or 0) / 1e6,
                         float(r["solid_m2"] or 0) / 1e6) for r in rows)
    names = {k: u[1] for k, u in _v04_units(ctx).items()}
    common = dict(period_label=label, period_start=ps, period_end=pe, estimate_type="assessment",
                  confidence="medium", verification_status="verified", boundary_basis="COD-AB v04 (area overlay)")
    for eid, v in sorted(values.items()):
        if not v.from_districts and v.strips:
            ctx.stat("worst_strips_left_out")
        total_note, worst_note = ipc_notes(ps, pe, analysis, v, names)
        ctx.obs("food.ipc_phase", eid, round(v.mean, 2), notes=total_note, **common)
        ctx.obs("food.ipc_phase", eid, float(v.worst), disagg="worst", notes=worst_note, **common)
    ctx.stats["areas"] = len(data["features"])
