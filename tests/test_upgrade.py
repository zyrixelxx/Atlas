"""All persistent data belongs to a disposable directory. No desktop or network actions."""
import datetime as dt
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from core import config, storage
from core.commands import Engine
from core.memory import Memory
from core.routing.calculator import calculate
from core.routing.calendar import calendar
from core.routing.context import Context
from core.router import route
from core.tasks import Task, Dispatcher, outcome
from core.stt import Listener
from core.tools import Tools
from core.chatlog import ChatLog
from core.llm import Ollama, LLMError
from core.agent import Agent
from app.api import Api


class Examples(unittest.TestCase):
    pass


def cases(label, fn, pairs):
    for i,(question,expected) in enumerate(pairs):
        def check(self,q=question,e=expected):
            self.assertEqual(fn(q),e,q)
        check.__doc__ = str(question)
        setattr(Examples,f"test_{label}_{i:02d}",check)


cases("english_math", calculate, [
    ("What is 3 plus 5?", "8"), ("Calculate 5 minus 9", "-4"), ("12 times 6", "72"),
    ("15 divided by 2", "7.5"), ("10 divided by 0", "Cannot divide by zero."),
    ("5 percent of 40", "2"), ("42% of 50", "21"), ("0.5 percent of 300", "1.5"),
    ("25% of -8", "-2"), ("calculate (3 plus 4) times 2", "14"),
    ("What is 1.2 plus 3.4?", "4.6"), ("Calculate 2,5 times 2", "5"),
    ("convert 2.5 km to meters", "2500 meters"), ("1 mile in m", "1609.344 m"),
    ("1 km in cm", "100000 cm"), ("1.2 meters in mm", "1200 mm"),
    ("convert 6000 mm to m", "6 m"), ("1 kilometer in m", "1000 m"),
    ("500 centimeters in meters", "5 meters"), ("1 mi in km", "1.609344 km"),
    ("1 kg in g", "1000 g"), ("convert 500 grams to kg", "0.5 kg"),
    ("0.25 kilograms in grams", "250 grams"), ("1 l in ml", "1000 ml"),
    ("500 milliliters in liters", "0.5 liters"), ("2 hours in min", "120 min"),
    ("1.5 h to s", "5400 s"), ("2 days in hours", "48 hours"),
    ("90 minutes in seconds", "5400 seconds"), ("3600 seconds in h", "1 h"),
    ("1 kg in km", "Incompatible units."), ("3 days in liters", "Incompatible units."),
    ("1 m in s", "Incompatible units."), ("-1 km in m", "-1000 m"),
    ("0 g in kg", "0 kg"), ("5 pounds in dollars", None), ("convert a file", None),
    ("what is a times table?", None), ("2 plus two", None), ("what is 10 / 4?", "2.5"),
    ("100% of 0", "0"), ("5% of 1.5", "0.075"), ("2 km to miles", "1.24274238447 miles")])
cases("english_calendar",lambda q:calendar(q,dt.date(2024,2,29)),[
    ("What day is today?", "Thursday, 2024-02-29."),
    ("What is the date tomorrow?", "Friday, 2024-03-01."),
    ("What day of the week is yesterday?", "Wednesday, 2024-02-28."),
    ("How many days until Christmas?", "300 days (2024-12-25)."),
    ("How many days to Halloween", "245 days (2024-10-31)."),
    ("How many days till New Year", "307 days (2025-01-01)."),
    ("How many days until the new year's day?", "307 days (2025-01-01)."),
    ("How many days until 2024-02-29", "0 days (2024-02-29)."),
    ("How many days until 2024-03-01", "1 day (2024-03-01)."),
    ("How many days to 2024-02-28", "1 day ago (2024-02-28)."),
    ("How many days to 2024-02-01", "28 days ago (2024-02-01)."),
    ("How many days until 2025-02-29", "Enter a valid date (YYYY-MM-DD)."),
    ("How many days until 2024-13-01", "Enter a valid date (YYYY-MM-DD)."),
    ("How many days until 2024-01-00", "Enter a valid date (YYYY-MM-DD)."),
    ("How many days until my birthday?",None), ("What day is my appointment?",None)])

