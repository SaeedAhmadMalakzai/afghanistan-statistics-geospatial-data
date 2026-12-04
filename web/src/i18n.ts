// Interface strings. Dari and Pashto are drafts that still need review by a native speaker.
import type { Lang } from "./api";

type Dict = Record<string, string>;

const en: Dict = {
  search: "Search places and statistics, or ask a question",
  askHint: "Answers come only from this site's database, with sources.",
  layers: "Layers", ranking: "Ranking", statistic: "Statistic", provinces: "Provinces", districts: "Districts",
  terrain: "Relief", flat: "Flat", hillshade: "Shaded", threeD: "3D",
  overlays: "On the map", sources: "Sources", admin: "Admin", map: "Map", place: "Place",
  source: "Source", tier: "Tier", period: "Period", status: "Status", verified: "Verified", provisional: "Provisional",
  unverified: "Unverified", otherSources: "Other sources for this map", download: "Download CSV",
  national: "Afghanistan", noData: "No data", rankOf: "{r} of {n}", area: "Area", population: "Population",
  popSources: "Sources disagree on population", popNote: "Each bar is a different publisher and method. Nothing is averaged.",
  keyFigures: "Key figures", showDistricts: "Show districts", children: "Districts", hazards: "Hazards",
  quakes: "Largest earthquakes since 1990", disasters: "Natural disaster incidents 2025–26", partners: "Humanitarian partners (3W, Apr–Jun 2026)",
  mapped: "Mapped in OpenStreetMap", mappedNote: "Volunteer-mapped features. Completeness varies; not an official count.",
  history: "History", close: "Close", back: "Back", method: "Method", caveats: "Caveats", openSource: "Open the source",
  ageSex: "Population by age and sex", female: "Female", male: "Male", estimate: "Estimate", confidence: "Confidence",
  lastChecked: "Last checked", updated: "Data last changed", reviewQueue: "Open review items", translationNote: "Dari and Pashto text is a draft awaiting native review.",
  health: "Health", education: "Education", agriculture: "Agriculture", industry: "Industry and mining", economy: "Economy", transport: "Transport",
  displacement: "Displacement", food_security: "Food security", organizations: "Organisations", energy: "Energy",
  water: "Water and sanitation", telecom: "Telecommunications", environment: "Environment", demographics: "Demographics",
  places: "Places", facilities: "Facilities", indicators: "Statistics", organisations: "Organisations",
  l_health: "Health facilities", l_education: "Schools and universities", l_market: "WFP food markets",
  l_airport: "Airports and airstrips", l_infrastructure: "Public buildings and works", l_place: "Cities, towns, villages",
  l_earthquakes: "Earthquakes M4+ (USGS)", l_disasters: "Disaster incidents (OCHA)", l_ipc: "Food insecurity phase (FEWS NET)",
  l_roads: "Road network (OSM)", l_water: "Rivers and canals (OSM)", l_alt: "2014 district lines (geoBoundaries)",
  minMag: "Minimum magnitude", depth: "Depth", deep: "deep", shallow: "shallow",
  higherBetter: "Higher is better.", higherWorse: "Higher is worse.", rankHint: "Hover a row to find it on the map",
  explore: "Explore", provinceOf: "Province", district: "District", capital: "Provincial capital",
  sourceChip: "{src} · tier {tier} · {period}", compare: "Compare", nothingFound: "Nothing matched. Try another spelling.",
  thinking: "Looking it up…", disagg: "Breakdown",
};

const prs: Dict = {
  search: "مکان‌ها و شاخص‌ها را جستجو کنید، یا سؤال بپرسید",
  askHint: "پاسخ‌ها فقط از دیتابیس این سایت با ذکر منبع داده می‌شوند.", layers: "لایه‌ها", ranking: "رده‌بندی",
  statistic: "شاخص", provinces: "ولایات", districts: "ولسوالی‌ها", terrain: "برجستگی", flat: "هموار",
  hillshade: "سایه‌دار", threeD: "سه‌بعدی", overlays: "روی نقشه", sources: "منابع", admin: "مدیریت", map: "نقشه",
  place: "مکان", source: "منبع", tier: "سطح", period: "دوره", status: "وضعیت", verified: "تأیید شده",
  provisional: "موقت", unverified: "تأیید ناشده", otherSources: "منابع دیگر برای این نقشه", download: "دانلود CSV",
  national: "افغانستان", noData: "بدون ارقام", rankOf: "{r} از {n}", area: "مساحت", population: "نفوس",
  popSources: "منابع دربارهٔ نفوس اختلاف دارند", popNote: "هر ستون ناشر و روش جداگانه دارد. چیزی میانگین گرفته نشده است.",
  keyFigures: "ارقام کلیدی", showDistricts: "نمایش ولسوالی‌ها", children: "ولسوالی‌ها", hazards: "خطرات",
  quakes: "بزرگ‌ترین زلزله‌ها از ۱۹۹۰", disasters: "حوادث طبیعی ۲۰۲۵–۲۶", partners: "شرکای بشردوستانه (3W)",
  mapped: "ثبت‌شده در OpenStreetMap", mappedNote: "داده‌های داوطلبانه؛ کامل نیست و شمارش رسمی نمی‌باشد.",
  history: "تاریخچه", close: "بستن", back: "برگشت", method: "روش", caveats: "ملاحظات", openSource: "باز کردن منبع",
  ageSex: "نفوس بر اساس سن و جنس", female: "اناث", male: "ذکور", estimate: "نوع تخمین", confidence: "اطمینان",
  lastChecked: "آخرین بررسی", updated: "آخرین تغییر ارقام", reviewQueue: "موارد باز بررسی",
  translationNote: "متن دری و پښتو پیش‌نویس است و به بازبینی زبان‌شناس نیاز دارد.",
  health: "صحت", education: "معارف", agriculture: "زراعت", industry: "صنعت و معادن", economy: "اقتصاد", transport: "ترانسپورت",
  displacement: "بیجاشدگی", food_security: "امنیت غذایی", organizations: "موسسات", energy: "انرژی",
  water: "آب و حفظ‌الصحه", telecom: "مخابرات", environment: "محیط زیست", demographics: "نفوس‌شناسی",
  places: "مکان‌ها", facilities: "مراکز", indicators: "شاخص‌ها", organisations: "موسسات",
  l_health: "مراکز صحی", l_education: "مکاتب و پوهنتون‌ها", l_market: "بازارهای WFP", l_airport: "میدان‌های هوایی",
  l_infrastructure: "ساختمان‌ها و تأسیسات عامه", l_place: "شهرها و قریه‌ها", l_earthquakes: "زلزله‌ها (USGS)",
  l_disasters: "حوادث طبیعی (OCHA)", l_ipc: "مرحلهٔ ناامنی غذایی (FEWS NET)", l_roads: "شبکهٔ سرک‌ها", l_water: "دریاها و کانال‌ها",
  l_alt: "مرز ولسوالی‌ها ۲۰۱۴", minMag: "کمترین بزرگی", depth: "عمق", deep: "عمیق", shallow: "کم‌عمق",
  higherBetter: "بیشتر بهتر است.", higherWorse: "بیشتر بدتر است.", rankHint: "برای یافتن روی نقشه، روی سطر بروید",
  explore: "کاوش", provinceOf: "ولایت", district: "ولسوالی", capital: "مرکز ولایت", sourceChip: "{src} · سطح {tier} · {period}",
  compare: "مقایسه", nothingFound: "چیزی پیدا نشد. املای دیگری امتحان کنید.", thinking: "در حال جستجو…", disagg: "تفکیک",
};

const ps: Dict = {
  search: "ځایونه او شاخصونه ولټوئ، یا پوښتنه وکړئ",
  askHint: "ځوابونه یوازې د دې سایټ له ډیټابیس څخه، له سرچینې سره ورکول کیږي.", layers: "پاڼې", ranking: "درجه بندي",
  statistic: "شاخص", provinces: "ولایتونه", districts: "ولسوالۍ", terrain: "لوړوالی", flat: "هوار", hillshade: "سیوري لرونکی",
  threeD: "درې اړخیز", overlays: "پر نقشه", sources: "سرچینې", admin: "اداره", map: "نقشه", place: "ځای", source: "سرچینه",
  tier: "کچه", period: "موده", status: "حالت", verified: "تایید شوی", provisional: "لنډمهاله", unverified: "نا تایید شوی",
  otherSources: "د دې نقشې نورې سرچینې", download: "CSV ښکته کول", national: "افغانستان", noData: "ارقام نشته",
  rankOf: "{r} له {n}", area: "مساحت", population: "نفوس", popSources: "سرچینې د نفوسو په اړه توپیر لري",
  popNote: "هره میله جلا خپرونکی او طریقه لري. هیڅ اوسط نه دی اخیستل شوی.", keyFigures: "مهمې شمېرې",
  showDistricts: "ولسوالۍ وښایاست", children: "ولسوالۍ", hazards: "خطرونه", quakes: "له ۱۹۹۰ راهیسې تر ټولو لوی زلزلې",
  disasters: "طبیعي پېښې ۲۰۲۵–۲۶", partners: "بشردوستانه شریکان (3W)", mapped: "په OpenStreetMap کې ثبت شوي",
  mappedNote: "رضاکارانه معلومات؛ بشپړ نه دي او رسمي شمېر نه دی.", history: "تاریخچه", close: "بندول", back: "شاته",
  method: "طریقه", caveats: "پاملرنې", openSource: "سرچینه پرانیزئ", ageSex: "نفوس د عمر او جنس له مخې", female: "ښځینه",
  male: "نارینه", estimate: "د اټکل ډول", confidence: "باور", lastChecked: "وروستۍ کتنه", updated: "د ارقامو وروستی بدلون",
  reviewQueue: "د کتنې پرانیستي توکي", translationNote: "دري او پښتو متن مسوده ده او د ژبپوه کتنې ته اړتیا لري.",
  health: "روغتیا", education: "ښوونه", agriculture: "کرنه", industry: "صنعت او کانونه", economy: "اقتصاد", transport: "ټرانسپورټ",
  displacement: "بې ځایه کېدل", food_security: "خوړو امنیت", organizations: "موسسې", energy: "انرژي",
  water: "اوبه او حفظ الصحه", telecom: "مخابرات", environment: "چاپېریال", demographics: "نفوس پوهنه", places: "ځایونه",
  facilities: "مرکزونه", indicators: "شاخصونه", organisations: "موسسې", l_health: "روغتیايي مرکزونه",
  l_education: "ښوونځي او پوهنتونونه", l_market: "د WFP بازارونه", l_airport: "هوايي ډګرونه",
  l_infrastructure: "عامه ودانۍ او تاسیسات", l_place: "ښارونه او کلي", l_earthquakes: "زلزلې (USGS)",
  l_disasters: "طبیعي پېښې (OCHA)", l_ipc: "د خوړو ناامنۍ پړاو (FEWS NET)", l_roads: "د سړکونو شبکه", l_water: "سیندونه او کانالونه",
  l_alt: "د ۲۰۱۴ ولسوالیو پولې", minMag: "لږترلږه شدت", depth: "ژوروالی", deep: "ژور", shallow: "سطحي",
  higherBetter: "څومره لوړ، هومره ښه.", higherWorse: "څومره لوړ، هومره بد.", rankHint: "په نقشه کې د موندلو لپاره پر کرښه ودرېږئ",
  explore: "وپلټئ", provinceOf: "ولایت", district: "ولسوالي", capital: "د ولایت مرکز", sourceChip: "{src} · کچه {tier} · {period}",
  compare: "پرتله", nothingFound: "هیڅ ونه موندل شو. بله املا وازمویئ.", thinking: "لټون روان دی…", disagg: "وېش",
};


