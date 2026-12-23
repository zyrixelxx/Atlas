"""One active operation, newest pending request wins."""
import threading
import queue
from collections import deque
import logging
import time
import uuid
from dataclasses import dataclass, asdict


@dataclass
class Result:
    status: str
    message: str
    data: object = None
    error: str | None = None

    def dict(self):
        return asdict(self)


def outcome(message, completed=0):
    text = str(message or "").strip()
    if text.startswith(("Отменено", "Действие отменено", "Отклонено", "Отказ", "Команда отклонена", "Denied", "Command denied", "Cancelled")):
        return Result("cancelled", text)
    if not text or text.startswith(("Этот файл хранит ключи", "Яркость программно не меняется", "Доступно только", "Яркость меняется только", "Windows only", "Команда выполняется дольше", "Command timed out", "Системные папки", "Корень диска", "Не " , "Нет ", "Ошибка", "Нельзя ", "Проверьте выражение", "На ноль ", "Неизвест", "Такую валюту", "Запрос отклон", "Неверн", "Неизвестн", "Файла нет",
                                    "Фрагмент old не найден", "Укажите", "Запись памяти отключена",
                                    "Could not", "Cannot ", "Check the expression", "Incompatible units", "Enter a valid date", "Timer: 1 second", "That time has already passed", "I did not get when", "Failed", "Bad arguments", "Unknown", "No such", "Not found")):
        return Result("partial" if completed else "failed", text or "Нет подтверждения выполнения.", error=text or "empty")
    return Result("success", text)


class Task(threading.Event):
    def __init__(self):
        super().__init__()
        self.id = uuid.uuid4().hex
        self.finished = threading.Event()
        self.status = "queued"
        self.result = Result("success", "")
        self.timings = {}
        self.start = time.monotonic()
        self.steps = 0


class Dispatcher:
    def __init__(self, finish):
        self.lock = threading.RLock()
        self.serial = threading.Lock()
        self.current = None
        self.finish = finish
        self.local = threading.local()
        self.pending = deque()
        self.active = None
        self.running = False

    def stop(self):
        with self.lock:
            if self.active:
                self.active.set()
            for task,_ in self.pending:
                task.set()

    def submit(self, fn, *, scheduled=False):
        with self.lock:
            if not scheduled:
                self.stop()
            task = Task()
            self.current = task
            self.pending.append((task,fn))
            if not self.running:
                self.running = True
                threading.Thread(target=self._drain,daemon=True).start()
            return task

    def _drain(self):
        while True:
            with self.lock:
                if not self.pending:
                    self.running = False
                    self.active = None
                    return
                self.active,fn = self.pending.popleft()
            try:
                self.run(self.active,fn)
            except Exception:
                logging.getLogger("assistant").exception("task finalization")

    def run(self, task, fn):
        with self.serial:
            self.local.task = task
            try:
                if not task.is_set():
                    task.status = "running"
                    fn(task)
            except Exception as exc:
                task.result = Result("failed", str(exc), error=type(exc).__name__)
            finally:
                if task.is_set():
                    task.result = Result("cancelled", "Отменено.")
                task.status = task.result.status
                task.timings["total"] = time.monotonic() - task.start
                try:
                    self.finish(task)
                finally:
                    task.finished.set()


def cancellable_stream(factory, cancel):
    """A blocked HTTP read may outlive the task. Only this consumer can dispatch actions."""
    events = queue.Queue(maxsize=32)
    closed = threading.Event()

    def send(item):
        while not closed.is_set() and not cancel.is_set():
            try:
                events.put(item,timeout=.05)
                return
            except queue.Full:
                continue

    def read():
        try:
            for item in factory():
                if closed.is_set() or cancel.is_set():
                    return
                send(item)
        except Exception as exc:
            send(exc)
        finally:
            send(None)

    if cancel.is_set():
        return
    threading.Thread(target=read,daemon=True).start()
    try:
        while not cancel.is_set():
            try:
                entry=events.get(timeout=.05)
            except queue.Empty:
                continue
            if entry is None:
                break
            if isinstance(entry,Exception):
                raise entry
            yield entry
    finally:
        closed.set()