cases("arithmetic",calculate,[
    ("2+2","4"), ("2+3*4","14"), ("(2+3)*4","20"),("один плюс два","3"),
    ("Тридцать пять минус пять","30"),("сколько будет два умножить на три?","6"),
    ("разделить на два",None),("пять разделить на два","2,5"),("-8/-2","4"),("1 / 0","На ноль делить нельзя."),
    ("12,5+0,5","13"),("2 × 3","6"),("посчитай 15÷3","5"),("3-(-4)","7"),
    ("1+2+3","6"),("10% от 200","20"),("Двадцать пять процентов от 80","20"),
    ("0,5 процента от 1000","5"),("1 процент от 400","4"),("100% от -30","-30"),
    ("2**10","Проверьте выражение."),("8//2","Проверьте выражение."),("3+(2","Проверьте выражение."),
    ("позвони 123",None),("2026-12-25",None),("abs(5)",None),("42",None),("1+"*100,None)])
cases("unit",calculate,[
    ("переведи 2,5 км в метры","2500 метров"),("1 км в м","1000 м"),("1000 м в км","1 км"),("1,5 км в метров","1500 метров"),
    ("2 метра в см","200 см"),("10 мм в см","1 см"),("3 см в мм","30 мм"),("1 миля в м","1609,344 м"),
    ("2 кг в г","2000 г"),("5 граммов в кг","0,005 кг"),("2 т в кг","2000 кг"),
    ("90 минут в часов","1,5 часа"),("3 часа в минут","180 минут"),("1 день в часы","24 часа"),
    ("2 дня в часов","48 часов"),("60 секунд в мин","1 мин"),("3 л в мл","3000 мл"),
    ("500 мл в л","0,5 л"),("2 м в л","Нельзя перевести разные типы величин."),("пять км в м","5000 м")])
cases("date",lambda q:calendar(q,dt.date(2026,10,25)),[
    ("Сколько дней осталось до Нового года?","68 дней (01.01.2027)."),
    ("сколько дней до завтра","1 день (26.10.2026)."),("сколько дней до сегодня","0 дней (25.10.2026)."),
    ("сколько суток до послезавтра","2 дня (27.10.2026)."),("сколько дней до вчера","1 день назад (24.10.2026)."),
    ("сколько дней до 5 ноября","11 дней (05.11.2026)."),("сколько дней до 15 ноября","21 день (15.11.2026)."),
    ("сколько дней до 16.11","22 дня (16.11.2026)."),("сколько дней до 01/01/2027","68 дней (01.01.2027)."),
    ("сколько дней до 2027-01-01","68 дней (01.01.2027)."),
    ("сколько дней с 28.02.2024 по 01.03.2024","2 дня (01.03.2024)."),
    ("сколько дней между 28.02.2025 и 01.03.2025","1 день (01.03.2025)."),
    ("какая дата через 7 дней","01.11.2026, воскресенье."),("какое число было вчера","24.10.2026, суббота."),
    ("какое число через 1 день","26.10.2026, понедельник."),("какой день недели сегодня","25.10.2026, воскресенье."),("какое сегодня число","25.10.2026, воскресенье."),
    ("какой день недели был 01.01.2000","01.01.2000, суббота."),("какой день недели 29 февраля","29.02.2028, вторник."),
    ("какой день будет завтра","26.10.2026, понедельник."),("какая дата 10 дней назад","15.10.2026, четверг."),
    ("ближайший праздник","Хэллоуин — 31.10.2026."),("сколько дней до рождества","61 день (25.12.2026)."),
    ("сколько дней до 31.02.2026","Укажите дату в формате ДД.ММ.ГГГГ."),
    ("сколько дней до отпуска","Укажите дату в формате ДД.ММ.ГГГГ."),
    ("сколько дней до 32 января","Укажите дату в формате ДД.ММ.ГГГГ."),
    ("сколько дней до 1.13","Укажите дату в формате ДД.ММ.ГГГГ."),("расскажи про календарь",None)])