// Added with the map interface. Same caveat: Dari and Pashto need native review.
Object.assign(en, {
  change: "Change", pickStat: "Choose a statistic", filterStats: "Filter statistics",
  nationalOnly: "Only a national figure exists for this statistic, so the map is not shaded.", provincesOnly: "Provinces only for this statistic.",
  highestFirst: "Highest first", lowestFirst: "Lowest first", all: "All", inUnit: "In {p}", clickMap: "Select a province or district on the map, or search.",
  psMissing: "No Pashto name in the sources yet; the Dari name is shown.", overTime: "Over time", superseded: "Earlier values, replaced or withdrawn",
  psFromOsm: "Pashto name from OpenStreetMap: mapped by volunteers, not an official spelling.", withdrawn: "withdrawn",
  published: "Published", ingested: "Loaded", verifiedOn: "Verified", dataset: "Dataset", unitsCovered: "{n} units",
  tier1: "Government statistics", tier2: "International agencies", tier3: "Research and modelled data", tier4: "Open and volunteer data", tier5: "Unverified reports",
  relief: "Relief", layersTitle: "Map layers", notLoaded: "Not loaded yet: the source was unavailable at the last run.",
  type: "Type", operator: "Operator", where: "Location", prices: "Latest market prices", priceHistory: "Price history", magnitude: "Magnitude",
  when: "When", affected: "People affected", killed: "Killed", eventPage: "USGS event page",
  showOnMap: "Show on the map", citations: "From", datasetsTitle: "Datasets loaded",
  access: "Access", license: "Licence", rows: "Rows", lastRun: "Last run", schedule: "Checks", every: "every {h} h", openItems: "Open review items",
  sourcesIntro: "Every number on this site points back to one of these datasets. Tiers rank how directly a figure comes from an accountable publisher; they do not rank accuracy.",
  value: "Value", share: "Share", byAge: "Population by age group and sex", perYear: "Bars show people in each age group; groups span different numbers of years.",
  exportCsv: "Download CSV", districtsOf: "Districts of {p}", searchResults: "Results", unitProvince: "province", unitDistrict: "district",
  legendNote: "Each mark above the scale is one {u}. Classes are quantiles.", ipcNote: "Area-weighted phase, rounded to the nearest phase.",
  noValue: "No value for this place", sourcesCount: "{n} sources", vsNational: "Afghanistan: {v}", hatchNote: "Hatched: provisional. Dotted: unverified.",
  minMagValue: "M{m} and above", skip: "Skip to the map", skipMain: "Skip to the content", lang: "Language", backToMap: "Back to the map",
  obsCount: "{n} values, {d} datasets, {s} sources",
});
Object.assign(prs, {
  change: "تغییر", pickStat: "یک شاخص انتخاب کنید", filterStats: "فلتر شاخص‌ها",
  nationalOnly: "برای این شاخص تنها رقم ملی موجود است، بنابراین نقشه رنگ نمی‌شود.", provincesOnly: "این شاخص تنها در سطح ولایت موجود است.",
  highestFirst: "بیشترین اول", lowestFirst: "کمترین اول", all: "همه", inUnit: "در {p}", clickMap: "یک ولایت یا ولسوالی را روی نقشه انتخاب یا جستجو کنید.",
  psMissing: "نام پښتو هنوز در منابع نیست؛ نام دری نشان داده شده است.", overTime: "در طول زمان", superseded: "ارقام قبلی که جایگزین یا پس گرفته شده‌اند",
  psFromOsm: "نام پشتو از OpenStreetMap گرفته شده است: کار داوطلبان، نه املای رسمی.", withdrawn: "پس گرفته شده",
  published: "نشر", ingested: "بارگذاری", verifiedOn: "تأیید", dataset: "مجموعه ارقام", unitsCovered: "{n} واحد",
  tier1: "احصائیه‌های دولتی", tier2: "نهادهای بین‌المللی", tier3: "تحقیقات و ارقام مدل‌شده", tier4: "ارقام باز و داوطلبانه", tier5: "گزارش‌های تأییدناشده",
  relief: "برجستگی", layersTitle: "لایه‌های نقشه", notLoaded: "هنوز بارگذاری نشده: منبع در آخرین اجرا در دسترس نبود.",
  type: "نوع", operator: "اداره‌کننده", where: "موقعیت", prices: "آخرین قیمت‌های بازار", priceHistory: "تاریخچهٔ قیمت", magnitude: "بزرگی",
  when: "زمان", affected: "افراد متأثر", killed: "جان‌باخته", eventPage: "صفحهٔ رویداد USGS",
  showOnMap: "نمایش روی نقشه", citations: "از", datasetsTitle: "مجموعه‌های بارگذاری‌شده",
  access: "دسترسی", license: "جواز", rows: "سطرها", lastRun: "آخرین اجرا", schedule: "بررسی", every: "هر {h} ساعت", openItems: "موارد باز بررسی",
  sourcesIntro: "هر رقم در این سایت به یکی از این مجموعه‌ها برمی‌گردد. سطح نشان می‌دهد رقم چقدر مستقیم از ناشر مسئول آمده است، نه دقت آن را.",
  value: "ارزش", share: "سهم", byAge: "نفوس بر اساس گروه سنی و جنس", perYear: "ستون‌ها شمار افراد هر گروه سنی را نشان می‌دهند؛ طول گروه‌ها یکسان نیست.",
  exportCsv: "دانلود CSV", districtsOf: "ولسوالی‌های {p}", searchResults: "نتایج", unitProvince: "ولایت", unitDistrict: "ولسوالی",
  legendNote: "هر نشانه بالای مقیاس یک {u} است. طبقه‌ها چندک هستند.", ipcNote: "مرحلهٔ وزن‌دار بر اساس مساحت، گرد شده.",
  noValue: "برای این مکان رقمی نیست", sourcesCount: "{n} منبع", vsNational: "افغانستان: {v}", hatchNote: "هاشور: موقت. نقطه‌دار: تأییدناشده.",
  minMagValue: "بزرگی {m} و بیشتر", skip: "رفتن به نقشه", skipMain: "رفتن به محتوا", lang: "زبان", backToMap: "برگشت به نقشه",
  obsCount: "{n} رقم، {d} مجموعه، {s} منبع",
});
Object.assign(ps, {
  change: "بدلول", pickStat: "یو شاخص وټاکئ", filterStats: "شاخصونه چاڼ کړئ",
  nationalOnly: "د دې شاخص لپاره یوازې ملي شمېره شته، نو نقشه نه رنګ کیږي.", provincesOnly: "دا شاخص یوازې د ولایت په کچه شته.",
  highestFirst: "تر ټولو ډېر لومړی", lowestFirst: "تر ټولو لږ لومړی", all: "ټول", inUnit: "په {p} کې", clickMap: "په نقشه کې یو ولایت یا ولسوالي وټاکئ، یا یې ولټوئ.",
  psMissing: "په سرچینو کې لا پښتو نوم نشته؛ دري نوم ښودل شوی.", overTime: "د وخت په اوږدو کې", superseded: "پخوانۍ شمېرې چې بدلې یا بېرته اخیستل شوې",
  psFromOsm: "پښتو نوم له OpenStreetMap څخه اخیستل شوی: د رضاکارانو کار دی، رسمي لیکدود نه دی.", withdrawn: "بېرته اخیستل شوی",
  published: "خپور شوی", ingested: "پورته شوی", verifiedOn: "تایید شوی", dataset: "د ارقامو ټولګه", unitsCovered: "{n} واحدونه",
  tier1: "دولتي احصایې", tier2: "نړیوال بنسټونه", tier3: "څېړنې او ماډل شوي ارقام", tier4: "خلاص او رضاکارانه ارقام", tier5: "نا تایید شوي راپورونه",
  relief: "لوړوالی", layersTitle: "د نقشې پاڼې", notLoaded: "لا نه دی پورته شوی: سرچینه په وروستي ځل کې نه وه.",
  type: "ډول", operator: "چلونکی", where: "ځای", prices: "د بازار وروستۍ بیې", priceHistory: "د بیو تاریخچه", magnitude: "شدت",
  when: "کله", affected: "اغېزمن خلک", killed: "وژل شوي", eventPage: "د USGS پاڼه",
  showOnMap: "پر نقشه یې وښایاست", citations: "له", datasetsTitle: "پورته شوې ټولګې",
  access: "لاسرسی", license: "جواز", rows: "کرښې", lastRun: "وروستی ځل", schedule: "کتنه", every: "هر {h} ساعته", openItems: "د کتنې پرانیستي توکي",
  sourcesIntro: "په دې سایټ کې هره شمېره یوې له دې ټولګو ته ورګرځي. کچه ښيي چې شمېره څومره مستقیم له مسؤل خپرونکي راغلې، نه د هغې دقت.",
  value: "ارزښت", share: "برخه", byAge: "نفوس د عمر ډلې او جنس له مخې", perYear: "میلې د هرې عمري ډلې خلک ښيي؛ ډلې د کلونو برابر شمېر نه لري.",
  exportCsv: "CSV ښکته کول", districtsOf: "د {p} ولسوالۍ", searchResults: "پایلې", unitProvince: "ولایت", unitDistrict: "ولسوالي",
  legendNote: "د پیمانې پورته هره نښه یو {u} دی. ټولګي د کوانټایل له مخې دي.", ipcNote: "د مساحت له مخې وزن لرونکی پړاو، ګرد شوی.",
  noValue: "د دې ځای لپاره شمېره نشته", sourcesCount: "{n} سرچینې", vsNational: "افغانستان: {v}", hatchNote: "کرښه لرونکی: لنډمهاله. ټکي لرونکی: نا تایید شوی.",
  minMagValue: "شدت {m} او ډېر", skip: "نقشې ته تلل", skipMain: "منځپانګې ته تلل", lang: "ژبه", backToMap: "نقشې ته ستنېدل",
  obsCount: "{n} شمېرې، {d} ټولګې، {s} سرچینې",
});

// The site's name and credit (29 Nov 2026; the working name was "Naqsha"). The name is split where the
// header breaks it into two lines. The developer's name stays in Latin letters in every language.
Object.assign(en, {
  siteName: "Afghanistan Statistics and Geospatial Data", siteName1: "Afghanistan Statistics", siteName2: "& Geospatial Data",
  credit: "Developed by Saeed Malakzai", home: "home",
  about: "A centralized, independent collection of Afghanistan's public statistics and maps. Not a government website.",
});
Object.assign(prs, {
  siteName: "احصائیه و معلومات جغرافیایی افغانستان", siteName1: "احصائیه و معلومات", siteName2: "جغرافیایی افغانستان",
  credit: "توسعه‌دهنده: Saeed Malakzai", home: "صفحهٔ اصلی",
  about: "مجموعهٔ متمرکز و مستقلِ احصائیه‌ها و نقشه‌های عمومی افغانستان. این یک وب‌سایت دولتی نیست.",
});
Object.assign(ps, {
  siteName: "د افغانستان احصائیې او جغرافیایي معلومات", siteName1: "د افغانستان احصائیې", siteName2: "او جغرافیایي معلومات",
  credit: "جوړوونکی: Saeed Malakzai", home: "کورپاڼه",
  about: "د افغانستان د عامه احصائیو او نقشو یوه مرکزي او خپلواکه ټولګه. دا دولتي وېب‌پاڼه نه ده.",
});

