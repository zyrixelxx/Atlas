"""Быстрый разбор команд без участия нейросети (мгновенно и надёжно).
Всё, что не распознано, уходит в языковую модель."""
import re

from .util import norm
from .whenparse import extract_when, find_duration, split_schedule

SITE_WORDS = r"(?:интернете|сети|гугле|google|гугл|ютубе|youtube|ютуб|яндексе|яндекс|википедии|wikipedia|гитхабе|github|картах|maps)"
ENGINE = {"гугл": "google", "google": "google", "ютуб": "youtube", "youtube": "youtube", "яндекс": "yandex",
          "википеди": "wikipedia", "wikipedia": "wikipedia", "гитхаб": "github", "github": "github",
          "карт": "maps", "maps": "maps"}
UNITS = {"ноль": 0, "один": 1, "одну": 1, "два": 2, "две": 2, "три": 3, "четыре": 4, "пять": 5, "шесть": 6,
         "семь": 7, "восемь": 8, "девять": 9, "десять": 10, "одиннадцать": 11, "двенадцать": 12,
         "тринадцать": 13, "четырнадцать": 14, "пятнадцать": 15, "шестнадцать": 16, "семнадцать": 17,
         "восемнадцать": 18, "девятнадцать": 19}
TENS = {"двадцать": 20, "тридцать": 30, "сорок": 40, "пятьдесят": 50, "шестьдесят": 60, "семьдесят": 70,
        "восемьдесят": 80, "девяносто": 90}


def _engine(word):
    for k, v in ENGINE.items():
        if word.startswith(k):
            return v
    return "google"


def words_to_digits(t):
    """«тридцать пять» -> «35» (распознавание речи иногда пишет числа словами)."""
    toks, out, i = t.split(), [], 0
    while i < len(toks):
        w = toks[i]
        if w == "сто":
            out.append("100")
        elif w in TENS:
            v = TENS[w]
            if i + 1 < len(toks) and toks[i + 1] in UNITS and 1 <= UNITS[toks[i + 1]] <= 9:
                v += UNITS[toks[i + 1]]
                i += 1
            out.append(str(v))
        elif w in UNITS:
            out.append(str(UNITS[w]))
        else:
            out.append(w)
        i += 1
    return " ".join(out)


