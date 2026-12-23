"""Автотесты ядра. Запуск из папки assistant:   python -m unittest discover -s tests -v
Сеть и Windows не нужны: сеть подменяется, системные вызовы тоже."""
import datetime as dt
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from core import packs, sources as S, tools as T, whenparse as W            # noqa: E402
from core.commands import Engine, Phrase, stem_names                        # noqa: E402
from core.config import Config                                              # noqa: E402
from core.router import route                                               # noqa: E402
from core.scheduler import Scheduler                                        # noqa: E402

NOW = dt.datetime(2026, 10, 20, 14, 0)      # вторник, 14:00


class TestWhenParse(unittest.TestCase):
    def dur(self, t):
        r = W.find_duration(t)
        return r[0] if r else None

    def test_duration(self):
        for t, sec in [("таймер на 5 минут", 300), ("таймер на полчаса", 1800), ("таймер на час", 3600),
                       ("на 1 час 30 минут", 5400), ("засеки две минуты", 120), ("пятнадцать секунд", 15),
                       ("полтора часа", 5400), ("двадцать пять минут", 1500), ("1.5 часа", 5400)]:
            self.assertEqual(self.dur(t), sec, t)

    def when(self, t):
        r = W.extract_when(t, NOW)
        return (r["due"].strftime("%d.%m %H:%M"), r["rest"]) if r else None

    def test_relative_and_absolute(self):
        self.assertEqual(self.when("через 20 минут выключить плиту"), ("20.10 14:20", "выключить плиту"))
        self.assertEqual(self.when("в 18:30 позвонить маме"), ("20.10 18:30", "позвонить маме"))
        self.assertEqual(self.when("завтра в 9 утра про встречу"), ("21.10 09:00", "про встречу"))
        self.assertEqual(self.when("в 9 купить хлеб"), ("20.10 21:00", "купить хлеб"))         # ближайшее будущее: 9 вечера
        self.assertEqual(self.when("в 3 часа ночи проверить"), ("21.10 03:00", "проверить"))
        self.assertEqual(self.when("в 13:00 обед"), ("21.10 13:00", "обед"))                    # сегодня уже прошло
        self.assertEqual(self.when("в понедельник в 10 созвон"), ("26.10 10:00", "созвон"))
        self.assertEqual(self.when("будильник на 7 утра")[0], "21.10 07:00")
        self.assertIsNone(self.when("что-нибудь без времени"))

    def test_schedule(self):
        r = W.split_schedule("каждый день в 9 утра открывай почту", NOW)
        self.assertEqual((r["days"], r["h"], r["mi"], r["task"]), (list(range(7)), 9, 0, "открой почту"))
        r = W.split_schedule("по будням в 8:30 включай рабочий режим", NOW)
        self.assertEqual((r["days"], r["h"], r["mi"]), ([0, 1, 2, 3, 4], 8, 30))
        r = W.split_schedule("по понедельникам и средам в 19:00 напоминай сделать зарядку", NOW)
        self.assertEqual((r["days"], r["task"]), ([0, 2], "напомни сделать зарядку"))
        self.assertIsNone(W.split_schedule("в 9 утра я встаю", NOW))
        self.assertIsNone(W.split_schedule("завтра в 8 включи музыку", NOW))                    # без «запланируй» — не расписание
        self.assertIsNotNone(W.split_schedule("запланируй завтра в 8 включи музыку", NOW))

    def test_format(self):
        self.assertEqual(W.fmt_duration(200), "3 минуты 20 секунд")
        self.assertEqual(W.fmt_duration(3900), "1 час 5 минут")
        self.assertEqual(W.fmt_duration(90, True), "1 минуту 30 секунд")
        self.assertEqual(W.fmt_days([0, 1, 2, 3, 4]), "по будням")