// Geology and terrain (29 Nov 2026): USGS mineral records, pegmatite fields and mountain passes. "Deposit" here is the
// size class of the 2007 source, never a reserve; the Dari and Pashto words for it need a geologist's review.
Object.assign(en, {
  geology: "Geology and terrain", l_mineral: "Mineral records (USGS, 2007)", l_pegmatite: "Pegmatite fields (USGS, 2007)",
  l_terrain: "Mountain passes (USGS)", pass: "Mountain pass", pegmatite: "Pegmatite field",
  mineralNote: "Recorded up to 2007 from older surveys. Not a list of working mines, and no class here is a reserve estimate.",
  mineralClass: "Class in the source", mc_occurrence: "Occurrence", mc_showing: "Showing", mc_deposit_small: "Small deposit",
  mc_deposit_medium: "Medium deposit", mc_deposit_large: "Large deposit", mc_not_stated: "No class given",
  mf_energy: "Coal, oil, gas and peat", mf_metal: "Metals", mf_industrial: "Industrial minerals", mf_precious: "Gold and gemstones",
  mf_stone: "Stone and building materials", mf_rare: "Lithium and rare metals",
  mg_copper: "Copper", mg_iron: "Iron", mg_gold: "Gold", mg_lead_zinc: "Lead and zinc", mg_tin_tungsten: "Tin and tungsten",
  mg_chromium: "Chromite", mg_mercury: "Mercury", mg_aluminium: "Bauxite", mg_other_metals: "Other metals",
  mg_rare_metals: "Lithium and rare metals", mg_gemstones: "Gemstones", mg_industrial: "Industrial minerals",
  mg_construction: "Stone and building materials", mg_coal: "Coal", mg_oil_gas: "Oil and gas", mg_peat: "Peat",
  allCommodities: "All commodities", commodity: "Commodity", depositsOnly: "Deposits only",
  keyOccurrence: "Occurrence, showing or no class given", keyDeposit: "Deposit: small, medium, large",
  commodities: "Commodities", minorCommodities: "also", depositType: "Deposit type", quotedResource: "Figure in the source",
  quotedNote: "As written in the 2007 database. Not a reserve estimate.", extent: "Size of the body", oreAge: "Age",
  hostRock: "Host rock", sourceProvince: "Province in the source", sourceRef: "Record no.", mapSheet: "Map sheet",
  gazetteer: "Gazetteer page", passNote: "Position read from 1:250,000 maps. The file gives no elevation.",
  geoRecords: "Geology (USGS, 2007)", depositsLabel: "Deposits", occurrencesLabel: "Occurrences and showings", noClassLabel: "No class given",
});
Object.assign(prs, {
  geology: "زمین‌شناسی و عوارض زمین", l_mineral: "منرال‌های ثبت‌شده (USGS، ۲۰۰۷)", l_pegmatite: "ساحات پگماتیت (USGS، ۲۰۰۷)",
  l_terrain: "کوتل‌ها (USGS)", pass: "کوتل", pegmatite: "ساحهٔ پگماتیت",
  mineralNote: "تا سال ۲۰۰۷ از سروی‌های قدیمی ثبت شده است. فهرست معادن فعال نیست و هیچ صنفی در اینجا تخمین ذخیره نیست.",
  mineralClass: "صنف در منبع", mc_occurrence: "ظهور معدنی", mc_showing: "نشانهٔ معدنی", mc_deposit_small: "کانسار کوچک",
  mc_deposit_medium: "کانسار متوسط", mc_deposit_large: "کانسار بزرگ", mc_not_stated: "صنف ذکر نشده",
  mf_energy: "زغال، نفت، گاز و پیت", mf_metal: "فلزات", mf_industrial: "منرال‌های صنعتی", mf_precious: "طلا و احجار قیمتی",
  mf_stone: "سنگ و مواد ساختمانی", mf_rare: "لیتیم و فلزات نادر",
  mg_copper: "مس", mg_iron: "آهن", mg_gold: "طلا", mg_lead_zinc: "سرب و جست", mg_tin_tungsten: "قلعی و تنگستن",
  mg_chromium: "کرومایت", mg_mercury: "سیماب", mg_aluminium: "بوکسیت", mg_other_metals: "سایر فلزات",
  mg_rare_metals: "لیتیم و فلزات نادر", mg_gemstones: "احجار قیمتی", mg_industrial: "منرال‌های صنعتی",
  mg_construction: "سنگ و مواد ساختمانی", mg_coal: "زغال سنگ", mg_oil_gas: "نفت و گاز", mg_peat: "پیت",
  allCommodities: "همهٔ مواد", commodity: "ماده", depositsOnly: "تنها کانسارها",
  keyOccurrence: "ظهور، نشانه یا بدون صنف", keyDeposit: "کانسار: کوچک، متوسط، بزرگ",
  commodities: "مواد", minorCommodities: "همچنان", depositType: "نوع کانسار", quotedResource: "رقم ذکرشده در منبع",
  quotedNote: "چنان‌که در دیتابیس ۲۰۰۷ نوشته شده است. تخمین ذخیره نیست.", extent: "اندازهٔ جسم معدنی", oreAge: "سن",
  hostRock: "سنگ میزبان", sourceProvince: "ولایت در منبع", sourceRef: "شمارهٔ ثبت", mapSheet: "ورق نقشه",
  gazetteer: "صفحهٔ فهرست نام‌ها", passNote: "موقعیت از نقشه‌های ۱:۲۵۰٬۰۰۰ خوانده شده است. در فایل ارتفاع ذکر نشده.",
  geoRecords: "زمین‌شناسی (USGS، ۲۰۰۷)", depositsLabel: "کانسارها", occurrencesLabel: "ظهورات و نشانه‌ها", noClassLabel: "بدون صنف",
});
Object.assign(ps, {
  geology: "ځمکپېژندنه او د ځمکې بڼه", l_mineral: "ثبت شوي منرالونه (USGS، ۲۰۰۷)", l_pegmatite: "د پګماټیټ ساحې (USGS، ۲۰۰۷)",
  l_terrain: "کوتلونه (USGS)", pass: "کوتل", pegmatite: "د پګماټیټ ساحه",
  mineralNote: "تر ۲۰۰۷ کال پورې له پخوانیو سروې ګانو ثبت شوي دي. دا د فعالو کانونو لېست نه دی او دلته هېڅ ټولګی د زېرمې اټکل نه دی.",
  mineralClass: "په سرچینه کې ټولګی", mc_occurrence: "معدني ظهور", mc_showing: "معدني نښه", mc_deposit_small: "کوچنی کانسار",
  mc_deposit_medium: "منځنی کانسار", mc_deposit_large: "لوی کانسار", mc_not_stated: "ټولګی نه دی ویل شوی",
  mf_energy: "سکاره، تېل، ګاز او پیټ", mf_metal: "فلزات", mf_industrial: "صنعتي منرالونه", mf_precious: "سره زر او قیمتي ډبرې",
  mf_stone: "ډبرې او ساختماني مواد", mf_rare: "لیتیم او نادر فلزات",
  mg_copper: "مس", mg_iron: "اوسپنه", mg_gold: "سره زر", mg_lead_zinc: "سرپ او جست", mg_tin_tungsten: "قلعي او ټنګسټن",
  mg_chromium: "کرومایټ", mg_mercury: "سیماب", mg_aluminium: "بوکسایټ", mg_other_metals: "نور فلزات",
  mg_rare_metals: "لیتیم او نادر فلزات", mg_gemstones: "قیمتي ډبرې", mg_industrial: "صنعتي منرالونه",
  mg_construction: "ډبرې او ساختماني مواد", mg_coal: "د ډبرو سکاره", mg_oil_gas: "تېل او ګاز", mg_peat: "پیټ",
  allCommodities: "ټول مواد", commodity: "ماده", depositsOnly: "یوازې کانسارونه",
  keyOccurrence: "ظهور، نښه یا بې ټولګي", keyDeposit: "کانسار: کوچنی، منځنی، لوی",
  commodities: "مواد", minorCommodities: "همدارنګه", depositType: "د کانسار ډول", quotedResource: "په سرچینه کې راغلی رقم",
  quotedNote: "لکه څنګه چې د ۲۰۰۷ په ډیټابېس کې لیکل شوی. د زېرمې اټکل نه دی.", extent: "د معدني جسم اندازه", oreAge: "عمر",
  hostRock: "کوربه ډبره", sourceProvince: "په سرچینه کې ولایت", sourceRef: "د ثبت شمېره", mapSheet: "د نقشې پاڼه",
  gazetteer: "د نومونو د لړلیک پاڼه", passNote: "ځای له ۱:۲۵۰٬۰۰۰ نقشو لوستل شوی. فایل لوړوالی نه ورکوي.",
  geoRecords: "ځمکپېژندنه (USGS، ۲۰۰۷)", depositsLabel: "کانسارونه", occurrencesLabel: "ظهورونه او نښې", noClassLabel: "بې ټولګي",
});

// Trade and transit tables under a national total. Dari and Pashto are drafts.
Object.assign(en, {
  tradeTables: "Rows of the source tables", tradeView: "Table",
  tradeNational: "Every row is for the whole country: the source has no trade by province. The tables are not added to one another.",
  tradeFind: "Search commodity, country or HS code", tradeFindTransit: "Search commodity, country or customs post",
  tradeRows: "Table {table} of the source file, {n} rows, largest first.", tradeNoRows: "No row matches.",
  tradeInUsd: "Values in US dollars.", tradeInTonnes: "Quantities in tonnes.", tradeMore: "Show {n} more",
  tradeNarrow: "The first {n} rows are shown. Type in the search box to find the others.",
  tv_sector: "By sector", tv_group: "By commodity group", tv_commodity: "By commodity", tv_country: "By country",
  tv_destination: "By country of destination", tv_producer: "By producing country", tv_origin: "By country of origin",
  tv_producer_destination: "By producing country and destination", tv_origin_destination: "By origin and destination",
  tv_partner_commodity: "By country and commodity", tv_origin_partner_commodity: "By countries and commodity",
  tv_post_pair: "By customs post of entry and exit", tv_post_in: "By customs post of entry", tv_post_out: "By customs post of exit",
  tv_post_pair_commodity: "By customs posts and commodity",
});
Object.assign(prs, {
  tradeTables: "سطرهای جدول‌های منبع", tradeView: "جدول",
  tradeNational: "هر سطر برای تمام کشور است: منبع تجارت را به تفکیک ولایت ندارد. جدول‌ها با یکدیگر جمع نمی‌شوند.",
  tradeFind: "جستجوی کالا، کشور یا کود HS", tradeFindTransit: "جستجوی کالا، کشور یا گمرک",
  tradeRows: "جدول {table} فایل منبع، {n} سطر، از بزرگ به کوچک.", tradeNoRows: "هیچ سطری با این جستجو برابر نیست.",
  tradeInUsd: "ارزش‌ها به دالر امریکایی.", tradeInTonnes: "مقدارها به تُن.", tradeMore: "{n} سطر دیگر",
  tradeNarrow: "{n} سطر نخست نشان داده شده است. برای یافتن بقیه در خانهٔ جستجو بنویسید.",
  tv_sector: "به تفکیک سکتور", tv_group: "به تفکیک گروه کالا", tv_commodity: "به تفکیک کالا", tv_country: "به تفکیک کشور",
  tv_destination: "به تفکیک کشور مقصد", tv_producer: "به تفکیک کشور تولیدکننده", tv_origin: "به تفکیک کشور مبدأ",
  tv_producer_destination: "به تفکیک کشور تولیدکننده و مقصد", tv_origin_destination: "به تفکیک مبدأ و مقصد",
  tv_partner_commodity: "به تفکیک کشور و کالا", tv_origin_partner_commodity: "به تفکیک کشورها و کالا",
  tv_post_pair: "به تفکیک گمرک ورود و خروج", tv_post_in: "به تفکیک گمرک ورود", tv_post_out: "به تفکیک گمرک خروج",
  tv_post_pair_commodity: "به تفکیک گمرک‌ها و کالا",
});
Object.assign(ps, {
  tradeTables: "د سرچینې د جدولونو کرښې", tradeView: "جدول",
  tradeNational: "هره کرښه د ټول هېواد لپاره ده: سرچینه د ولایت په کچه سوداګري نه لري. جدولونه یو له بل سره نه جمع کیږي.",
  tradeFind: "توکی، هېواد یا HS کوډ ولټوئ", tradeFindTransit: "توکی، هېواد یا ګمرک ولټوئ",
  tradeRows: "د سرچینې د فایل {table} جدول، {n} کرښې، له لوی څخه کوچني ته.", tradeNoRows: "هېڅ کرښه له دې لټون سره برابره نه ده.",
  tradeInUsd: "ارزښتونه په امریکایي ډالرو.", tradeInTonnes: "اندازې په ټن.", tradeMore: "{n} نورې کرښې",
  tradeNarrow: "لومړۍ {n} کرښې ښودل شوې دي. د نورو موندلو لپاره د لټون په خانه کې ولیکئ.",
  tv_sector: "د سکتور له مخې", tv_group: "د توکو د ډلې له مخې", tv_commodity: "د توکي له مخې", tv_country: "د هېواد له مخې",
  tv_destination: "د مقصد هېواد له مخې", tv_producer: "د تولیدوونکي هېواد له مخې", tv_origin: "د مبدأ هېواد له مخې",
  tv_producer_destination: "د تولیدوونکي او مقصد هېواد له مخې", tv_origin_destination: "د مبدأ او مقصد له مخې",
  tv_partner_commodity: "د هېواد او توکي له مخې", tv_origin_partner_commodity: "د هېوادونو او توکي له مخې",
  tv_post_pair: "د ننوتلو او وتلو ګمرک له مخې", tv_post_in: "د ننوتلو ګمرک له مخې", tv_post_out: "د وتلو ګمرک له مخې",
  tv_post_pair_commodity: "د ګمرکونو او توکي له مخې",
});

// Records of a funder's list under a national count. Dari and Pashto are drafts.
Object.assign(en, {
  projRecords: "Records of the funder's list",
  projNote: "One row is one record of the funder's own list. A status describes the financing, not works on the ground. Each amount belongs to its record: amounts are not added up. The list gives no place precise enough to draw, so nothing of it is on the map.",
  projStatus: "Status", projAll: "All statuses ({n})", projFind: "Search title, agency or sector",
  projCount: "{n} records, newest first by the funder's date.", projNone: "No record matches.",
  ps_pipeline: "Pipeline (in preparation)", ps_active: "Active", ps_finalisation: "Finalisation", ps_closed: "Closed",
  ps_cancelled: "Cancelled or dropped", ps_suspended: "Suspended", ps_unknown: "Status not stated",
  projInWords: "Status in the funder's words",
  pd_approved_on: "Approved by the board", pd_closing_on: "Closing date", pd_start_planned: "Planned start",
  pd_start_actual: "Actual start", pd_end_planned: "Planned end", pd_end_actual: "Actual end",
  projAmount: "Amount", pa_commitment: "Commitment", pa_proposed: "Proposed, not a commitment", projUsd: "US$ {v}",
  projDisbursed: "Disbursed, as the file reports", projNoDisbursed: "No disbursement in the file", projLastPaid: "(last one on {d})",
  projInstrument: "Instrument", projSectors: "Sectors", projAgency: "Implementing agency", projRef: "Identifier",
  projPage: "This record on the funder's site",
});
Object.assign(prs, {
  projRecords: "ثبت‌های فهرست تمویل‌کننده",
  projNote: "هر سطر یک ثبت از فهرست خود تمویل‌کننده است. وضعیت، وضعیت تمویل را بیان می‌کند، نه کار در ساحه را. هر مبلغ مربوط به همان ثبت است: مبلغ‌ها با هم جمع نمی‌شوند. فهرست جای دقیقی برای ترسیم نمی‌دهد، بنابراین چیزی از آن روی نقشه نیست.",
  projStatus: "وضعیت", projAll: "همهٔ وضعیت‌ها ({n})", projFind: "جستجوی عنوان، اداره یا سکتور",
  projCount: "{n} ثبت، از تازه به کهنه بر اساس تاریخ تمویل‌کننده.", projNone: "هیچ ثبتی با این جستجو برابر نیست.",
  ps_pipeline: "در دست تهیه", ps_active: "فعال", ps_finalisation: "در مرحلهٔ نهایی", ps_closed: "بسته‌شده",
  ps_cancelled: "لغو یا حذف‌شده", ps_suspended: "معلق", ps_unknown: "وضعیت بیان نشده",
  projInWords: "وضعیت به گفتهٔ تمویل‌کننده",
  pd_approved_on: "تصویب هیئت مدیره", pd_closing_on: "تاریخ ختم", pd_start_planned: "آغاز پلان‌شده",
  pd_start_actual: "آغاز واقعی", pd_end_planned: "ختم پلان‌شده", pd_end_actual: "ختم واقعی",
  projAmount: "مبلغ", pa_commitment: "تعهد", pa_proposed: "پیشنهادی، نه تعهد", projUsd: "{v} دالر امریکایی",
  projDisbursed: "پرداخت‌شده، به گزارش فایل", projNoDisbursed: "در فایل هیچ پرداختی نیست", projLastPaid: "(آخرین پرداخت در {d})",
  projInstrument: "نوع تمویل", projSectors: "سکتورها", projAgency: "ادارهٔ تطبیق‌کننده", projRef: "شناسه",
  projPage: "این ثبت در سایت تمویل‌کننده",
});
Object.assign(ps, {
  projRecords: "د تمویلوونکي د لړلیک ثبتونه",
  projNote: "هره کرښه د تمویلوونکي د خپل لړلیک یو ثبت دی. حالت د تمویل حالت بیانوي، نه په ساحه کې کار. هره اندازه د خپل ثبت ده: اندازې سره نه جمع کیږي. لړلیک د رسمولو لپاره دقیق ځای نه ورکوي، نو له هغه څخه هېڅ شی په نقشه نشته.",
  projStatus: "حالت", projAll: "ټول حالتونه ({n})", projFind: "سرلیک، اداره یا سکتور ولټوئ",
  projCount: "{n} ثبتونه، د تمویلوونکي د نېټې له مخې له نوي څخه زاړه ته.", projNone: "هېڅ ثبت له دې لټون سره برابر نه دی.",
  ps_pipeline: "د چمتووالي په حال کې", ps_active: "فعال", ps_finalisation: "په وروستي پړاو کې", ps_closed: "تړل شوی",
  ps_cancelled: "لغوه یا لرې شوی", ps_suspended: "ځنډول شوی", ps_unknown: "حالت نه دی ویل شوی",
  projInWords: "حالت د تمویلوونکي په وینا",
  pd_approved_on: "د بورډ تصویب", pd_closing_on: "د تړلو نېټه", pd_start_planned: "پلان شوی پیل",
  pd_start_actual: "واقعي پیل", pd_end_planned: "پلان شوی پای", pd_end_actual: "واقعي پای",
  projAmount: "اندازه", pa_commitment: "ژمنه", pa_proposed: "وړاندیز شوې، ژمنه نه ده", projUsd: "{v} امریکایي ډالر",
  projDisbursed: "ورکړل شوې، د فایل په راپور", projNoDisbursed: "په فایل کې هېڅ ورکړه نشته", projLastPaid: "(وروستۍ ورکړه په {d})",
  projInstrument: "د تمویل ډول", projSectors: "سکتورونه", projAgency: "پلي کوونکې اداره", projRef: "پېژندنه",
  projPage: "دا ثبت د تمویلوونکي په سایټ کې",
});

