"""Разбор времени из русской речи: «через 20 минут», «в 18:30», «завтра в 9 утра», «по будням в 8:15».
Нейросеть не нужна: всё разбирается правилами, поэтому таймеры и напоминания ставятся мгновенно."""
import datetime as dt
import math
import re

from .util import norm

_WDW = "понедельник|вторник|сред|четверг|пятниц|суббот|воскресен"
WD_STEMS = (("понедельник", 0), ("вторник", 1), ("сред", 2), ("четверг", 3), ("пятниц", 4), ("суббот", 5), ("воскресен", 6))
DAY_SHORT = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
SPECIAL = ((r"полтора часа", "90 минут"), (r"полторы минуты", "90 секунд"), (r"пол ?часа", "30 минут"),
           (r"пол ?минуты", "30 секунд"), (r"четверть часа", "15 минут"))
IMPERATIVE = {"открывай": "открой", "запускай": "запусти", "включай": "включи", "выключай": "выключи", "закрывай": "закрой",
              "напоминай": "напомни", "говори": "скажи", "показывай": "покажи", "ставь": "поставь", "находи": "найди",
              "делай": "сделай", "читай": "прочитай"}

_UNIT = r"(?:секунд\w*|сек\b|минут\w*|мин\b|час\w*|ч\b)"
_NUM = r"\d+(?:[.,]\d+)?"
_ITEM = rf"{_NUM}\s*{_UNIT}"
DUR_RX = rf"{_ITEM}(?:\s+(?:и\s+)?{_ITEM})*"
_PER = r"(утра|дня|вечера|ночи)"
_T_A = re.compile(rf"\b(?:в|к)\s+(\d{{1,2}})(?:\s*[:.]\s*|\s+)?(\d{{2}})?\s*{_PER}?(?:\s*час\w*(?:\s+(\d{{1,2}})\s*мин\w*)?\s*{_PER}?)?")
_T_B = re.compile(rf"\bна\s+(\d{{1,2}})(?:\s*[:.]\s*|\s+)?(\d{{2}})?\s*{_PER}")
_DAY_RX = re.compile(r"\b(сегодня|завтра|послезавтра)\b")
_WDAY_RX = re.compile(rf"\b(?:в|во)\s+((?:{_WDW})\w*)")


def prep(text):
    """Нижний регистр, числа словами -> цифры, «полчаса» -> «30 минут», «через час» -> «через 1 час»."""
    from .router import words_to_digits          # здесь, чтобы не было циклического импорта
    t = norm(text)
    for a, b in SPECIAL:
        t = re.sub(a, b, t)
    t = words_to_digits(t)
    return re.sub(r"(?<![\d.,])(?<![\d.,]\s)\b(час|минуту|секунду)\b", r"1 \1", t)


def _cut(t, *spans):
    for s, e in sorted(spans, reverse=True):
        t = t[:s] + " " + t[e:]
    return re.sub(r"\s+", " ", t).strip()


