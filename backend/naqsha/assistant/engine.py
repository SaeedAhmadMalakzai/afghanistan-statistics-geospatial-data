"""Database-grounded assistant. No language model: it parses the question,
finds places and indicators in the database, and answers only with stored
values and their sources. When the database has nothing, it says so.

Every reply says what kind of answer it is (`kind`): value, rank, profile, compare, which (two districts share the
name), none (the database has no figure), noplace (a place it does not hold) or unknown (nothing matched).
"""
from __future__ import annotations

import re
from typing import Any

from ..api import db

# ------------------------------------------------------------------ letters

# Arabic-script letters that are written more than one way, folded to one form so that a question matches the keywords
# below and the place names however it is typed: the Arabic yeh and kaf, Pashto letters typed on a Dari keyboard (ګ as
# گ, ټ as ت, ډ as د, ړ as ر, ښ as ش, ږ as ژ, ڼ as ن, ې and ۍ as ی), Urdu forms, teh marbuta and the alef forms. Search
# folds the same letters in geo.norm (db/migrations/012_norm_pashto_letters.sql); tests/test_assistant.py checks that
# the two agree letter by letter.
LETTER_FOLDS = {"ي": "ی", "ى": "ی", "ې": "ی", "ۍ": "ی", "ئ": "ی", "ك": "ک", "ګ": "گ", "ټ": "ت", "ٹ": "ت", "ډ": "د",
                "ڈ": "د", "ړ": "ر", "ڑ": "ر", "ښ": "ش", "ږ": "ژ", "ڼ": "ن", "ة": "ه", "ۀ": "ه", "ھ": "ه", "ہ": "ه",
                "أ": "ا", "إ": "ا", "آ": "ا", "ؤ": "و"}
# Tatweel and the zero-width joiners are dropped, so "کم‌ترین" and "کمترین" are one word, as in geo.norm.
FOLD = str.maketrans({**LETTER_FOLDS, "ـ": None, "‌": None, "‍": None})
DIACRITICS = re.compile("[ً-ٰٟ]")
PUNCTUATION = str.maketrans({c: " " for c in "?!.,;:؟،؛٬«»()\"“”"})
DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def fold(s: str) -> str:
    """Lower case, one form per letter, no short vowels: what keywords and questions are compared in."""
    return DIACRITICS.sub("", s.lower().translate(FOLD))


def _text(q: str) -> str:
    """The question folded, punctuation as spaces, one space between words and one at each end, so a key can be
    matched as a whole word (" most ") or as the start of one ("health facilit")."""
    return f" {' '.join(fold(q).translate(PUNCTUATION).split())} "


def _folded(words) -> tuple[str, ...]:
    return tuple(fold(w) for w in words)


def _has_word(text: str, words: tuple[str, ...]) -> bool:
    return any(f" {w.strip()} " in text for w in words)


# ------------------------------------------------------------------ keywords

# Keyword -> indicator. Order matters: more specific phrases first. Matched inside the folded question, so a key may
# be the start of a word ("health facilit", "ښوونځ").
SYNONYMS: list[tuple[tuple[str, ...], str | None]] = [
    (_folded(k), i) for k, i in [
        (("beds per", "bed per", "beds per 10"), "health.beds_per_10k"),
        (("doctors per", "doctor per"), "health.doctors_per_100k"),
        (("schools per",), "edu.schools_per_100k"),
        (("facilities per", "health facilities per", "clinics per"), "health.facilities_per_100k"),
        (("girls", "female students", "دختران", "نجونې"), "edu.students_female_share"),
        (("pupil teacher", "students per teacher", "pupil-teacher"), "edu.pupil_teacher"),
        (("population density", "density", "تراکم", "ګڼوالی"), "pop.density"),
        (("urban share", "urbanisation", "urbanization"), "pop.urban_share"),
        (("urban population", "نفوس شهری"), "pop.urban"),
        (("rural population", "نفوس دهاتی"), "pop.rural"),
        (("nomad", "kuchi", "کوچی"), "pop.nomadic"),
        (("hospital beds", "beds", "بستر"), "health.beds"),
        (("hospital", "hospitals", "شفاخانه", "روغتون"), "health.hospitals"),
        (("comprehensive health", "chc"), "health.chc"),
        (("basic health", "bhc"), "health.bhc"),
        (("sub health", "shc"), "health.shc"),
        (("health facilit", "clinic", "کلینیک", "مراکز صحی", "مرکز صحی", "روغتیایي مرکز"), "health.public_facilities"),
        (("pharmac", "دواخانه", "درملتون"), "health.pharmacies"),
        (("doctor", "physician", "داکتر", "ډاکټر"), "health.doctors"),
        (("lab",), "health.labs"),
        (("under-five", "under five", "child mortality", "u5mr"), "health.u5mr"),
        (("infant mortality",), "health.imr"),
        (("maternal mortality",), "health.mmr"),
        (("life expectancy",), "health.life_expectancy"),
        (("vaccin", "immunis", "immuniz"), "health.vacc_basic"),
        (("school", "schools", "مکتب", "مکاتب", "ښوونځي", "ښوونځی"), "edu.schools"),
        (("student", "pupil", "شاگرد", "زده کوونکي"), "edu.students"),
        (("teacher", "معلم", "ښوونکي"), "edu.teachers"),
        (("enrolment", "enrollment"), "edu.ger_primary"),
        (("literacy", "سواد"), "edu.literacy_15_49_f"),
        (("wheat production", "wheat", "گندم", "غنم"), "agri.wheat_prod"),
        (("fruit",), "agri.fruit_prod"),
        (("road", "roads", "سرک", "سړک"), "transport.road_km"),
        (("earthquake", "quake", "زلزله", "زلزلې"), "hazard.quakes_m4"),
        (("flood", "disaster", "سیلاب", "حادثات طبیعی"), "hazard.disaster_incidents"),
        (("idp", "displaced", "بیجا", "بې ځایه"), "disp.idps"),
        (("refugee", "مهاجر", "کډوال"), "disp.refugees_abroad"),
        (("food insecurity", "ipc", "hunger", "food security", "ناامنی غذایی", "ناامنی حاد غذایی", "امنیت غذایی",
          "گرسنگی", "خوړو ناامن", "خوړو حادې ناامن", "خوراکي ناامن", "لوږه"), "food.ipc_phase"),
        (("ngo", "partner", "organisation", "organization", "humanitarian", "موسسه"), "org.partners"),
        (("electricity", "برق", "بریښنا"), "energy.electricity_hh"),
        (("internet",), "telecom.internet_users"),
        (("mobile phone",), "telecom.mobile_phone_hh"),
        (("gdp per capita", "income per"), "econ.gdp_pc_usd"),
        (("gdp",), "econ.gdp_usd"),
        (("inflation",), "econ.inflation"),
        (("unemployment",), "econ.unemployment"),
        (("exchange rate", " afghani ", " afghanis "), "econ.fx_afn_usd"),       # not the "afghani" inside "Afghanistan"
        # Trade: the national authority's own tables first; the World Bank's goods-and-services figures by their name.
        (("goods and services",), None),
        (("re-export", "reexport", "re export", "صادرات مجدد", "بیا صادرات"), "trade.reexports"),
        (("duty-free", "duty free"), "trade.duty_free_imports"),
        (("goods in transit", " transit ", "transit trade", "ترانزیت"), "trade.transit"),
        ((" export", "صادرات"), "trade.exports"),
        ((" imports", " import ", " imported", "واردات"), "trade.imports"),
        (("population", "people live", "how many people", "inhabitants", "نفوس", "جمعیت", "وګړي", " ولس "), "pop.total"),
    ]
]