// Land and water: named landforms and water bodies (GeoNames), canals, elevation (expansion step 5).
Object.assign(en, {
  landWater: "Land and water", land: "Land and water", l_landform: "Mountains, valleys and plains (GeoNames)",
  l_waterbody: "Lakes, reservoirs and glaciers (GeoNames)", l_water: "Rivers and streams (OSM)", l_canal: "Canals (OSM)",
  lf_range: "Mountain range", lf_mountain: "Mountain", lf_peak: "Peak", lf_hill: "Hill", lf_ridge: "Ridge", lf_valley: "Valley",
  lf_plain: "Plain", lf_plateau: "Plateau", lf_desert: "Desert", lf_gorge: "Gorge", lf_depression: "Depression",
  wb_lake: "Lake", wb_reservoir: "Reservoir", wb_glacier: "Glacier", metres: "{v} m",
  elevGazetteer: "Elevation in the gazetteer", elevModel: "Terrain model at the point",
  elevModelNote: "Modelled: the mean of a 90 m or 900 m cell (SRTM or GTOPO30), as GeoNames gives it.",
  localNameNote: "The name in Arabic script is one of the gazetteer's alternate names; the gazetteer does not say whether it is Dari or Pashto.",
  gnChanged: "Last changed in the gazetteer", gnRecord: "Record on GeoNames", gnRomanised: "Romanised in the gazetteer",
  landformNote: "A name with one position, not an outline: a mountain range or a plain is one point. Positions were not checked here.",
});
Object.assign(prs, {
  landWater: "زمین و آب", land: "زمین و آب", l_landform: "کوه‌ها، دره‌ها و دشت‌ها (GeoNames)",
  l_waterbody: "جهیل‌ها، ذخیره‌گاه‌ها و یخچال‌ها (GeoNames)", l_water: "دریاها و جوی‌ها (OSM)", l_canal: "کانال‌ها (OSM)",
  lf_range: "سلسله کوه", lf_mountain: "کوه", lf_peak: "قله", lf_hill: "تپه", lf_ridge: "پشته", lf_valley: "دره",
  lf_plain: "دشت", lf_plateau: "فلات", lf_desert: "صحرا", lf_gorge: "تنگی", lf_depression: "گودال",
  wb_lake: "جهیل", wb_reservoir: "ذخیره‌گاه آب", wb_glacier: "یخچال طبیعی", metres: "{v} متر",
  elevGazetteer: "ارتفاع در فهرست نام‌ها", elevModel: "مدل زمین در این نقطه",
  elevModelNote: "مدل‌شده: اوسط یک خانهٔ ۹۰ یا ۹۰۰ متری (SRTM یا GTOPO30)، چنان‌که GeoNames می‌دهد.",
  localNameNote: "نام به خط عربی یکی از نام‌های دیگر در فهرست است؛ فهرست نمی‌گوید که این نام دری است یا پشتو.",
  gnChanged: "آخرین تغییر در فهرست نام‌ها", gnRecord: "ثبت در GeoNames", gnRomanised: "نام لاتین در فهرست",
  landformNote: "نامی با یک موقعیت، نه حدود آن: یک سلسله کوه یا یک دشت یک نقطه است. موقعیت‌ها این‌جا بررسی نشده‌اند.",
});
Object.assign(ps, {
  landWater: "ځمکه او اوبه", land: "ځمکه او اوبه", l_landform: "غرونه، درې او دښتې (GeoNames)",
  l_waterbody: "ډنډونه، زېرمې او یخچالونه (GeoNames)", l_water: "سیندونه او ویالې (OSM)", l_canal: "کانالونه (OSM)",
  lf_range: "غرنۍ لړۍ", lf_mountain: "غر", lf_peak: "څوکه", lf_hill: "غونډۍ", lf_ridge: "پشته", lf_valley: "دره",
  lf_plain: "دښته", lf_plateau: "فلات", lf_desert: "صحرا", lf_gorge: "تنګی", lf_depression: "ژوره ځمکه",
  wb_lake: "ډنډ", wb_reservoir: "د اوبو زېرمه", wb_glacier: "یخچال", metres: "{v} متره",
  elevGazetteer: "د نومونو په لړلیک کې لوړوالی", elevModel: "په دې ټکي کې د ځمکې ماډل",
  elevModelNote: "ماډل شوی: د ۹۰ یا ۹۰۰ متري خانې منځنی (SRTM یا GTOPO30)، لکه څنګه چې GeoNames یې ورکوي.",
  localNameNote: "په عربي لیک نوم په لړلیک کې یو بل نوم دی؛ لړلیک نه وايي چې دا نوم دري دی که پښتو.",
  gnChanged: "په لړلیک کې وروستی بدلون", gnRecord: "په GeoNames کې ثبت", gnRomanised: "په لړلیک کې لاتیني نوم",
  landformNote: "یو نوم له یوه ځای سره، نه د هغه پوله: یوه غرنۍ لړۍ یا دښته یو ټکی دی. ځایونه دلته نه دي کتل شوي.",
});

