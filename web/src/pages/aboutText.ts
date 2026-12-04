// The About page, short and plain, rewritten from docs/ABOUT.md. One object per language with one shared type, so tsc
// fails when Dari or Pashto lacks a section. Counts are not written here: the page fills them from /api/meta.
// Placeholders in {braces} are filled by the page (pages/About.tsx). Dari and Pashto are drafts.
import type { Lang } from "../api";

export const SITE_URL = "https://afghanistan-statistics.vercel.app";

export interface AboutText {
  title: string;
  whatTitle: string; what: string[];
  holdsTitle: string;
  /** {provinces} {districts} {stats} {values} {datasets} {publishers} {points} */
  holds: string; holdsNote: string; holdsMissing: string;
  doTitle: string; does: string[];
  fromTitle: string; fromIntro: string; fromMore: string;
  labelTitle: string; labels: string[];
  honestTitle: string; honest: string[];
  notYetTitle: string; notYet: string[];
  /** {site} {name} {url} {date} */
  citeTitle: string; cite: string; citeNote: string;
  /** The draft-translation note, Dari and Pashto only. */
  draft: string | null;
}

const en: AboutText = {
  title: "About this site",
  whatTitle: "What this is",
  what: [
    "Afghanistan Statistics and Geospatial Data puts Afghanistan's public statistics and maps in one place. Open the map, choose a statistic and see its figure for every province or district.",
    "Every figure names its publisher, its dataset, the period it covers and whether it has been verified. The site works in English, Dari and Pashto. It is an independent project, not a government website.",
  ],
  holdsTitle: "What it holds",
  holds: "{provinces} provinces and {districts} districts, with their boundaries. {stats} statistics with {values} values, from {datasets} datasets by {publishers} publishers. {points} mapped points: schools, health facilities, towns and villages, markets, airports, mineral records, mountain passes and named landforms.",
  holdsNote: "These counts are read from the database when this page opens.",
  holdsMissing: "The counts could not be loaded just now.",
  doTitle: "What you can do",
  does: [
    "Shade the map by any statistic, by province or by district, with a ranking beside it.",
    "Step through the years of a statistic with the time slider, where its source gives several.",
    "Open a page for any province or district: its figures, their history and their sources.",
    "Compare two places side by side, each value with its own source and period.",
    "Use the one box at the top to find a place, a statistic or a facility, or to ask a question in plain words. An answer is read from the database and names its source; the map changes only when you choose Show on the map.",
    "Download any statistic as a CSV file, with the source in the file.",
    "Turn map layers on and off: roads, rivers and basins, health and education facilities, markets, mineral records, earthquakes, food insecurity and more.",
    "Read Data sources for every publisher and dataset, and What data exists for what is held for each subject and each place.",
  ],
  fromTitle: "Where the data comes from",
  fromIntro: "Data from these publishers is loaded here:",
  fromMore: "Data sources lists every publisher and dataset with its licence and the date it was last checked, including the publishers whose data is not loaded yet.",
  labelTitle: "How each number is labelled",
  labels: [
    "Every figure carries a source chip with its publisher and period. Open the chip for the dataset, the method and the dates.",
    "The kind of figure is named: an official figure, a census or survey result, an estimate or a projection, a modelled figure, a volunteer-mapped count, or a figure this site computed from published figures, with the formula shown.",
    "Provisional values are hatched on the map and unverified ones are dotted, and both are marked wherever they appear.",
    "Where sources disagree, their figures are shown side by side. Nothing is averaged, and a missing figure stays missing.",
  ],
  honestTitle: "How it is kept honest and safe",
  honest: [
    "When a source changes a figure, the old value is kept, so the history of every figure can be seen.",
    "A changed file waits in a review queue before it is published.",
    "Military, police, intelligence, prison and embassy sites are left out, and so are substations, power lines and masts.",
  ],
  notYetTitle: "Not in it yet",
  notYet: [
    "Data from the ministries themselves. Only the GSIA yearbooks are loaded.",
    "Figures from WHO, FAO, UNESCO and UNICEF.",
    "Climate and rainfall, working mines and mining licences, customs revenue and elections.",
    "Trade by province, which no source publishes.",
    "Pashto names for 100 districts, and a native speaker's review of the Dari and Pashto text.",
  ],
  citeTitle: "How to cite",
  cite: "{site}, developed by {name}, {url}, accessed {date}.",
  citeNote: "Cite the original publisher shown with each figure.",
  draft: null,
};

