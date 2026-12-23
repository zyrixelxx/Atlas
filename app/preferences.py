import logging
import threading
import psutil
from core import tts
from core.storage import BASE, issues
from core.chatlog import LOG_DIR
from core.log import log
from .transfer import Transfer


def process_memory():
    current = psutil.Process()
    totals = dict(assistant=current.memory_info().rss, webview=0, ollama=0)
    children = {p.pid for p in current.children(recursive=True)}
    for p in psutil.process_iter(["name"]):
        name = (p.info["name"] or "").lower()
        if name.startswith("ollama"):
            group = "ollama"
        elif p.pid in children and name.startswith("msedgewebview2"):
            group = "webview"
        elif p.pid in children and name in ("piper.exe","python.exe","pythonw.exe"):
            group = "assistant"
        else:
            continue
        try:
            totals[group] += p.memory_info().rss
        except psutil.Error:
            continue
    return {key:round(value/2**20) for key,value in totals.items()}


class Preferences(Transfer):
    def open_data(self):
        import os
        os.startfile(BASE)

    def release_memory(self):
        import gc
        if not self._tasks.serial.acquire(blocking=False):
            return "busy"
        if not self._warm_lock.acquire(blocking=False):
            self._tasks.serial.release()
            return "busy"
        try:
            if (self._speaker.speaking or self._speaker._pending or self._listener.running
                    or self._listener._load_lock.locked()):
                return "busy"
            self._listener.reload_model()
            self._speaker.close()
            gc.collect()
            models = {self._cfg["model"]} if self._cfg["main_provider"] == "ollama" else set()
            if self._cfg["dual_mode"] and self._cfg["fast_provider"] == "ollama":
                models.add(self._cfg["fast_model"])
            results = [self._llm.unload(m) for m in models if m and "cloud" not in m.lower()]
            return "ok" if all(results) else "partial"
        finally:
            self._warm_lock.release()
            self._tasks.serial.release()

    def archive(self, query=""):
        return dict(history=self._memory.history(query,100,archive=True), facts=self._memory.entries(),
                    tasks=self._memory.tasks())

    def clear_data(self, group):
        self.stop()
        with self._tasks.serial:
            if group == "history":
                self._agent.clear(erase=True)
                self._agent.context = type(self._agent.context)()
                self._latest = {}
            elif group == "memory":
                self._memory.clear()
            elif group == "logs":
                for pattern in ("dialog-*.txt","dialog-*.jsonl","problems-*.txt"):
                    for path in LOG_DIR.glob(pattern):
                        path.unlink()
                for handler in log.handlers:
                    if isinstance(handler, logging.FileHandler):
                        handler.acquire()
                        try:
                            handler.flush()
                            handler.stream.seek(0)
                            handler.stream.truncate()
                        finally:
                            handler.release()
                for name in ("assistant.log.1","commands.log"):
                    (BASE/name).unlink(missing_ok=True)
            else:
                raise ValueError(group)

    def diagnostics(self):
        l = self._listener
        model = self._cfg["stt_model"]
        size = {"tiny":75,"base":145,"small":485,"medium":1530,"large-v3-turbo":1620}
        return {"processes":process_memory(), "path":str(BASE),"ollama":self._llm.alive(),"models":[m["name"] for m in self._llm.installed(wait=False)],
                "piper":tts.engine_ready(),"microphone":l.running,"engine":getattr(l,"_engine",self._cfg["stt_engine"]),
                "noise":round(float(l.noise),4),"level":round(float(l.last_rms),4),"threshold":round(float(l.thr),4),"latency":l.latency,
                "whisper":model,"size":size.get(model,"?"),"cached":l.model_cached(),
                "loading":l._load_lock.locked(),"loaded":l._model is not None,
                "ram":round(psutil.virtual_memory().available/2**30,1),
                "rss":round(psutil.Process().memory_info().rss/2**20),
                "timings":self._latest.get("timings",{}),"issues":list(issues[-5:]),
                "tray":bool(self._desktop and self._desktop.icon)}

    def install_whisper(self):
        def load():
            try:
                self._listener.load_model()
                self._notify("Whisper готов к работе.")
            except Exception as exc:
                self._notify(f"Whisper недоступен. {exc}","error")
        if not self._listener._load_lock.locked():
            threading.Thread(target=load,daemon=True).start()

    def compact(self, on):
        # WebView2 is hosted by WinForms. Mutating TopMost off the GUI thread can deadlock.
        from System import Action
        from System.Drawing import Size
        from System.Windows.Forms import FormWindowState
        form = self._window.native

        def resize():
            self._compact = bool(on)
            if on:
                self._normal_state = form.WindowState
                form.WindowState = FormWindowState.Normal
                self._normal_bounds = form.Bounds
                scale = form.DeviceDpi/96
                form.Size = Size(round(440*scale), round(490*scale))
            elif hasattr(self,"_normal_bounds"):
                form.Bounds = self._normal_bounds
                form.WindowState = self._normal_state
            form.TopMost = bool(on)

        form.BeginInvoke(Action(resize))

    def to_tray(self):
        if self._desktop and self._desktop.icon and self._desktop.icon.visible:
            self._ui("windowHidden", True)
            self._window.hide()
        else:
            self._notify("Значок в трее недоступен","error")

    def benchmark_model(self):
        """Compare warmed local context sizes with the same fixed probe."""
        import time
        from core.llm import Ollama
        model = self._cfg["model"]
        if self._cfg["main_provider"]!="ollama" or not model or "cloud" in model.lower():
            return dict(ok=False,message="Выберите установленную локальную модель Ollama.")
        if not any(m["name"]==model for m in self._llm.installed()):
            return dict(ok=False,message="Модель недоступна. Проверьте Ollama и список моделей.")
        if self._thinking or (self._tasks.current and not self._tasks.current.finished.is_set()):
            return dict(ok=False,message="Дождитесь завершения текущего ответа.")
        sizes = sorted({int(self._cfg["num_ctx"]),2048,4096},reverse=True)
        def probe(task):
            timings = {}
            for size in sizes:
                if task.is_set():
                    return
                client=Ollama(dict(self._cfg,num_ctx=size))
                client.warmup()
                start=time.monotonic()
                stream=client.chat_stream(model,[dict(role="user",content="Reply only OK.")],cancel=task,max_tokens=8)
                try:
                    for kind,value in stream:
                        if kind=="token" and value:
                            timings[size]=time.monotonic()-start
                            break
                finally:
                    stream.close()
            if task.is_set():
                return
            if not timings:
                raise RuntimeError("Нет ответа от модели.")
            best=min(timings.values())
            selected=max(k for k,v in timings.items() if v<=best*1.15)
            self._cfg.update({"num_ctx":selected})
            task.result.message=f"Контекст {selected}. Первый токен за {timings[selected]:.2f} с."
            task.timings.update({f"context_{k}":v for k,v in timings.items()})
        task=self._tasks.submit(probe)
        self._cancel=task
        task.finished.wait()
        return dict(ok=not task.is_set() and not task.result.error,
                    message="Замер отменён" if task.is_set() else task.result.message)