// Rivers and basins, modelled (HydroATLAS, expansion step 6). Every figure is the model's, none is gauged.
Object.assign(en, {
  l_rivers: "River network, modelled (HydroATLAS)", l_basin: "River basins, modelled (HydroATLAS)",
  riverKey: "Wider lines drain more land. Click a river to follow it up and down.",
  basinKey: "Thick lines: basins (level 4). Thin lines: sub-basins (level 6). Click one for its figures.",
  traceKey: "Solid: upstream. Dashed: downstream.",
  pct: "{v}%", m3s: "{v} m³/s", km2: "{v} km²", mmYear: "{v} mm a year", upKm2: "{v} km² drain here",
  traceLabel: "Follow the river", traceUp: "Upstream: all that drains here", traceDown: "Downstream: where the water goes",
  traceUpBasins: "Basins upstream", traceDownBasins: "Basins downstream",
  reachUnnamed: "Unnamed reach", reachKind: "River reach, modelled", reachOutside: "Just outside the national boundary",
  upArea: "Land upstream", flowModel: "Average flow (model)", flowRange: "monthly means from {lo} to {hi}",
  strahler: "Stream order (Strahler)", glacierUp: "Glacier upstream", irrigatedUp: "Irrigated land upstream",
  upNetwork: "Upstream on this map", upNetworkValue: "{n} reaches, {km} km of river", upNone: "None: the network starts here",
  downNetwork: "Downstream", afterKm: "after {km} km", nextReach: "next reach",
  end_leaves: "Leaves the country after {km} km", end_sink: "Ends in an inland basin after {km} km",
  end_outlet: "Reaches its outlet after {km} km", endCut: "Followed for 5,000 reaches; the list stops there",
  inBasins: "Basins", basinUnnamed: "Unnamed basin", basinLevel4: "Basin (level 4)", basinLevel6: "Sub-basin (level 6)",
  nameFromOsm: "Name from OpenStreetMap: {p} of this reach lies within about 500 m of a mapped river of that name. The model names no rivers.",
  nameSmall: "No name: only reaches with at least 100 km² upstream are matched to OpenStreetMap names.",
  nameNone: "No name: no named OpenStreetMap river runs along most of this reach.",
  reachOutsideNote: "This reach lies just outside the national boundary. It is drawn because it joins two parts of the network inside the country.",
  riverModelNote: "Modelled by HydroATLAS from a 15 arc-second (about 450 m) elevation grid: the line is where water would run, not a surveyed channel. Flows are model averages for 1971–2000 without canals, dams or withdrawals, not gauge readings.",
  basinScale: "Basin size", basinOf: "{name} basin", areaIn: "Area in Afghanistan", areaShare: "{p} of the whole basin's {all}",
  flowOutlet: "Average flow at its outlet (model)", runoff: "Runoff (model)", meanElevation: "Mean elevation", drains: "Drains",
  drainsLine: "{where}; {endo}", drainsOut: "Out of the country", drainsNext: "Into the next basin on this map",
  drainsOwn: "To its own outlet", endoYes: "its water never reaches the sea", endoNo: "its water reaches the sea",
  basinNamedNote: "Named after its main river: the largest river in it with a name matched from OpenStreetMap that drains at least half as much land as its largest river. The source numbers basins and names none.",
  basinUnnamedNote: "The source numbers basins and names none, and the largest river in this one has no matched name.",
  basinModelNote: "Modelled by HydroBASINS from the same elevation grid. These are not the national watershed atlas's five basins and 41 sub-basins, which follow their own lines.",
  areaMapped: "Mapped area", minorCommoditiesRow: "Minor commodities",
  pegmatiteNote: "An outline from the 2007 USGS assessment maps: a field where pegmatites with these minerals were recorded. Not a measured resource and not a working mine.",
});
Object.assign(prs, {
  l_rivers: "شبکهٔ دریاها، مدل‌شده (HydroATLAS)", l_basin: "حوزه‌های دریایی، مدل‌شده (HydroATLAS)",
  riverKey: "خط پهن‌تر زمین بیشتری را آب می‌دهد. روی یک دریا کلیک کنید تا بالا و پایین آن را دنبال کنید.",
  basinKey: "خط‌های ضخیم: حوزه‌ها (سطح ۴). خط‌های نازک: حوزه‌های فرعی (سطح ۶). برای ارقام روی یکی کلیک کنید.",
  traceKey: "خط پیوسته: بالادست. خط بریده: پایین‌دست.",
  pct: "{v}٪", m3s: "{v} متر مکعب در ثانیه", km2: "{v} کیلومتر مربع", mmYear: "{v} ملی‌متر در سال", upKm2: "آب {v} کیلومتر مربع به این‌جا می‌رسد",
  traceLabel: "دنبال کردن دریا", traceUp: "بالادست: هرچه به این‌جا می‌ریزد", traceDown: "پایین‌دست: آب به کجا می‌رود",
  traceUpBasins: "حوزه‌های بالادست", traceDownBasins: "حوزه‌های پایین‌دست",
  reachUnnamed: "بخش بی‌نام دریا", reachKind: "بخشی از دریا، مدل‌شده", reachOutside: "اندکی بیرون از سرحد ملی",
  upArea: "زمین بالادست", flowModel: "اوسط جریان (مدل)", flowRange: "اوسط ماهانه از {lo} تا {hi}",
  strahler: "درجهٔ جریان (Strahler)", glacierUp: "یخچال در بالادست", irrigatedUp: "زمین آبی در بالادست",
  upNetwork: "بالادست در این نقشه", upNetworkValue: "{n} بخش، {km} کیلومتر دریا", upNone: "هیچ: شبکه از این‌جا آغاز می‌شود",
  downNetwork: "پایین‌دست", afterKm: "پس از {km} کیلومتر", nextReach: "بخش بعدی",
  end_leaves: "پس از {km} کیلومتر از کشور بیرون می‌رود", end_sink: "پس از {km} کیلومتر در یک حوزهٔ بسته پایان می‌یابد",
  end_outlet: "پس از {km} کیلومتر به مصب خود می‌رسد", endCut: "۵٬۰۰۰ بخش دنبال شد؛ فهرست همین‌جا قطع می‌شود",
  inBasins: "حوزه‌ها", basinUnnamed: "حوزهٔ بی‌نام", basinLevel4: "حوزه (سطح ۴)", basinLevel6: "حوزهٔ فرعی (سطح ۶)",
  nameFromOsm: "نام از OpenStreetMap: {p} این بخش در فاصلهٔ حدود ۵۰۰ متری دریایی به همین نام است. خود مدل هیچ دریایی را نام نمی‌گذارد.",
  nameSmall: "بی‌نام: تنها بخش‌هایی که دست‌کم ۱۰۰ کیلومتر مربع بالادست دارند با نام‌های OpenStreetMap جور شده‌اند.",
  nameNone: "بی‌نام: هیچ دریای نام‌دار OpenStreetMap در امتداد بیشتر این بخش نیست.",
  reachOutsideNote: "این بخش اندکی بیرون از سرحد ملی است. نشان داده شده چون دو بخش شبکه را در داخل کشور به هم وصل می‌کند.",
  riverModelNote: "مدل‌شده توسط HydroATLAS از شبکهٔ ارتفاع ۱۵ ثانیهٔ قوسی (حدود ۴۵۰ متر): خط جایی است که آب جاری می‌شد، نه بستر سروی‌شده. جریان‌ها اوسط مدل برای ۱۹۷۱ تا ۲۰۰۰ اند، بدون کانال، بند و برداشت آب؛ اندازه‌گیری ایستگاه نیستند.",
  basinScale: "اندازهٔ حوزه", basinOf: "حوزهٔ {name}", areaIn: "مساحت در افغانستان", areaShare: "{p} از {all} کل حوزه",
  flowOutlet: "اوسط جریان در خروجی (مدل)", runoff: "رواناب (مدل)", meanElevation: "اوسط ارتفاع", drains: "آب به کجا می‌رود",
  drainsLine: "{where}؛ {endo}", drainsOut: "بیرون از کشور", drainsNext: "به حوزهٔ بعدی در این نقشه",
  drainsOwn: "به خروجی خودش", endoYes: "آب آن هرگز به بحر نمی‌رسد", endoNo: "آب آن به بحر می‌رسد",
  basinNamedNote: "به نام دریای اصلی آن: بزرگ‌ترین دریای نام‌دار آن (نام از OpenStreetMap) که دست‌کم نیمِ زمینِ بزرگ‌ترین دریای حوزه را زهکشی می‌کند. منبع حوزه‌ها را شماره می‌دهد و نام نمی‌گذارد.",
  basinUnnamedNote: "منبع حوزه‌ها را شماره می‌دهد و نام نمی‌گذارد، و بزرگ‌ترین دریای این حوزه نام جورشده ندارد.",
  basinModelNote: "مدل‌شده توسط HydroBASINS از همان شبکهٔ ارتفاع. این‌ها پنج حوزه و ۴۱ حوزهٔ فرعی اطلس ملی آبریز نیستند که خطوط خود را دارند.",
  areaMapped: "مساحت نقشه‌شده", minorCommoditiesRow: "مواد فرعی",
  pegmatiteNote: "حدودی از نقشه‌های ارزیابی USGS سال ۲۰۰۷: ساحه‌ای که پگماتیت با این منرال‌ها در آن ثبت شده است. ذخیرهٔ اندازه‌گیری‌شده یا معدن فعال نیست.",
});
Object.assign(ps, {
  l_rivers: "د سیندونو شبکه، ماډل شوې (HydroATLAS)", l_basin: "د سیندونو حوزې، ماډل شوې (HydroATLAS)",
  riverKey: "پلنه کرښه ډېره ځمکه اوبه کوي. پر یوه سیند کلیک وکړئ چې پورته او ښکته یې تعقیب کړئ.",
  basinKey: "پېړې کرښې: حوزې (۴ کچه). نرۍ کرښې: فرعي حوزې (۶ کچه). د شمېرو لپاره پر یوې کلیک وکړئ.",
  traceKey: "پرله‌پسې کرښه: پورته‌خوا. پرې‌پرې کرښه: ښکته‌خوا.",
  pct: "{v}٪", m3s: "{v} متر مکعب په ثانیه کې", km2: "{v} کیلومتر مربع", mmYear: "{v} ملي‌متره په کال کې", upKm2: "د {v} کیلومتر مربع اوبه دلته راځي",
  traceLabel: "سیند تعقیبول", traceUp: "پورته‌خوا: هر څه چې دلته بهېږي", traceDown: "ښکته‌خوا: اوبه چېرته ځي",
  traceUpBasins: "پورته‌خوا حوزې", traceDownBasins: "ښکته‌خوا حوزې",
  reachUnnamed: "د سیند بې‌نومه برخه", reachKind: "د سیند برخه، ماډل شوې", reachOutside: "له ملي پولې لږ بهر",
  upArea: "پورته‌خوا ځمکه", flowModel: "منځنی بهیر (ماډل)", flowRange: "میاشتنی منځنی له {lo} تر {hi}",
  strahler: "د بهیر درجه (Strahler)", glacierUp: "پورته‌خوا یخچال", irrigatedUp: "پورته‌خوا اوبه لرونکې ځمکه",
  upNetwork: "په دې نقشه کې پورته‌خوا", upNetworkValue: "{n} برخې، {km} کیلومتره سیند", upNone: "هېڅ: شبکه له دې ځایه پیلېږي",
  downNetwork: "ښکته‌خوا", afterKm: "له {km} کیلومترو وروسته", nextReach: "بله برخه",
  end_leaves: "له {km} کیلومترو وروسته له هېواده وځي", end_sink: "له {km} کیلومترو وروسته په یوه تړلې حوزه کې پای ته رسي",
  end_outlet: "له {km} کیلومترو وروسته خپلې خولې ته رسي", endCut: "۵٬۰۰۰ برخې تعقیب شوې؛ لېست دلته درېږي",
  inBasins: "حوزې", basinUnnamed: "بې‌نومه حوزه", basinLevel4: "حوزه (۴ کچه)", basinLevel6: "فرعي حوزه (۶ کچه)",
  nameFromOsm: "نوم له OpenStreetMap: د دې برخې {p} د همدې نوم له سیند سره نږدې ۵۰۰ متره واټن کې دی. ماډل پخپله هېڅ سیند نه نوموي.",
  nameSmall: "بې‌نومه: یوازې هغه برخې چې لږ تر لږه ۱۰۰ کیلومتر مربع پورته‌خوا لري د OpenStreetMap له نومونو سره سمې شوې دي.",
  nameNone: "بې‌نومه: د OpenStreetMap هېڅ نوم‌لرونکی سیند د دې برخې د ډېرې برخې په اوږدو کې نه بهېږي.",
  reachOutsideNote: "دا برخه له ملي پولې لږ بهر ده. ښودل شوې ځکه چې د هېواد دننه د شبکې دوه برخې سره نښلوي.",
  riverModelNote: "د HydroATLAS له خوا د ۱۵ قوسي ثانیو (نږدې ۴۵۰ متره) د لوړوالي له شبکې ماډل شوې: کرښه هغه ځای دی چې اوبه به پکې بهېدې، نه سروې شوې بستر. بهیرونه د ۱۹۷۱ تر ۲۰۰۰ د ماډل منځني دي، پرته له کانالونو، بندونو او اوبو اخیستلو؛ د سټېشن اندازې نه دي.",
  basinScale: "د حوزې اندازه", basinOf: "د {name} حوزه", areaIn: "په افغانستان کې مساحت", areaShare: "د ټولې حوزې له {all} څخه {p}",
  flowOutlet: "په وتلو ځای کې منځنی بهیر (ماډل)", runoff: "روانې اوبه (ماډل)", meanElevation: "منځنی لوړوالی", drains: "اوبه چېرته ځي",
  drainsLine: "{where}؛ {endo}", drainsOut: "له هېواده بهر", drainsNext: "په دې نقشه کې بلې حوزې ته",
  drainsOwn: "خپل وتلو ځای ته", endoYes: "اوبه یې هېڅکله سمندر ته نه رسېږي", endoNo: "اوبه یې سمندر ته رسېږي",
  basinNamedNote: "د خپل اصلي سیند په نوم: په حوزه کې تر ټولو لوی نوم‌لرونکی سیند (نوم له OpenStreetMap څخه) چې لږ تر لږه د حوزې د تر ټولو لوی سیند د ځمکې نیمایي اوبه راټولوي. سرچینه حوزې شمېروي او نه یې نوموي.",
  basinUnnamedNote: "سرچینه حوزې شمېروي او نه یې نوموي، او د دې حوزې تر ټولو لوی سیند سم شوی نوم نه لري.",
  basinModelNote: "د HydroBASINS له خوا د همغه لوړوالي له شبکې ماډل شوې. دا د ملي اوبو اطلس پنځه حوزې او ۴۱ فرعي حوزې نه دي، چې خپلې کرښې لري.",
  areaMapped: "پر نقشه مساحت", minorCommoditiesRow: "فرعي مواد",
  pegmatiteNote: "د USGS د ۲۰۰۷ کال د ارزونې له نقشو یوه پوله: هغه ساحه چې پکې د دې منرالونو پګماټیټ ثبت شوي. اندازه شوې زېرمه یا فعال کان نه دی.",
});

// Expansion step 8: layer opacity, the time slider, comparing two places. Dari and Pashto are drafts.
Object.assign(en, {
  opacity: "Opacity", pctValue: "{n}%", play: "Play", pause: "Pause", periodOf: "{i} of {n} periods",
  sameScale: "One colour scale for all periods of this source: a place changes colour only where its value changes. The periods are spaced by their dates.",
  compareWith: "Compare with another place", comparePick: "Province or district", compareMapHint: "Or click a place on the map.",
  compareTitle: "{a} and {b}", levelsDiffer: "A province and a district: their sizes differ.",
  compareNote: "Each value is the latest this site holds for the place, from the source shown under it. Where the sources or years differ, the two values are not directly comparable. A place with no figure has none in any source here; that is not a zero.",
  areaRow: "Area", noFigure: "No figure", diffSources: "Different sources", diffYears: "Different years", mappedRecords: "Mapped features and records",
});
Object.assign(prs, {
  opacity: "وضوح", pctValue: "{n}٪", play: "پخش", pause: "توقف", periodOf: "دورهٔ {i} از {n}",
  sameScale: "یک مقیاس رنگ برای همهٔ دوره‌های این منبع: رنگ یک مکان تنها جایی تغییر می‌کند که رقم آن تغییر کند. فاصلهٔ دوره‌ها به اندازهٔ تاریخ‌های آن‌هاست.",
  compareWith: "مقایسه با مکان دیگر", comparePick: "ولایت یا ولسوالی", compareMapHint: "یا روی مکانی در نقشه کلیک کنید.",
  compareTitle: "{a} و {b}", levelsDiffer: "یک ولایت و یک ولسوالی: اندازهٔ آن‌ها فرق دارد.",
  compareNote: "هر رقم تازه‌ترین رقمی است که این سایت برای آن مکان دارد، از منبعی که زیر آن آمده. جایی که منبع یا سال فرق دارد، دو رقم مستقیماً قابل مقایسه نیستند. مکانی که رقمی ندارد، در هیچ منبعی در اینجا رقم ندارد؛ این صفر نیست.",
  areaRow: "مساحت", noFigure: "رقمی نیست", diffSources: "منابع متفاوت", diffYears: "سال‌های متفاوت", mappedRecords: "موارد ثبت‌شده در نقشه",
});
Object.assign(ps, {
  opacity: "ښکاره‌والی", pctValue: "{n}٪", play: "پیلول", pause: "درول", periodOf: "موده {i} له {n}",
  sameScale: "د دې سرچینې ټولو مودو لپاره د رنګ یوه پیمانه: د یوه ځای رنګ یوازې هلته بدلېږي چې شمېره یې بدله شي. د مودو ترمنځ واټن د هغوی د نېټو په اندازه دی.",
  compareWith: "له بل ځای سره پرتله", comparePick: "ولایت یا ولسوالي", compareMapHint: "یا په نقشه کې پر یوه ځای کلیک وکړئ.",
  compareTitle: "{a} او {b}", levelsDiffer: "یو ولایت او یوه ولسوالي: اندازه یې توپیر لري.",
  compareNote: "هره شمېره هغه وروستۍ شمېره ده چې دا سایټ یې د هغه ځای لپاره لري، له هغې سرچینې چې لاندې یې ښودل شوې. چېرې چې سرچینې یا کلونه توپیر ولري، دواړه شمېرې په مستقیم ډول د پرتلې وړ نه دي. هغه ځای چې شمېره نه لري، دلته په هېڅ سرچینه کې شمېره نه لري؛ دا صفر نه دی.",
  areaRow: "مساحت", noFigure: "شمېره نشته", diffSources: "بېلې سرچینې", diffYears: "بېل کلونه", mappedRecords: "پر نقشه ثبت شوي توکي",
});

