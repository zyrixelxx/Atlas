"""Ассистент: окно с чатом слева и анимированным аватаром справа. Запуск: python main.py"""
import base64
import os
import re
import subprocess
import sys
import threading
import time
import uuid

import webview

from core import personas as personamod
from core import tts as ttsmod
from core import winctl
from core.agent import Agent
from core.brain import Brain
from core.commands import NO as VOICE_NO
from core.commands import YES as VOICE_YES
from core.chatlog import LOG_DIR, chatlog
from core.config import BASE, Config
from core.llm import CATALOG, LLMError, Ollama, fit_label
from core.log import log
from core.memory import Memory
from core.providers import CLOUD, PROVIDERS
from core.recorder import Recorder
from core.secrets import Secrets
from core.scheduler import Scheduler
from core.whenparse import fmt_days, fmt_duration, fmt_when
from core.sounds import beep
from core.stt import Listener, list_mics
from core.sysinfo import gpu_info, hardware, ram_info
from core.tools import Tools
from core.tasks import Dispatcher, Result, outcome
from core.util import norm, strip_name

from core.storage import ROOT, issues
UI_DIR = ROOT / "ui"
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


from .events import UiBus
from .preferences import Preferences


class Api(Preferences):
    """Все публичные методы доступны из JavaScript как pywebview.api.<имя>()."""

    def __init__(self):
        self._window = None
        self._bus = UiBus(lambda: self._window)
        self._cfg = Config()
        chatlog.configure(self._cfg)
        self._memory = Memory(self._cfg)
        self._llm = Ollama(self._cfg)
        self._secrets = Secrets()
        self._brain = Brain(self._cfg, self._llm, self._secrets)
        self._tools = Tools(self._cfg, self._confirm, self._ui, self._memory, self._secrets)
        self._speaker = ttsmod.Speaker(self._cfg, self._on_tts_level, self._on_tts_start, self._on_tts_idle,
                                       lambda t: self._ui("caption", t), self._notify)
        self._listener = Listener(self._cfg, self._on_voice, self._on_mic_active, self._on_mic_level, self._notify)
        self._agent = Agent(self._cfg, self._brain, self._tools, self._ui, self._speak, self._stop_all, self._memory)
        self._sched = Scheduler(self._on_timer_fire, self._on_job_fire)
        self._tools.scheduler = self._sched
        self._thinking = False
        self._conv_until = 0.0
        self._listener.activated = lambda: time.time()<self._conv_until
        self._listener.on_recognition = lambda active: self._ui("setState","recognizing") if active else self._state()
        self._desktop = None
        self._cancel = threading.Event()
        self._tasks = Dispatcher(self._finish)
        self._latest = {}
        self._submit_lock = threading.Lock()
        self._confirms = {}
        self._voice_confirm = None     # id запроса, на который можно ответить голосом «да/нет»
        self._rec = None
        self._pulls = {}
        self._last_level = 0.0
        self._warm_lock = threading.Lock()
        self._errors = {}
        self._error_lock = threading.Lock()
        self._gpu = []
        self._hw = None

    # ---------------- мост в интерфейс ----------------
    def _ui(self, name, *args):
        if self._window:
            self._bus.send(name, args)

    def _notify(self, msg, kind="info"):
        if kind == "error":
            with self._error_lock:
                now = time.monotonic()
                self._errors = {k:v for k,v in self._errors.items() if now-v < 30}
                if msg in self._errors:
                    return
                self._errors[msg] = now
            log.error(msg)
            beep("error") if self._cfg["sounds"] else None
            self._ui("addMessage", "error", msg, "")
        self._ui("toast", msg, kind)

    def _state(self):
        if self._speaker.speaking:
            s = "speaking"
        elif self._thinking:
            s = "thinking"
        elif self._listener.running:
            s = "listening"
        else:
            s = "idle"
        self._ui("setState", s)

    def _push_level(self, v, force=False):
        now = time.time()
        if force or now - self._last_level > 0.035:
            self._last_level = now
            self._ui("setLevel", round(float(v), 3))

    # ---------------- обратные вызовы ----------------
    def _on_tts_level(self, v):
        self._push_level(v, force=(v == 0))

    def _on_tts_start(self):
        self._listener.mute_until = time.time() + 600
        self._state()

    def _on_tts_idle(self):
        self._listener.mute_until = time.time() + 0.7
        self._ui("caption", "")
        self._state()

    def _on_mic_level(self, v):
        if not self._speaker.speaking:
            ref = max(self._listener.thr * 4, 0.02)       # шкала подстраивается под громкость микрофона
            self._push_level(min(1.2, v / ref))

    def _on_mic_active(self, on):
        self._ui("setMic", bool(on))
        self._state()
        if on:
            hint = ("Удерживайте кнопку микрофона и говорите." if self._cfg["mic_mode"] == "ptt" else
                    ("Микрофон включён. Начинайте фразу с имени «%s»." % self._cfg["assistant_name"]
                     if self._cfg["wake_mode"] == "name" else "Микрофон включён. Говорите."))
            if self._cfg.get("ui_language")=="en":
                hint = ("Hold F2 or the microphone button to talk." if self._cfg["mic_mode"]=="ptt"
                        else "Say the wake word first." if self._cfg["wake_mode"]=="name" else "Microphone on.")
            self._ui("toast", hint, "ok")
            if self._cfg["sounds"]:
                beep("start")

    def _speak(self, text):
        if self._cfg["voice_enabled"] and not (getattr(self._tasks.local,"task",None) and self._tasks.local.task.is_set()):
            for word, spoken in self._cfg["pronunciation"].items():
                if word:
                    text = re.sub(r"(?<!\w)"+re.escape(word)+r"(?!\w)",lambda m:spoken,text,flags=re.I)
            t0=time.perf_counter()
            self._speaker.say(text)
            task=getattr(self._tasks.local,"task",None)
            if task:
                task.timings.setdefault("speech_queue",time.perf_counter()-t0)

    def _stop_all(self):
        self._tasks.stop()
        self._cancel.set()
        for cid in list(self._confirms):
            self.confirm_result(cid, False)
        self._ui("confirmDone", "")
        self._speaker.stop()

    def _confirm(self, command, danger=False, kind="cmd"):
        cid = uuid.uuid4().hex
        task = getattr(self._tasks.local, "task", None)
        if task and task.is_set():
            return False
        ev = threading.Event()
        self._confirms[cid] = [ev, False]
        chatlog.note(f"ЗАПРОС ПОДТВЕРЖДЕНИЯ ({'опасно' if danger else 'обычное'}, {kind}): {str(command)[:300]}")
        self._ui("confirm", cid, command, danger, kind)
        if kind == "action" and self._cfg["voice_enabled"]:
            q = str(command).split("\n")[0].strip().rstrip(":").strip("«»")
            self._voice_confirm = cid
            self._speaker.say(self._tools.t(f"Подтвердите: {q}. Скажите да или нет.", f"Please confirm: {q}. Say yes or no."))
        try:
            deadline = time.monotonic() + 90
            while not ev.wait(.05) and time.monotonic() < deadline:
                if task and task.is_set():
                    break
        finally:
            self._voice_confirm = None
            self._ui("confirmDone", cid)
        ok = self._confirms.pop(cid, [None, False])[1]
        chatlog.note("подтверждение: " + ("РАЗРЕШЕНО" if ok else "отказ / нет ответа"))
        return ok and not (task and task.is_set())

    def _on_voice(self, text, forced=False):
        name = self._cfg["assistant_name"]
        hit, rest = strip_name(text, name)
        intent = norm(rest if hit else text).strip(" .")
        if intent in ("стоп", "stop", "stop talking", "be quiet", "замолчи", "хватит", "помолчи", "отмена", "cancel"):
            if forced or hit or self._thinking or self._speaker.speaking or self._voice_confirm or time.time()<self._conv_until:
                self.stop()
            return
        vc = self._voice_confirm
        if vc and vc in self._confirms:                       # ждём «да/нет» на подтверждение опасной команды
            t = intent
            if VOICE_YES.fullmatch(t) or VOICE_NO.fullmatch(t):
                self._ui("heard", text, True)
                self.confirm_result(vc, bool(VOICE_YES.fullmatch(t)))
                self._ui("confirmDone", vc)
            return
        active = time.time() < self._conv_until
        if self._cfg["wake_mode"] == "name" and not forced and not hit and not active:
            self._ui("heard", "", False)
            return
        if intent in ("выключи микрофон", "отключи микрофон", "mute microphone", "turn off the microphone"):
            self.toggle_mic(False)
            return
        if intent in ("выключи озвучку", "включи озвучку", "mute replies", "unmute replies"):
            enabled = intent in ("включи озвучку", "unmute replies")
            self.set_config({"voice_enabled": enabled})
            self._ui("voiceEnabled",enabled)
            return
        self._ui("heard", text, True)
        if self._cfg["sounds"]:
            self._listener.mute_until = time.time() + 0.45
            beep("ok")
        if hit:
            self._conv_until = time.time()+25
        if hit and not rest:
            title = ", " + self._cfg["user_title"] if self._cfg["user_title"] else ""
            self._submit_text(self._tools.t("Слушаю" + title + ".", "Listening."), say_only=True)
            return
        self._submit_text(rest if hit else text, source="voice")

    # ---------------- обработка сообщений ----------------
    def _submit_text(self, text, source="text", say_only=False, files=None):
        if norm(text).strip(".") in ("стоп", "stop", "замолчи","хватит","отмена","помолчи","молчи"):
            self.stop()
            return
        with self._submit_lock:
            scheduled = source == "расписание"
            if not scheduled:
                self._stop_all()
            self._cancel = self._tasks.submit(
                lambda task: self._work(text, source, say_only, task, files or []),scheduled=scheduled)

    def _finish(self, task):
        self._latest = dict(id=task.id, timings=task.timings, **task.result.dict())
        if task.result.error and task.result.status == "failed":
            self._notify(task.result.message, "error")
        self._ui("taskDone", self._latest)
        try:
            self._memory.task(task.id, task.status, task.timings["total"], task.result.message)
        except Exception as e:
            self._notify(f"История задач не сохранена ({type(e).__name__})","error")

    def _work(self, text, source, say_only, cancel, files=()):
        try:
            if say_only:
                self._agent._say_result(text)
                return
            self._tools.task = cancel
            cancel.timings["queue"] = time.monotonic()-cancel.start
            log.info("request")
            chatlog.begin(text, source, files)
            self._ui("addMessage", "user", text, source, [f["name"] for f in files])
            self._thinking = True
            self._state()
            if source=="voice":
                cancel.timings["recognition"]=self._listener.latency
            if source == "regenerate":
                self._agent.regenerate(text, cancel)
            else:
                self._agent.respond(text, cancel, list(files))
        except LLMError as e:
            cancel.result = Result("failed",str(e),error="LLM")
            log.error("LLM")
            chatlog.error(f"LLM: {e}")
        except Exception as e:
            cancel.result = Result("failed",str(e),error=type(e).__name__)
            log.exception("ошибка обработки запроса")
            chatlog.error(f"{type(e).__name__}: {e}")
            cancel.result.message = self._tools.t("Не удалось выполнить запрос. ", "Request failed. ") + str(e)
        finally:
            self._tools.task = None
            chatlog.end()
            self._thinking = False
            if source=="voice" and not cancel.is_set() and self._listener.running:
                self._conv_until = time.time() + 25
            self._state()

    # ---------------- таймеры, расписание ----------------
    def _on_timer_fire(self, it):
        """Время вышло: сигнал, уведомление и голос."""
        title = ", " + self._cfg["user_title"] if self._cfg["user_title"] else ""
        label = it.get("label") or ""
        if it.get("kind") == "reminder":
            text = self._tools.t(f"Напоминаю{title}: {label}.", f"Reminder: {label}.")
        else:
            dur = fmt_duration(it["dur"], True) if it.get("dur") else ""
            tail = f" «{label}»" if label else (f" на {dur}" if dur else "")
            text = self._tools.t(f"Таймер{tail}: время вышло{title}.", f"Timer {label}: time is up." if label else "Time is up.")
        if it.get("late"):
            text += self._tools.t(" (сработало с опозданием: ассистент был выключен)", " (late: the assistant was off)")
        log.info("сработал %s: %s", it.get("kind"), label)
        if self._cfg["sounds"]:
            beep("alarm")
        self._ui("toast", text, "info")
        self._agent._say_result(text)

    def _on_job_fire(self, job):
        """Время задачи расписания: сказать, запустить свою команду или выполнить фразу, как будто вы её сказали."""
        name = job.get("name") or "задача"
        log.info("расписание: %s", name)
        self._ui("toast", self._tools.t(f"По расписанию: {name}", f"Scheduled: {name}"), "info")
        if job.get("say"):
            self._agent._say_result(job["say"])
        elif job.get("cmd"):
            c = next((x for x in self._agent.rules.store.user if x["id"] == job["cmd"]), None)
            if not c:
                self._ui("toast", self._tools.t(f"Команда для задачи «{name}» не найдена", "Command not found"), "error")
                return
            self._run_command(c,scheduled=True)
        elif job.get("phrase"):
            self._submit_text(job["phrase"], source="расписание")

    def sched_state(self):
        now = time.time()
        timers = []
        for t in self._sched.list_timers():
            import datetime as _dt
            timers.append({"id": t["id"], "kind": t["kind"], "label": t.get("label", ""), "due": t["due"], "dur": t.get("dur", 0),
                           "when": fmt_when(_dt.datetime.fromtimestamp(t["due"]))})
        cmds = [{"id": c["id"], "name": c["name"]} for c in self._agent.rules.store.user]
        names = {c["id"]: c["name"] for c in cmds}
        jobs = []
        for j in self._sched.list_jobs():
            target = (self._tools.t("говорит: ", "says: ") + j["say"]) if j.get("say") else (
                self._tools.t("команда: ", "command: ") + names.get(j.get("cmd"), "?")) if j.get("cmd") else "«" + j.get("phrase", "") + "»"
            when = j["date"] if j.get("date") else fmt_days(j.get("days"))
            jobs.append(dict(j, target=target, when=when))
        return {"timers": timers, "jobs": jobs, "cmds": cmds, "now": now}

    def add_timer_ui(self, seconds, label=""):
        if type(seconds) not in (int,float) or not 1<=seconds<=604800:
            return {"error":"Укажите длительность до 7 дней"}
        self._sched.add_timer(int(seconds), label)
        return self.sched_state()

    def add_reminder_ui(self, iso, text=""):
        import datetime as _dt
        try:
            due = _dt.datetime.fromisoformat(iso)
            if due.tzinfo or _dt.datetime.fromtimestamp(due.timestamp())!=due:
                raise ValueError()
        except (TypeError, OSError, OverflowError, ValueError):
            return {"error":"Укажите существующие дату и местное время"}
        if due.timestamp() <= time.time():
            return {"error": "Это время уже прошло"}
        self._sched.add_at(due.timestamp(), text or ("Reminder" if self._cfg.get("ui_language")=="en" else "Напоминание"), "reminder")
        return self.sched_state()

    def cancel_timer(self, tid):
        self._sched.cancel(tid)
        return self.sched_state()

    def save_job(self, job):
        try:
            self._sched.put_job(job)
        except ValueError as e:
            return {"error": str(e)}
        return self.sched_state()

    def delete_job(self, jid):
        self._sched.delete_job(jid)
        return self.sched_state()

    def toggle_job(self, jid, on):
        self._sched.toggle_job(jid, on)
        return self.sched_state()

    def run_job_now(self, jid):
        j = self._sched.get_job(jid)
        if j:
            threading.Thread(target=self._on_job_fire, args=(j,), daemon=True).start()
        return True

    # ---------------- источники ----------------
    def sources_state(self):
        return {"x_has": self._secrets.has("x_bearer"), "x_mask": self._secrets.mask("x_bearer"),
                "cfg": {k: self._cfg.get(k) for k in ("news_edition", "news_feeds", "tg_channels", "wiki_lang")}}

    def test_source(self, source, query="", channel=""):
        """Кнопка «Проверить» в настройках источников (без нейросети)."""
        return self._tools.sources.tool_search_source(source, query, channel, 5)

    # ---------------- API для интерфейса ----------------
    def _probe_hw(self, force=False):
        import json
        from core.storage import write_json
        path = BASE / "hardware.json"
        if not force:
            try:
                data = json.loads(path.read_text(encoding="utf8"))
                if (0 <= time.time() - path.stat().st_mtime < 86400
                        and isinstance(data["gpu"], list) and isinstance(data["cpu"], str)
                        and all(isinstance(g["total_gb"], (float,int)) for g in data["gpu"])):
                    self._gpu, self._hw = data["gpu"], data
                    return
            except (OSError, ValueError, KeyError, TypeError):
                pass
        self._gpu = gpu_info()
        log.info("запуск, GPU: %s", self._gpu or "не найдена")
        self._hw = hardware(self._gpu)
        try:
            write_json(path, self._hw)
        except OSError:
            log.warning("Hardware cache unavailable")

    def init(self):
        threading.Thread(target=self._probe_hw, daemon=True).start()     # железо опрашиваем в фоне, окно не ждёт
        try:
            c = self._cfg
            chatlog.session_info(f"умная={self._brain.model_name('smart')} ({c['main_provider']}); быстрая={self._brain.model_name('fast') or '—'} "
                                 f"({c['fast_provider']}), две модели={'да' if c['dual_mode'] else 'нет'}; персонаж={c['persona']}; "
                                 f"размышления={'показ' if c['show_thinking'] else 'выкл'}; история={c['history_limit']}; микрофон={c['stt_engine']}/{c['wake_mode']}")
        except Exception:
            pass
        threading.Thread(target=self._bootstrap, daemon=True).start()
        self._sched.start()
        for issue in issues:
            self._notify(issue,"error")
        return {"version": (ROOT / "VERSION").read_text().strip(), "config": dict(self._cfg), "history": self._agent.history[-30:],
                "profiles": {k: v["label"] for k, v in ttsmod.PROFILES.items()}, "ollama": self._llm.alive()}

    def _warm_model(self):
        if not self._cfg.get("eco"):
            with self._warm_lock:
                self._llm.warmup()

    def _warm_voice(self):
        with self._warm_lock:
            self._speaker.warmup()

    def _bootstrap(self):
        if self._cfg["voice_enabled"] and sys.platform == "win32":
            threading.Thread(target=self._ensure_voice_pack,daemon=True).start()
        uses = self._brain.uses_ollama()
        inst = []
        if uses:
            self._llm.ensure_running()
            inst = [m for m in self._llm.installed() if "cloud" not in m["name"].lower()]
            if not self._cfg["model"] and inst and self._cfg["main_provider"] == "ollama":
                self._cfg.update({"model": inst[0]["name"]})
        p = self._cfg["main_provider"]
        if p == "ollama":
            self._ui("ready", any(m["name"]==self._cfg["model"] for m in inst), self._cfg["model"], self._llm.alive())
        else:                                                   # облако: нужен ключ (у «другого» провайдера он необязателен)
            ok = self._secrets.has(p) or bool(PROVIDERS[p].get("optional_key"))
            self._ui("ready", ok, self._brain.model_name("smart"), True)
        if not self._cfg.get("eco") and p == "ollama" and any(m["name"]==self._cfg["model"] for m in inst):
            threading.Thread(target=self._warm_model, daemon=True).start()
        if (ram_info()["free_gb"] >= 1.5 and (self._cfg["stt_engine"] == "whisper" or
                self._cfg["wake_mode"] == "name" or self._cfg["private"])):
            threading.Thread(target=self._listener.preload, daemon=True).start()      # модель речи — в память заранее


    def _ensure_voice_pack(self):
        try:
            if not ttsmod.engine_ready():
                self._ui("toast", "Скачиваю голосовой движок Piper (~20 МБ)…", "info")
                ttsmod.install_engine(lambda d, t: self._ui("voiceProgress", "engine", d, t))
                self._ui("voiceProgress", "engine", 1, 1)
            prof = ttsmod.PROFILES[self._cfg["voice_profile"]]
            order = [prof[self._cfg["language"]], prof["en" if self._cfg["language"] == "ru" else "ru"]]
            for index,vid in enumerate(order):
                # Keep uncertain third-party voices opt-in. Existing local files still work.
                if not ttsmod.voice_installed(vid) and vid not in {
                        "ru_RU-dmitri-medium", "ru_RU-denis-medium",
                        "en_GB-jenny_dioco-medium", "en_GB-northern_english_male-medium"}:
                    continue
                if not ttsmod.voice_installed(vid):
                    self._ui("toast", f"Скачиваю голос: {ttsmod.CATALOG[vid]['label']}…", "info")
                    ttsmod.install_voice(vid, lambda d, t, v=vid: self._ui("voiceProgress", v, d, t))
                    self._ui("voiceProgress", vid, 1, 1)
                if index==0:
                    threading.Thread(target=self._warm_voice, daemon=True).start()
            self._ui("voicesChanged")
            if ttsmod.voice_installed(order[0]):
                self._ui("toast", "Голос готов", "ok")
            else:
                self._ui("toast", "Choose a voice in Settings → Voice." if self._cfg.get("ui_language") == "en"
                         else "Выберите голос в настройках озвучки.", "info")
        except Exception as e:
            log.exception("загрузка голоса")
            self._notify("Не удалось скачать голос: " + str(e)[:140], "error")

    TEXT_EXT = {".txt", ".md", ".py", ".js", ".ts", ".json", ".csv", ".html", ".htm", ".css", ".xml", ".yml", ".yaml", ".ini",
                ".log", ".bat", ".ps1", ".sh", ".c", ".cpp", ".h", ".java", ".cs", ".go", ".rs", ".sql", ".toml", ".cfg", ".tsv"}
    DOC_EXT = {".pdf", ".docx", ".pptx", ".xlsx"}
    IMG_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}

    def _file_info(self, path):
        p = os.path.abspath(path)
        ext = os.path.splitext(p)[1].lower()
        kind = "image" if ext in self.IMG_EXT else "doc" if ext in self.DOC_EXT else "text" if ext in self.TEXT_EXT else "other"
        return {"path": p, "name": os.path.basename(p), "size": os.path.getsize(p), "kind": kind}

    def regenerate(self, text):
        if text.strip():
            self._submit_text(text, "regenerate")

    def send(self, text, files=None):
        text = (text or "").strip()
        good = []
        for f in files or []:
            try:
                good.append(self._file_info(f["path"]))
            except Exception:
                log.warning("вложение недоступно: %s", f)
        if good and not text:
            text = self._tools.t("Посмотри прикреплённые файлы.", "Take a look at the attached files.")
        if text:
            self._submit_text(text, "text", files=good)

    def attach_path(self, path):
        try:
            return self._file_info(path)
        except OSError:
            return None

    def pick_files(self):
        """Окно выбора файлов -> список вложений."""
        try:
            dlg = getattr(getattr(webview, "FileDialog", None), "OPEN", None) or webview.OPEN_DIALOG
            res = self._window.create_file_dialog(dlg, allow_multiple=True)
        except Exception:
            log.exception("диалог выбора файлов")
            return []
        out = []
        for p in res or []:
            try:
                out.append(self._file_info(p))
            except OSError:
                pass
        return out

    def save_upload(self, name, data_b64):
        """Файл, перетащенный в окно (браузер не отдаёт путь): сохраняем во временную папку uploads."""
        try:
            raw = base64.b64decode(data_b64)
            if len(raw) > 30 * 1024 * 1024:
                return {"error": "Файл больше 30 МБ"}
            up = BASE / "uploads"
            up.mkdir(exist_ok=True)
            for old in up.iterdir():                       # чистим всё старше недели
                if time.time() - old.stat().st_mtime > 7 * 86400:
                    old.unlink()
            safe = re.sub(r'[\\/:*?"<>|]', "_", name or "file")[:120]
            path = up / f"{uuid.uuid4().hex[:8]}_{safe}"
            path.write_bytes(raw)
            info = self._file_info(str(path))
            info["name"] = safe
            return info
        except Exception as e:
            return {"error": str(e)}

    def open_link(self, url):
        if re.match(r"^https?://", url or ""):
            import webbrowser
            webbrowser.open_new_tab(url)

    # ---- облачные модели и ключи ----
    def provider_state(self):
        provs = []
        for pid in CLOUD:
            sp = PROVIDERS[pid]
            provs.append({"id": pid, "label": sp["label"], "has_key": self._secrets.has(pid), "mask": self._secrets.mask(pid),
                          "key_url": sp.get("key_url", ""), "models": sp.get("models", []), "smart": sp.get("smart", ""),
                          "fast": sp.get("fast", ""), "optional_key": bool(sp.get("optional_key"))})
        return {"providers": provs, "brave": self._secrets.has("brave"), "brave_mask": self._secrets.mask("brave"),
                "dual": self._brain.dual(), "uses_ollama": self._brain.uses_ollama()}

    def set_api_key(self, name, key):
        if name in CLOUD or name in ("brave", "x_bearer"):
            self._secrets.set(name, key)
        return self.provider_state()

    def test_provider(self, pid, model):
        if pid not in CLOUD:
            return {"ok": False, "msg": "Неизвестный провайдер"}
        ok, msg = self._brain.cloud(pid).test(model or PROVIDERS[pid].get("smart", ""))
        return {"ok": ok, "msg": msg}

    def cloud_models(self, pid):
        if pid not in CLOUD:
            return {"ok": False, "error": "Неизвестный провайдер"}
        try:
            return {"ok": True, "models": self._brain.cloud(pid).list_models()}
        except Exception as e:
            return {"ok": False, "error": str(e)[:200]}

    def stop(self):
        self._conv_until = 0
        chatlog.cancelled()
        self._stop_all()
        self._thinking = False
        self._state()

    def toggle_mic(self, on):
        if on:
            self._listener.start()
        else:
            self._conv_until = 0
            self._listener.stop()
            self._ui("setMic", False)
            self._state()
        return bool(on)

    def ptt(self, down):
        """Кнопка «удерживать и говорить»."""
        if down:
            if self._cfg["mic_mode"] != "ptt":
                return
            if self._speaker.speaking:
                self._speaker.stop()
            if not self._listener.running:
                self._listener.start()
            if not self._listener.running:
                return
            self._listener.ptt_down()
            if self._cfg["sounds"]:
                beep("start")
        else:
            self._listener.ptt_up()

    def mic_test(self):
        return self._listener.test(4)

    def clear_chat(self):
        chatlog.note("диалог очищен пользователем (история модели сброшена)")
        self.stop()
        with self._tasks.serial:
            self._agent.clear()
            self._agent.context = type(self._agent.context)()

    def get_config(self):
        return dict(self._cfg)

    def set_config(self, patch):
        private_change = "private" in patch and patch["private"] != self._cfg["private"]
        if private_change:
            self.stop()
            with self._tasks.serial:
                self._agent.history = [] if patch["private"] else self._memory.history()
                self._agent.context = type(self._agent.context)()
                self._tools._cache.clear()
                self._cfg.update(patch)
        else:
            self._cfg.update(patch)
        if patch.get("voice_enabled") is False:
            self._speaker.stop()
        if "mic_mode" in patch or "wake_mode" in patch:
            self._listener.ptt_up()
            self._conv_until = 0
        if self._desktop and ("hotkey" in patch or "tray" in patch or "ui_language" in patch):
            self._desktop.configure()
        if any(k in patch for k in ("stt_model", "stt_device")):
            self._listener.reload_model()
        if self._cfg["voice_enabled"] and any(k in patch for k in ("voice_profile", "language")) and sys.platform == "win32":
            threading.Thread(target=self._ensure_voice_pack, daemon=True).start()
        return dict(self._cfg)

    # ---------------- быстрые команды ----------------
    def commands_state(self):
        st = self._agent.rules.state()
        st["cfg"] = {k: self._cfg.get(k) for k in ("cmd_enabled", "cmd_confirm_danger", "music_source", "music_url", "agent_desktop")}
        return st

    def save_command(self, cmd):
        saved = self._agent.rules.store.put(cmd)
        return {"saved": saved, "state": self.commands_state()}

    def delete_command(self, cid):
        self._agent.rules.store.delete(cid)
        return self.commands_state()

    def toggle_command(self, cid, on):
        if str(cid).startswith("u-"):
            for c in self._agent.rules.store.user:
                if c["id"] == cid:
                    c["enabled"] = bool(on)
            self._agent.rules.store.save()
        else:
            dis = [x for x in (self._cfg.get("cmd_disabled") or []) if x != cid]
            if not on:
                dis.append(cid)
            self._cfg.update({"cmd_disabled": dis})
        return self.commands_state()

    def toggle_pack(self, pid, on):
        off = [x for x in (self._cfg.get("cmd_packs_off") or []) if x != pid]
        if not on:
            off.append(pid)
        self._cfg.update({"cmd_packs_off": off})
        return self.commands_state()

    def test_phrase(self, text):
        return self._agent.rules.test(text)

    def run_command(self, cmd):
        """Запуск команды из редактора («Проверить»)."""
        self._run_command(cmd)

    def _run_command(self,cmd,scheduled=False):
        c = self._agent.rules.store.clean(cmd)

        def go(task):
            self._tools.task = task
            try:
                res = self._agent.rules.run_command(c, {}, chips_cb=lambda n,v: self._ui("addTool", n,v), cancel=task)
                if task.result.status=="success":
                    task.result = outcome(res or "Отменено.")
                self._ui("toast",task.result.message,"info")
            finally:
                self._tools.task = None
        with self._submit_lock:
            if not scheduled:
                self._stop_all()
            self._cancel = self._tasks.submit(go,scheduled=scheduled)

    def add_examples(self):
        from core.packs import EXAMPLES
        have = {c["name"] for c in self._agent.rules.store.user}
        for e in EXAMPLES:
            if e["name"] not in have:
                self._agent.rules.store.put(dict(e))
        return self.commands_state()

    def detect_window(self):
        """Через 3 секунды вернуть активное окно (чтобы привязать к нему команду)."""
        time.sleep(3)
        w = winctl.foreground()
        if w.get("pid") == winctl.OWN_PID:
            w = winctl.target_window()
        return {"proc": w.get("proc", ""), "title": w.get("title", "")}

    def _own_rect(self):
        w = self._window
        try:
            return (w.x, w.y, w.width, w.height) if w else None
        except Exception:
            return None

    def record_start(self):
        try:
            if self._rec and self._rec.active:
                self._rec.stop()
            self._rec = Recorder(self._own_rect)
            self._rec.start()
            return {"ok": True}
        except Exception as e:
            return {"error": str(e)}

    def record_status(self):
        r = self._rec
        if not r:
            return {"active": False, "result": None}
        return {"active": r.active, "count": len(r.events), "result": None if r.active else r.result}

    def record_stop(self):
        r = self._rec
        return r.stop() if r else []

    # ---------------- персонажи ----------------
    def personas_state(self):
        pid, _ = personamod.current(self._cfg)
        ps = personamod.all_personas(self._cfg)
        order = personamod.ORDER + [k for k in ps if k not in personamod.ORDER]
        return {"current": pid, "list": [dict(ps[k], id=k) for k in order if k in ps],
                "defaults": {k: v["prompt"] for k, v in personamod.PRESETS.items()}}

    def select_persona(self, pid):
        ps = personamod.all_personas(self._cfg)
        if pid not in ps:
            return self.personas_state()
        p = ps[pid]
        patch = {"persona": pid, "assistant_name": p["name"]}
        if p.get("title"):
            patch["user_title"] = p["title"]
        if p.get("voice"):
            patch["voice_profile"] = p["voice"]
        self._cfg.update(patch)
        if "voice_profile" in patch and sys.platform == "win32":
            threading.Thread(target=self._ensure_voice_pack, daemon=True).start()
        self.stop()
        with self._tasks.serial:
            self._agent.clear()                                  # история с прежним характером только сбивает
        self._ui("cleared")
        return self.personas_state()

    def save_persona(self, p):
        pid = p.get("id") or personamod.new_id(self._cfg, p.get("name", "custom"))
        users = dict(self._cfg.get("personas") or {})
        users[pid] = {"name": (p.get("name") or "Ассистент").strip()[:30], "title": (p.get("title") or "").strip()[:20],
                      "prompt": (p.get("prompt") or "").strip()[:4000], "voice": p.get("voice") or ""}
        self._cfg["personas"] = users
        self._cfg.save()
        cur, _ = personamod.current(self._cfg)
        if cur == pid:
            self._cfg.update({"assistant_name": users[pid]["name"]})
            if users[pid]["title"]:
                self._cfg.update({"user_title": users[pid]["title"]})
        return self.personas_state()

    def reset_persona(self, pid):
        users = dict(self._cfg.get("personas") or {})
        users.pop(pid, None)
        self._cfg["personas"] = users
        self._cfg.save()
        return self.personas_state()

    def delete_persona(self, pid):
        if pid in personamod.PRESETS:
            return self.reset_persona(pid)
        users = dict(self._cfg.get("personas") or {})
        users.pop(pid, None)
        self._cfg["personas"] = users
        self._cfg.save()
        if self._cfg.get("persona") == pid:
            return self.select_persona(personamod.DEFAULT_ID)
        return self.personas_state()

    def mics(self):
        return list_mics()

    def get_memory(self):
        return list(self._memory.facts)

    def set_memory(self, items):
        self._memory.set_all(items or [])

    def weather(self):
        try:
            geo, w = self._tools.weather_data(self._cfg["city"])
            c = w["current"]
            return {"city": geo.get("name", self._cfg["city"]), "temp": round(c["temperature_2m"]), "code": c["weather_code"]}
        except Exception as e:
            return {"error": str(e)}

    def open_apps_file(self):
        try:
            os.startfile(str(BASE / "apps.json"))
        except Exception:
            pass

    def mark_reply(self, mid, kind):
        """Кнопка под ответом: bred / lie / wrong -> запись в журнал и в problems-*.txt."""
        return chatlog.mark(mid, kind)

    def open_chatlog(self, kind="dialog"):
        try:
            p = chatlog.path("problems" if kind == "problems" else "dialog")
            if not p.exists():
                LOG_DIR.mkdir(exist_ok=True)
                p.write_text("Пока пусто.\n" if kind == "problems" else "Пока пусто — напишите ассистенту что-нибудь.\n", encoding="utf-8")
            os.startfile(str(p))
        except Exception:
            log.exception("открытие журнала диалога")

    def open_logdir(self):
        try:
            LOG_DIR.mkdir(exist_ok=True)
            os.startfile(str(LOG_DIR))
        except Exception:
            pass

    def open_log(self):
        try:
            os.startfile(str(BASE / "assistant.log"))
        except Exception:
            pass

    def copy_text(self, text):
        """Запасной способ копирования в буфер обмена."""
        try:
            subprocess.run(["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value $env:CLIP_TEXT"],
                           env=dict(os.environ, CLIP_TEXT=text), creationflags=NO_WINDOW, timeout=10)
            return True
        except Exception:
            return False

    # ---- модели ----
    def models_state(self):
        gpu = self._gpu
        hw = dict(self._hw) if self._hw is not None else hardware(gpu)
        hw["ram"] = ram_info() or hw.get("ram")
        c = self._cfg
        detected = gpu[0]["total_gb"] if gpu else 0
        vram = c["vram_override_gb"] if (c["vram_manual"] and c["vram_override_gb"] > 0) else detected
        ram_total = hw["ram"]["total_gb"] or 0
        ram_use = max(0, min(float(c["ram_use_gb"]), max(0, ram_total - 1.5))) if ram_total else float(c["ram_use_gb"])
        mode = "gpu" if c["vram_only"] else c["mem_mode"]          # gpu | gpu_ram | ram
        if mode in ("gpu", "gpu_ram") and not vram:
            mode = "ram"                                           # видеопамяти нет: считаем на процессоре
        budget = {"gpu": vram, "gpu_ram": vram + ram_use, "ram": ram_use}[mode]
        cpu_mode = mode == "ram"
        inst = self._llm.installed(wait=False)
        have = {(m["name"] if ":" in m["name"] else m["name"] + ":latest") for m in inst}
        cat = []
        for m in CATALOG:
            key = m["id"] if ":" in m["id"] else m["id"] + ":latest"
            cat.append({**m, "installed": key in have, "fit": fit_label(m["size"], budget, c["num_ctx"]),
                        "pulling": m["id"] in self._pulls})
        best = [m for m in cat if m["fit"] == "ok" and m["tools"] and m["ru"] >= 2 and not m.get("think")]
        if not best:      # совсем слабое железо: берём любую умещающуюся модель с функциями
            best = [m for m in cat if m["fit"] in ("ok", "tight") and m["tools"] and not m.get("think")]
        rec = None
        if best:
            if mode == "ram":          # на процессоре большие модели медленные: берём умную из небольших (до ~3 ГБ)
                pool = [m for m in best if m["size"] <= 3.0] or best
            elif mode == "gpu_ram":    # быстрее всего, когда модель целиком в видеопамяти
                pool = [m for m in best if fit_label(m["size"], vram, c["num_ctx"]) == "ok"] or best
            else:
                pool = best
            rec = max(pool, key=lambda m: (m["ru"], m["size"]))
            rec["recommended"] = True
        known = {m["id"] if ":" in m["id"] else m["id"] + ":latest" for m in CATALOG}
        extra = [m for m in inst if m["name"] not in known]
        return {"alive": self._llm.alive(), "profile_store": self._llm.using_profile_store, "gpu": gpu, "vram": vram, "detected_vram": detected, "hw": hw,
                "mode": mode, "cpu_mode": cpu_mode, "budget_gb": round(budget, 1), "ram_max": max(2, int(ram_total - 2)) if ram_total else 16,
                "recommended": rec["id"] if rec else "",
                "installed": inst, "extra": extra, "catalog": cat, "selected": c["model"]}

    def rescan_hardware(self):
        """Заново определить железо (после смены видеокарты или драйвера)."""
        self._probe_hw(force=True)
        return self.models_state()

    def auto_pick_model(self):
        """Выбрать подходящую модель под железо и начать скачивание, если её нет."""
        st = self.models_state()
        mid = st.get("recommended")
        if not mid:
            return {"ok": False, "error": "Не нашёл подходящую модель: проверьте объём видеопамяти в настройках."}
        if not st["detected_vram"] and not self._cfg["vram_manual"] and self._cfg["vram_only"]:
            self._cfg.update({"vram_only": False, "mem_mode": "ram"})      # видеокарты нет: считаем на процессоре
        item = next((m for m in st["catalog"] if m["id"] == mid), None)
        if item and item["installed"]:
            self.select_model(mid)
        else:
            self.pull_model(mid, True)
        return {"ok": True, "model": mid, "installed": bool(item and item["installed"])}

    def start_ollama(self):
        return self._llm.ensure_running()

    def pull_model(self, name, select=False):
        name = name.strip()
        if not name or name in self._pulls:
            return
        cancel = threading.Event()
        self._pulls[name] = cancel

        def run():
            try:
                if not self._llm.ensure_running():
                    raise LLMError("Ollama не запущена. Установите с ollama.com")
                self._llm.check_space(name)
                self._llm.pull(name, lambda s, d, t: self._ui("pullProgress", name, s, d, t), cancel)
                if select or not self._cfg["model"]:
                    self._cfg.update({"model": name})
                    threading.Thread(target=self._warm_model, daemon=True).start()
                self._ui("toast", f"Модель {name} скачана", "ok")
            except Exception as e:
                self._notify(f"{name}: {e}", "error")
            finally:
                self._pulls.pop(name, None)
                self._ui("modelsChanged")
        threading.Thread(target=run, daemon=True).start()

    def cancel_pull(self, name):
        if name in self._pulls:
            self._pulls[name].set()

    def delete_model(self, name):
        try:
            self._llm.delete(name)
            if self._cfg["model"] == name:
                self._cfg.update({"model": ""})
        except Exception as e:
            self._ui("toast", str(e), "error")
        self._ui("modelsChanged")

    def select_model(self, name):
        self._cfg.update({"model": name})
        self._ui("modelsChanged")
        threading.Thread(target=self._warm_model, daemon=True).start()

    # ---- голоса ----
    def voices_state(self):
        return {
            "engine": ttsmod.engine_ready(),
            "windows": sys.platform == "win32",
            "catalog": [{"id": k, "label": v["label"], "lang": v["lang"], "installed": ttsmod.voice_installed(k),
                         "community": bool(v.get("community"))} for k, v in ttsmod.CATALOG.items()],
            "custom": [v for v in ttsmod.installed_voices() if v not in ttsmod.CATALOG],
            "profiles": {k: {"label": v["label"], "ru": v["ru"], "en": v["en"]} for k, v in ttsmod.PROFILES.items()},
        }

    def install_voice(self, vid):
        def run():
            try:
                if not ttsmod.engine_ready():
                    ttsmod.install_engine(lambda d, t: self._ui("voiceProgress", "engine", d, t))
                ttsmod.install_voice(vid, lambda d, t: self._ui("voiceProgress", vid, d, t))
                self._ui("toast", "Голос установлен", "ok")
            except Exception as e:
                self._notify("Не удалось скачать голос: " + str(e)[:140], "error")
            self._ui("voicesChanged")
        threading.Thread(target=run, daemon=True).start()

    def install_engine(self):
        def run():
            try:
                ttsmod.install_engine(lambda d, t: self._ui("voiceProgress", "engine", d, t))
                self._ui("toast", "Движок Piper установлен", "ok")
            except Exception as e:
                self._notify(str(e)[:160], "error")
            self._ui("voicesChanged")
        threading.Thread(target=run, daemon=True).start()

    def install_custom_voice(self, url):
        def run():
            try:
                name = ttsmod.install_custom_voice(url, lambda d, t: self._ui("voiceProgress", "custom", d, t))
                self._ui("toast", f"Голос «{name}» добавлен — выберите его в списке", "ok")
            except Exception as e:
                self._notify("Не удалось скачать: " + str(e)[:140], "error")
            self._ui("voicesChanged")
        threading.Thread(target=run, daemon=True).start()

    def test_voice(self):
        self._speaker.stop()
        ru = self._cfg["language"] == "ru"
        self._speaker.say("Системы в норме. К вашим услугам." if ru else "All systems online. At your service.")

    def confirm_result(self, cid, allowed):
        item = self._confirms.get(cid)
        if item:
            item[1] = bool(allowed)
            item[0].set()

    def _shutdown(self):
        try:
            self._stop_all()
            self._sched.stop()
            self._listener.stop()
            self._speaker.stop()
            self._speaker.close()
            self._llm.unload()
        except Exception:
            log.warning("SHUTDOWN_FAILED")
        finally:
            self._llm.close()
