"""Планировщик: таймеры, напоминания и задачи по расписанию. Хранится в schedule.json, переживает перезапуск.

Таймер/напоминание: {id, kind: timer|reminder, label, due (unix-время), dur (секунд, для таймера)}.
Задача: {id, name, time "HH:MM", days [0=пн…6=вс] или date "YYYY-MM-DD" (разовая), cmd (id своей команды) | phrase | say, enabled, last}.
Если ассистент был закрыт, пропущенные задачи не выполняются (чтобы утром не сработало вчерашнее), а таймеры и напоминания —
срабатывают сразу после запуска (если просрочены не больше 12 часов)."""
import datetime as dt
import re
import threading
import time
import uuid

from .storage import BASE, read_json, write_json
from .log import log

PATH = BASE / "schedule.json"
LATE_LIMIT = 12 * 3600          # просроченный таймер старше этого времени молча удаляется
GRACE = 120                     # задача сработает, даже если компьютер «проснулся» через ≤2 минут после назначенного времени
TIME_RX = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def _id():
    return uuid.uuid4().hex[:8]


class Scheduler:
    def __init__(self, on_timer, on_job, path=None):
        self.path = path or PATH
        self.on_timer, self.on_job = on_timer, on_job
        self.lock = threading.RLock()
        self.timers, self.jobs = [], []
        self._stop = threading.Event()
        self._thread = None
        self.load()

    # ---------------------------------------------------------------- файл
    def load(self):
        def valid(d):
            return (isinstance(d.get("timers",[]),list) and isinstance(d.get("jobs",[]),list)
                    and all(isinstance(t,dict) and isinstance(t.get("due"),(int,float)) for t in d.get("timers",[]))
                    and all(isinstance(j,dict) and "id" in j for j in d.get("jobs",[])))
        d = read_json(self.path, {},valid)
        self.timers, self.jobs = list(d.get("timers", [])), list(d.get("jobs", []))
        now = time.time()
        self.timers = [t for t in self.timers if t.get("due", 0) > now - LATE_LIMIT]

    def save(self):
        try:
            write_json(self.path, {"timers": self.timers, "jobs": self.jobs})
        except OSError:
            self.load()
            raise

    def add_timer(self, seconds, label="", kind="timer"):
        return self.add_at(time.time() + int(seconds), label, kind, dur=int(seconds))

    def add_at(self, due, label="", kind="reminder", dur=0):
        it = {"id": _id(), "kind": kind, "label": (label or "").strip(), "due": float(due), "dur": int(dur)}
        with self.lock:
            self.timers.append(it)
            self.save()
        return dict(it)

    def list_timers(self):
        with self.lock:
            return sorted((dict(t) for t in self.timers), key=lambda t: t["due"])

    def cancel(self, which=""):
        """which: «all», id, часть названия/длительности («плит», «5 минут»); пусто — ближайший. -> список отменённых."""
        w = (which or "").strip().lower()
        with self.lock:
            items = sorted(self.timers, key=lambda t: t["due"])
            if not items:
                return []
            if w in ("all", "все", "всё"):
                gone = list(items)
            elif any(t["id"]==w for t in items):
                gone = [t for t in items if t["id"]==w]
            elif w:
                gone = [t for t in items if t["id"] == w or w in (t.get("label") or "").lower() or (t.get("dur") and w == str(t["dur"] // 60))]
            else:
                gone = [items[0]]
            ids = {t["id"] for t in gone}
            self.timers = [t for t in self.timers if t["id"] not in ids]
            if gone:
                self.save()
        return [dict(t) for t in gone]

    # ---------------------------------------------------------------- задачи по расписанию
    @staticmethod
    def clean_job(j):
        m = TIME_RX.match(str(j.get("time", "")).strip())
        if not m:
            raise ValueError("Время должно быть в формате ЧЧ:ММ")
        days = sorted({int(x) for x in (j.get("days") or []) if str(x).isdigit() and 0 <= int(x) <= 6})
        date = str(j.get("date") or "").strip()
        if date:
            try:
                date=dt.date.fromisoformat(date).isoformat()
            except ValueError:
                raise ValueError("Проверьте дату задачи") from None
        if not days and not date:
            raise ValueError("Выберите хотя бы один день недели")
        if not (j.get("cmd") or str(j.get("phrase", "")).strip() or str(j.get("say", "")).strip()):
            raise ValueError("Выберите команду или напишите фразу")
        return {"id": j.get("id") or _id(), "name": (str(j.get("name") or "Задача")).strip()[:60],
                "time": f"{int(m.group(1)):02d}:{m.group(2)}", "days": [] if date else days, "date": date,
                "cmd": j.get("cmd") or "", "phrase": str(j.get("phrase") or "").strip(), "say": str(j.get("say") or "").strip(),
                "enabled": j.get("enabled", True) is not False, "last": j.get("last", "")}

    def put_job(self, j):
        j = self.clean_job(j)
        with self.lock:
            for i, x in enumerate(self.jobs):
                if x["id"] == j["id"]:
                    j["last"] = x.get("last","")
                    self.jobs[i] = j
                    break
            else:
                self.jobs.append(j)
            self.save()
        return dict(j)

    def delete_job(self, jid):
        with self.lock:
            self.jobs = [j for j in self.jobs if j["id"] != jid]
            self.save()

    def toggle_job(self, jid, on):
        with self.lock:
            for j in self.jobs:
                if j["id"] == jid:
                    j["enabled"] = bool(on)
            self.save()

    def get_job(self, jid):
        with self.lock:
            return next((dict(j) for j in self.jobs if j["id"] == jid), None)

    def list_jobs(self):
        with self.lock:
            return sorted((dict(j) for j in self.jobs), key=lambda j: j["time"])

    # ---------------------------------------------------------------- цикл
    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="scheduler", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _loop(self):
        while not self._stop.wait(0.5):
            try:
                self.tick()
            except Exception:
                log.exception("планировщик")

    def due_jobs(self, now):
        """Задачи, которые пора выполнить сейчас (и помечает их выполненными)."""
        out = []
        for j in self.jobs:
            if not j.get("enabled", True):
                continue
            try:
                h, m = map(int, j["time"].split(":"))
            except Exception:
                continue
            if j.get("date"):
                try:
                    day = dt.date.fromisoformat(j["date"])
                except ValueError:
                    continue
            else:
                if now.weekday() not in j.get("days", []):
                    continue
                day = now.date()
            sched = dt.datetime.combine(day, dt.time(h, m))
            key = sched.strftime("%Y-%m-%d %H:%M")
            if 0 <= (now - sched).total_seconds() <= GRACE and j.get("last") != key:
                j["last"] = key
                out.append(dict(j))
        return out

    def tick(self, now=None):
        now = now or dt.datetime.now()
        ts = now.timestamp()
        fire_t, fire_j = [], []
        with self.lock:
            due = [t for t in self.timers if t["due"] <= ts]
            if due:
                self.timers = [t for t in self.timers if t["due"] > ts]
                for t in due:
                    t = dict(t)
                    t["late"] = ts - t["due"] > 20
                    fire_t.append(t)
            fire_j = self.due_jobs(now)
            for j in fire_j:                                    # разовые задачи удаляем после запуска
                if j.get("date"):
                    self.jobs = [x for x in self.jobs if x["id"] != j["id"]]
            if due or fire_j:
                self.save()
        for t in fire_t:
            try:
                self.on_timer(t)
            except Exception:
                log.exception("сигнал таймера")
        # The application dispatcher owns execution. Enqueue jobs in schedule order.
        for j in fire_j:
            self._run_job(j)

    def _run_job(self, j):
        try:
            self.on_job(j)
        except Exception:
            log.exception("задача расписания «%s»", j.get("name"))