// Expansion step 8: the coverage page. Dari and Pashto are drafts.
Object.assign(en, {
  coverage: "Coverage",
  coverageIntro: "What this site holds for each subject and each place, and where it holds nothing. These are counts of what is here: a gap stays a gap, and no figure is filled in from a neighbouring place or from the national total.",
  bySubject: "By subject and level", subject: "Subject", forAll: "{n} for all {of}", noneHeld: "None",
  bySubjectNote: "Statistics with at least one current figure at each level. Under each count: how many of them have a figure for every province or district.",
  byPlace: "Place by place", allProvinces: "All provinces", recordsView: "Records on the map", allSubjects: "All subjects",
  allRecords: "All records", ofN: "of {n}", level: "Level", show: "Show",
  byPlaceNote: "A statistic counts for a place when the place has a current figure for it, from any source and period. A higher count means more is documented here, not that the figures are better: modelled and satellite figures cover every district alike.",
  shadeStats: "Darker cells hold a larger share of the subject's statistics. The number in each cell is the count.",
  shadeRecords: "Darker cells hold more records than most of the places shown. Volunteer-mapped records and older surveys: completeness varies, and a count is not an official total.",
  byStatistic: "Statistic by statistic",
  byStatisticNote: "Old: the newest figure is for a period that ended before {date}. Provisional: some figures are modelled, volunteer-mapped or derived from such figures, and are marked so wherever they appear. Where sources disagree, both values are kept.",
  f_incomplete: "Not every place", f_old: "Old", f_provisional: "Provisional", f_several: "Several sources", f_disagree: "Sources disagree",
  nStats: "{n} statistics", oneStat: "1 statistic", heldFor: "Held for", heldProvinces: "{n} of {of} provinces",
  heldDistricts: "{n} of {of} districts", noFigureFor: "No figure for {names}", newest: "Newest", nPeriods: "{n} periods",
  onePeriod: "1 period", notes: "Notes", oldNote: "Newest period ended {date}", provNote: "{n} of {m} figures provisional",
  severalNote: "{n} sources, shown side by side", disagreeNote: "Sources disagree: an open review item on the Data sources page",
  noneShown: "No statistic matches.",
  layerOrder: "Layers draw in a fixed order: points over lines over areas, so no layer hides a point or a boundary. Lower an area's opacity to see what lies under it.",
});
Object.assign(prs, {
  coverage: "پوشش",
  coverageIntro: "آنچه این سایت برای هر موضوع و هر مکان دارد، و جاهایی که هیچ رقمی ندارد. این‌ها شمار موجودی همین سایت است: خلا خالی می‌ماند و هیچ رقمی از مکان همسایه یا از رقم ملی پُر نمی‌شود.",
  bySubject: "به تفکیک موضوع و سطح", subject: "موضوع", forAll: "{n} برای همهٔ {of}", noneHeld: "هیچ",
  bySubjectNote: "شاخص‌هایی که در هر سطح دست‌کم یک رقم جاری دارند. زیر هر شمار: چند تای آن‌ها برای همهٔ ولایات یا ولسوالی‌ها رقم دارند.",
  byPlace: "مکان به مکان", allProvinces: "همهٔ ولایات", recordsView: "موارد روی نقشه", allSubjects: "همهٔ موضوعات",
  allRecords: "همهٔ موارد", ofN: "از {n}", level: "سطح", show: "نمایش",
  byPlaceNote: "یک شاخص برای مکانی شمرده می‌شود که برای آن رقم جاری داشته باشد، از هر منبع و هر دوره. شمار بیشتر یعنی ارقام بیشتری در اینجا ثبت است، نه این که ارقام بهتر اند: ارقام مدل‌شده و ماهواره‌ای همهٔ ولسوالی‌ها را یکسان می‌پوشانند.",
  shadeStats: "خانه‌های تیره‌تر سهم بیشتری از شاخص‌های آن موضوع را دارند. عدد هر خانه شمار است.",
  shadeRecords: "خانه‌های تیره‌تر از بیشتر مکان‌های نشان‌داده‌شده موارد بیشتری دارند. موارد داوطلبانه و سروی‌های قدیمی کامل نیستند و شمار رسمی نمی‌باشند.",
  byStatistic: "شاخص به شاخص",
  byStatisticNote: "قدیمی: تازه‌ترین رقم برای دوره‌ای است که پیش از {date} پایان یافته. موقت: برخی ارقام مدل‌شده، داوطلبانه یا برگرفته از چنین ارقامی اند و هر جا نشان داده شوند همین علامت را دارند. جایی که منابع اختلاف دارند، هر دو رقم نگه داشته می‌شود.",
  f_incomplete: "نه برای همهٔ مکان‌ها", f_old: "قدیمی", f_provisional: "موقت", f_several: "چند منبع", f_disagree: "اختلاف منابع",
  nStats: "{n} شاخص", oneStat: "۱ شاخص", heldFor: "موجود برای", heldProvinces: "{n} از {of} ولایت",
  heldDistricts: "{n} از {of} ولسوالی", noFigureFor: "بدون رقم برای {names}", newest: "تازه‌ترین", nPeriods: "{n} دوره",
  onePeriod: "۱ دوره", notes: "یادداشت‌ها", oldNote: "تازه‌ترین دوره در {date} پایان یافته", provNote: "{n} از {m} رقم موقت",
  severalNote: "{n} منبع، در کنار هم", disagreeNote: "اختلاف منابع: موردی باز برای بررسی در صفحهٔ منابع ارقام",
  noneShown: "هیچ شاخصی مطابقت ندارد.",
  layerOrder: "لایه‌ها به ترتیب ثابت کشیده می‌شوند: نقطه‌ها روی خط‌ها و خط‌ها روی ساحه‌ها، تا هیچ لایه‌ای نقطه یا سرحدی را نپوشاند. برای دیدن زیر یک ساحه، وضوح آن را کم کنید.",
});
Object.assign(ps, {
  coverage: "پوښښ",
  coverageIntro: "دا سایټ د هرې موضوع او هر ځای لپاره څه لري، او چېرته هېڅ شمېره نه لري. دا یوازې د همدې سایټ د موجودو شیانو شمېر دی: تشه تشه پاتې کېږي، او هېڅ شمېره له ګاونډي ځای یا له ملي شمېرې نه ډکېږي.",
  bySubject: "د موضوع او کچې له مخې", subject: "موضوع", forAll: "{n} د ټولو {of} لپاره", noneHeld: "هېڅ",
  bySubjectNote: "هغه شاخصونه چې په هره کچه لږترلږه یوه اوسنۍ شمېره لري. د هرې شمېرې لاندې: څو یې د هر ولایت یا ولسوالۍ لپاره شمېره لري.",
  byPlace: "ځای په ځای", allProvinces: "ټول ولایتونه", recordsView: "پر نقشه توکي", allSubjects: "ټولې موضوعګانې",
  allRecords: "ټول توکي", ofN: "له {n}", level: "کچه", show: "ښودل",
  byPlaceNote: "یو شاخص د هغه ځای لپاره شمېرل کېږي چې ورته اوسنۍ شمېره ولري، له هرې سرچینې او هرې مودې. ډېر شمېر دا مانا لري چې دلته ډېر ثبت دي، نه دا چې شمېرې ښې دي: ماډل شوې او سپوږمکۍ شمېرې ټولې ولسوالۍ یو شان پوښي.",
  shadeStats: "تیاره خونې د هغې موضوع د شاخصونو لویه برخه لري. په هره خونه کې عدد شمېر دی.",
  shadeRecords: "تیاره خونې د ښودل شویو ډېرو ځایونو په پرتله ډېر توکي لري. رضاکارانه توکي او زړې سروې بشپړې نه دي او رسمي شمېر نه دی.",
  byStatistic: "شاخص په شاخص",
  byStatisticNote: "زوړ: وروستۍ شمېره د هغې مودې ده چې تر {date} مخکې پای ته رسېدلې. لنډمهاله: ځینې شمېرې ماډل شوې، رضاکارانه یا له داسې شمېرو اخیستل شوې دي، او هر چېرې چې ښودل کېږي همداسې نښه لري. چېرې چې سرچینې سره توپیر ولري، دواړه شمېرې ساتل کېږي.",
  f_incomplete: "نه د ټولو ځایونو لپاره", f_old: "زوړ", f_provisional: "لنډمهاله", f_several: "څو سرچینې", f_disagree: "د سرچینو توپیر",
  nStats: "{n} شاخصونه", oneStat: "۱ شاخص", heldFor: "د دې لپاره شته", heldProvinces: "{n} له {of} ولایتونو",
  heldDistricts: "{n} له {of} ولسوالیو", noFigureFor: "شمېره نشته: {names}", newest: "وروستۍ", nPeriods: "{n} مودې",
  onePeriod: "۱ موده", notes: "یادښتونه", oldNote: "وروستۍ موده په {date} پای ته رسېدلې", provNote: "{n} له {m} شمېرو لنډمهاله",
  severalNote: "{n} سرچینې، څنګ په څنګ", disagreeNote: "د سرچینو توپیر: د ارقامو د سرچینو په پاڼه کې د کتنې پرانیستی توکی",
  noneShown: "هېڅ شاخص سمون نه لري.",
  layerOrder: "پاڼې په ثابت ترتیب انځورېږي: ټکي پر کرښو او کرښې پر ساحو، څو هېڅ پاڼه یو ټکی یا پوله پټه نه کړي. د یوې ساحې لاندې لیدو لپاره یې ښکاره‌والی کم کړئ.",
});

// The simpler layout (30 Nov 2026): one panel with a Back bar, the page names, the footer, the phone top bar and
// sheet, the map tools and the floating legend. Dari and Pashto are drafts. `satisfies` makes tsc fail on a gap.
const shellEn = {
  navSources: "Data sources", navCoverage: "What data exists", navAbout: "About", navLabel: "Main", breadcrumb: "Breadcrumb",
  mapLabel: "Map of Afghanistan", backTo: "Back to {name}", wholeCountry: "Whole country", mapStyle: "Map style", menu: "Menu",
  expandPanel: "Expand panel", collapsePanel: "Collapse panel", viewFeature: "Map feature", viewCompare: "Comparison",
  footCounts: "{n} values from {s} publishers.", footChanged: "Data last changed {date}.",
  footIndependent: "An independent collection of public statistics and maps. Not a government website.",
  creditBy: "Developed by {name}", aboutLink: "About this site", covNational: "National figure only",
  ipc1: "Minimal", ipc2: "Stressed", ipc3: "Crisis", ipc4: "Emergency", ipc5: "Famine",
  errTitle: "Something broke on this page", errBody: "The data is safe; only the interface failed. Reload to try again.", errReload: "Reload",
  mlZoomIn: "Zoom in", mlZoomOut: "Zoom out", mlNorth: "Drag to rotate the map, click to point north", mlAttrib: "Show or hide the map credits",
  mlMarker: "Marker on the map", layersOn: "({n} on)", searchShort: "Search or ask a question",
};
Object.assign(en, shellEn);
Object.assign(prs, {
  navSources: "منابع ارقام", navCoverage: "کدام ارقام موجود است", navAbout: "دربارهٔ سایت", navLabel: "اصلی", breadcrumb: "مسیر",
  mapLabel: "نقشهٔ افغانستان", backTo: "برگشت به {name}", wholeCountry: "تمام کشور", mapStyle: "سبک نقشه", menu: "مینو",
  expandPanel: "بزرگ‌کردن پنل", collapsePanel: "کوچک‌کردن پنل", viewFeature: "مورد روی نقشه", viewCompare: "مقایسه",
  footCounts: "{n} رقم از {s} ناشر.", footChanged: "آخرین تغییر ارقام: {date}.",
  footIndependent: "مجموعهٔ مستقلِ احصائیه‌ها و نقشه‌های عمومی. این یک وب‌سایت دولتی نیست.",
  creditBy: "توسعه‌دهنده: {name}", aboutLink: "دربارهٔ این سایت", covNational: "تنها رقم ملی",
  ipc1: "حداقل", ipc2: "تحت فشار", ipc3: "بحران", ipc4: "اضطرار", ipc5: "قحطی",
  errTitle: "در این صفحه مشکلی پیش آمد", errBody: "ارقام سالم است؛ تنها صفحه از کار افتاد. برای تلاش دوباره صفحه را تازه کنید.", errReload: "تازه‌کردن",
  mlZoomIn: "بزرگ‌نمایی", mlZoomOut: "کوچک‌نمایی", mlNorth: "برای چرخاندن نقشه بکشید؛ برای رو به شمال کردن آن کلیک کنید", mlAttrib: "نمایش یا پنهان‌کردن منابع نقشه",
  mlMarker: "نشانه روی نقشه", layersOn: "({n} فعال)", searchShort: "جستجو کنید یا سؤال بپرسید",
} satisfies Record<keyof typeof shellEn, string>);
Object.assign(ps, {
  navSources: "د ارقامو سرچینې", navCoverage: "کوم ارقام شته", navAbout: "د سایټ په اړه", navLabel: "اصلي", breadcrumb: "لاره",
  mapLabel: "د افغانستان نقشه", backTo: "{name} ته ستنېدل", wholeCountry: "ټول هېواد", mapStyle: "د نقشې بڼه", menu: "مېنو",
  expandPanel: "پینل لویول", collapsePanel: "پینل کوچنی کول", viewFeature: "پر نقشه توکی", viewCompare: "پرتله",
  footCounts: "{n} شمېرې له {s} خپرونکو.", footChanged: "د ارقامو وروستی بدلون: {date}.",
  footIndependent: "د عامه احصائیو او نقشو یوه خپلواکه ټولګه. دا دولتي وېب‌پاڼه نه ده.",
  creditBy: "جوړوونکی: {name}", aboutLink: "د دې سایټ په اړه", covNational: "یوازې ملي شمېره",
  ipc1: "لږ تر لږه", ipc2: "تر فشار لاندې", ipc3: "بحران", ipc4: "بیړنی حالت", ipc5: "قحطي",
  errTitle: "په دې پاڼه کې ستونزه پېښه شوه", errBody: "ارقام خوندي دي؛ یوازې پاڼه له کاره ولوېده. د بیا هڅې لپاره پاڼه بیا پورته کړئ.", errReload: "بیا پورته کول",
  mlZoomIn: "نږدې کول", mlZoomOut: "لرې کول", mlNorth: "د نقشې د تاوولو لپاره یې کش کړئ؛ شمال ته د اړولو لپاره کلیک وکړئ", mlAttrib: "د نقشې د سرچینو ښودل یا پټول",
  mlMarker: "پر نقشه نښه", layersOn: "({n} فعالې)", searchShort: "ولټوئ یا پوښتنه وکړئ",
} satisfies Record<keyof typeof shellEn, string>);