class TestRouter(unittest.TestCase):
    def tool(self, t):
        r = route(t)
        return r[0] if r else None

    def test_new_routes(self):
        for phrase, tool in [("поставь таймер на 5 минут", "set_timer"), ("напомни через час позвонить", "set_reminder"),
                             ("поставь будильник на 7 утра", "set_reminder"), ("какие таймеры", "list_timers"),
                             ("отмени все таймеры", "cancel_timer"), ("каждый день в 9 утра открывай почту", "schedule_task"),
                             ("включи режим экономии", "set_power_mode"), ("какой режим питания", "set_power_mode"),
                             ("яркость 50", "set_brightness"), ("сделай ярче", "change_brightness"), ("поставь громкость 30", "set_volume")]:
            self.assertEqual(self.tool(phrase), tool, phrase)

    def test_no_false_positive(self):
        for phrase in ["в 9 утра я встаю", "напомни мне что ты умеешь", "рабочий режим", "расскажи про квантовую физику"]:
            r = route(phrase)
            self.assertTrue(r is None or r[0] not in ("schedule_task", "set_reminder", "set_power_mode"), phrase)

    def test_power_args(self):
        self.assertEqual(route("выключи режим энергосбережения")[1], {"mode": "balanced"})
        self.assertEqual(route("режим питания производительность")[1], {"mode": "performance"})
        self.assertEqual(route("убавь яркость на 20")[1], {"delta": -20})


class TestScheduler(unittest.TestCase):
    def setUp(self):
        self.fired = {"t": [], "j": []}
        self.path = pathlib.Path(tempfile.mkdtemp()) / "schedule.json"
        self.s = Scheduler(self.fired["t"].append, self.fired["j"].append, path=self.path)

    def test_timer_fires_and_persists(self):
        self.s.add_timer(60, "чай")
        s2 = Scheduler(lambda *a: None, lambda *a: None, path=self.path)
        self.assertEqual(len(s2.timers), 1)
        self.s.tick(dt.datetime.now() + dt.timedelta(seconds=61))
        self.assertEqual([t["label"] for t in self.fired["t"]], ["чай"])
        self.assertEqual(self.s.timers, [])

    def test_cancel(self):
        self.s.add_timer(300, "")
        self.s.add_timer(90, "пицца")
        self.assertEqual(len(self.s.cancel("пицца")), 1)
        self.assertEqual(len(self.s.cancel("5")), 1)
        self.s.add_timer(10, "a")
        self.s.add_timer(20, "b")
        self.assertEqual(len(self.s.cancel("all")), 2)

    def test_job_fires_once_per_day(self):
        self.s.put_job({"name": "почта", "time": "09:00", "days": [0, 1, 2, 3, 4], "phrase": "открой почту"})
        wed = dt.datetime(2026, 10, 21, 9, 0, 5)
        self.s.tick(wed)
        self.s.tick(wed + dt.timedelta(seconds=20))
        self.assertEqual(len(self.fired["j"]), 1)
        self.s.tick(dt.datetime(2026, 10, 24, 9, 0, 5))        # суббота — не по будням
        self.assertEqual(len(self.fired["j"]), 1)
        self.s.tick(dt.datetime(2026, 10, 22, 9, 1, 30))       # чт: проснулись через 1.5 минуты — всё равно сработает
        self.assertEqual(len(self.fired["j"]), 2)
        self.s.tick(dt.datetime(2026, 10, 23, 9, 10, 0))       # пт: опоздание больше двух минут — пропуск
        self.assertEqual(len(self.fired["j"]), 2)

    def test_one_shot_deleted(self):
        self.s.put_job({"name": "x", "time": "08:00", "date": "2026-10-21", "say": "привет"})
        self.s.tick(dt.datetime(2026, 10, 21, 8, 0, 3))
        self.assertEqual(len(self.fired["j"]), 1)
        self.assertEqual(self.s.jobs, [])

    def test_validation(self):
        for bad in [{"time": "25:00", "days": [1], "phrase": "x"}, {"time": "09:00", "days": [], "phrase": "x"},
                    {"time": "09:00", "days": [1]}]:
            with self.assertRaises(ValueError):
                Scheduler.clean_job(bad)


class FakeProc:
    def __init__(self, code=0, out=b""):
        self.returncode, self.stdout, self.stderr = code, out, b""