cases("speech",lambda t:(route(t) or [None])[0],[
    ("Пагода завтра","get_weather"),("погодаа в Киеве","get_weather"),("громкасть двадцать","set_volume"),
    ("таимер на пять минут","set_timer"),("таймир на 3 секунды","set_timer"),("стоп.","__stop__"),
    ("замолчи!","__stop__"),("пожалуйста, громкость 40","set_volume"),("громкость сто","set_volume"),
    ("таймер на минуту","set_timer"),("таймер на одну минуту","set_timer"),("таймер на две минуты","set_timer"),
    ("таймер на десять минут","set_timer"),("таймер на пять секунд","set_timer"),("погода в Лондоне завтра","get_weather"),
    ("покажи новости","news_brief"),("новости про космос","news_brief"),("открой","__say__"),
    ("запусти","__say__"),("закрой его","__say__"),("найди","__say__"),("поставь","__say__"),
    ("выключи эту музыку","media_control"),("останови видео","media_control"),("выключи песню","media_control")])
cases("outcome",lambda s:outcome(s).status,[
    ("Отменено.","cancelled"),("Cancelled.","cancelled"),("Не получилось: тест","failed"),("Ошибка чтения","failed"),
    ("Неверные аргументы","failed"),("Not found","failed"),("", "failed"),(None,"failed"),("Погода получена.","success")])