const prs: AboutText = {
  title: "دربارهٔ این سایت",
  whatTitle: "این سایت چیست",
  what: [
    "«احصائیه و معلومات جغرافیایی افغانستان» احصائیه‌ها و نقشه‌های عمومی افغانستان را در یک جا گرد می‌آورد. نقشه را باز کنید، یک شاخص انتخاب کنید و رقم آن را برای هر ولایت یا ولسوالی ببینید.",
    "هر رقم ناشر، مجموعهٔ ارقام، دورهٔ زمانی و وضعیت تأیید خود را نشان می‌دهد. سایت به انگلیسی، دری و پښتو کار می‌کند. این یک پروژهٔ مستقل است، نه یک وب‌سایت دولتی.",
  ],
  holdsTitle: "چه چیزی در آن است",
  holds: "{provinces} ولایت و {districts} ولسوالی، با مرزهای آن‌ها. {stats} شاخص با {values} رقم، از {datasets} مجموعهٔ ارقام و {publishers} ناشر. {points} نقطه روی نقشه: مکاتب، مراکز صحی، شهرها و قریه‌ها، بازارها، میدان‌های هوایی، ثبت‌های معدنی، کوتل‌ها و نام‌های کوه‌ها و دیگر عوارض زمین.",
  holdsNote: "این شمارش‌ها هنگام باز شدن این صفحه از دیتابیس خوانده می‌شوند.",
  holdsMissing: "شمارش‌ها اکنون بارگذاری نشدند.",
  doTitle: "چه کار می‌توانید بکنید",
  does: [
    "نقشه را بر اساس هر شاخص، در سطح ولایت یا ولسوالی، رنگ کنید و رده‌بندی را در کنار آن ببینید.",
    "با لغزندهٔ زمان سال‌های یک شاخص را یکی پس از دیگری ببینید، هرجا که منبع آن چند سال داده باشد.",
    "صفحهٔ هر ولایت یا ولسوالی را باز کنید: ارقام، تاریخچه و منابع آن.",
    "دو مکان را کنار هم مقایسه کنید؛ هر رقم با منبع و دورهٔ خودش.",
    "در همان یک خانهٔ بالای صفحه، مکان، شاخص یا مرکزی را پیدا کنید یا سؤال خود را به زبان ساده بپرسید. پاسخ از دیتابیس خوانده می‌شود و منبع خود را نام می‌برد؛ نقشه تنها وقتی تغییر می‌کند که «نمایش روی نقشه» را انتخاب کنید.",
    "هر شاخص را به شکل فایل CSV دانلود کنید؛ منبع در خود فایل است.",
    "لایه‌های نقشه را روشن و خاموش کنید: سرک‌ها، دریاها و حوزه‌ها، مراکز صحی و تعلیمی، بازارها، ثبت‌های معدنی، زلزله‌ها، ناامنی غذایی و غیره.",
    "در «منابع ارقام» هر ناشر و مجموعهٔ ارقام را ببینید، و در «کدام ارقام موجود است» ببینید برای هر موضوع و هر مکان چه چیزی هست.",
  ],
  fromTitle: "ارقام از کجا می‌آیند",
  fromIntro: "ارقام این ناشران در اینجا بارگذاری شده است:",
  fromMore: "«منابع ارقام» هر ناشر و مجموعهٔ ارقام را با جواز و تاریخ آخرین بررسی آن فهرست می‌کند، از جمله ناشرانی که ارقام شان هنوز بارگذاری نشده است.",
  labelTitle: "هر رقم چگونه نشانه‌گذاری می‌شود",
  labels: [
    "هر رقم یک نشانهٔ منبع با ناشر و دورهٔ خود دارد. با باز کردن آن، مجموعهٔ ارقام، روش و تاریخ‌ها را می‌بینید.",
    "نوع رقم نام برده می‌شود: رقم رسمی، نتیجهٔ سرشماری یا سروی، تخمین یا پیش‌بینی، رقم مدل‌شده، شمارش داوطلبان روی نقشه، یا رقمی که این سایت از ارقام نشرشده حساب کرده است، با فرمول آن.",
    "ارقام موقت روی نقشه هاشور خورده و ارقام تأییدناشده نقطه‌دار هستند، و هر دو هرجا ظاهر شوند همین نشانه را دارند.",
    "جایی که منابع با هم اختلاف دارند، ارقام آن‌ها کنار هم نشان داده می‌شوند. چیزی میانگین گرفته نمی‌شود و رقمی که نیست، خالی می‌ماند.",
  ],
  honestTitle: "چگونه درست و امن نگه داشته می‌شود",
  honest: [
    "وقتی منبعی رقمی را تغییر دهد، رقم قبلی نگه داشته می‌شود تا تاریخچهٔ هر رقم دیده شود.",
    "فایلی که تغییر کرده، پیش از نشر در صف بررسی می‌ماند.",
    "مکان‌های نظامی، پولیس، استخبارات، زندان‌ها و سفارت‌ها، و همچنین سب‌ستیشن‌ها، لین‌های برق و دکل‌ها نشان داده نمی‌شوند.",
  ],
  notYetTitle: "آنچه هنوز در آن نیست",
  notYet: [
    "ارقام خود وزارت‌ها. تنها سالنامه‌های GSIA بارگذاری شده‌اند.",
    "ارقام سازمان صحی جهان، سازمان خوار و بار و زراعت ملل متحد، یونسکو و یونیسف.",
    "اقلیم و بارندگی، معادن فعال و جوازهای معدن، عواید گمرکی و انتخابات.",
    "تجارت به تفکیک ولایت، که هیچ منبعی آن را نشر نمی‌کند.",
    "نام پښتو برای ۱۰۰ ولسوالی، و بازبینی متن دری و پښتو توسط یک زبان‌شناس.",
  ],
  citeTitle: "چگونه به این سایت ارجاع دهید",
  cite: "{site}، توسعه‌دهنده: {name}، {url}، دسترسی در {date}.",
  citeNote: "ناشر اصلی را که کنار هر رقم آمده است نیز ذکر کنید.",
  draft: "متن دری و پښتو این سایت پیش‌نویس است و هنوز توسط یک زبان‌شناس بازبینی نشده است.",
};