# A rate per 100,000 or per 10,000 people, written in figures or words in any of the three languages (after DIGITS):
# "per 100,000", "در هر ۱۰۰ هزار نفر", "صد هزار", "په هرو ۱۰۰ زرو", "سلو زرو".
RATE_PATTERNS = {
    "100k": re.compile(r"(?<!\d)100 ?(?:000|k|هزار|زر|زره|زرو)(?![\d])|صد ?هزار|سلو? ?زرو?"),
    "10k": re.compile(r"(?<!\d)10 ?(?:000|k|هزار|زر|زره|زرو)(?![\d])|ده ?هزار|لسو? ?زرو?"),
}
RATES: dict[str, list[tuple[tuple[str, ...], str]]] = {
    "100k": [(_folded(k), i) for k, i in [
        (("doctor", "physician", "داکتر", "ډاکټر"), "health.doctors_per_100k"),
        (("school", "مکتب", "مکاتب", "ښوونځ"), "edu.schools_per_100k"),
        (("facilit", "clinic", "health", "hospital", "مراکز صحی", "مرکز صحی", "کلینیک", "شفاخانه", "روغتیا", "روغتون"),
         "health.facilities_per_100k"),
    ]],
    "10k": [(_folded(("bed", "بستر")), "health.beds_per_10k")],
}

# Whole words (or phrases) only: "most" is not inside "almost", nor the Pashto ډېر inside the Dari مدیر.
RANK_HI = _folded(("highest", "most", "largest", "biggest", "top", "maximum",
                   "بیشترین", "زیادترین", "بلندترین", "بزرگترین",
                   "تر ټولو ډېر", "تر ټولو زیات", "تر ټولو لوړ", "تر ټولو لوی", "ډېر", "ډېرو", "ډېرې", "زیاتره"))
RANK_LO = _folded(("lowest", "least", "smallest", "fewest", "minimum",
                   "کمترین", "پایینترین", "پائینترین", "کوچکترین",
                   "تر ټولو لږ", "تر ټولو کم", "تر ټولو ټیټ", "لږ", "لږو"))
# "Largest earthquakes": the events themselves, by magnitude, not a count of them.
SIZE_WORDS = _folded(("largest", "biggest", "strongest", "worst", "بزرگترین", "قویترین", "شدیدترین",
                      "تر ټولو لوی", "تر ټولو غښتلي", "تر ټولو سخت"))
COMPARE = _folded(("compare", " vs ", "versus", "difference between", "مقایسه", "پرتله"))
SOURCE_Q = _folded(("source", "where does", "how is", "how was", "calculated", "methodology", "منبع", "سرچینه"))
DISTRICT_WORDS = _folded(("district", "districts", "ولسوالی", "ولسوالۍ", "ولسوالیو"))
PROVINCE_WORDS = _folded(("province", "provinces", "ولایت", "ولایات", "ولایتونو"))
QUAKES = "hazard.quakes_m4"
AR = re.compile(r"[؀-ۿ]")

