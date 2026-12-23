"""Regression checks for schedule editing, concurrent jobs and preview."""
import datetime as dt
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from app.api import Api
from core.commands import Engine
from core.scheduler import Scheduler
from core.tasks import Dispatcher
from core.memory import Memory


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.fired = []
        self.s = Scheduler(Mock(), self.fired.append, path=self.root/'jobs.json')
        self.api = Api.__new__(Api)
        self.api._sched = self.s
        self.api._agent = Mock()
        self.api._agent.rules.store.user=[]
        self.api._tools = Mock()
        self.api._tools.t.side_effect = lambda ru,en: ru

    def test_speech_separate_from_execution(self):
        data = self.api.save_job(dict(days=[1],time="7:05",say="Проветрить комнату"))
        self.assertEqual(data["jobs"][0]["time"],"07:05")
        self.assertEqual(data["jobs"][0]["phrase"],"")
        self.api._ui=Mock()
        self.api._submit_text=Mock()
        self.api._on_job_fire(data["jobs"][0])
        self.api._submit_text.assert_not_called()
        self.api._agent._say_result.assert_called_once_with("Проветрить комнату")

    def test_edit_same_minute_after_restart(self):
        j=self.s.put_job(dict(days=[0],time="09:00",phrase="2+2"))
        instant=dt.datetime(2030,1,7,9,0,7)
        self.s.tick(instant)
        self.s.put_job(dict(j,name="Другое имя"))
        saved=Scheduler(Mock(), self.fired.append,path=self.s.path)
        saved.tick(instant)
        self.assertEqual(len(self.fired),1)
        self.assertEqual(saved.jobs[0]["name"],"Другое имя")

    def test_reminder_validation(self):
        for value in ("",None,"2027-02-29T09:00","01.01.2027","2000-01-01T00:00","2100-02-28T24:60"):
            self.assertIn("error",self.api.add_reminder_ui(value))
        self.assertEqual(self.s.list_timers(),[])

    def test_invalid_dates(self):
        for date in ("2027-02-29","2029-13-15","x"):
            with self.assertRaises(ValueError):
                self.s.put_job(dict(date=date,time="12:00",say="hello"))

    def test_timer_max(self):
        for delay in (0, -1, 604801, float("nan"), None):
            self.assertIn("error",self.api.add_timer_ui(delay))

    def test_cancel_by_id(self):
        self.s.add_timer(120,"one")
        tid=self.s.timers[0]["id"]
        self.s.add_timer(120,"copy "+tid)
        self.api.cancel_timer(tid)
        self.assertEqual(len(self.s.timers),1)

    def test_tasks_same_time(self):
        order=[]
        d=Dispatcher(lambda t:order.append(t.status))
        gate=threading.Event()
        first=d.submit(lambda t:gate.wait(.5))
        second=d.submit(lambda t:order.append("first job"),scheduled=True)
        third=d.submit(lambda t:order.append("second job"),scheduled=True)
        gate.set()
        self.assertTrue(third.finished.wait(2))
        self.assertEqual(order,["success","first job","success","second job","success"])
        self.assertFalse(first.is_set() or second.is_set())

    def test_context_preview(self):
        e=Engine({},Mock(),Mock())
        with patch("core.commands.winctl.WIN",False):
            rows=e.test("громкость 50 затем сделай ещё на десять")
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[1]["kind"],"builtin")
        e.tools.call.assert_not_called()

    def test_edited_fact_kind(self):
        m=Memory({},self.root)
        m.set_all([{"text":"Предпочитаю чай","pinned":True}])
        self.assertEqual(m.entries()[0]["kind"],"preference")
        m.set_all([{"text":"Моё имя Иван","pinned":True,"kind":"preference"}])
        self.assertEqual(m.entries()[0]["kind"],"fact")