// The statistic view (30 Nov 2026): the intro and start maps, the picker by topic, the controls, the legend and "How to
// read this map", and the national figure over the map. Dari and Pashto are drafts. `satisfies` makes tsc fail on a gap.
const statEn = {
  introLine: "Public statistics and maps for Afghanistan's {p} provinces and {d} districts, from {s} publishers. Every number links to its source.",
  // The start maps show each statistic's own name from the site's records; these stand in only where a name is missing.
  startWith: "Start with", start_pop: "Population", start_food: "Acute food insecurity phase", start_idps: "Internally displaced persons",
  start_girls: "Girls' share of students, government schools", start_health: "Hospitals and health centres per 100,000 people", start_quakes: "Earthquakes M4+ since 1990",
  changeStat: "Change statistic: {name}", findStat: "Find a statistic", topics: "Topics", allTopics: "All topics",
  someMaps: "{m} with a map", allMaps: "all with a map", noMaps: "none with a map", oneMap: "with a map",
  covBoth: "Map: provinces and districts", covProv: "Map: provinces", covDist: "Map: districts", covOf: "{n} of {of}",
  foundN: "{n} statistics found", foundOne: "1 statistic found", more: "More", less: "Less",
  mapLevel: "Map level", provOnly: "Provinces only", distOnly: "Districts only", districtsOnly: "Districts only for this statistic.",
  otherSrc: "Other sources", partOf: "Figures for", howToRead: "How to read this map", computedAs: "How it is computed:",
  quantProv: "Each colour holds about the same number of provinces.", quantDist: "Each colour holds about the same number of districts.",
  marksProv: "Each mark above the colour bar is one province.", marksDist: "Each mark above the colour bar is one district.",
  ipcScale: "Each colour is one phase of the IPC scale of acute food insecurity, from 1 (Minimal) to 5 (Famine).",
  fewerOf: "Fewer {u}", moreOf: "More {u}", lower: "Lower", higher: "Higher", legendLabel: "{name}: colours from {lo} to {hi}",
  hideFig: "Hide", showFig: "Show the chart on the map", showFigures: "Show the figures", figLabel: "Chart of {name}, {from} to {to}",
};
Object.assign(en, statEn);
Object.assign(prs, {
  introLine: "احصائیه‌ها و نقشه‌های عمومی برای {p} ولایت و {d} ولسوالی افغانستان، از {s} ناشر. هر رقم به منبع خود وصل است.",
  startWith: "شروع با", start_pop: "نفوس", start_food: "مرحلهٔ ناامنی حاد غذایی", start_idps: "بیجاشدگان داخلی",
  start_girls: "سهم دختران از شاگردان مکاتب دولتی", start_health: "شفاخانه ها و مراکز صحی برای هر ۱۰۰٬۰۰۰ نفر", start_quakes: "زلزله‌های با بزرگی ۴ و بیشتر از ۱۹۹۰ به این سو",
  changeStat: "تغییر شاخص: {name}", findStat: "یافتن شاخص", topics: "موضوعات", allTopics: "همهٔ موضوعات",
  someMaps: "{m} با نقشه", allMaps: "همه با نقشه", noMaps: "هیچ‌کدام نقشه ندارد", oneMap: "با نقشه",
  covBoth: "نقشه: ولایات و ولسوالی‌ها", covProv: "نقشه: ولایات", covDist: "نقشه: ولسوالی‌ها", covOf: "{n} از {of}",
  foundN: "{n} شاخص پیدا شد", foundOne: "۱ شاخص پیدا شد", more: "بیشتر", less: "کمتر",
  mapLevel: "سطح نقشه", provOnly: "تنها ولایات", distOnly: "تنها ولسوالی‌ها", districtsOnly: "این شاخص تنها در سطح ولسوالی موجود است.",
  otherSrc: "منابع دیگر", partOf: "ارقام برای", howToRead: "این نقشه را چگونه بخوانید", computedAs: "طرز محاسبه:",
  quantProv: "در هر رنگ تقریباً شمار برابری از ولایات قرار دارد.", quantDist: "در هر رنگ تقریباً شمار برابری از ولسوالی‌ها قرار دارد.",
  marksProv: "هر نشانه بالای نوار رنگ یک ولایت است.", marksDist: "هر نشانه بالای نوار رنگ یک ولسوالی است.",
  ipcScale: "هر رنگ یک مرحله از مقیاس IPC برای ناامنی حاد غذایی است، از ۱ (حداقل) تا ۵ (قحطی).",
  fewerOf: "{u} کمتر", moreOf: "{u} بیشتر", lower: "کمتر", higher: "بیشتر", legendLabel: "{name}: رنگ‌ها از {lo} تا {hi}",
  hideFig: "پنهان کردن", showFig: "نمایش نمودار روی نقشه", showFigures: "نمایش ارقام", figLabel: "نمودار {name}، از {from} تا {to}",
} satisfies Record<keyof typeof statEn, string>);
Object.assign(ps, {
  introLine: "د افغانستان د {p} ولایتونو او {d} ولسوالیو لپاره عامه احصایې او نقشې، له {s} خپرونکو. هره شمېره له خپلې سرچینې سره تړلې ده.",
  startWith: "پیل له", start_pop: "نفوس", start_food: "د خوړو د حادې ناامنۍ پړاو", start_idps: "کورني بې ځایه شوي",
  start_girls: "په دولتي ښوونځیو کې د نجونو برخه", start_health: "په هرو ۱۰۰٬۰۰۰ تنو کې روغتونونه او روغتیايي مرکزونه", start_quakes: "له ۱۹۹۰ راهیسې د ۴ او ډېر شدت زلزلې",
  changeStat: "شاخص بدلول: {name}", findStat: "شاخص ومومئ", topics: "موضوعګانې", allTopics: "ټولې موضوعګانې",
  someMaps: "{m} له نقشې سره", allMaps: "ټول له نقشې سره", noMaps: "هېڅ یو نقشه نه لري", oneMap: "له نقشې سره",
  covBoth: "نقشه: ولایتونه او ولسوالۍ", covProv: "نقشه: ولایتونه", covDist: "نقشه: ولسوالۍ", covOf: "{n} له {of}",
  foundN: "{n} شاخصونه وموندل شول", foundOne: "۱ شاخص وموندل شو", more: "نور", less: "لږ",
  mapLevel: "د نقشې کچه", provOnly: "یوازې ولایتونه", distOnly: "یوازې ولسوالۍ", districtsOnly: "دا شاخص یوازې د ولسوالۍ په کچه شته.",
  otherSrc: "نورې سرچینې", partOf: "د کومې برخې شمېرې", howToRead: "دا نقشه څنګه ولولئ", computedAs: "څنګه حساب شوې:",
  quantProv: "په هر رنګ کې نږدې برابر شمېر ولایتونه دي.", quantDist: "په هر رنګ کې نږدې برابر شمېر ولسوالۍ دي.",
  marksProv: "د رنګ له پټې پورته هره نښه یو ولایت دی.", marksDist: "د رنګ له پټې پورته هره نښه یوه ولسوالي ده.",
  ipcScale: "هر رنګ د خوړو د حادې ناامنۍ د IPC پیمانې یو پړاو دی، له ۱ (لږ تر لږه) تر ۵ (قحطي).",
  fewerOf: "لږ {u}", moreOf: "ډېر {u}", lower: "ټیټ", higher: "لوړ", legendLabel: "{name}: رنګونه له {lo} تر {hi}",
  hideFig: "پټول", showFig: "پر نقشه چارټ ښودل", showFigures: "شمېرې ښودل", figLabel: "د {name} چارټ، له {from} تر {to}",
} satisfies Record<keyof typeof statEn, string>);

// Numbers, charts, source chips and wording (30 Nov 2026): the tier as a word, the source record in words, the status
// of each dataset as a sentence, and the review items. Dari and Pashto are drafts. `satisfies` makes tsc fail on a gap.
const numEn = {
  tierShort1: "Government", tierShort2: "International", tierShort3: "Research", tierShort4: "Volunteer", tierShort5: "Unverified",
  ci95: "95% confidence range {lo} to {hi}", incidents: "Incidents", depthKm: "{v} km", priceOf: "Price of {name}",
  disasterPlaced: "Placed at the district centre: OCHA reports incidents by district, not by exact location.",
  est_census: "Census", est_survey: "Survey", est_official_estimate: "Official estimate",
  est_international_estimate: "International estimate", est_modeled: "Model estimate", est_projection: "Projection",
  est_administrative: "Administrative records", est_crowdsourced: "Volunteer-mapped",
  est_derived: "Computed by this site from published figures", est_assessment: "Assessment",
  est_mapped_feature: "Mapped feature", est_published_record: "Published record", est_gazetteer_record: "Gazetteer record",
  conf_high: "High", conf_medium: "Medium", conf_low: "Low",
  noDataYet: "No data loaded from this publisher yet.",
  acc_api: "Through its API.", acc_download: "By file download.", acc_manual: "By hand, from its documents.", acc_unavailable: "Not available.",
  chk_accessed: "Data downloaded and read.", chk_reachable_no_data: "The site answered, but no machine-readable data was found.",
  chk_unreachable: "The site could not be reached.", chk_manual_only: "The figures are only in reports or PDFs that need copying by hand.",
  chk_not_checked: "Listed for completeness; not checked yet.",
  vs_published: "Published.", vs_fetched: "Downloaded; not checked yet.", vs_validated: "Checked; not published yet.",
  vs_pending_review: "Waiting for review before it is published.", vs_approved: "Approved; about to be published.",
  vs_rejected: "Rejected at review; nothing from it is shown.", vs_superseded: "Replaced by a newer version.",
  vs_failed: "The load failed; nothing from it is shown.", vs_none: "Not loaded yet.",
  run_no_change: "No change at the last check.",
  run_failed_kept: "The last update attempt failed, so the figures from the last successful load are shown.",
  run_failed: "The last update attempt failed.", run_running: "An update is running now.",
  run_pending_kept: "A newer download is waiting for review; the published figures are shown until then.",
  run_pending: "A newer download is waiting for review.",
  rk_conflict: "Sources disagree", rk_anomaly: "Unusual figures", rk_changed_dataset: "Dataset changed", rk_high_impact: "Large change",
  rk_low_confidence: "Low confidence", rk_boundary_discrepancy: "Boundaries differ", rk_missing_value: "Value missing",
  sev_info: "Note", sev_warning: "Warning", sev_critical: "Serious",
};
Object.assign(en, numEn);
Object.assign(prs, {
  tierShort1: "دولتی", tierShort2: "بین‌المللی", tierShort3: "تحقیقاتی", tierShort4: "داوطلبانه", tierShort5: "تأییدناشده",
  ci95: "دامنهٔ اطمینان ۹۵٪: {lo} تا {hi}", incidents: "حوادث", depthKm: "{v} کیلومتر", priceOf: "قیمت {name}",
  disasterPlaced: "در مرکز ولسوالی نشان داده شده است: OCHA حوادث را به تفکیک ولسوالی گزارش می‌دهد، نه با موقعیت دقیق.",
  est_census: "سرشماری", est_survey: "سروی", est_official_estimate: "تخمین رسمی",
  est_international_estimate: "تخمین بین‌المللی", est_modeled: "تخمین مدل", est_projection: "پیش‌بینی",
  est_administrative: "اسناد اداری", est_crowdsourced: "نقشه‌برداری داوطلبانه",
  est_derived: "محاسبه‌شده توسط این سایت از ارقام نشرشده", est_assessment: "ارزیابی",
  est_mapped_feature: "مورد نقشه‌شده", est_published_record: "ثبت نشرشده", est_gazetteer_record: "ثبت فهرست نام‌ها",
  conf_high: "بالا", conf_medium: "متوسط", conf_low: "پایین",
  noDataYet: "هنوز هیچ رقمی از این ناشر بارگذاری نشده است.",
  acc_api: "از طریق API آن.", acc_download: "با دانلود فایل.", acc_manual: "به‌صورت دستی، از اسناد آن.", acc_unavailable: "در دسترس نیست.",
  chk_accessed: "ارقام دانلود و خوانده شد.", chk_reachable_no_data: "سایت پاسخ داد، اما ارقامی که ماشین بتواند بخواند پیدا نشد.",
  chk_unreachable: "به سایت دسترسی ممکن نشد.", chk_manual_only: "ارقام تنها در گزارش‌ها یا فایل‌های PDF است که باید دستی نقل شود.",
  chk_not_checked: "برای کامل بودن فهرست آمده؛ هنوز بررسی نشده است.",
  vs_published: "نشر شده.", vs_fetched: "دانلود شده؛ هنوز بررسی نشده.", vs_validated: "بررسی شده؛ هنوز نشر نشده.",
  vs_pending_review: "پیش از نشر در انتظار بررسی است.", vs_approved: "تأیید شده؛ به‌زودی نشر می‌شود.",
  vs_rejected: "در بررسی رد شد؛ چیزی از آن نشان داده نمی‌شود.", vs_superseded: "نسخهٔ تازه‌تر جای آن را گرفته است.",
  vs_failed: "بارگذاری ناکام شد؛ چیزی از آن نشان داده نمی‌شود.", vs_none: "هنوز بارگذاری نشده.",
  run_no_change: "در آخرین بررسی تغییری نبود.",
  run_failed_kept: "آخرین تلاش برای تازه‌سازی ناکام شد، بنابراین ارقام آخرین بارگذاری موفق نشان داده می‌شود.",
  run_failed: "آخرین تلاش برای تازه‌سازی ناکام شد.", run_running: "اکنون تازه‌سازی در جریان است.",
  run_pending_kept: "دانلود تازه‌تری در انتظار بررسی است؛ تا آن زمان ارقام نشرشده نشان داده می‌شود.",
  run_pending: "دانلود تازه‌تری در انتظار بررسی است.",
  rk_conflict: "اختلاف منابع", rk_anomaly: "ارقام غیرعادی", rk_changed_dataset: "تغییر مجموعهٔ ارقام", rk_high_impact: "تغییر بزرگ",
  rk_low_confidence: "اطمینان کم", rk_boundary_discrepancy: "اختلاف سرحدات", rk_missing_value: "رقم موجود نیست",
  sev_info: "یادداشت", sev_warning: "هشدار", sev_critical: "جدی",
} satisfies Record<keyof typeof numEn, string>);
Object.assign(ps, {
  tierShort1: "دولتي", tierShort2: "نړیوال", tierShort3: "څېړنیز", tierShort4: "رضاکارانه", tierShort5: "نا تایید شوی",
  ci95: "د ۹۵٪ باور حد: له {lo} تر {hi}", incidents: "پېښې", depthKm: "{v} کیلومتره", priceOf: "د {name} بیه",
  disasterPlaced: "د ولسوالۍ په مرکز کې ښودل شوې: OCHA پېښې د ولسوالۍ له مخې راپوروي، نه د دقیق ځای له مخې.",
  est_census: "سرشمېرنه", est_survey: "سروې", est_official_estimate: "رسمي اټکل",
  est_international_estimate: "نړیوال اټکل", est_modeled: "د ماډل اټکل", est_projection: "وړاندوینه",
  est_administrative: "اداري ریکارډونه", est_crowdsourced: "رضاکارانه نقشه اخیستنه",
  est_derived: "د دې سایټ له خوا له خپرو شویو شمېرو حساب شوې", est_assessment: "ارزونه",
  est_mapped_feature: "پر نقشه توکی", est_published_record: "خپور شوی ثبت", est_gazetteer_record: "د نومونو د لړلیک ثبت",
  conf_high: "لوړ", conf_medium: "منځنی", conf_low: "ټیټ",
  noDataYet: "له دې خپرونکي لا هېڅ شمېره نه ده پورته شوې.",
  acc_api: "د هغه د API له لارې.", acc_download: "د فایل په ښکته کولو.", acc_manual: "په لاس، د هغه له اسنادو.", acc_unavailable: "د لاسرسي وړ نه دی.",
  chk_accessed: "ارقام ښکته او ولوستل شول.", chk_reachable_no_data: "سایټ ځواب ورکړ، خو داسې ارقام ونه موندل شول چې ماشین یې ولولي.",
  chk_unreachable: "سایټ ته لاسرسی ونه شو.", chk_manual_only: "شمېرې یوازې په راپورونو یا PDF فایلونو کې دي چې باید په لاس ولیکل شي.",
  chk_not_checked: "د بشپړتیا لپاره لیکل شوی؛ لا نه دی کتل شوی.",
  vs_published: "خپور شوی.", vs_fetched: "ښکته شوی؛ لا نه دی کتل شوی.", vs_validated: "کتل شوی؛ لا نه دی خپور شوی.",
  vs_pending_review: "تر خپرېدو مخکې د کتنې په تمه دی.", vs_approved: "تایید شوی؛ ژر به خپور شي.",
  vs_rejected: "په کتنه کې رد شو؛ له هغه هېڅ نه ښودل کېږي.", vs_superseded: "نوې نسخې یې ځای نیولی دی.",
  vs_failed: "پورته کول ناکام شول؛ له هغه هېڅ نه ښودل کېږي.", vs_none: "لا نه دی پورته شوی.",
  run_no_change: "په وروستۍ کتنه کې بدلون نه و.",
  run_failed_kept: "د تازه کولو وروستۍ هڅه ناکامه شوه، نو د وروستي بریالي پورته کولو شمېرې ښودل کېږي.",
  run_failed: "د تازه کولو وروستۍ هڅه ناکامه شوه.", run_running: "اوس تازه کول روان دي.",
  run_pending_kept: "یوه نوې ښکته شوې نسخه د کتنې په تمه ده؛ تر هغه وخته خپرې شوې شمېرې ښودل کېږي.",
  run_pending: "یوه نوې ښکته شوې نسخه د کتنې په تمه ده.",
  rk_conflict: "د سرچینو توپیر", rk_anomaly: "غیرعادي شمېرې", rk_changed_dataset: "د ارقامو ټولګه بدله شوه", rk_high_impact: "لوی بدلون",
  rk_low_confidence: "لږ باور", rk_boundary_discrepancy: "د پولو توپیر", rk_missing_value: "شمېره نشته",
  sev_info: "یادښت", sev_warning: "خبرداری", sev_critical: "جدي",
} satisfies Record<keyof typeof numEn, string>);