T = {
    "en": dict(value="{ind} in {place}: {val} ({period}). Source: {src}, {tier}, {status}.",
               none="This site's database has no value for {ind} in {place}.",
               none_level="This site's database has no values by {units} for {ind} in {place}.",
               which="More than one district has that name: {options}. Ask again with the province.",
               noplace=("I could not find a place called \"{name}\" in Afghanistan, so I have not given a number. "
                        "This site covers Afghanistan's provinces and districts."),
               unknown=("I answer only from this site's database and could not match this question to a place or an "
                        "indicator I hold. Try a province or district name with a topic, for example "
                        "'hospitals in Herat' or 'which province has the most schools'."),
               rank_hi="Highest {ind} among {n} {units}: {items}.", rank_lo="Lowest {ind} among {n} {units}: {items}.",
               rank_hi_in="Highest {ind} among the {n} {units} of {place}: {items}.",
               rank_lo_in="Lowest {ind} among the {n} {units} of {place}: {items}.",
               quakes="Largest earthquakes recorded in {place}: {items}.",
               alt="Other sources: {items}.", provinces="provinces", districts="districts",
               profile="{place}: {facts}.", source_one="Source: {src}."),
    "prs": dict(value="{ind} در {place}: {val} ({period}). منبع: {src}، {tier}، {status}.",
                none="در دیتابیس این سایت برای {ind} در {place} ارقامی موجود نیست.",
                none_level="در دیتابیس این سایت برای {ind} در {place} ارقامی در سطح {units} موجود نیست.",
                which="چند ولسوالی به این نام وجود دارد: {options}. لطفاً ولایت را هم بنویسید.",
                noplace="جایی به نام «{name}» در افغانستان پیدا نشد، بنابراین رقمی ارائه نکردم.",
                unknown=("من فقط از دیتابیس این سایت پاسخ می‌دهم و نتوانستم این سؤال را با یک مکان یا شاخص تطبیق دهم. "
                         "مثلاً بنویسید: «شفاخانه‌ها در هرات»."),
                rank_hi="بیشترین {ind} در میان {n} {units}: {items}.", rank_lo="کمترین {ind} در میان {n} {units}: {items}.",
                rank_hi_in="بیشترین {ind} در میان {n} {units} {place}: {items}.",
                rank_lo_in="کمترین {ind} در میان {n} {units} {place}: {items}.",
                quakes="بزرگترین زلزله‌های ثبت‌شده در {place}: {items}.",
                alt="منابع دیگر: {items}.", provinces="ولایت", districts="ولسوالی", profile="{place}: {facts}.",
                source_one="منبع: {src}."),
    "ps": dict(value="{ind} په {place} کې: {val} ({period}). سرچینه: {src}، {tier}، {status}.",
               none="د دې سایټ په ډیټابیس کې په {place} کې د {ind} لپاره ارقام نشته.",
               none_level="د دې سایټ په ډیټابیس کې په {place} کې د {ind} لپاره د {units} په کچه ارقام نشته.",
               which="څو ولسوالۍ همدا نوم لري: {options}. مهرباني وکړئ ولایت هم ولیکئ.",
               noplace="په افغانستان کې د «{name}» په نوم ځای ونه موندل شو، نو هېڅ شمېره مې ورنکړه.",
               unknown=("زه یوازې د دې سایټ له ډیټابیس ځواب ورکوم او دا پوښتنه مې له کوم ځای یا شاخص سره سمه نه کړه. "
                        "د بېلګې په توګه: «په هرات کې روغتونونه»."),
               rank_hi="تر ټولو ډیر {ind} په {n} {units} کې: {items}.", rank_lo="تر ټولو لږ {ind} په {n} {units} کې: {items}.",
               rank_hi_in="تر ټولو ډیر {ind} د {place} په {n} {units} کې: {items}.",
               rank_lo_in="تر ټولو لږ {ind} د {place} په {n} {units} کې: {items}.",
               quakes="په {place} کې تر ټولو لویې ثبت شوې زلزلې: {items}.",
               alt="نورې سرچینې: {items}.", provinces="ولایتونو", districts="ولسوالیو", profile="{place}: {facts}.",
               source_one="سرچینه: {src}."),
}
STATUS = {"en": {"verified": "verified", "provisional": "provisional", "unverified": "unverified"},
          "prs": {"verified": "تأیید شده", "provisional": "موقت", "unverified": "تأیید ناشده"},
          "ps": {"verified": "تایید شوی", "provisional": "لنډمهاله", "unverified": "نا تایید شوی"}}
# A source's tier as the site writes it (web/src/i18n.ts tier1 to tier4); tests/test_assistant.py keeps the two equal.
TIER_WORDS = {"en": {1: "Government statistics", 2: "International agencies", 3: "Research and modelled data",
                     4: "Open and volunteer data"},
              "prs": {1: "احصائیه‌های دولتی", 2: "نهادهای بین‌المللی", 3: "تحقیقات و ارقام مدل‌شده", 4: "ارقام باز و داوطلبانه"},
              "ps": {1: "دولتي احصایې", 2: "نړیوال بنسټونه", 3: "څېړنې او ماډل شوي ارقام", 4: "خلاص او رضاکارانه ارقام"}}