class TestTools(unittest.TestCase):
    def setUp(self):
        self.cfg = Config()
        self.cfg["language"], self.cfg["user_title"] = "ru", ""
        self.tl = T.Tools(self.cfg, lambda *a, **k: True, lambda *a: None, None, None)
        self.tl.scheduler = Scheduler(lambda *a: None, lambda *a: None, path=pathlib.Path(tempfile.mkdtemp()) / "s.json")

    def test_timer_reminder_schedule(self):
        self.assertIn("5 минут", self.tl.call("set_timer", {"seconds": 300}))
        self.assertIn("напомню", self.tl.call("set_reminder", {"when": "через 20 минут выключить плиту"}))
        self.assertIn("Не понял", self.tl.call("set_reminder", {"when": "когда-нибудь"}))
        self.assertIn("в расписание", self.tl.call("schedule_task", {"when": "", "task": "по будням в 8:30 включай рабочий режим"}))
        self.assertEqual(self.tl.scheduler.list_jobs()[0]["phrase"], "включи рабочий режим")
        self.assertIn("до сигнала", self.tl.call("list_timers", {}))
        self.assertIn("Отменил", self.tl.call("cancel_timer", {"which": "all"}))

    def test_power_and_brightness(self):
        calls = []

        def fake(cmd, **kw):
            calls.append(cmd)
            if cmd[0] == "powercfg" and cmd[1] == "/setactive" and cmd[2] == "SCHEME_MIN":
                return FakeProc(1, b"err")
            if cmd[0] == "powercfg" and cmd[1] == "/duplicatescheme":
                return FakeProc(0, b"GUID: 11111111-2222-3333-4444-555555555555")
            if cmd[0] == "powershell" and "CurrentBrightness" in cmd[-1]:
                return FakeProc(0, b"40")
            return FakeProc(0, b"")
        with mock.patch.object(T, "WIN", True), mock.patch.object(T.subprocess, "run", fake):
            self.assertIn("экономия", self.tl.call("set_power_mode", {"mode": "saver"}))
            self.assertIn("производительность", self.tl.call("set_power_mode", {"mode": "performance"}))
            self.assertIn("70", self.tl.call("set_brightness", {"level": 70}))
            self.assertIn("25", self.tl.call("change_brightness", {"delta": -15}))
        self.assertIn(["powercfg", "/setactive", "11111111-2222-3333-4444-555555555555"], calls)


RSS = """<rss version="2.0"><channel><item><title>Телескоп запущен - Reuters</title><link>https://n.example/a</link>
<pubDate>Tue, 20 Oct 2026 09:15:00 GMT</pubDate><source url="https://r.com">Reuters</source></item></channel></rss>""".encode("utf-8")
TG = """<div class="tgme_widget_message_wrap"><div class="tgme_widget_message_text" dir="auto">Пост<br/>про <b>космос</b> &amp; ракеты</div>
<a class="tgme_widget_message_date" href="https://t.me/ch/5"><time datetime="2026-10-20T08:00:00+00:00">11:00</time></a></div>"""


class Resp:
    def __init__(self, status=200, js=None, text="", raw=b""):
        self.status_code, self._js, self.text, self._raw = status, js, text, raw

    def json(self):
        return self._js

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)

    def iter_content(self, n):
        yield self._raw

    def close(self):
        pass


def fake_get(url, **kw):
    q = (kw.get("params") or {})
    if "w/api.php" in url:
        return Resp(js={"query": {"search": [{"title": "Космос"}]}}) if "ru." in url else Resp(js={"query": {"search": []}})
    if "rest_v1" in url:
        return Resp(js={"title": "Космос", "extract": "Космос — пространство за атмосферой.", "content_urls": {"desktop": {"page": "https://ru.wikipedia.org/wiki/Космос"}}})
    if "news.google" in url:
        return Resp(raw=RSS)
    if "t.me/s/ch" in url:
        return Resp(text=TG)
    if "t.me/s/" in url:
        return Resp(text="<html></html>")
    return Resp(404)


class TestSources(unittest.TestCase):
    def setUp(self):
        self.cfg = Config()
        self.cfg["language"] = "ru"
        self.src = S.Sources(self.cfg, None, lambda *a: None)

    def test_parsers(self):
        self.assertEqual(S.parse_rss(RSS)[0]["source"], "Reuters")
        p = S.parse_tg(TG, "ch")[0]
        self.assertEqual((p["text"], p["url"]), ("Пост про космос & ракеты", "https://t.me/ch/5"))
        self.assertEqual([S.channel_name(x) for x in ["https://t.me/s/durov?x=1", "@durov", "t.me/durov/12"]], ["durov"] * 3)

    def test_sources_with_fake_network(self):
        with mock.patch.object(S, "_get", fake_get):
            self.assertIn("пространство за атмосферой", self.src.tool_search_source("wikipedia", "космос"))
            self.assertIn("Телескоп", self.src.tool_search_source("news"))
            self.assertIn("ракеты", self.src.tool_search_source("telegram", "", "@ch"))
            self.assertIn("нет публичной веб-страницы", self.src.tool_search_source("telegram", "", "nochannel"))
            self.assertIn("токен", self.src.tool_search_source("x", "ai").lower())
            self.assertIn("Неизвестный", self.src.tool_search_source("reddit", "x"))