class Disk(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.path=self.base/"config.json"
        p=patch.object(config,"CONFIG_PATH",self.path)
        p.start()
        self.addCleanup(p.stop)

    def test_defaults(self):
        c=config.Config()
        self.assertEqual(c["stt_engine"],"whisper")
        self.assertFalse(c["setup_done"])

    def test_versions(self):
        for version in range(1,8):
            with self.subTest(version):
                storage.write_json(self.path,dict(config_version=version,stt_engine="google",voice_profile="friday",personas={"z":{"name":"Z"}}))
                c=config.Config()
                self.assertEqual(c["config_version"],7)
                self.assertEqual(c["stt_engine"],"google")
                self.assertEqual(c["personas"]["z"]["name"],"Z")
                if version<7:
                    self.assertEqual(c["persona"],"friday")

    def test_recovery(self):
        for n in range(9):
            storage.write_json(self.path,dict(n=n))
        self.assertEqual(len(list(self.base.glob("*.bak*"))),5)
        self.path.write_text("{")
        self.assertEqual(storage.read_json(self.path,{}),dict(n=7))
        storage.write_json(self.path,dict(n=9))
        self.assertEqual(storage.read_json(self.path,{}),dict(n=9))

    def test_save_failure(self):
        c=config.Config()
        c.update({"city":"A"})
        with patch.object(Path,"replace",side_effect=PermissionError),self.assertRaises(OSError):
            c.update({"city":"B"})
        self.assertEqual(c["city"],"A")
        self.assertEqual(config.Config()["city"],"A")

    def test_migrate_once(self):
        dest=self.base/"new"
        dest.mkdir()
        for name in ["commands","apps","config","schedule"]:
            storage.write_json(self.base/(name+".json"),{"original":True})
        storage.migrate(self.base,dest)
        storage.write_json(dest/"config.json", {"changed":True})
        storage.migrate(self.base,dest)
        self.assertTrue(json.loads((dest/"config.json").read_text())["changed"])
        self.assertTrue(json.loads((dest/"commands.json").read_text())["original"])

    def test_history_import(self):
        storage.write_json(self.base/"history.json",[{"role":"user","content":"чай"}])
        storage.write_json(self.base/"memory.json",["кофе"])
        Memory({},self.base)
        m=Memory({},self.base)
        self.assertEqual(m.facts,["кофе"])
        self.assertEqual(len(m.history()),1)
        self.assertTrue((self.base/"memory.json.original").exists())

    def test_db_recovery(self):
        m=Memory({},self.base)
        m.append("A","B")
        m=Memory({},self.base)
        m.path.write_bytes(b"interrupted")
        self.assertEqual(len(Memory({},self.base).history()),2)

    def test_search(self):
        m=Memory({},self.base)
        m.append("Путешествие в лес","ветки")
        self.assertEqual(len(m.history("путеш лес")),1)
        self.assertFalse(m.history("море"))
        self.assertFalse(m.history(' "OR" '))
        m.clear_chat()
        self.assertFalse(m.history())
        self.assertEqual(len(m.history(archive=True)),2)
        m.append("A","B")
        self.assertEqual(len(m.history()),2)
        m.clear_chat(True)
        self.assertFalse(m.history(archive=True))

    def test_preferences(self):
        m=Memory({},self.base)
        m.add("люблю чай")
        self.assertEqual(m.entries()[0]["kind"],"preference")
        m.set_all([dict(text="A",pinned=True),"B","B"])
        self.assertTrue(m.entries()[0]["pinned"])
        self.assertEqual(len(m.facts),2)
        m.clear()
        self.assertEqual(m.facts,[])

    def test_private(self):
        cfg=dict(private=True,chat_log=True)
        m=Memory(cfg,self.base)
        m.add("A")
        m.append("A","B")
        m.task("x","success",1,"test")
        self.assertFalse(m.tasks() or m.facts or m.history())
        l=ChatLog()
        l.configure(cfg)
        self.assertFalse(l.enabled)

    def test_dispatch_and_calendar(self):
        c=config.Config()
        m=Memory(c,self.base)
        brain=Mock()
        a=Agent(c,brain,Mock(),Mock(),Mock(),Mock(),m)
        task=Task()
        a.respond("сколько дней до Нового года",task)
        self.assertLess(task.timings["routing"],.1)
        self.assertIn("01.01.",a.history[-1]["content"])
        brain.endpoint.assert_not_called()

    def test_private_context(self):
        m=Memory({},self.base)
        m.add("secret")
        m.cfg["private"]=True
        self.assertFalse(m.prompt())

    def test_concurrent_json(self):
        threads=[threading.Thread(target=storage.write_json,args=(self.path,dict(i=i))) for i in range(10)]
        for t in threads:t.start()
        for t in threads:t.join()
        self.assertIn(json.loads(self.path.read_text())["i"],range(10))


class Flow(unittest.TestCase):
    def test_pre_cancel(self):
        e=Engine({},Mock(),Mock())
        cancel=Task()
        cancel.set()
        self.assertEqual(e.run_command({"actions":[{"type":"launch"}]}, {},cancel=cancel),"Отменено.")
        e.tools.call.assert_not_called()

    def test_cancel_wait(self):
        e=Engine({},Mock(),Mock())
        c=Task()
        threading.Timer(.03,c.set).start()
        msg=e.run_command(dict(actions=[dict(type="wait",seconds=15),dict(type="launch")],say="ok"),{},cancel=c)
        self.assertEqual(msg,"Отменено.")
        self.assertLess(time.monotonic()-c.start,.4)
        e.tools.call.assert_not_called()

    def test_confirmation(self):
        a=Api.__new__(Api)
        a._cfg={"voice_enabled":False}
        a._confirms={}
        a._ui=Mock()
        a._speaker=Mock()
        done=threading.Event()
        a._tasks=Dispatcher(lambda task:done.set())
        results=[]
        a._cancel=a._tasks.submit(lambda t:results.append(a._confirm("demo")))
        for i in range(100):
            if a._confirms:break
            time.sleep(.005)
        a._stop_all()
        self.assertTrue(done.wait(.5))
        self.assertEqual(results,[False])
        self.assertFalse(a._confirms)

    def test_serial(self):
        first=threading.Event()
        done=threading.Event()
        order=[]
        d=Dispatcher(lambda t:order.append(t.status))
        def busy(task):
            first.set()
            task.wait(1)
            order.append("old")
        d.submit(busy)
        self.assertTrue(first.wait(1))
        d.submit(lambda task:done.set())
        self.assertTrue(done.wait(1))
        self.assertEqual(order[:2],["old","cancelled"])

    def test_partial(self):
        t=Tools(dict(language="ru"),Mock(),Mock())
        t.task=Task()
        t._call=Mock(side_effect=["Открыто","Не удалось продолжить","нельзя"])
        e=Engine({},t,Mock())
        e.run_command(dict(actions=[dict(type="volume")]*3),{},cancel=t.task)
        self.assertEqual(t.task.result.status,"partial")
        self.assertEqual(t._call.call_count,2)

    def test_cache(self):
        t=Tools(dict(language="ru"),Mock(),Mock())
        t._call=Mock(return_value="ясно")
        for city in ("A","A","B"):
            t.call("get_weather",{"city":city})
        self.assertEqual(t._call.call_count,2)

    def test_local_voice(self):
        for engine,wake,private in [("whisper","off",False),("google","name",False),("google","off",True)]:
            l=Listener(dict(stt_engine=engine,wake_mode=wake,private=private),Mock(),Mock(),Mock(),Mock())
            l._google=Mock()
            l._transcribe_audio=Mock(return_value="тест")
            self.assertEqual(l.transcribe_audio([]),"тест")
            l._google.assert_not_called()

    def test_cloud_after_activation(self):
        l=Listener(dict(stt_engine="google",wake_mode="name"),Mock(),Mock(),Mock(),Mock())
        l.activated=lambda:True
        l._google=Mock(return_value="тест")
        self.assertEqual(l.transcribe_audio([]),"тест")
        l._google.assert_called_once()

    def test_no_ollama(self):
        llm=Ollama(config.DEFAULTS)
        with patch("core.llm.requests.get",side_effect=OSError),patch("core.llm.subprocess.Popen",side_effect=OSError):
            self.assertFalse(llm.ensure_running())
            self.assertEqual(llm.installed(),[])

    def test_cancel_generation(self):
        llm=Ollama(config.DEFAULTS)
        c=Task()
        def stream():
            yield b'{"message":{"content":"one"}}'
            c.set()
            yield b'{"message":{"content":"two"}}'
        r=Mock(status_code=200)
        r.iter_lines=stream
        with patch("core.llm.requests.post",return_value=r):
            self.assertEqual(list(llm.chat_stream("demo",[],cancel=c)),[("token","one")])
        r.close.assert_called_once()

    def test_missing_model(self):
        r=Mock(status_code=404,text="model not found")
        with patch("core.llm.requests.post",return_value=r),self.assertRaises(LLMError):
            list(Ollama(config.DEFAULTS).chat_stream("demo",[]))

    def test_context(self):
        c=Context()
        t=Mock()
        t._get_vol.return_value=40
        c.before("set_volume",{"level":20},t)
        self.assertEqual(c.resolve("сделай ещё на десять",t)[0][1]["delta"],-10)
        self.assertEqual(c.resolve("отмени последнее",t)[0][1]["level"],40)
        self.assertTrue(c.resolve("открой",t)[1])
        self.assertEqual(c.resolve("блокнот",t)[0],"открой блокнот")
        c.last="пример"
        self.assertEqual(c.resolve("повтори",t)[1],"пример")

    def test_no_mic(self):
        from core.stt import list_mics
        with patch("sounddevice.query_devices",side_effect=OSError):
            self.assertEqual(list_mics(),[])


    def test_early_stream_cancel(self):
        from core.tasks import cancellable_stream
        task=Task()
        blocked=threading.Event()
        def stream():
            yield "first"
            blocked.wait(2)
            yield "late"
        iterator=cancellable_stream(stream,task)
        self.assertEqual(next(iterator),"first")
        threading.Timer(.02,task.set).start()
        self.assertEqual(list(iterator),[])
        blocked.set()
        self.assertLess(time.monotonic()-task.start,.4)

    def test_refused_chain(self):
        tools=Tools(dict(language="ru"),lambda *a:False,Mock())
        task=tools.task=Task()
        tools._call=Mock(return_value="Отклонено пользователем.")
        e=Engine({},tools,Mock())
        e.run_command(dict(actions=[dict(type="volume")]*2,say="Готово"),{},cancel=task)
        self.assertEqual(task.result.status,"cancelled")
        self.assertEqual(tools._call.call_count,1)

    def test_volume_verification(self):
        tools=Tools(dict(language="ru",user_title=""),Mock(),Mock())
        with patch("core.tools._endpoint") as audio:
            audio.return_value.GetMasterVolumeLevelScalar.return_value=.43
            self.assertEqual(outcome(tools.tool_set_volume(50)).status,"failed")
            self.assertEqual(outcome(tools.tool_set_volume(43)).status,"success")

    def test_diagnostics_mask(self):
        from core.log import Technical
        import logging
        record=logging.LogRecord("assistant",20,"file",22,"input: %s",("personal",),None)
        self.assertNotIn("personal",Technical().format(record))

    def test_speech_stop(self):
        from core.tts import Speaker
        with patch("core.tts.aout.stop") as stop:
            s=Speaker(config.DEFAULTS,Mock(),Mock(),Mock(),Mock(),Mock())
            s.speaking=True
            start=time.monotonic()
            s.stop()
            self.assertLess(time.monotonic()-start,.3)
            self.assertFalse(s.speaking)
            stop.assert_called_once()

    def test_pronunciation(self):
        a=Api.__new__(Api)
        a._speaker=Mock()
        a._tasks=Dispatcher(Mock())
        a._cfg={"pronunciation":{"RAM":"память"},"voice_enabled":True}
        a._speak("RAM и грамм")
        a._speaker.say.assert_called_once_with("память и грамм")

    def test_empty_command(self):
        e=Engine({},Mock(),Mock())
        self.assertEqual(outcome(e.run_command({"actions":[]},{})).status,"failed")

    def test_undo_needs_confirmation(self):
        c=Context()
        tools=Mock()
        tools.files.undo=[dict(path="test")]
        tools.confirm.return_value=False
        c.file_action=tools.files.undo[-1]
        self.assertEqual(c.resolve("отмени последнее",tools)[1],"Отменено.")
        tools.confirm.assert_called_once()


    def test_definition_without_network(self):
        a=Agent.__new__(Agent)
        a.cfg=config.DEFAULTS
        endpoint=Mock(big=False)
        self.assertEqual(a.tools_for("Что такое радуга?",[],endpoint),([],()))
        self.assertIn("web",a.tools_for("Что такое актуальный курс?",[],endpoint)[1])

    def test_chain_with_dependency(self):
        tools=Mock()
        tools._get_vol.side_effect=[25,50]
        tools.call.side_effect=["50 процентов.","60 процентов."]
        e=Engine({},tools,Mock())
        e.context=Context()
        e._needs_window=lambda:False
        e.find=lambda *a:None
        answer=e.handle("громкость 50 затем сделай ещё на десять",Task())
        self.assertIn("60",answer[0])
        tools.call.assert_called_with("change_volume",dict(delta=10))

    def test_nonzero_exit(self):
        tools=Tools(dict(language="ru",confirm_commands=True),lambda *a:True,Mock())
        tools._audit=Mock()
        with patch("core.tools.subprocess.run",return_value=Mock(returncode=2,stdout=b"",stderr=b"")):
            self.assertEqual(outcome(tools.tool_run_command("demo")).status,"failed")