# A unit in Dari and Pashto, as the site writes it (web/src/lib.ts UNITS, drafts); tests/test_assistant.py keeps the two
# equal. A unit missing here stays in English.
UNIT_WORDS = {
    "people": ("نفر", "تنه"), "%": ("٪", "٪"), "years": ("سال", "کاله"), "km": ("کیلومتر", "کیلومتره"), "tonnes": ("تن", "ټنه"),
    "hectares": ("هکتار", "هکتاره"), "thousand hectares": ("هزار هکتار", "زره هکتاره"), "facilities": ("مرکز", "مرکزونه"),
    "beds": ("بستر", "بسترې"), "doctors": ("داکتر", "ډاکټران"), "schools": ("مکتب", "ښوونځي"),
    "students": ("شاگرد", "زده کوونکي"), "teachers": ("معلم", "ښوونکي"), "events": ("رویداد", "پېښې"),
    "incidents": ("حادثه", "پېښې"), "organisations": ("موسسه", "موسسې"), "features": ("مورد", "توکي"),
    "pharmacies": ("دواخانه", "درملتونونه"), "people per km²": ("نفر در کیلومتر مربع", "تنه په هر کیلومتر مربع"),
    "per 10,000": ("در ۱۰٬۰۰۰", "په ۱۰٬۰۰۰ کې"), "per 100,000": ("در ۱۰۰٬۰۰۰", "په ۱۰۰٬۰۰۰ کې"),
    "per 1,000 live births": ("در ۱۰۰۰ تولد زنده", "په ۱۰۰۰ ژوندیو زیږونونو کې"),
    "km per 100 km²": ("کیلومتر در ۱۰۰ کیلومتر مربع", "کیلومتره په ۱۰۰ کیلومتر مربع کې"),
    "children per woman": ("طفل برای هر زن", "ماشومان په هره ښځه"), "million AFN": ("میلیون افغانی", "میلیون افغانۍ"),
    "thousand tonnes": ("هزار تن", "زره ټنه"), "million m³": ("میلیون متر مکعب", "میلیون متر مکعب"),
    "thousand m³": ("هزار متر مکعب", "زره متر مکعب"), "carats": ("قیراط", "قیراطه"), "companies": ("شرکت", "شرکتونه"),
    "projects": ("پروژه", "پروژې"), "records": ("ثبت", "ثبتونه"), "m": ("متر", "متره"), "km²": ("کیلومتر مربع", "کیلومتر مربع"),
    "kg per hectare": ("کیلوگرام فی هکتار", "کیلوګرامه په هکتار کې"), "animals": ("حیوان", "حیوانات"),
    "post offices": ("دفتر پستی", "پوستي دفترونه"), "lines": ("خط", "لینونه"), "thousand AFN": ("هزار افغانی", "زره افغانۍ"),
    "US$": ("دالر امریکایی", "امریکايي ډالر"), "AFN": ("افغانی", "افغانۍ"), "kg": ("کیلوگرام", "کیلوګرامه"),
    "per 1,000 people": ("در ۱۰۰۰ نفر", "په ۱۰۰۰ تنو کې"), "per 100 people": ("در ۱۰۰ نفر", "په ۱۰۰ تنو کې"),
    "per 100,000 live births": ("در ۱۰۰٬۰۰۰ تولد زنده", "په ۱۰۰٬۰۰۰ ژوندیو زیږونونو کې"),
    "% of population": ("٪ نفوس", "٪ نفوس"), "% of total": ("٪ مجموع", "٪ ټولټال"),
    "households": ("خانوار", "کورنۍ"), "cooperatives": ("کوپراتیف", "کوپراتیفونه"), "index": ("شاخص", "شاخص"),
    "IPC phase": ("مرحله", "پړاو"), "ratio": ("نسبت", "نسبت"),
}
# Between the items of a list, and between the parts of one item.
LIST_SEP = {"en": "; ", "prs": "؛ ", "ps": "؛ "}
COMMA = {"en": ", ", "prs": "، ", "ps": "، "}


# The same words the web app uses for large numbers (web/src/format.ts).
BIG = {"en": ("million", "billion"), "prs": ("میلیون", "میلیارد"), "ps": ("میلیونه", "میلیارده")}
# Dari and Pashto figures in the reader's digits, with the Arabic separators, as the site writes them (Intl fa-AF).
FA_NUMERALS = str.maketrans("0123456789,.", "۰۱۲۳۴۵۶۷۸۹٬٫")


def _fmt(v: float | None, decimals: int = 0, lang: str = "en") -> str:
    if v is None:
        return "-"
    million, billion = BIG.get(lang, BIG["en"])
    if abs(v) >= 1e9:
        text = f"{v / 1e9:,.2f} {billion}"
    elif abs(v) >= 1e6 and decimals == 0:
        text = f"{v / 1e6:,.2f} {million}"
    else:
        text = f"{v:,.{decimals}f}"
    return text if lang == "en" else text.translate(FA_NUMERALS)


def _count(n: int, lang: str) -> str:
    """A whole count inside a sentence ("34 provinces"), in the reader's digits."""
    return str(n) if lang == "en" else str(n).translate(FA_NUMERALS)


def _value(v: float, decimals: int, unit: str, lang: str) -> str:
    """A figure with its unit in the answer's language: "2.43 million" (people are understood), "41.0%", "۱٬۳۱۲ داکتر"."""
    text = _fmt(v, decimals, lang)
    if unit == "people" or not unit:
        return text
    if unit == "%":
        return f"{text}{'%' if lang == 'en' else '٪'}"
    words = UNIT_WORDS.get(unit)
    return f"{text} {words[0 if lang == 'prs' else 1] if words and lang != 'en' else unit}"


def _tier(tier: int | None, lang: str) -> str:
    return TIER_WORDS[lang].get(tier or 0, "")


def _lang(q: str, requested: str | None) -> str:
    if requested in ("en", "prs", "ps"):
        return requested
    if AR.search(q):
        # Letters only Pashto uses, or the Pashto genitive particle "د" standing alone.
        return "ps" if re.search(r"[ټډړږښګڼۍېځڅ]|(?:^|\s)د\s", q) else "prs"
    return "en"


