"""Sites this atlas never shows.

The brief rules out military, police, intelligence and diplomatic locations, prisons, and the parts of
the power and telecom networks that are not public knowledge. OpenStreetMap marks some of them with a
tag and many only by name (a security directorate is often just office=government), so everything taken
from OpenStreetMap passes both checks before it is stored: point features, road and river names, and the
labels of the basemap. A feature an earlier load stored is removed when a check starts to match it.

The rule prefers leaving out a civil site to showing a security site.

Limits. A word list is never complete: a site that mappers neither tagged nor named for what it is, or
named with a word this file does not know, is not recognised. Names are read in English, Dari and Pashto,
with a short list for Arabic, Urdu, Hindi, Russian, Chinese and four European languages.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

from .framework import fold

# Loads record this id. When the rule changes, stored data is judged again (see reapply.py).
RULE_ID = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]

# ----------------------------------------------------------------------------------------- tags
# (key, value); a value of None means any value of that key. Keys and values are compared in lower case,
# a value such as "police;townhall" or "military/public" counts once per part, and a lifecycle prefix on
# the key (abandoned:military=base) is ignored: a former base is left out as well.
EXCLUDED_TAGS = {
    # power and telecom networks (named power plants and dams are public and stay)
    ("power", "substation"), ("power", "sub_station"), ("power", "station"), ("power", "line"), ("power", "minor_line"),
    ("power", "cable"), ("power", "tower"), ("power", "pole"), ("power", "portal"), ("power", "transformer"),
    ("power", "switch"), ("power", "switchgear"), ("power", "converter"), ("power", "terminal"), ("substation", None),
    ("man_made", "mast"), ("man_made", "tower"), ("man_made", "communications_tower"), ("man_made", "antenna"),
    ("telecom", None), ("tower:type", "communication"),
    # armed forces
    ("military", None), ("landuse", "military"), ("building", "military"), ("building", "barracks"),
    ("building", "bunker"), ("office", "military"), ("government", "military"), ("government", "defence"),
    ("government", "defense"), ("aerodrome:type", "military"), ("aerodrome", "military"), ("access", "military"),
    ("ownership", "military"), ("operator:type", "military"), ("operator_type", "military"), ("barrier", "checkpoint"),
    # police, intelligence, prisons
    ("amenity", "police"), ("police", None), ("office", "police"), ("building", "police"), ("government", "police"),
    ("government", "intelligence"), ("government", "security"), ("government", "public_safety"),
    ("operator:type", "police"), ("operator_type", "police"),      # the HOT exports spell the key with an underscore
    ("amenity", "prison"), ("building", "prison"), ("government", "prison"),
    # diplomatic
    ("office", "diplomatic"), ("amenity", "embassy"), ("diplomatic", None), ("embassy", None), ("consulate", None),
}
_LIFECYCLE = re.compile(r"^(?:abandoned|disused|was|former|old|demolished|removed|razed|ruins|proposed|construction):")
_VALUE_PARTS = re.compile(r"[;/,]")

# ------------------------------------------------------------------------------------ name keys
# Keys whose text names the site: name, name2, name:en, name_fa, alt_name, official_name:ps, was:name,
# operator, operator:en, description, note, addr:housename.
NAME_KEY = re.compile(r"""^(?:
      (?:(?:alt|official|short|old|loc|int|nat|reg|full|long|was|former)[_:])?name\d*(?:[:_].+)?
    | operator(?:[:_](?!type$).+)?
    | description(?::.+)?
    | note | label | addr[:_](?:housename|place)
    )$""", re.X)
# Keys that name the surroundings. Only the words for a base count there: a school in the city zone
# "Police Station Zone # 5" is a school.
LOCALITY_KEY = re.compile(r"^(?:addr[:_]city|is_in(?::.+)?)$")

# ------------------------------------------------------------------------------------ text form
# Patterns run on _forms(text): fold()ed (lower case, one spelling per Arabic-script letter, no
# diacritics, punctuation as single spaces), with Pashto and Urdu letter shapes mapped to the Dari ones
# and invisible characters removed. The patterns below are written in that alphabet: گ د ت ر ن ه ی.
_INVISIBLE = dict.fromkeys(map(ord, "​‍‎‏‪‫‬‭‮⁠﻿­"))
_LETTERS = str.maketrans("ګډټړڼەہھۃےۍېٹڈڑں", "گدترن" + "هههه" + "ییی" + "تدرن")
_ZWNJ = "‌"


def _forms(text: str) -> list[str]:
    """One or two forms to search: Dari writes a zero-width non-joiner both inside a word and between
    the parts of a compound (قول‌اردو), so it is tried as a space and as nothing."""
    text = text.translate(_INVISIBLE)
    forms = [fold(text.replace(_ZWNJ, " ")).translate(_LETTERS)]
    if _ZWNJ in text:
        forms.append(fold(text).translate(_LETTERS))
    return forms


_W = r"(?:(?<=\s)|^)"       # start of a word
_E = r"(?=\s|$)"            # end of a word
_BASE_NAMES = r"bastion|leatherneck|dwyer|shorabak|salerno|phoenix|eggers|marmal|julien|morehead|shank|chapman"

# ---------------------------------------------------------------------------- full word lists
# For facilities: offices, clinics, schools, universities, markets, mosques, airfields, and names of roads.
_EN = re.compile(rf"""\b(?:
      police | gendarmerie | military | army | armed\ forces | air\ ?force | air\ ?base | barracks? | garrison
    | cantonment | cantt | battalion | (?<!fire\ )brigade | (?:army|\d+(?:st|nd|rd|th)?(?:\ \w+)?)\ corps
    | kandak | commandos? | (?:republican | presidential | national | border)\ guards?
    | (?<!artificial\ )intelligence | national\ security | directorate\ of\ security | nds | gdi | cid
    | security\ (?:directorate | department | command(?:er|ment)? | headquarters | hq | office | forces? | post)
    | counter\ terrorism
    | ministry\ of\ (?:national\ )?defen[cs]e | national\ defen[cs]e | defen[cs]e\ (?:ministry | university | academy)
    | mod | marshal\ fahim
    | ministry\ of\ (?:the\ )?interior | interior\ ministry | moi
    | prisons? | jails? | detention | juvenile\ (?:rehabilitation | correction | detention)
    | embassy | embassies | consulates? | consular | consul\ general | diplomatic\ mission | high\ commission
    | ambassador\ s?\ ?residence | (?:eu | european\ union)\ delegation
    | check\ ?points?\ ?\d* | check\ ?posts? | cp\ ?\d* | fob | forward\ operating | combat\ outpost | fire\ ?base | prt
    | (?:anp | ana | anbp | ancop | alp)\ (?:post | base | hq | cp | checkpoint | headquarters | compound | camp)
    | camp\ (?:{_BASE_NAMES})
    | sub\ ?station | (?:telecom\w* | cell | communications?)\ tower | transmission\ (?:line | tower)
    # Dari and Pashto words in Latin letters
    | q[ou]m+andan[iy] | amn[iy]{{1,2}}a[ht]? | z[ei]ndan | mahbas | harbi | q[ou]l\ e\ (?:urdu | ordu)
    | (?:urdu | ordu)\ (?:y?e\ )?m[ei]ll?i | hawzah?\ ?\d+ | s[ae]farat | qarargah | ghund
    # German, French, Spanish, Turkish
    | botschaft | konsulat | polizei | gefangnis | kaserne | ambassade | consulat | embajada | consulado | policia
    | comisaria | carcel | cuartel | buyukelciligi | konsoloslugu | karakol | polis | askeri
    )\b""", re.X)
# "Askari" is the military word and also the name of an imam that mosques and schools are named after.
_EN_MILITARY = re.compile(r"\baskar[iy]\b")
_EN_NAMED_AFTER = re.compile(r"\b(?:imam|has+an)\ (?:\w+\ )?askar[iy]\b")

_LOCAL = re.compile(rf"""
      پولیس | پلیس | څارندوی | سارندوی | ژاندارم | کلانتری | پاسگاه
    | قو?ما?ندانی | امنی[هی]{_E} | ریاست\ امنیت(?!\ غذایی) | امنیت\ ملی | ملی\ امنیت | امریت\ امنیت | استخبارات
    | (?<!زبان\ ){_W}اردوی?{_E}(?!\ بازار) | {_W}کندک(?:ونه|ونو|های?)?{_E} | قرارگاه | {_W}لوای{_E} | {_W}غند{_E} | {_W}فرقه\ [0-9۰-۹]+ | کماندو | قشله
    | گارد\ ملی | پادگان | {_W}ارتش{_E} | قوای\ (?:هوایی|مسلح|خاص|سرحدی) | هوایی\ ځواک | {_W}پوځی?{_E} | حربی
    | وزارت\ دفاع | دفاع\ ملی | ملی\ دفاع | دفاع\ وزارت | {_W}دفاعی{_E} | مارشال\ فهیم
    | وزارت\ (?:امور\ )?داخله | داخله\ چارو | کورنیو\ چارو
    | {_W}زندان{_E} | محبس | توقیف\ ?خانه | توقیفگاه | نظارت\ ?خانه | بندی\ ?خانه | بازداشتگاه | {_W}جیل{_E}
    | دارالتادیب | اصلاح\ (?:و\ تربیت|طفل|اطفال)
    | سفارت | اقامتگاه\ سفیر | قو?نسل | کنسول | کونسل | نمایندگی\ سیاسی
    | امنیتی | {_W}تلاشی{_E} | {_W}پوسته{_E}(?!\ خانه) | {_W}پاتک{_E} | {_W}تانه{_E} | چک\ پاینت
    | {_W}حوزه{_E}(?!\ علمیه|\ ابریز|\ دریایی)
    | سب\ ?استیشن | سب\ ?ستیشن | (?:انتن|برج|پایه)\ مخابرات
    # Arabic, Urdu, Hindi, Russian, Chinese
    | شرطه | {_W}سجن{_E} | سفاره | قنصلیه | {_W}جیش{_E} | تهانه | چهاونی
    | पुलिस | थाना | दूतावास | छावनी
    | посольств | консульств | тюрьм | полици | милици | военн | гарнизон | казарм
    | 大使[馆館] | [领領]事[馆館] | 警察 | 派出所 | [监監][狱獄] | [军軍]事 | 兵[营營]
    """, re.X)
# "نظامی" and "عسکری" mean military, and are also the names of a poet and an imam that schools and
# mosques are named after. They count unless they stand in one of those people's names.
_LOCAL_MILITARY = re.compile(rf"نظامی|عسکری|{_W}عسکر{_E}")
_NAMED_AFTER = re.compile(r"(?:امام\ )?حسن\ عسکری|امام\ عسکری|عسکریین|نظامی\ گنجوی|حکیم\ نظامی|نظامیه")

# ------------------------------------------------------------------------- shorter word lists
# Settlements, and the place labels of the basemap. A village can be called Zandan (prison) or after a
# fort without being one, so only words that cannot be a village name count.
_EN_PLACE = re.compile(rf"""\b(?:
      police | gendarmerie | military | army | armed\ forces | air\ ?force | air\ ?base | air\ ?field | barracks?
    | garrison | cantonment | cantt | battalion | kandak | commandos? | intelligence | nds | prisons? | jails?
    | detention | embassy | embassies | consulates? | check\ ?points? | check\ ?posts? | fob | forward\ operating
    | combat\ outpost | fire\ ?base | camp\ (?:{_BASE_NAMES})
    | ministry\ of\ (?:national\ )?defen[cs]e | ministry\ of\ (?:the\ )?interior
    )\b""", re.X)
_LOCAL_PLACE = re.compile(rf"""
      پولیس | پلیس | څارندوی | سارندوی | کلانتری | پاسگاه | قو?ما?ندانی | امنی[هی]{_E} | امنیتی | قرارگاه
    | {_W}کندک{_E} | قول\ اردو | پادگان | {_W}زندان\ \S | محبس | وزارت\ دفاع | وزارت\ (?:امور\ )?داخله | سفارت
    | چک\ پاینت | تهانه | چهاونی
    """, re.X)
# Address and "is in" keys: words for a base only.
_BASE = re.compile(rf"""\b(?:military | army | air\ ?force | air\ ?base | air\ ?field | barracks? | garrison | cantonment
    | fob | forward\ operating | camp\ (?:{_BASE_NAMES}) | kandak)\b
    | قرارگاه | {_W}کندک{_E} | پادگان | قول\ اردو | نظامی""", re.X)
# Airfields: bases named without a military word, and field names that only bases use.
_AIRFIELD = re.compile(rf"\b(?:camp|landing\ zone|lz|bagram|shindand|farkhor|{_BASE_NAMES})\b", re.X)


def _set(v: object) -> bool:
    return isinstance(v, str) and v.strip().lower() not in ("", "no", "none")


def _tag_reason(tags: dict) -> str | None:
    for k, v in tags.items():
        if not _set(v):
            continue
        key = _LIFECYCLE.sub("", str(k).strip().lower())
        if (key, None) in EXCLUDED_TAGS:
            return f"tag {key}"
        for part in _VALUE_PARTS.split(v.lower()):
            if (key, part.strip()) in EXCLUDED_TAGS:
                return f"tag {key}"
    return None


def _named(text: str, layer: str | None) -> bool:
    """Does this text name a site that must not be shown? `layer` picks the word list."""
    for form in _forms(text):
        if layer == "place":
            if _EN_PLACE.search(form) or _LOCAL_PLACE.search(form):
                return True
            continue
        if _EN.search(form) or _LOCAL.search(form):
            return True
        if _LOCAL_MILITARY.search(_NAMED_AFTER.sub(" ", form)) or _EN_MILITARY.search(_EN_NAMED_AFTER.sub(" ", form)):
            return True
        if layer == "airport" and _AIRFIELD.search(form):
            return True
    return False


def sensitive(tags: dict, layer: str | None = None) -> str | None:
    """Why a feature with these tags must not be stored, or None.

    `tags` is an OpenStreetMap tag set, the property row of a HOT export, or the names of a basemap label.
    Settlements (layer "place") are judged by the shorter word lists."""
    reason = _tag_reason(tags)
    if reason:
        return reason
    for k, v in tags.items():
        if not (isinstance(v, str) and v):
            continue
        key = str(k).strip().lower()
        if NAME_KEY.match(key):
            if _named(v, layer):
                return "name"
        elif LOCALITY_KEY.match(key) and any(_BASE.search(form) for form in _forms(v)):
            return "address"
    return None


def names_a_site(text: str | None, layer: str | None = None) -> bool:
    """True when a single name (a road, a river, an address) names a site that must not be shown."""
    return isinstance(text, str) and bool(text) and _named(text, layer)


def stored_tags(row: dict) -> dict:
    """The tag set of a row of geo.feature, as far as it was stored: its attributes and all its names."""
    return {**(row.get("attrs") or {}), "name": row.get("name"), "name:local": row.get("name_local"),
            **{f"name:{k}": v for k, v in (row.get("names") or {}).items()}}


def drop_stored(cur, dataset_id: str, layer: str | None, excluded_ids: list[str]) -> list[str]:
    """Remove features of this dataset that an earlier load stored and the rule now excludes: the ones the
    file still has (by id) and the ones it no longer has (by their stored names and attributes). They are
    deleted, not marked: the public tables keep no trace. The append-only change log keeps the earlier row.
    Returns the removed ids."""
    rows = cur.execute("SELECT feature_id, name, name_local, names, attrs FROM geo.feature WHERE dataset_id=%s",
                       (dataset_id,)).fetchall()
    stored = {r["feature_id"] for r in rows}
    gone = stored.intersection(excluded_ids)
    gone.update(r["feature_id"] for r in rows if sensitive(stored_tags(r), layer))
    if gone:
        cur.execute("DELETE FROM geo.feature WHERE feature_id = ANY(%s)", (sorted(gone),))
    return sorted(gone)