class TestPacks(unittest.TestCase):
    def test_all_commands_valid(self):
        ids = [c["id"] for p in packs.PACKS for c in p["commands"]]
        self.assertEqual(len(ids), len(set(ids)), "повторяются id команд")
        for p in packs.PACKS:
            for c in p["commands"]:
                for tpl in c["phrases"]:
                    self.assertNotIn(")?", tpl, f"{c['id']}: «(…)?» не поддерживается, используйте [..]")
                    Phrase(tpl)
                for a in c["actions"]:
                    if a["type"] == "launch":
                        self.assertIn(a["target"], T.APP_ALIASES, f"{c['id']}: нет псевдонима «{a['target']}»")

    def test_matching_by_window(self):
        e = Engine({}, None, lambda *a: None)
        cases = [("открой чат с Иваном", "telegram", "tg.chat"), ("выключи микрофон", "discord", "dc.mic"), ("выключи микрофон", "zoom", "z.mic"),
                 ("создай новую папку", "explorer", "ex.new"), ("сделай жирным", "winword", "of.bold"), ("открой блютуз", "chrome", "ws.bt"),
                 ("открой загрузки", "chrome", "fd.dl"), ("вкладка 3", "chrome", "bx.tabn"), ("создай новый рабочий стол", "chrome", "wx.newdesk")]
        for text, proc, cid in cases:
            f = e.find(text, {"proc": proc, "title": ""})
            self.assertTrue(f and f[0]["id"] == cid, f"{text} @ {proc} -> {f and f[0]['id']}")
        self.assertIsNone(e.find("выключи микрофон", {"proc": "chrome", "title": ""}))

    def test_stem_names(self):
        self.assertEqual([stem_names(x) for x in ["иваном", "маше", "иван"]], ["иван", "маш", "иван"])


class TestComplexity(unittest.TestCase):
    def test_routing_between_models(self):
        from core import agent

        class D:
            def _classify(self, *a):
                return None
        for text, want in [("расскажи про квантовую физику", "complex"), ("сделай телеграм бота", "complex"),
                           ("объясни как работает блокчейн", "complex"), ("исправь ошибку в файле main.py", "complex"),
                           ("открой ютуб", "simple"), ("поставь таймер на 5 минут", "simple"), ("создай папку на рабочем столе", "simple"),
                           ("расскажи анекдот", "simple"), ("что такое ввп", "simple")]:
            self.assertEqual(agent.Agent.complexity(D(), text, [], None)[0], want, text)


class ChatLogTests(unittest.TestCase):
    def test_flags_and_files(self):
        """Журнал диалога: пишет файлы, сам помечает «сделано» без вызова функции и метку пользователя."""
        from core import chatlog as cl
        with tempfile.TemporaryDirectory() as d, mock.patch.object(cl, "LOG_DIR", pathlib.Path(d)):
            lg = cl.ChatLog()
            lg.configure({"chat_log": True, "language": "ru"})
            lg.begin("создай папку Тест на рабочем столе", "voice", [])
            lg.mid(7)
            lg.route("модель", "тест")
            lg.llm_call("qwen3:4b", "qwen3:4b", 1, ["make_dir", "write_file"], {"files"}, [{"role": "system", "content": "sys"}, {"role": "user", "content": "x"}])
            lg.llm_out("qwen3:4b", 1, "Готово, папка создана.", "", [], 0.5, 1.0)
            lg.final("Готово, папка создана.")
            lg.end()
            self.assertTrue(lg.mark(7, "lie"))
            dialog = next(pathlib.Path(d).glob("dialog-*.txt")).read_text(encoding="utf-8")
            problems = next(pathlib.Path(d).glob("problems-*.txt")).read_text(encoding="utf-8")
            self.assertIn("[LIE]", dialog)
            self.assertIn("МЕТКА ПОЛЬЗОВАТЕЛЯ", problems)
            self.assertGreaterEqual(next(pathlib.Path(d).glob("dialog-*.jsonl")).read_text(encoding="utf-8").count("\n"), 5)


if __name__ == "__main__":
    unittest.main()