def find_places(c, q: str, prefer_district: bool = False) -> tuple[list[dict], list[list[dict]]]:
    """Place names that appear as whole words in the question (longest match first).

    Returns (places, ambiguous). Candidates for the same words are grouped; a province beats its
    same-named district unless the question says "district". When two districts share the name, the one
    inside a province the question also names wins; if none does, the group is returned as ambiguous."""
    rows = c.execute(
        """WITH qq AS (SELECT ' ' || geo.norm(%s) || ' ' AS t)
           SELECT DISTINCT ON (e.entity_id) e.entity_id, e.level, e.name_en, e.name_prs, coalesce(e.name_ps, e.name_prs) name_ps,
                  e.parent_id, pe.name_en parent_en, pe.name_prs parent_prs, coalesce(pe.name_ps, pe.name_prs) parent_ps,
                  length(n.norm) len, position(' ' || n.norm || ' ' IN qq.t) pos, n.name_type = 'official' official
           FROM geo.entity_name n JOIN geo.entity e USING (entity_id) LEFT JOIN geo.entity pe ON pe.entity_id = e.parent_id, qq
           WHERE length(n.norm) >= 3 AND position(' ' || n.norm || ' ' IN qq.t) > 0
           ORDER BY e.entity_id, len DESC, official DESC""", (q,)).fetchall()
    if not rows:
        return [], []
    rows.sort(key=lambda r: (-r["len"], -r["level"] if prefer_district else r["level"], r["entity_id"]))
    groups: list[tuple[set[int], list[dict]]] = []
    for r in rows:
        span = set(range(r["pos"], r["pos"] + r["len"]))
        for g_span, members in groups:
            if span & g_span:
                members.append(r)
                break
        else:
            groups.append((span, [r]))
    named_provinces = {m["entity_id"] for _, members in groups for m in members if m["level"] == 1}
    picked: list[tuple[dict, list[dict]]] = []
    ambiguous: list[list[dict]] = []
    for _, members in groups:
        best = members[0]
        same = [m for m in members if m["level"] == best["level"] and m["len"] == best["len"]]
        if len(same) > 1 and best["level"] == 2:
            # Official names beat former and alternative ones (Dand was once called Kandahar).
            same = [m for m in same if m["official"]] or same
            inside = [m for m in same if m["parent_id"] in named_provinces]
            if len(same) == 1:
                best = same[0]
            elif len(inside) == 1:
                best = inside[0]
            else:
                ambiguous.append(same)
                continue
        picked.append((best, members))
    # "Nawa district in Ghazni": "Ghazni" is the province that qualifies Nawa, not Ghazni district.
    out = []
    for best, members in picked:
        if best["level"] == 2:
            qualifies = {o["parent_id"] for o, _ in picked if o is not best and o["level"] == 2}
            best = next((m for m in members if m["level"] == 1 and m["entity_id"] in qualifies), best)
        out.append(best)
    out.sort(key=lambda r: r["pos"])   # answer in the order the question names them
    return out, ambiguous


SERVICES = (("export", "econ.exports_usd"), ("import", "econ.imports_usd"))


def find_indicator(q: str) -> str | None:
    low = _text(q)
    rate = next((k for k, p in RATE_PATTERNS.items() if p.search(low.translate(DIGITS))), None)
    if rate:   # "health facilities per 100,000 people", "مراکز صحی در هر ۱۰۰ هزار نفر"
        hit = next((iid for keys, iid in RATES[rate] if any(k in low for k in keys)), None)
        if hit:
            return hit
    for keys, iid in SYNONYMS:
        if not any(k in low for k in keys):
            continue
        if iid is None:                                # "goods and services": the World Bank's wider figure
            return next((wide for word, wide in SERVICES if word in low), None)
        return iid
    return None


# ------------------------------------------------------------------ places it does not hold

# "... of Atlantis", "... in New York": a capitalised name after a preposition that matched no place we hold.
NAMED_PLACE = re.compile(r"\b(?:of|in|for|at)\s+((?:[A-Z][\w'-]+)(?:\s+[A-Z][\w'-]+){0,2})")
NATIONAL = {"afghanistan", "the country", "afghan"}
# Where a Dari or Pashto question names a place: after "در" (in), inside "په ... کې" (in), or next to the word for a
# province, district or city. A word there that is neither a place we hold nor a word of the question's own is taken as
# the name of a place we do not hold.
FA_IN = fold("در")
PS_IN, PS_IN_END = fold("په"), fold("کې")
PLACE_KIND_WORDS = set(_folded(("ولایت", "ولایات", "ولایتونو", "ولسوالی", "ولسوالۍ", "ولسوالیو", "ولسوالیها", "ولسوالیهای",
                                "شهر", "ښار", "ښاروالۍ", "شاروالی")))
STOP_WORDS = set(_folded((
    # Dari
    "در", "هر", "از", "به", "با", "و", "که", "را", "این", "آن", "چه", "چند", "چقدر", "کدام", "کجا", "است", "هست", "هستند",
    "دارد", "دارند", "تعداد", "نفر", "مردم", "کشور", "افغانستان", "کل", "همه", "تمام", "سال", "ماه", "سطح", "میان", "بین",
    "مورد", "باره", "درباره", "فی", "ازای", "نسبت", "چگونه", "چطور", "شده", "شد", "می", "میشود", "وجود", "زندگی", "میکنند",
    "کنند", "کند", "یک", "ملی", "عمومی",
    # Pashto
    "په", "کې", "د", "له", "سره", "او", "کوم", "کومه", "کومو", "څومره", "څو", "څه", "دی", "ده", "دي", "لري", "کوي", "شوي",
    "شوی", "هېواد", "ټول", "ټولو", "خلک", "کسان", "کسانو", "تنه", "تنو", "هرو", "هره", "زرو", "زره", "سلو", "ژوند", "ته",
    "تر", "چې", "یو", "دا", "هغه", "کال", "شمېر", "شمیر", "ملي", "عامه",
)))
# Every word of every keyword above: a word of the question's topic is not a place name.
TOPIC_WORDS = {w for keys in [k for k, _ in SYNONYMS] + [k for r in RATES.values() for k, _ in r]
               for key in keys for w in key.split()}
