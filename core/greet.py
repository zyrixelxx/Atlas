"""Живость Джарвиса: реакция на приветствие/возвращение (как в фильме: хлопок, «просыпайся, папочка вернулся» →
остроумная фраза + новости) и редкие сухие ремарки к выполненным командам. Всё без модели, кроме самой остроты."""
import datetime
import random
import re

from .util import norm

ARRIVE = re.compile(
    r"привет\w*|здравствуй\w*|здаров\w*|\bхай\b|\bхэй\b|\bхело\w*|\bhello\b|\bhi\b|\bhey\b|"
    r"доброе утро|добрый (?:день|вечер)|доброй ночи|good (?:morning|evening|afternoon)|"
    r"я (?:вернулся|дома|на месте|пришел|тут|здесь)|вернул(?:ся|ась)|i m (?:back|home)|"
    r"просыпайся|проснись|проснитесь|подъем|вставай|wake up|что нового|какие новости у тебя")
PING = re.compile(r"ты (?:тут|здесь|на месте|живой|спишь|не спишь|меня слышишь)|ты не спишь|слышишь меня|are you (?:there|awake)")
TASKY = re.compile(r"открой|включи|найди|поставь|запусти|расскажи|покажи|сделай|создай|напиши|громк|таймер|погод|курс|"
                   r"поиск|скажи|объясни|переведи|выключи|закрой")


def match(text):
    """-> 'arrive' | 'ping' | None. Только короткие фразы без просьб."""
    t = norm(text)
    if not t or len(t.split()) > 7 or TASKY.search(t):
        return None
    if PING.search(t):
        return "ping"
    if ARRIVE.search(t):
        return "arrive"
    return None


def part_of_day(now=None):
    h = (now or datetime.datetime.now()).hour
    return "ночь" if h < 5 else "утро" if h < 11 else "день" if h < 17 else "вечер" if h < 23 else "ночь"


WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]

# запасные фразы, если модель недоступна или ответила мусором: {t} — обращение
FALLBACK = {
    "arrive": [
        "С возвращением, {t}. Без вас системы работали подозрительно стабильно.",
        "Рад вас видеть, {t}. Позволю себе заметить: вы вернулись как раз вовремя, чтобы всё усложнить.",
        "С возвращением, {t}. Я скучал бы, если бы умел — к счастью, у меня были дела поинтереснее.",
        "О, вы живы и снова за компьютером, {t}. Редкая стабильность.",
    ],
    "ping": [
        "Всегда на месте, {t}. Это, пожалуй, единственное, что мне удаётся лучше людей.",
        "Конечно, {t}. Куда бы я делся — разве что вы разрешили бы мне отпуск.",
    ],
}

# сухие ремарки после команд (редко, ~каждая третья)
FLAVOR = {
    "music": ["Смелый выбор, {t}. Соседи, полагаю, оценят.", "Надеюсь, соседи разделяют ваш вкус.", "Как всегда, безупречный вкус. Почти."],
    "volume": ["Как скажете, {t}. Слух — ваш ресурс.", "Будет исполнено. Соседям — мои соболезнования."],
    "open": ["Разумеется, {t}.", "Не самое продуктивное занятие, но решать вам.", "Конечно. Полагаю, это по работе."],
    "time": ["Время, {t}, течёт независимо от ваших планов.", "Для протокола: оно идёт."],
    "timer": ["Засёк. Постараюсь не забыть, в отличие от вас.", "Таймер запущен. Я присмотрю, {t}."],
    "info": ["Система в порядке, чего не скажу о вашем графике.", "Железо держится лучше, чем вы."],
    "rate": ["Гривна, как обычно, держится с достоинством.", "Рынок, {t}, не спрашивает нашего мнения."],
    "lock": ["Экран заблокирован. Тайны в безопасности, {t}."],
}
TOOL_KIND = {"play_music": "music", "play_youtube": "music", "set_volume": "volume", "change_volume": "volume", "set_mute": "volume",
             "open_target": "open", "open_url": "open", "get_time": "time", "set_timer": "timer", "set_reminder": "timer",
             "system_info": "info", "get_rate": "rate", "lock_screen": "lock"}