def route(text):
    """-> (tool, args, soft) или None. soft=True: если инструмент вернул None — отдать модели."""
    raw = text.strip()
    t = norm(raw).rstrip(".")
    t = re.sub(r"^(?:громкасть|громкост|громкаст)\b","громкость",t)
    t = re.sub(r"^(?:пагода|погодаа)\b","погода",t)
    t = re.sub(r"^(?:таймир|таимер)\b","таймер",t)
    t = re.sub(r"\b(пожалуйста|будь добр|будь любезен|please|давай|а ну)\b", " ", t)
    t = words_to_digits(re.sub(r"\s+", " ", t).strip())
    if not t:
        return None
    n_words = len(t.split())
    timer = re.fullmatch(r"(?:set |start )?(?:a )?timer (?:for )?(\d+) (second|minute|hour)s?", t)
    if timer:
        seconds = int(timer[1]) * {"second":1, "minute":60, "hour":3600}[timer[2]]
        return ("set_timer", {"seconds": seconds, "label": ""}, False)
    reminder = re.fullmatch(r"remind me in (\d+) (second|minute|hour)s? to (.+)",t)
    if reminder:
        unit = {"second":"секунд","minute":"минут","hour":"часов"}[reminder[2]]
        return ("set_reminder", {"when":f"через {reminder[1]} {unit}", "text":reminder[3]}, False)
    if t in ("list timers","show timers","show my timers","how much time is left"):
        return ("list_timers", {}, False)
    if t in ("cancel timer","cancel the timer"):
        return ("cancel_timer", {"which":""}, False)
    if t in ("system info","system information","show system information"):
        return ("system_info", {}, False)
    if t in ("latest news","show the news","news headlines"):
        return ("news_brief", {"query":"","open":False}, False)
    if t in ("open","launch","find","close","delete"):
        return ("__say__", {"text":"What would you like me to "+t+"?"}, False)

    if re.fullmatch(r"(стоп|хватит|замолчи|тихо|помолчи|молчи|stop|shut up|quiet|отмена)", t):
        return ("__stop__", {}, False)

    # --- «Выключи.» / «Открой.» без объекта: не гадаем (модель в таких случаях выдумывает «система выключена») ---
    if re.fullmatch(r"(выключи|отключи|включи|закрой|открой|запусти|останови|поставь|найди|удали|сделай|покажи)( (это|его|её|ее|там))?", t):
        return ("__say__", {"text": "Что именно, {t}? Назовите объект."}, False)

    # --- путь Windows + «проверь/покажи/что в»: это функция list_dir, а не рассуждения «папки не существует» ---
    pm = re.search(r"[A-Za-z]:[\\/][^\s\"'«»]*", raw)
    if pm and re.search(r"проверь|посмотри|покажи|что в |что внутри|содержим|список|выведи|листинг|\bls\b|\bdir\b", t) and n_words <= 12:
        return ("list_dir", {"path": pm.group(0).rstrip(".,;)")}, False)

    # --- выключить музыку/видео = пауза (а не «включить музыку») ---
    if re.fullmatch(r"(выключи|выруби|вырубай|отключи|заглуши|останови) (эту |мою )?(музыку|песню|трек|видео|воспроизведение)", t):
        return ("media_control", {"action": "play_pause"}, False)

    # --- память ---
    m = re.match(r"\s*(?:запомни|запиши себе|remember)[,:]?\s*(?:что|that)?\s*(.+)$", raw, re.I | re.S)
    if m:
        return ("remember", {"text": m.group(1).strip()}, False)
    if re.search(r"что ты (обо мне )?(помнишь|знаешь обо мне)|what do you (remember|know about me)", t):
        return ("recall", {}, False)
    if re.fullmatch(r"(забудь (все|всё|обо мне все|обо мне всё)|очисти память|forget everything)", t):
        return ("forget_all", {}, False)

    m = re.match(r"\s*(?:консоль|терминал|командная строка|командную строку|cmd|powershell|"
                 r"выполни команду|выполни в консоли|запусти команду|run command|console)\s*[:\-—]?\s*(.+)$",
                 raw, re.I | re.S)
    if m:
        return ("run_command", {"command": m.group(1).strip()}, False)

    # --- расписание: «каждый день в 9 утра открывай почту», «по будням в 8:30 включай рабочий режим» ---
    if re.search(r"кажд|ежедневно|по (будням|выходным|понедельник|вторник|сред|четверг|пятниц|суббот|воскресен)|в (будни|выходные)|"
                 r"запланируй|в расписание|по расписанию", t) and split_schedule(raw):
        return ("schedule_task", {"when": "", "task": raw}, False)

    # --- таймеры и напоминания ---
    m = re.match(r"^(?:отмени|удали|выключи|останови|убери|сбрось)\s+(?P<all>все\s+)?(?:мои\s+)?"
                 r"(?:таймер\w*|будильник\w*|напоминани\w*)\s*(?P<rest>.*)$", t)
    if m:
        rest = m.group("rest").strip()
        d = find_duration(rest) if rest else None
        which = "all" if m.group("all") else (str(d[0] // 60) if d else re.sub(r"^(?:про|на|о|об)\s+", "", rest))
        return ("cancel_timer", {"which": which}, False)
    if re.search(r"\b(таймер\w*|будильник\w*|напоминани\w*)\b", t) and n_words <= 8 and \
            re.search(r"какие|покажи|список|сколько осталось|что осталось|сколько времени осталось|что стоит", t):
        return ("list_timers", {}, False)
    if re.fullmatch(r"(сколько )?(времени )?осталось( до сигнала| на таймере| на таймер)?", t):
        return ("list_timers", {}, False)
    if re.search(r"\b(таймер\w*|засеки|засечь|будильник\w*|разбуди\w*)\b", t):
        d = find_duration(raw)
        if d and d[0] > 0:
            label = re.sub(r"\b(поставь\w*|включи|запусти|засеки|засечь|установи|заведи|сделай|таймер\w*|будильник\w*|разбуди|меня|мне|"
                           r"пожалуйста|на|через|минут\w*)\b", " ", d[1])
            return ("set_timer", {"seconds": d[0], "label": re.sub(r"\s+", " ", label).strip()}, False)
        if re.search(r"будильник|разбуди", t) and extract_when(raw):
            return ("set_reminder", {"when": raw, "text": "Будильник"}, False)
    m = re.match(r"^(?:напомни(?:ть)?|напоминай|поставь напоминание|создай напоминание|добавь напоминание|remind me)\b(.*)$", t)
    if m and extract_when(m.group(1)):
        return ("set_reminder", {"when": m.group(1).strip(), "text": ""}, False)

    # --- режим питания и яркость ---
    if re.search(r"(режим\w*|схем\w*)\s+питани|питани\w*\s+(режим|схем)", t) or (n_words <= 6 and re.search(r"\bрежим\w*\b", t)):
        mode = None
        if re.search(r"экономн\w*|энергосбереж\w*|экономи\w*|батаре\w*|saver", t):
            mode = "saver"
        elif re.search(r"сбалансирован\w*|баланс\w*|обычн\w*|balanced", t):
            mode = "balanced"
        elif re.search(r"производительн\w*|максимальн\w*|мощн\w*|performance", t):
            mode = "performance"
        if re.search(r"какой|какая|текущ\w+|статус", t) and "питани" in t:
            mode = "status"
        if mode == "saver" and re.search(r"\b(выключи|отключи|убери)\b", t):
            mode = "balanced"
        if mode:
            return ("set_power_mode", {"mode": mode}, False)
    if n_words <= 8 and (re.search(r"яркост", t) or re.fullmatch(r"(сделай )?(ярче|поярче|темнее|потемнее)( экран| немного| чуть)?", t)):
        bn = re.search(r"\b(\d{1,3})\b", t)
        if re.search(r"максимум|на полную|на всю", t):
            return ("set_brightness", {"level": 100}, False)
        if re.search(r"минимум|на ноль", t):
            return ("set_brightness", {"level": 5}, False)
        b_up = re.search(r"ярче|поярче|прибав\w*|подним\w*|увелич\w*|добав\w*|повыс\w*", t)
        b_down = re.search(r"темнее|потемнее|убав\w*|уменьш\w*|понизь|сниз\w*|приглуш\w*", t)
        if b_up or b_down:
            d = int(bn.group(1)) if bn else 15
            return ("change_brightness", {"delta": d if b_up else -d}, False)
        if bn:
            return ("set_brightness", {"level": int(bn.group(1))}, False)

    # --- громкость ---
    has_vol = re.search(r"громк|звук|volume|sound", t)
    num = re.search(r"\b(\d{1,3})\b", t)
    if re.search(r"(выключи|отключи|убери|заглуши)( весь)? (звук|громкость)|без звука|\bmute\b", t):
        return ("set_mute", {"muted": True}, False)
    if re.search(r"(включи|верни|размуть) звук|\bunmute\b", t):
        return ("set_mute", {"muted": False}, False)
    if has_vol and re.search(r"максимум|на полную|на всю|full|max\b", t):
        return ("set_volume", {"level": 100}, False)
    if has_vol and re.search(r"минимум|на ноль|\bmin\b", t):
        return ("set_volume", {"level": 0}, False)
    up = re.search(r"\b(громче|погромче|louder)\b", t) or (
        has_vol and re.search(r"\b(прибав\w*|подним\w*|увелич\w*|добав\w*|побольше|повыше|посильнее|больше|выше|up|increase|raise)\b", t))
    down = re.search(r"\b(тише|потише|quieter)\b", t) or (
        has_vol and re.search(r"(убав\w*|уменьш\w*|понизь|сниз\w*|опуст\w*|поменьше|пониже|меньше|ниже|\bdown\b|decrease|lower)", t))
    if (up or down) and n_words <= 8:
        d = int(num.group(1)) if num else 10
        return ("change_volume", {"delta": d if up else -d}, False)
    if has_vol and num and n_words <= 8:
        return ("set_volume", {"level": int(num.group(1))}, False)

    # --- курс валют: всегда из API, не из головы модели ---
    cur = re.search(r"\b(доллар\w*|бакс\w*|usd|евро|eur|злот\w*|pln|фунт\w*|gbp|франк\w*|юан\w*|иен\w*|лир\w*)", t)
    if cur and n_words <= 10 and re.search(r"курс|сколько стоит|почём|почем|в гривн\w*|сколько будет|сколько гривен", t):
        w = cur.group(1)
        key = ("eur" if w.startswith(("евро", "eur")) else "pln" if w.startswith(("злот", "pln")) else "gbp" if w.startswith(("фунт", "gbp"))
               else "chf" if w.startswith("франк") else "cny" if w.startswith("юан") else "jpy" if w.startswith("иен")
               else "try" if w.startswith("лир") else "usd")
        am = re.search(r"\b(\d+(?:[.,]\d+)?)\b", t)
        return ("get_rate", {"currency": key, "amount": float(am.group(1).replace(",", ".")) if am else 1}, False)

    # --- новости: заголовки берём из ленты сами (модель выдумывала «новостей нет» и погоду) ---
    if re.search(r"\bновост\w*", t) and n_words <= 8 and not re.search(r"\b(таймер|напомни|напоминани)", t):
        q = re.search(r"новост\w*\s+(?:про|о|об|по|насчет|насчёт)\s+(.+)$", t)
        opn = bool(re.match(r"(открой|покажи|включи|запусти)\s+(мне\s+)?(последние\s+|свежие\s+)?новост\w*$", t))
        return ("news_brief", {"query": q.group(1).strip() if q else "", "open": opn}, False)

    # --- погода, время (только короткие фразы-запросы) ---
    if re.search(r"\bпогод\w*|\bweather\b", t) and n_words <= 9:
        city = ""
        m = re.search(r"\b(?:в|во|для|in|for)\s+([a-zа-я][a-zа-я\- ]*?)(?:\s+(?:сегодня|завтра|сейчас|today|tomorrow|now))?$", t)
        if m:
            city = m.group(1).strip()
        return ("get_weather", {"city": city, "tomorrow": bool(re.search(r"завтра|tomorrow", t))}, False)
    if re.search(r"который час|сколько времени|сколько сейчас времени|what time|скажи время|время сейчас", t) and n_words <= 7:
        return ("get_time", {"what": "time"}, False)
    if re.search(r"какое (сегодня )?число|какая (сегодня )?дата|какой (сегодня )?день|what date|what day", t) and n_words <= 7:
        return ("get_time", {"what": "date"}, False)

    # --- поиск: только явный (с сайтом) или «загугли»; простое «найди …» оставляем модели ---
    m = re.match(rf"(?:найди|поищи|загугли|ищи|search for|search|google)\s+(?:в|на|in|on)\s+({SITE_WORDS})\s+(.+)$", t)
    if m:
        return ("web_search", {"query": m.group(2), "engine": _engine(m.group(1))}, False)
    m = re.match(rf"(?:найди|поищи|ищи|search for|search)\s+(.+?)\s+(?:в|на|in|on)\s+({SITE_WORDS})$", t)
    if m:
        return ("web_search", {"query": m.group(1), "engine": _engine(m.group(2))}, False)
    # «загугли X» без сайта — не открываем браузер, а отдаём модели: она найдёт и прочитает ответ (search_internet)

    # --- медиа и горячие клавиши ---
    if re.fullmatch(r"(пауза|поставь на паузу|останови музыку|продолжи музыку|продолжи|играй|play|pause|"
                    r"воспроизведение|play pause)", t):
        return ("media_control", {"action": "play_pause"}, False)
    if n_words <= 6 and re.search(r"(следующ\w+|дальше|другое) видео|видео дальше|переключи видео", t):
        return ("hotkey", {"keys": "shift+n"}, False)
    if n_words <= 6 and re.search(r"(предыдущ\w+|прошл\w+) видео", t):
        return ("hotkey", {"keys": "shift+p"}, False)
    if re.search(r"следующ\w+ (трек|песн\w*|композици\w*)|пропусти (трек|песню)|^дальше$|next (track|song)|^next$", t):
        return ("media_control", {"action": "next"}, False)
    if re.search(r"предыдущ\w+ (трек|песн\w*|композици\w*)|^назад$|previous (track|song)|^previous$", t):
        return ("media_control", {"action": "prev"}, False)
    hot = [
        (r"закрой (эту )?вкладку|close tab", "ctrl+w"),
        (r"(новая|открой новую|создай новую) вкладк\w*|new tab", "ctrl+t"),
        (r"следующ\w+ вкладк\w*|next tab", "ctrl+tab"),
        (r"предыдущ\w+ вкладк\w*|previous tab", "ctrl+shift+tab"),
        (r"обнови (страницу|вкладку)|перезагрузи страницу|refresh|reload", "f5"),
        (r"сверни все окна|покажи рабочий стол|show desktop", "win+d"),
        (r"^(сделай )?(скриншот|снимок экрана)$|^(take a )?screenshot$", "win+shift+s"),
        (r"закрой (это )?окно|закрой программу", "alt+f4"),
    ]
    if n_words <= 5:
        for pat, keys in hot:
            if re.search(pat, t):
                return ("hotkey", {"keys": keys}, False)

    if re.search(r"заблокируй (компьютер|пк|экран|систему)|lock (the )?(screen|computer|pc)", t):
        return ("lock_screen", {}, False)
    if n_words <= 9 and re.search(r"состояни\w+ (системы|пк|компьютера)|загрузк\w+ (процессор\w*|системы|пк|цп|компьютера)|"
                                  r"(процессор\w*|цп|пк|компьютер\w*|систем\w*) (сейчас )?(сильно |очень |как |насколько )?(загружен\w*|нагружен\w*)|"
                                  r"(загружен\w*|нагружен\w*) (сейчас )?(процессор\w*|цп|пк|компьютер\w*|систем\w*)|"
                                  r"нагрузк\w+ (на )?(процессор\w*|цп|пк|систем\w*)|сколько (свободно )?(памяти|оперативки|озу)|"
                                  r"system (status|info)|заряд батареи|battery", t):
        return ("system_info", {}, False)
    if n_words <= 5 and re.search(r"(проверь|посмотри|покажи|открой|запусти) (мне )?(в )?диспетчер\w* задач|task manager", t):
        return ("open_target", {"name": "диспетчер задач", "hint": "app"}, False)

    # --- открыть сайт / приложение ---
    m = re.match(r"(?:открой|открыть|запусти|запустить|включи|зайди на|зайди в|перейди на|open|launch|start|run|go to)\s+"
                 r"(сайт\s+|приложение\s+|программу\s+|игру\s+|site\s+|app\s+)?(.+)$", t)
    if m and n_words <= 6:
        kind = (m.group(1) or "").strip()
        target = m.group(2).strip()
        hint = "site" if kind in ("сайт", "site") else ("app" if kind else "")
        return ("open_target", {"name": target, "hint": hint}, True)
    return None