VOCABULARY = STOP_WORDS | PLACE_KIND_WORDS | TOPIC_WORDS | {
    w for keys in (RANK_HI, RANK_LO, SIZE_WORDS, COMPARE, SOURCE_Q, DISTRICT_WORDS, PROVINCE_WORDS)
    for key in keys for w in key.split()}
# A topic word with another ending ("ښوونځیو" for the key "ښوونځ"). Short words are left out: a place name may start
# with one ("سالنگ" with "سال").
TOPIC_STEMS = tuple(w for w in TOPIC_WORDS if len(w) >= 4 and AR.search(w))


def _known_word(w: str) -> bool:
    """A word of the question's own (a keyword, a function word, a figure), not a name."""
    return not AR.search(w) or w.translate(DIGITS).isdigit() or w in VOCABULARY or w.startswith(TOPIC_STEMS)


def _unmatched_place_fa(q: str) -> str | None:
    """A Dari or Pashto question's place name that matched no place we hold ("نفوس در پاریس", "په پاریس کې نفوس")."""
    raw = q.translate(PUNCTUATION).split()
    words = [fold(w) for w in raw]
    spans: list[list[int]] = []
    for i, w in enumerate(words):
        if w == FA_IN and i + 1 < len(words):
            spans.append([i + 1])
        if w in PLACE_KIND_WORDS:
            spans += [[j] for j in (i - 1, i + 1) if 0 <= j < len(words)]
        if w == PS_IN:
            end = next((j for j in range(i + 2, min(i + 5, len(words))) if words[j] == PS_IN_END), None)
            if end:
                spans.append(list(range(i + 1, end)))
    for span in spans:
        unknown = [j for j in span if not _known_word(words[j])]
        if unknown:
            return " ".join(raw[j] for j in unknown)
    return None


def _unmatched_place(q: str) -> str | None:
    """The name of a place the question asks about that is clearly not one we hold, in any of the three languages."""
    for m in NAMED_PLACE.finditer(q):
        name = m.group(1).strip()
        if name.lower() not in NATIONAL and not name.isupper():   # skip acronyms such as GDP, IPC
            return name
    return _unmatched_place_fa(q) if AR.search(q) else None


# ------------------------------------------------------------------ names

def _mid_sentence(name: str) -> str:
    """'Hospital beds per 10,000' reads 'hospital beds ...' inside a sentence; acronyms (IPC, GDP) stay as they are."""
    return name[0].lower() + name[1:] if len(name) > 1 and name[0].isupper() and name[1].islower() else name


def _ind_name(ind: dict, lang: str) -> str:
    return (ind.get(f"name_{lang}") if lang != "en" else None) or ind["name_en"]


def _place_name(p: dict, lang: str) -> str:
    return (p.get(f"name_{lang}") if lang != "en" else None) or p["name_en"]


def _place_label(p: dict, lang: str) -> str:
    """Districts carry their province ("Nawa, Helmand"): eleven district names occur twice."""
    if p.get("level") == 2 and p.get("parent_en"):
        parent = (p.get(f"parent_{lang}") if lang != "en" else None) or p["parent_en"]
        return f"{_place_name(p, lang)}{COMMA[lang]}{parent}"
    return _place_name(p, lang)


NATIONAL_PLACE = dict(entity_id="AF", level=0, name_en="Afghanistan", name_prs="افغانستان", name_ps="افغانستان",
                      parent_id=None)


def _reply(kind: str, lang: str, text: str, facts: list | None = None, citations: list | None = None,
           action: dict | None = None) -> dict[str, Any]:
    return dict(kind=kind, lang=lang, answer=text, facts=facts or [], citations=citations or [], action=action)


# ------------------------------------------------------------------ the answer

def answer(q: str, lang: str | None = None) -> dict[str, Any]:
    q = q.strip()[:300]
    lang = _lang(q, lang)
    t = T[lang]
    low = _text(q)
    with db.conn() as c:
        wants_district = any(w in low for w in DISTRICT_WORDS)
        is_hi = _has_word(low, RANK_HI)
        is_lo = _has_word(low, RANK_LO)
        places, ambiguous = find_places(c, q, prefer_district=wants_district and not (is_hi or is_lo))
        is_compare = any(w in low for w in COMPARE)
        if not is_compare:
            # "Nawa, Helmand": the province only says which Nawa is meant. (A province and its same-named
            # capital district match the same words and were already reduced to one by find_places.)
            parents = {p["parent_id"] for p in places if p["level"] == 2}
            places = [p for p in places if not (p["level"] == 1 and p["entity_id"] in parents)]
        if ambiguous:
            # Two districts share this name and the question does not say which: ask, never guess.
            options = LIST_SEP[lang].join(_place_label(o, lang) for o in ambiguous[0])
            return _reply("which", lang, t["which"].format(options=options))
        iid = find_indicator(q)
        ind = c.execute("SELECT * FROM stat.indicator WHERE indicator_id=%s", (iid,)).fetchone() if iid else None
        if ind:
            # "Population of Afghanistan": a topic with no province or district is answered for the whole country.
            places = [p for p in places if p["level"] > 0]
        if not places and (missing := _unmatched_place(q)):
            # A place we do not hold is never answered with the national figure.
            return _reply("noplace", lang, t["noplace"].format(name=missing))
        # "Largest earthquakes in Badakhshan": the events by magnitude, in the place named or in the whole country.
        quakes = bool(ind and ind["indicator_id"] == QUAKES and _has_word(low, SIZE_WORDS) and len(places) <= 1)
        # A ranking question about one district ("most schools in Spin Boldak") is answered with its own figure.
        ranking = bool(ind and (is_hi or is_lo) and len(places) <= 1 and not (places and places[0]["level"] == 2))
        if not (quakes or ranking):
            return _value_or_profile(c, q, lang, t, low, places, ind)
    # Ranking runs after the connection above is returned: rank() takes its own from the pool.
    if quakes:
        return _quake_answer(ind, places[0] if places else None, lang, t)
    reply = _rank_answer(ind, places, is_hi, low, lang, t)
    if reply["kind"] == "none" and places and not wants_district:
        # "Most schools in Herat" where no district has a figure: the province's own figure, not a blank.
        with db.conn() as c:
            return _value_or_profile(c, q, lang, t, low, places, ind)
    return reply