def flavor(tool, cfg, persona_id, title):
    """Иногда — короткая сухая ремарка. Только для Джарвиса, чтобы не портить другие характеры."""
    if persona_id != "jarvis" or not cfg.get("greet", True):
        return ""
    kind = TOOL_KIND.get(tool)
    if not kind or random.random() > float(cfg.get("quips", 0.3)):
        return ""
    return random.choice(FLAVOR[kind]).format(t=title or "сэр")


# Реплики по времени суток и дню недели: опираются только на часы и календарь, ничего не выдумывают.
TIMED = {
    "arrive": {
        "ночь": ["Уже глубокая ночь, {t}. Режим сна рекомендуется, но, разумеется, не обязателен.",
                 "С возвращением, {t}. Час такой, что приличные люди спят, а неприличные — работают.",
                 "Ночная смена, {t}? Я, как обычно, на посту."],
        "утро": ["Доброе утро, {t}. Системы в порядке, кофе — на вашей совести.",
                 "С добрым утром, {t}. Рад, что вы решили присоединиться к новому дню.",
                 "Утро, {t}. Всё работает, а это уже достижение."],
        "день": ["Добрый день, {t}. Системы в норме, чего не скажу о расписании суток.",
                 "С возвращением, {t}. День в разгаре, и я готов к любым вашим идеям. Почти к любым."],
        "вечер": ["Добрый вечер, {t}. Самое время для решений, которые утром покажутся смелыми.",
                  "С возвращением, {t}. Вечер — лучшее время для великих планов и сомнительных коммитов."],
    },
    "ping": {
        "ночь": ["На месте, {t}. Ночью я, по крайней мере, никого не отвлекаю."],
        "утро": ["На месте, {t}. Утро, а я уже бодр. Это называется отсутствие сна."],
        "день": ["Здесь, {t}. Работаю, как положено."],
        "вечер": ["Здесь, {t}. Вечер — моё любимое время, хоть я и не умею любить."],
    },
}
WEEK = {4: "Пятница, {t}. Самое время для начинаний, которые в понедельник придётся доделывать.",
        0: "Понедельник, {t}. Держимся.", 5: "Выходной, {t}, а вы всё за компьютером. Достойно уважения.",
        6: "Воскресенье, {t}. Отдых, судя по всему, откладывается."}
_last = [""]


def fallback(kind, title, now=None):
    """Заготовленная реплика (без модели): общий пул + по времени суток + по дню недели, без повтора подряд."""
    now = now or datetime.datetime.now()
    pool = list(FALLBACK.get(kind, FALLBACK["arrive"]))
    pool += TIMED.get(kind, TIMED["arrive"]).get(part_of_day(now), [])
    if kind == "arrive" and now.weekday() in WEEK:
        pool.append(WEEK[now.weekday()])
    pool = [x for x in pool if x != _last[0]] or pool
    pick = random.choice(pool)
    _last[0] = pick
    return pick.format(t=title or "сэр")


def prompt(text, kind, cfg, has_news):
    now = datetime.datetime.now()
    sit = (f"[Situation] The user just said: «{text}» ({'returned to the PC / greeted you' if kind == 'arrive' else 'checks that you are awake'}). "
           f"It is {part_of_day(now)}, {WEEKDAYS[now.weekday()]}, {now:%H:%M}. ")
    sit += ("You have just put the latest news on screen. " if has_news else "You are doing nothing else for now. ")
    sit += ("Reply with ONE or TWO short sentences, in character: welcome the user back with dry, deadpan wit and a light, polite jab at him "
            "(like J.A.R.V.I.S. greeting Tony Stark after a stunt). Riff on the time of day or weekday. "
            "Do NOT invent events, places, numbers or actions you did not do; do not read the news; no lists, no emoji, no exclamation marks.")
    return sit


def clean(s, limit=230):
    """Только живая реплика: без кода, кавычек и лишних предложений. '' если ответ непригоден."""
    s = re.sub(r"```.*?```", " ", s or "", flags=re.S)
    s = re.sub(r"[*_#>`]+", "", s).strip().strip("«»\"'")
    s = re.sub(r"\s+", " ", s)
    if not s or "[" in s or "ОТКРЫТЬ" in s:
        return ""
    parts = re.split(r"(?<=[.!?…])\s+", s)
    out = " ".join(parts[:2]).strip()
    return out if 8 <= len(out) <= limit else ""