const ps: AboutText = {
  title: "د دې سایټ په اړه",
  whatTitle: "دا سایټ څه دی",
  what: [
    "«د افغانستان احصائیې او جغرافیایي معلومات» د افغانستان عامه احصائیې او نقشې په یوه ځای کې راټولوي. نقشه پرانیزئ، یو شاخص وټاکئ او د هر ولایت یا ولسوالۍ لپاره یې شمېره وګورئ.",
    "هره شمېره خپل خپرونکی، د ارقامو ټولګه، موده او د تایید حالت ښيي. سایټ په انګلیسي، دري او پښتو کار کوي. دا یوه خپلواکه پروژه ده، دولتي وېب‌پاڼه نه ده.",
  ],
  holdsTitle: "په کې څه شته",
  holds: "{provinces} ولایتونه او {districts} ولسوالۍ، له پولو سره. {stats} شاخصونه له {values} شمېرو سره، له {datasets} ټولګو او {publishers} خپرونکو. {points} پر نقشه ټکي: ښوونځي، روغتیايي مرکزونه، ښارونه او کلي، بازارونه، هوايي ډګرونه، د کانونو ثبتونه، کوتلونه او د غرونو او نورو ځمکنیو بڼو نومونه.",
  holdsNote: "دا شمېرې د دې پاڼې د پرانیستلو پر مهال له ډیټابیس څخه لوستل کېږي.",
  holdsMissing: "شمېرې اوس پورته نه شوې.",
  doTitle: "څه کولی شئ",
  does: [
    "نقشه د هر شاخص له مخې، د ولایت یا ولسوالۍ په کچه، رنګ کړئ او درجه بندي یې څنګ ته وګورئ.",
    "د وخت په ښوییدونکي سره د یوه شاخص کلونه یو په بل پسې وګورئ، چېرې چې سرچینه یې څو کلونه ورکړي.",
    "د هر ولایت یا ولسوالۍ پاڼه پرانیزئ: شمېرې، تاریخچه او سرچینې یې.",
    "دوه ځایونه څنګ په څنګ پرتله کړئ؛ هره شمېره له خپلې سرچینې او مودې سره.",
    "په پورته هماغه یوه بکس کې ځای، شاخص یا مرکز ومومئ، یا په ساده ژبه پوښتنه وکړئ. ځواب له ډیټابیس څخه لوستل کېږي او خپله سرچینه ښيي؛ نقشه یوازې هغه وخت بدلېږي چې «پر نقشه یې وښایاست» وټاکئ.",
    "هر شاخص د CSV فایل په توګه ښکته کړئ؛ سرچینه په فایل کې ده.",
    "د نقشې پاڼې روښانه او بندې کړئ: سړکونه، سیندونه او حوزې، روغتیايي او ښوونیز مرکزونه، بازارونه، د کانونو ثبتونه، زلزلې، د خوړو ناامني او نور.",
    "په «د ارقامو سرچینې» کې هر خپرونکی او ټولګه وګورئ، او په «کوم ارقام شته» کې وګورئ چې د هرې موضوع او هر ځای لپاره څه شته.",
  ],
  fromTitle: "ارقام له کومه راځي",
  fromIntro: "د دې خپرونکو ارقام دلته پورته شوي دي:",
  fromMore: "«د ارقامو سرچینې» هر خپرونکی او ټولګه د جواز او وروستۍ کتنې له نېټې سره لېستوي، هغه خپرونکي هم چې ارقام یې لا نه دي پورته شوي.",
  labelTitle: "هره شمېره څنګه نښه کېږي",
  labels: [
    "هره شمېره د سرچینې نښه لري چې خپرونکی او موده یې پکې ده. د نښې په پرانیستلو د ارقامو ټولګه، طریقه او نېټې ښکاري.",
    "د شمېرې ډول ښودل کېږي: رسمي شمېره، د سرشمېرنې یا سروې پایله، اټکل یا وړاندوینه، ماډل شوې شمېره، پر نقشه د رضاکارانو شمېرنه، یا هغه شمېره چې دې سایټ له خپرو شویو شمېرو حساب کړې، له فورمول سره.",
    "لنډمهاله شمېرې پر نقشه کرښه لرونکې او نا تایید شوې ټکي لرونکې دي، او دواړه هر چېرې چې راشي همدا نښه لري.",
    "چېرې چې سرچینې سره توپیر ولري، شمېرې یې څنګ په څنګ ښودل کېږي. هېڅ اوسط نه اخیستل کېږي، او کومه شمېره چې نشته تشه پاتې کېږي.",
  ],
  honestTitle: "څنګه سم او خوندي ساتل کېږي",
  honest: [
    "کله چې یوه سرچینه شمېره بدله کړي، پخوانۍ شمېره ساتل کېږي، څو د هرې شمېرې تاریخچه ولیدل شي.",
    "بدل شوی فایل له خپرېدو مخکې د کتنې په کتار کې پاتې کېږي.",
    "پوځي، پولیسي او استخباراتي ځایونه، زندانونه او سفارتونه، او همداراز سب‌سټېشنونه، د برېښنا لینونه او برجونه نه ښودل کېږي.",
  ],
  notYetTitle: "څه چې لا په کې نشته",
  notYet: [
    "د وزارتونو خپل ارقام. یوازې د GSIA کلني کتابونه پورته شوي دي.",
    "د روغتیا نړیوال سازمان، د ملګرو ملتونو د خوړو او کرنې سازمان، یونسکو او یونیسف شمېرې.",
    "اقلیم او باران، فعال کانونه او د کانونو جوازونه، ګمرکي عواید او ټاکنې.",
    "د ولایتونو له مخې سوداګري، چې هېڅ سرچینه یې نه خپروي.",
    "د ۱۰۰ ولسوالیو پښتو نومونه، او د یوه ژبپوه لخوا د دري او پښتو متن کتنه.",
  ],
  citeTitle: "څنګه یې د سرچینې په توګه یاد کړئ",
  cite: "{site}، جوړوونکی: {name}، {url}، د کتلو نېټه {date}.",
  citeNote: "د هرې شمېرې سره ښودل شوی اصلي خپرونکی هم یاد کړئ.",
  draft: "د دې سایټ دري او پښتو متن مسوده ده او لا د یوه ژبپوه لخوا نه ده کتل شوې.",
};

export const ABOUT: Record<Lang, AboutText> = { en, prs, ps };