def _rank_answer(ind: dict, places: list[dict], is_hi: bool, low: str, lang: str, t: dict) -> dict[str, Any]:
    from fastapi import HTTPException

    from ..api.public import rank as rank_api
    named = places[0] if places and places[0]["level"] == 1 else None
    # A named province is ranked by its districts ("highest population in Herat"), unless the question asks for
    # provinces; "which district" ranks districts, in the named province if there is one.
    level = 2 if any(w in low for w in DISTRICT_WORDS) or (named and not any(w in low for w in PROVINCE_WORDS)) else 1
    parent_place = named if level == 2 else None
    parent = parent_place["entity_id"] if parent_place else None
    where = _place_name(parent_place, lang) if parent_place else _place_name(NATIONAL_PLACE, lang)
    units = t["districts" if level == 2 else "provinces"]
    none = _reply("none", lang, t["none_level"].format(ind=_ind_name(ind, lang), place=where, units=units))
    try:
        rk = rank_api(ind["indicator_id"], level=level, parent=parent)
    except HTTPException as exc:
        if exc.status_code == 404:   # no dataset at this level
            return none
        raise
    items = [i for i in rk["items"] if i["value"] is not None]
    if not items:
        return none
    items = items if is_hi else list(reversed(items))
    top = items[:5]
    p = rk["provenance"] or {}
    provinces = _province_names(lang) if level == 2 and not parent else {}
    listing = LIST_SEP[lang].join(
        f"{_place_name(i, lang)}{COMMA[lang] + provinces[i['parent_id']] if i.get('parent_id') in provinces else ''} "
        f"{_value(i['value'], ind['decimals'], ind['unit'], lang)}" for i in top)
    key = ("rank_hi" if is_hi else "rank_lo") + ("_in" if parent_place else "")
    text = t[key].format(ind=_mid_sentence(_ind_name(ind, lang)), n=_count(len(items), lang), units=units,
                         place=where, items=listing)
    text += f" ({p.get('period')}{LIST_SEP[lang]}{p.get('source')})"
    citation = dict(dataset_id=p.get("dataset_id"), dataset=p.get("dataset"), source=p.get("source"),
                    tier=p.get("tier"), url=p.get("url"))
    return _reply("rank", lang, text,
                  facts=[dict(entity_id=i["entity_id"], name=i["name_en"], value=i["value"], unit=ind["unit"],
                              period=p.get("period"), dataset_id=p.get("dataset_id")) for i in top],
                  citations=[citation],
                  action=dict(type="choropleth", indicator=ind["indicator_id"], level=level,
                              focus=parent, highlight=[i["entity_id"] for i in top]))


def _quake_answer(ind: dict, place: dict | None, lang: str, t: dict) -> dict[str, Any]:
    """The largest earthquakes recorded in a province or district (or the whole country), by magnitude: the events
    themselves, each with its date, from the earthquake catalogue the map draws."""
    col = {1: "adm1_id", 2: "adm2_id"}.get(place["level"]) if place else None
    where = f"AND e.{col} = %(e)s" if col else "AND e.adm1_id IS NOT NULL"
    rows = db.rows(f"""SELECT e.event_id, e.occurred_at, e.magnitude::float8 mag, e.adm1_id, e.adm2_id, e.dataset_id,
                              d.title dataset_title, s.name source_name, s.tier, d.url
                       FROM geo.event e JOIN meta.dataset d USING (dataset_id) JOIN meta.source s ON s.source_id = d.source_id
                       WHERE e.kind = 'earthquake' {where}
                       ORDER BY e.magnitude DESC, e.occurred_at DESC LIMIT 5""", {"e": place["entity_id"] if place else None})
    label = _place_label(place, lang) if place else _place_name(NATIONAL_PLACE, lang)
    if not rows:
        return _reply("none", lang, t["none"].format(ind=_ind_name(ind, lang), place=label))
    items = LIST_SEP[lang].join(f"M{_fmt(r['mag'], 1, lang)} ({r['occurred_at'].date().isoformat()})" for r in rows)
    sources = {r["dataset_id"]: r for r in rows}
    text = t["quakes"].format(place=label, items=items) + f" ({LIST_SEP[lang].join(r['source_name'] for r in sources.values())})"
    action = (dict(type="focus", entity_id=place["entity_id"], indicator=QUAKES, overlay="earthquakes") if place
              else dict(type="choropleth", indicator=QUAKES, level=1, overlay="earthquakes"))
    return _reply("rank", lang, text,
                  facts=[dict(event_id=r["event_id"], entity_id=r["adm2_id"] or r["adm1_id"], value=r["mag"], unit="magnitude",
                              period=r["occurred_at"].date().isoformat(), dataset_id=r["dataset_id"]) for r in rows],
                  citations=[dict(dataset_id=r["dataset_id"], dataset=r["dataset_title"], source=r["source_name"],
                                  tier=r["tier"], url=r["url"]) for r in sources.values()],
                  action=action)