// The place view (30 Nov 2026): "At a glance", ranks that share a place, topics that open and close, and the mineral
// records whose resource text the 2007 table cut. Dari and Pashto are drafts. `satisfies` makes tsc fail on a gap.
const placeEn = {
  glance: "At a glance", popOther: "Another source: {v}",
  forProvinces: "Published for provinces only.", forDistricts: "Published for districts only.", seeProvince: "See {p}",
  nationalOnlyHere: "This statistic exists only for Afghanistan as a whole.",
  ipcFact: "Phase {n}, {name}", ipcWeighted: "(area-weighted {v})",
  rankJoint: "joint {r} of {n}, with {k} others", rankJointOne: "joint {r} of {n}, with 1 other",
  nFigures: "{n} figures", oneFigure: "1 figure", nRecords: "{n} records", oneRecord: "1 record", topicsTitle: "By topic",
  fact_pop: "Population", fact_density: "Population density", fact_schools: "Schools (government and private)",
  fact_facilities: "Hospitals and health centres (Ministry of Public Health)", fact_food: "Acute food insecurity phase",
  quotedCut: "The 2007 table stops this text at its 26-character field, so the end may be missing. The file holds no fuller version.",
  swapBoth: "Swap the two places", cancelFind: "Close the place finder",
  orgsTotal: "{n} organisations", orgsListed: "The {k} listed work in the most districts and sectors.",
};
Object.assign(en, placeEn);
Object.assign(prs, {
  glance: "در یک نگاه", popOther: "منبع دیگر: {v}",
  forProvinces: "تنها برای ولایات نشر شده است.", forDistricts: "تنها برای ولسوالی‌ها نشر شده است.", seeProvince: "دیدن {p}",
  nationalOnlyHere: "این شاخص تنها برای کل افغانستان موجود است.",
  ipcFact: "مرحلهٔ {n}، {name}", ipcWeighted: "(میانگین وزن‌دار بر اساس مساحت: {v})",
  rankJoint: "{r} از {n}، مشترک با {k} مکان دیگر", rankJointOne: "{r} از {n}، مشترک با ۱ مکان دیگر",
  nFigures: "{n} رقم", oneFigure: "۱ رقم", nRecords: "{n} ثبت", oneRecord: "۱ ثبت", topicsTitle: "بر اساس موضوع",
  fact_pop: "نفوس", fact_density: "تراکم نفوس", fact_schools: "مکاتب (دولتی و خصوصی)",
  fact_facilities: "شفاخانه‌ها و مراکز صحی (وزارت صحت عامه)", fact_food: "مرحلهٔ ناامنی حاد غذایی",
  quotedCut: "جدول ۲۰۰۷ این متن را در ۲۶ حرفِ خانهٔ خود قطع می‌کند، بنابراین ممکن است پایان آن افتاده باشد. نسخهٔ کامل‌تری در فایل نیست.",
  swapBoth: "جابه‌جا کردن دو مکان", cancelFind: "بستن جستجوی مکان",
  orgsTotal: "{n} موسسه", orgsListed: "{k} موسسهٔ فهرست‌شده در بیشترین ولسوالی‌ها و سکتورها کار می‌کنند.",
} satisfies Record<keyof typeof placeEn, string>);
Object.assign(ps, {
  glance: "په لنډه توګه", popOther: "بله سرچینه: {v}",
  forProvinces: "یوازې د ولایتونو لپاره خپور شوی.", forDistricts: "یوازې د ولسوالیو لپاره خپور شوی.", seeProvince: "{p} وګورئ",
  nationalOnlyHere: "دا شاخص یوازې د ټول افغانستان لپاره شته.",
  ipcFact: "پړاو {n}، {name}", ipcWeighted: "(د مساحت له مخې وزن لرونکې منځنۍ: {v})",
  rankJoint: "{r} له {n}، له {k} نورو ځایونو سره ګډ", rankJointOne: "{r} له {n}، له یوه بل ځای سره ګډ",
  nFigures: "{n} شمېرې", oneFigure: "۱ شمېره", nRecords: "{n} ثبتونه", oneRecord: "۱ ثبت", topicsTitle: "د موضوع له مخې",
  fact_pop: "نفوس", fact_density: "د نفوسو ګڼوالی", fact_schools: "ښوونځي (دولتي او خصوصي)",
  fact_facilities: "روغتونونه او روغتیايي مرکزونه (د عامې روغتیا وزارت)", fact_food: "د خوړو د حادې ناامنۍ پړاو",
  quotedCut: "د ۲۰۰۷ جدول دا متن د خپل ۲۶ توري ځای په پای کې پرې کوي، نو کېدای شي پای یې ورک وي. په فایل کې تر دې بشپړه بڼه نشته.",
  swapBoth: "د دواړو ځایونو ځای بدلول", cancelFind: "د ځای لټون بندول",
  orgsTotal: "{n} موسسې", orgsListed: "لیکل شوې {k} موسسې په ډېرو ولسوالیو او سکتورونو کې کار کوي.",
} satisfies Record<keyof typeof placeEn, string>);

// One box for search and questions (2 Dec 2026): the answer above the results, the example questions, and the answer
// view in the panel. Dari and Pashto are drafts. `satisfies` makes tsc fail on a gap.
const askEn = {
  viewAnswer: "Answer", examples: "Questions you can ask", askTooMany: "Too many questions in a minute, try again shortly.",
  askFailed: "The answer could not be fetched. Try again.", searchFailed: "Search did not answer. Check the connection and try again.",
};
Object.assign(en, askEn);
Object.assign(prs, {
  viewAnswer: "پاسخ", examples: "سؤال‌هایی که می‌توانید بپرسید", askTooMany: "در یک دقیقه سؤال‌های زیادی پرسیده شد؛ کمی بعد دوباره امتحان کنید.",
  askFailed: "پاسخ دریافت نشد. دوباره امتحان کنید.", searchFailed: "جستجو پاسخ نداد. اتصال را بررسی کنید و دوباره امتحان کنید.",
} satisfies Record<keyof typeof askEn, string>);
Object.assign(ps, {
  viewAnswer: "ځواب", examples: "هغه پوښتنې چې کولای شئ یې وکړئ", askTooMany: "په یوه دقیقه کې ډېرې پوښتنې وشوې؛ لږ وروسته بیا هڅه وکړئ.",
  askFailed: "ځواب رانه وړل شو. بیا هڅه وکړئ.", searchFailed: "لټون ځواب ورنه کړ. اړیکه وګورئ او بیا هڅه وکړئ.",
} satisfies Record<keyof typeof askEn, string>);

const DICTS: Record<Lang, Dict> = { en, prs, ps };

// The split layout (3 Dec 2026): the divider between the data panel and the map. Dari and Pashto are drafts.
// `satisfies` makes tsc fail on a gap.
const splitEn = {
  resizePanel: "Resize the data panel", resizePanelHint: "Drag to resize. Double-click for the default split.",
};
Object.assign(en, splitEn);
Object.assign(prs, {
  resizePanel: "تغییر اندازهٔ پنل ارقام", resizePanelHint: "برای تغییر اندازه بکشید. برای برگشت به اندازهٔ اصلی دو بار کلیک کنید.",
} satisfies Record<keyof typeof splitEn, string>);
Object.assign(ps, {
  resizePanel: "د ارقامو د پینل اندازه بدلول", resizePanelHint: "د اندازې د بدلولو لپاره یې کش کړئ. د اصلي اندازې لپاره دوه ځله کلیک وکړئ.",
} satisfies Record<keyof typeof splitEn, string>);

export function t(lang: Lang, key: string, vars?: Record<string, string | number>): string {
  let s = DICTS[lang][key] ?? en[key] ?? key;
  if (vars) for (const [k, v] of Object.entries(vars)) s = s.replace(`{${k}}`, String(v));
  return s;
}

export const isRtl = (lang: Lang) => lang !== "en";
/** The comma that joins parts of a line (a period and its source, a status): the Arabic comma in Dari and Pashto. */
export const comma = (lang: Lang) => (isRtl(lang) ? "، " : ", ");

export function nameOf(o: { name_en: string; name_prs?: string | null; name_ps?: string | null }, lang: Lang): string {
  if (lang === "prs") return o.name_prs || o.name_en;
  if (lang === "ps") return o.name_ps || o.name_prs || o.name_en;
  return o.name_en;
}