class TestV7(unittest.TestCase):
    def test_currency_route(self):
        from core.router import route
        self.assertEqual(route("какой курс доллара в гривнах")[0], "get_rate")
        self.assertEqual(route("сто долларов в гривнах")[1]["amount"], 100.0)
        self.assertEqual(route("курс евро")[1]["currency"], "eur")

    def test_greet_match(self):
        from core import greet
        self.assertEqual(greet.match("подъём подъём папочка вернулся"), "arrive")
        self.assertEqual(greet.match("ты тут"), "ping")
        self.assertIsNone(greet.match("привет открой ютуб"))
        self.assertIsNone(greet.match("включи музыку"))

    def test_greet_clean(self):
        from core import greet
        self.assertEqual(greet.clean("```ОТКРЫТЬ ДВЕРЬ```"), "")
        self.assertTrue(greet.clean("С возвращением, сэр. Без вас тишина."))

    def test_query_filler(self):
        from core.tools import clean_query
        self.assertEqual(clean_query("допустим back in black"), "back in black")


class TestV76Fixes(unittest.TestCase):
    """Регрессии из логов 2026-10-23: где ассистент врал и бредил."""

    def r(self, t):
        return route(t)

    def test_fuzzy_does_not_flip_meaning(self):
        p = Phrase("(включи|поставь|запусти) музыку")
        self.assertIsNone(p.match("выключи музыку"))
        self.assertIsNotNone(p.match("включи музыку"))
        self.assertIsNotNone(p.match("вклюци музыку"))          # опечатка по-прежнему прощается

    def test_off_music_is_pause(self):
        self.assertEqual(self.r("Выключи музыку"), ("media_control", {"action": "play_pause"}, False))

    def test_bare_verb_asks_object(self):
        for t in ("Выключи", "включи", "открой это"):
            self.assertEqual(self.r(t)[0], "__say__", t)

    def test_volume_softer_words(self):
        self.assertEqual(self.r("поставь громкость на ютюбе поменьше")[1], {"delta": -10})
        self.assertEqual(self.r("сделай звук побольше")[1], {"delta": 10})

    def test_cpu_load_phrases(self):
        for t in ("на сколько сейчас загружен процессор", "процессор сильно нагружен", "насколько загружен пк"):
            self.assertEqual(self.r(t)[0], "system_info", t)

    def test_news_direct(self):
        self.assertEqual(self.r("есть новости")[0], "news_brief")
        self.assertTrue(self.r("открой новости")[1]["open"])
        self.assertEqual(self.r("расскажи новости про футбол")[1]["query"], "футбол")

    def test_next_video_and_task_manager_and_path(self):
        self.assertEqual(self.r("следующее видео на ютубе")[1]["keys"], "shift+n")
        self.assertEqual(self.r("проверь диспетчер задач")[0], "open_target")
        self.assertEqual(self.r("D:\\assistant проверь эту папку"), ("list_dir", {"path": "D:\\assistant"}, False))

    def test_music_next_phrases(self):
        e = Engine({}, None, lambda *a, **k: None)
        f = e.find("включи музыку дальше")
        self.assertTrue(f and f[0]["id"] == "m.next")

    def test_play_music_next_word(self):
        cfg = Config()
        cfg["language"], cfg["user_title"], cfg["music_source"] = "ru", "", "youtube"
        tl = T.Tools(cfg, lambda *a, **k: True, lambda *a: None, None, None)
        with mock.patch.object(T, "_media") as media:
            self.assertIn("Переключаю", tl.tool_play_music("дальше"))
            media.assert_called_with("next")
            self.assertIn("Что именно", tl.tool_play_music("это"))

    def test_tidy_reply_drops_invented_jabs(self):
        from core.agent import tidy_reply
        bad = "Включаю. Сэр, вы вечно путаете названия. Ваша работа завтра начинается в восемь утра."
        self.assertEqual(tidy_reply(bad), "Включаю.")
        self.assertEqual(tidy_reply("Громкость тридцать процентов."), "Громкость тридцать процентов.")
        self.assertEqual(tidy_reply("Завтра будет дождь. Возьмите зонт."), "Завтра будет дождь. Возьмите зонт.")

    def test_cant_and_fact_regexes(self):
        from core.agent import CANT, FACT_NEED, QUESTION, PERSONAL
        self.assertTrue(CANT.search("Папка не существует"))
        self.assertTrue(FACT_NEED.search("какая песня ассоциируется с Железным человеком"))
        self.assertTrue(QUESTION.search("Какая песня ассоциируется с Железным человеком"))
        self.assertTrue(PERSONAL.search("какой ты сегодня"))

    def test_greet_fallback_varies_and_formats(self):
        from core import greet
        seen = {greet.fallback("arrive", "сэр") for _ in range(30)}
        self.assertGreater(len(seen), 3)
        self.assertTrue(all("{" not in x for x in seen))