def _province_names(lang: str) -> dict[str, str]:
    rows = db.rows("SELECT entity_id, name_en, name_prs, coalesce(name_ps, name_prs) name_ps FROM geo.entity WHERE level=1")
    return {r["entity_id"]: _place_name(r, lang) for r in rows}


# The figures a place's short profile names, in this order; a comparison of two places names fewer.
PROFILE = ["pop.total", "pop.density", "health.hospitals", "edu.schools", "org.partners", "hazard.quakes_m4", "food.ipc_phase"]
COMPARED = ["pop.total", "pop.density", "edu.schools", "health.public_facilities"]


def _value_or_profile(c, q: str, lang: str, t: dict, low: str, places: list[dict], ind: dict | None) -> dict[str, Any]:
    facts: list[dict] = []
    citations: dict[str, dict] = {}

    def cite(r: dict) -> None:
        citations[r["dataset_id"]] = dict(dataset_id=r["dataset_id"], dataset=r["dataset_title"],
                                          source=r["source_name"], tier=r["tier"], url=r["source_url"])

    is_compare = any(w in low for w in COMPARE)
    # 2. Value / comparison questions
    if ind:
        targets = places or [NATIONAL_PLACE]
        lines = []
        for p in targets[:6]:
            rows = c.execute("SELECT * FROM stat.v_obs WHERE entity_id=%s AND indicator_id=%s AND disagg='total' "
                             "ORDER BY pref_rank, tier, period_end DESC", (p["entity_id"], ind["indicator_id"])).fetchall()
            if not rows:
                lines.append(t["none"].format(ind=_ind_name(ind, lang), place=_place_label(p, lang)))
                continue
            h = rows[0]
            cite(h)
            lines.append(t["value"].format(ind=_ind_name(ind, lang), place=_place_label(p, lang),
                                           val=_value(float(h["value"]), ind["decimals"], ind["unit"], lang),
                                           period=h["period_label"], src=h["source_name"], tier=_tier(h["tier"], lang),
                                           status=STATUS[lang][h["verification_status"]]))
            facts.append(dict(entity_id=p["entity_id"], name=p["name_en"], value=float(h["value"]), unit=ind["unit"],
                              period=h["period_label"], dataset_id=h["dataset_id"], status=h["verification_status"]))
            others = []
            seen = {h["dataset_id"]}
            for r in rows[1:]:
                if r["dataset_id"] in seen:
                    continue
                seen.add(r["dataset_id"])
                cite(r)
                others.append(f"{r['source_name']} {_value(float(r['value']), ind['decimals'], ind['unit'], lang)} ({r['period_label']})")
            if others:
                lines.append(t["alt"].format(items=LIST_SEP[lang].join(others[:3])))
            if h["notes"] and lang == "en":
                lines.append(h["notes"])
        if any(w in low for w in SOURCE_Q) and ind["derivation"]:
            lines.append(f"Method: {ind['derivation']}")
        action = (dict(type="focus", entity_id=targets[0]["entity_id"], indicator=ind["indicator_id"])
                  if places else dict(type="choropleth", indicator=ind["indicator_id"], level=1))
        kind = "value" if facts else "none"
        if len(places) > 1 or is_compare:
            action = dict(type="compare", ids=[p["entity_id"] for p in targets[:6]], indicator=ind["indicator_id"])
            kind = "compare" if facts else "none"
        return _reply(kind, lang, " ".join(lines), facts, list(citations.values()), action if facts else None)
    # 3. Places without a topic: a short profile of one, or two side by side ("Compare Kabul and Kandahar")
    if places:
        compared = places[:2] if len(places) > 1 else []
        ids = COMPARED if compared else PROFILE
        found = [(p, c.execute(
            """SELECT h.*, i.name_en ind_en, i.name_prs ind_prs, i.name_ps ind_ps, i.unit, i.decimals FROM stat.v_headline h
               JOIN stat.indicator i USING (indicator_id)
               WHERE h.entity_id=%s AND h.disagg='total' AND h.indicator_id = ANY(%s)
               ORDER BY array_position(%s::text[], h.indicator_id)""", (p["entity_id"], ids, ids)).fetchall())
                 for p in compared or places[:1]]
        # One publisher for every figure is named once, at the end; several are named figure by figure.
        sources = {r["source_name"] for _, rows in found for r in rows}
        lines = []
        for p, rows in found:
            parts = []
            for r in rows:
                cite(r)
                name = r.get(f"ind_{lang}") if lang != "en" else None
                said = r["period_label"] if len(sources) == 1 else f"{r['period_label']}{COMMA[lang]}{r['source_name']}"
                parts.append(f"{name or r['ind_en']} {_value(float(r['value']), r['decimals'], r['unit'], lang)} ({said})")
                facts.append(dict(entity_id=p["entity_id"], indicator_id=r["indicator_id"], value=float(r["value"]),
                                  unit=r["unit"], period=r["period_label"], dataset_id=r["dataset_id"]))
            lines.append(t["profile"].format(place=_place_label(p, lang), facts=LIST_SEP[lang].join(parts)) if parts else
                         t["none"].format(ind="-", place=_place_label(p, lang)))
        if len(sources) == 1:
            lines.append(t["source_one"].format(src=next(iter(sources))))
        if compared:
            return _reply("compare" if facts else "none", lang, " ".join(lines), facts, list(citations.values()),
                          dict(type="compare", ids=[p["entity_id"] for p in compared]))
        return _reply("profile" if facts else "none", lang, " ".join(lines), facts, list(citations.values()),
                      dict(type="focus", entity_id=places[0]["entity_id"]))
    return _reply("unknown", lang, t["unknown"])