def _clean_rest(s):
    s = re.sub(r"\b(напомни(?:ть)?|напоминай|напоминание|пожалуйста)\b", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^(?:мне\s+|нам\s+)?(?:что\s+|чтобы\s+)?", "", s)
    s = re.sub(r"^(?:и\s+|а\s+|,\s*)+", "", s)
    return s.strip(" ,.")


# ---------------------------------------------------------------- длительность
def _secs(s):
    total = 0.0
    for n, u in re.findall(rf"({_NUM})\s*({_UNIT})", s):
        v = float(n.replace(",", "."))
        total += v * (1 if u.startswith("сек") else 60 if u.startswith("мин") else 3600)
    return int(round(total))


def find_duration(text):
    """«поставь таймер на 1 час 30 минут для пиццы» -> (5400, 'поставь таймер на для пиццы') или None."""
    t = prep(text)
    m = re.search(DUR_RX, t)
    if not m:
        return None
    return _secs(m.group(0)), _cut(t, m.span())


# ---------------------------------------------------------------- время суток
def _h24(h, per):
    if per == "утра":
        return 0 if h == 12 else h
    if per == "дня":
        return h if h == 12 else (h + 12 if h < 12 else h)
    if per == "вечера":
        return h + 12 if h < 12 else h
    if per == "ночи":
        return 0 if h == 12 else (h + 12 if 6 <= h < 12 else h)
    return h % 24


def _clock(t):
    """-> (час, минута, период, явный_24ч, span) или None"""
    m = _T_A.search(t) or _T_B.search(t)
    if not m:
        return None
    g = m.groups()
    h = int(g[0])
    hm = g[3] if len(g) > 3 else None
    per = g[2] or (g[4] if len(g) > 4 else None)          # «в 3 часа ночи»: период может стоять после слова «часа»
    mi = int(g[1]) if g[1] else (int(hm) if hm else 0)
    if h > 24 or mi > 59:
        return None
    return h, mi, per, (h > 12 or h == 0), m.span()


def parse_clock(text):
    """Время так, как сказано (для расписания): «в 9 утра» -> (9, 0), «в 8 вечера» -> (20, 0), «в 7» -> (7, 0)."""
    c = _clock(prep(text))
    if not c:
        return None
    h, mi, per, _, _ = c
    return _h24(h, per) if per else h % 24, mi


def _wd(word):
    for stem, i in WD_STEMS:
        if word.startswith(stem):
            return i
    return None


def _absolute(t, now):
    c = _clock(t)
    if not c:
        return None
    h, mi, per, exp24, span = c
    spans = [span]
    dm, wm = _DAY_RX.search(t), _WDAY_RX.search(t)
    date, weekday = None, None
    if dm:
        date = now.date() + dt.timedelta(days={"сегодня": 0, "завтра": 1, "послезавтра": 2}[dm.group(1)])
        spans.append(dm.span())
    elif wm and _wd(wm.group(1)) is not None:
        weekday = _wd(wm.group(1))
        date = now.date() + dt.timedelta(days=(weekday - now.date().weekday()) % 7)
        spans.append(wm.span())
    if per or exp24 or h > 12:
        hours = [_h24(h, per) if per else h % 24]
    elif date is not None:
        hours = [h]                                   # «завтра в 9» — как сказано
    else:
        hours = sorted({h % 12, h % 12 + 12})         # «в 9»: ближайшее будущее — 9 утра или 9 вечера
    if date is not None:
        due = dt.datetime.combine(date, dt.time(hours[0] % 24, mi))
        if weekday is not None and due <= now:
            due += dt.timedelta(days=7)
    else:
        cands = [dt.datetime.combine(now.date(), dt.time(x % 24, mi)) for x in hours]
        future = [d for d in cands if d > now]
        due = min(future) if future else min(cands) + dt.timedelta(days=1)
    return {"due": due, "rest": _clean_rest(_cut(t, *spans)), "rel": False}


def extract_when(text, now=None):
    """«через 20 минут выключить плиту» / «завтра в 9 утра про встречу» -> {'due': datetime, 'rest': 'выключить плиту', 'rel': bool}"""
    now = now or dt.datetime.now()
    t = prep(text)
    m = re.search(rf"\bчерез\s+({DUR_RX})", t)
    if m:
        secs = _secs(m.group(1))
        if secs <= 0:
            return None
        return {"due": now + dt.timedelta(seconds=secs), "rest": _clean_rest(_cut(t, m.span())), "rel": True}
    return _absolute(t, now)


# ---------------------------------------------------------------- дни недели и расписание
def parse_days(t):
    """-> (список дней 0=пн…6=вс, span) или (None, None). t уже после prep()."""
    m = re.search(r"\b(?:ежедневно|каждое утро|каждый вечер|каждую ночь|кажд\w+\s+день)\b", t)
    if m:
        return list(range(7)), m.span()
    m = re.search(r"\b(?:по будням|в будни|по рабочим дням|в рабочие дни|каждый будний день)\b", t)
    if m:
        return [0, 1, 2, 3, 4], m.span()
    m = re.search(r"\b(?:по выходным|в выходные|каждые выходные)\b", t)
    if m:
        return [5, 6], m.span()
    m = re.search(rf"\b(?:по|кажд\w+)\s+((?:(?:{_WDW})\w*(?:\s*,\s*|\s+и\s+|\s+)?)+)", t)
    if m:
        days = sorted({_wd(w) for w in re.findall(rf"(?:{_WDW})\w*", m.group(1))})
        if days:
            return days, m.span()
    return None, None


def split_schedule(text, now=None):
    """«каждый день в 9 утра открывай почту» -> {'days': [0..6], 'h': 9, 'mi': 0, 'task': 'открой почту'}.
    Разовое («запланируй завтра в 8 включи музыку») -> {'days': None, 'due': datetime, ...}. Иначе None."""
    now = now or dt.datetime.now()
    t = prep(text)
    lead = re.match(r"^(?:запланируй|запланировать|добавь в расписание|поставь в расписание|по расписанию)\s+", t)
    if lead:
        t = t[lead.end():]
    days, dspan = parse_days(t)
    c = _clock(t)
    if not c or (not days and not lead):
        return None
    h, mi, per, _, cspan = c
    if days:
        task = _cut(t, dspan, cspan)
        out = {"days": days, "h": _h24(h, per) if per else h % 24, "mi": mi}
    else:
        ab = _absolute(t, now)
        if not ab:
            return None
        task = ab["rest"]
        out = {"days": None, "due": ab["due"], "h": ab["due"].hour, "mi": ab["due"].minute}
    task = " ".join(IMPERATIVE.get(w, w) for w in task.split())
    task = re.sub(r"^(?:и\s+|а\s+|,\s*)+", "", task).strip(" ,.")
    if not task:
        return None
    out["task"] = task
    return out


# ---------------------------------------------------------------- красивый вывод
def plural(n, forms):
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return forms[0]
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return forms[1]
    return forms[2]


def fmt_duration(sec, acc=False):
    """«3 минуты 20 секунд»; acc=True — для оборота «на …»: «1 минуту 30 секунд»."""
    sec = max(0, int(math.ceil(sec)))
    h, rest = divmod(sec, 3600)
    m, s = divmod(rest, 60)
    mf = ("минуту", "минуты", "минут") if acc else ("минута", "минуты", "минут")
    sf = ("секунду", "секунды", "секунд") if acc else ("секунда", "секунды", "секунд")
    parts = []
    if h:
        parts.append(f"{h} {plural(h, ('час', 'часа', 'часов'))}")
    if m:
        parts.append(f"{m} {plural(m, mf)}")
    if s and not h:
        parts.append(f"{s} {plural(s, sf)}")
    return " ".join(parts) or "0 секунд"


def fmt_clock(h, mi):
    return f"{int(h):02d}:{int(mi):02d}"


def fmt_when(due, now=None):
    now = now or dt.datetime.now()
    d = (due.date() - now.date()).days
    clock = fmt_clock(due.hour, due.minute)
    if d == 0:
        return f"сегодня в {clock}"
    if d == 1:
        return f"завтра в {clock}"
    return f"{due.day:02d}.{due.month:02d} в {clock}"


def fmt_days(days):
    d = sorted(set(days or []))
    if len(d) == 7:
        return "каждый день"
    if d == [0, 1, 2, 3, 4]:
        return "по будням"
    if d == [5, 6]:
        return "по выходным"
    return ", ".join(DAY_SHORT[i] for i in d)
