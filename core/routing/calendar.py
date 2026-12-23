import datetime as dt
import re
from ..whenparse import plural

MONTHS = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()
WEEK = "понедельник вторник среда четверг пятница суббота воскресенье".split()
EVENTS = {"нового года": (1,1), "рождества": (12,25), "8 марта": (3,8),
          "дня святого валентина": (2,14), "хэллоуина": (10,31)}


def parse(value, today):
    value = value.strip()
    if value != "нового года":
        value = value.removesuffix(" года")
    if value in ("сегодня", "завтра", "послезавтра", "вчера"):
        return today + dt.timedelta(days={"сегодня":0,"завтра":1,"послезавтра":2,"вчера":-1}[value])
    year = None
    if value in EVENTS:
        month, day = EVENTS[value]
    elif re.fullmatch(r"\d{4}-\d\d-\d\d", value):
        return dt.date.fromisoformat(value)
    else:
        m = re.fullmatch(r"(\d{1,2})[. /](\d{1,2}|[а-я]+)(?:[. /](\d{4}))?",value)
        if not m:
            raise ValueError()
        day, month, year = m.groups()
        month = int(month) if month.isdigit() else MONTHS.index(month)+1
        day = int(day)
    if year:
        return dt.date(int(year),month,day)
    for y in range(today.year,today.year+9):
        try:
            date = dt.date(y,month,day)
            if date >= today:
                return date
        except ValueError:
            continue
    raise ValueError()


def calendar(text, today=None):
    today = today or dt.date.today()
    t = text.lower().strip(" ?!.").replace("ё","е")
    if re.fullmatch(r"how many days (?:until|to|till) (?:the )?(?:new year(?:'s day)?|christmas|halloween|\d{4}-\d\d-\d\d)", t):
        name=t.split()[-1]
        event={"year":"нового года","day":"нового года","christmas":"рождества","halloween":"хэллоуина"}.get(name,name)
        try:
            end=parse(event,today)
        except (ValueError,OverflowError):
            return "Enter a valid date (YYYY-MM-DD)."
        n=(end-today).days
        return f"{abs(n)} day{'s' if abs(n)!=1 else ''}{' ago' if n<0 else ''} ({end})."
    match=re.fullmatch(r"(?:what day is|what is the date|what day of the week is) (today|tomorrow|yesterday)",t)
    if match:
        day=today+dt.timedelta(days={"today":0,"tomorrow":1,"yesterday":-1}[match[1]])
        weekday="Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()[day.weekday()]
        return f"{weekday}, {day}."
    t = re.sub(r"^какое (сегодня|завтра|вчера) число$",r"какое число \1",t)
    try:
        m = re.fullmatch(r"сколько (?:ещё |еще )?(?:дней|суток) (?:осталось )?(?:до |между |с )(.+)",t)
        if m:
            parts = re.split(" и | по | до ",m[1], maxsplit=1)
            first = parse(parts[0],today) if len(parts)>1 else today
            last = parse(parts[-1],first)
            n = (last-first).days
            return f"{abs(n)} {plural(n,('день','дня','дней'))} " + ("назад " if n<0 else "") + f"({last:%d.%m.%Y})."
        m = re.fullmatch(r"(?:какое число|какая дата|какой день(?: недели)?)(?: будет| был[оа]?)? (.+)",t)
        if m:
            offset = re.fullmatch(r"(?:через )?(\d+) (?:день|дня|дней)( назад)?",m[1])
            date = today+dt.timedelta(days=int(offset[1])*(-1 if offset[2] else 1)) if offset else parse(m[1],today)
            return f"{date:%d.%m.%Y}, {WEEK[date.weekday()]}."
        if re.fullmatch(r"(?:какой |когда )?(?:ближайший|следующий) праздник", t):
            date,name = min((parse(name,today),name) for name in EVENTS)
            titles = {"нового года":"Новый год","рождества":"Рождество","дня святого валентина":"День святого Валентина","хэллоуина":"Хэллоуин"}
            return f"{titles.get(name,name)} — {date:%d.%m.%Y}."
    except (ValueError, OverflowError):
        return "Укажите дату в формате ДД.ММ.ГГГГ."
