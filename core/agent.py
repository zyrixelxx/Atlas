"""Логика диалога: быстрый роутер -> (быстрая модель | умная модель) с вызовом функций, файлами и интернетом."""
import json
import os
import re
import time

from .chatlog import chatlog
from .files import FILE_TOOL_NAMES, extract_text
from .llm import LLMError, thinks
from .log import log
from .tasks import outcome, cancellable_stream
from .routing.context import Context
from .router import route
from . import personas
from .commands import Engine
from .tools import DESKTOP_SCHEMAS, SCHEMAS, SYSTEM_SCHEMAS
from .sources import SOURCE_TOOL_NAMES
from .web import WEB_TOOL_NAMES

WEB_NAMES = WEB_TOOL_NAMES | SOURCE_TOOL_NAMES


from .generation import Generation, CLAIM, tidy_reply, ACTION_HINT, BUILD, CANT, CODE_LIKE, CODE_OPS, DEFINE, DEVICE, ERR_PREFIX, EXPLAIN, EXTRA_HINT, EXTRA_NAMES, FACT_NEED, FILE_HINT, FORCE_SMART, HARD, LIGHT, MATH, MULTI, PERSONAL, PLAY_VERB, QUESTION, WEB_HINT, _ids
from .prompt import Prompt
from . import greet
from .util import norm


class Agent(Prompt, Generation):
    def __init__(self, cfg, brain, tools, ui, speak, on_stop, memory):
        self.cfg, self.brain, self.tools, self.ui = cfg, brain, tools, ui
        self.llm = brain.ollama
        self.speak_raw, self.on_stop, self.memory = speak, on_stop, memory
        self.tools_ok = {}
        self.rules = Engine(cfg, tools, ui)       # быстрые команды: паки + свои + составные фразы
        self.leaks = {}                # модель -> сколько раз начинала с рассуждений вслух
        self.native_think = set()      # модели, у которых Ollama сама отделяет рассуждения (поле thinking)
        self.spoken = 0
        self.history = [] if memory.private else memory.history()
        self.active_cancel = None
        self.context = Context()
        self.tools.on_change = self._record_change

    def _record_change(self, action):
        self.context.undo = None
        self.context.file_action = action

    # ---- живое приветствие ----
    def _quip(self, text, kind, has_news):
        """Одна-две остроумные фразы от модели; при любой неудаче — запасная реплика."""
        if self.cfg.get("language") == "en":
            return "I'm here." if kind == "ping" else ("Welcome back. Here are the headlines." if has_news else "Hello. How can I help?")
        per_id, per = personas.current(self.cfg)
        title = per.get("title") or ""
        try:
            ep = self.brain.endpoint("fast") if self.brain.dual() else self.brain.endpoint("smart")
            if not ep.big and self.cfg.get("greet_model", "auto") != "always":
                # 4B-модель на «остроумии» выдаёт «как в старом телевизоре, который не включался» — надёжнее заготовки
                return greet.fallback(kind, title)
            msgs = [{"role": "system", "content": self.system_prompt()},
                    {"role": "user", "content": greet.prompt(text, kind, self.cfg, has_news)}]
            out = ""
            for k, val in cancellable_stream(lambda: ep.client.chat_stream(ep.model, msgs, None, self.active_cancel, max_tokens=90),self.active_cancel):
                if k == "token":
                    out += val
            line = greet.clean(out)
            if line:
                return line
            chatlog.flag("GREET_FALLBACK", "модель выдала непригодную реплику приветствия — использована запасная", "info")
        except Exception as e:
            log.info("приветствие: модель недоступна (%s)", e)
        return greet.fallback(kind, title)

    def _greet(self, text):
        """«Привет / я вернулся / просыпайся» → остроумная реплика + новости (если включено). True — обработано."""
        if not self.cfg.get("greet", True):
            return False
        kind = greet.match(text)
        if not kind:
            return False
        import time as _t
        recent = (_t.time() - getattr(self, "_last_greet", 0)) < 600
        rows, shown = [], False
        if kind == "arrive" and self.cfg.get("greet_news", True) and not recent:
            try:
                src = self.tools.sources
                rows = src.news("", "", 3)
                self.tools.call("open_url", {"url": src.news_url()})
                self.ui("addTool", "open_url", {"url": "news"}, "")
                shown = True
            except Exception as e:
                log.info("приветствие: новости недоступны (%s)", e)
        self._last_greet = _t.time()
        chatlog.route("мгновенно", f"приветствие ({kind})" + (" + новости" if shown else ""))
        line = self._quip(text, kind, shown)
        if rows:
            head = re.sub(r"\s+[-–—]\s+[^-–—]{2,40}$", "", rows[0]["title"]).strip()
            line += f" Top story: {head}." if self.cfg.get("language")=="en" else f" Главное на сейчас: {head}."
        self._say_result(line)
        self._remember(text, line)
        return True

    # ---- служебное ----
    def clear(self, erase=False):
        self.history = []
        self.memory.clear_chat(erase)

    def speak(self, sentence):
        """Озвучиваем не больше N предложений: длинные ответы читать вслух неудобно, они остаются в чате."""
        cap = min(2 if self.cfg.get("short_speech") else 999, int(self.cfg["voice_max_sentences"]))
        if self.spoken < cap:
            self.spoken += 1
            self.speak_raw(sentence)
        elif self.spoken == cap:
            self.spoken += 1
            log.info("озвучка: достигнут лимит %d предложений, остальное только в чате (Настройки → Голос)", cap)

    def _fallback(self, bad):
        """Установленная локальная модель без рассуждений, которой можно ответить вместо `bad`."""
        try:
            names = [m["name"] for m in self.llm.installed()]
        except Exception:
            return None
        skip = re.compile(r"coder|uncensored|dolphin|abliter|embed|vision", re.I)
        cands = [n for n in names if n != bad and not thinks(n) and not skip.search(n)]
        for pref in (r"instruct", r"gemma3", r"qwen2\.5:(?:7|3)b", r"llama3", r"phi4-mini", r"mistral", r"qwen2\.5"):
            for n in cands:
                if re.search(pref, n, re.I):
                    return n
        return None

    def _remember(self, user, assistant):
        if self.active_cancel and self.active_cancel.is_set():
            return
        if hasattr(self.active_cancel, "result") and self.active_cancel.result.status == "success":
            self.active_cancel.result.message = assistant
        self.context.last = assistant
        chatlog.final(assistant)
        self.history.append({"role": "user", "content": user})
        self.history.append({"role": "assistant", "content": assistant})
        self.history = self.history[-60:]
        self.memory.append(user, assistant)

    def _say_result(self, text, speech=None):
        mid = next(_ids)
        chatlog.mid(mid)
        chatlog.said(text)
        self.ui("startAssistant", mid)
        self.ui("appendToken", mid, text)
        self.ui("endAssistant", mid)
        self.spoken = 0
        self.speak(speech or (text[:240].rsplit(" ",1)[0] + "…" if self.cfg.get("short_speech") and len(text)>240 else text))

    @staticmethod
    def _shrink(msgs):
        """Контекст переполнен: оставляем системный промт и текущий запрос, результаты функций режем."""
        idx = next((i for i in range(len(msgs) - 1, 0, -1) if msgs[i]["role"] == "user"
                    and not str(msgs[i].get("content", "")).startswith(("(", "["))), 1)
        msgs[:] = [msgs[0]] + msgs[idx:]
        for m in msgs:
            if m.get("role") == "tool":
                m["content"] = str(m.get("content", ""))[:500]

    def _cap(self, text, local):
        """Результат функции в контекст модели: длиннее — режем, иначе «request exceeds the available context size»."""
        if not local:
            return text
        lim = max(1000, (int(self.cfg.get("num_ctx", 4096)) - 3300) * 2)
        text = str(text)
        return text if len(text) <= lim else text[:lim] + "\n[…обрезано]"

    @staticmethod
    def _parse_tool_text(raw_list):
        calls = []
        for raw in raw_list:
            try:
                o = json.loads(raw.strip())
                if isinstance(o, dict) and o.get("name"):
                    calls.append({"function": {"name": o["name"], "arguments": o.get("arguments") or o.get("parameters") or {}}})
            except Exception:
                log.info("не удалось разобрать tool_call из текста: %r", raw[:120])
        return calls

    # ---- какие функции показать модели ----
    def tools_for(self, text, files, ep):
        """-> (схемы, группы). Большой модели — всё сразу, маленькой — только подходящую группу."""
        if (not files and re.match(r"^\s*(?:что такое|что значит|what is)\b",text,re.I)
                and not re.search(r"сегодня|сейчас|последн|новост|курс\b|погод|актуальн|в интернете|найди|источник|текущ|current|latest",text,re.I)):
            return [], ()
        if ep.big:
            desk = bool(self.cfg.get("agent_desktop"))
            names = {s["function"]["name"] for s in DESKTOP_SCHEMAS}
            return [s for s in SCHEMAS if desk or s["function"]["name"] not in names], ("files", "web") + (("desktop",) if desk else ())
        groups, out = [], []
        if ACTION_HINT.search(text):
            extra = bool(EXTRA_HINT.search(text))
            out += [x for x in SYSTEM_SCHEMAS if extra or x["function"]["name"] not in EXTRA_NAMES]
        if FILE_HINT.search(text) or files:
            groups.append("files")
            out += [s for s in SCHEMAS if s["function"]["name"] in FILE_TOOL_NAMES]
        if WEB_HINT.search(text) or (QUESTION.search(text) and not PERSONAL.search(text)):
            groups.append("web")
            out += [s for s in SCHEMAS if s["function"]["name"] in WEB_NAMES]
        seen, uniq = set(), []
        for s in out:
            n = s["function"]["name"]
            if n not in seen:
                seen.add(n)
                uniq.append(s)
        return uniq, tuple(groups)

    # ---- «быстрая + умная» ----
    def _classify(self, text, files, fast):
        """Быстрая модель сама решает, сложный ли запрос. None — не удалось."""
        sysm = ("You route requests for a PC voice assistant. Reply with exactly ONE word: SIMPLE or COMPLEX.\n"
                "SIMPLE = chit-chat, a one-line factual answer, opening apps or sites, volume, time, weather, a quick web search, "
                "creating a folder or one small file, reading one short file.\n"
                "COMPLEX = explaining or telling about a topic (science, history, how something works), writing/fixing/refactoring code, "
                "building a program, bot, website or game, multi-step tasks, editing several files, analysing long texts, "
                "planning, math or logic problems, essays, comparisons, anything that needs careful reasoning or a long answer.\n"
                "Examples:\n"
                "'открой ютуб' -> SIMPLE\n'сколько будет 15 умножить на 7' -> SIMPLE\n'какая столица Франции' -> SIMPLE\n"
                "'расскажи про квантовую физику' -> COMPLEX\n'сделай телеграм бота' -> COMPLEX\n"
                "'объясни как работает блокчейн' -> COMPLEX\n'напиши скрипт для переименования файлов' -> COMPLEX\n"
                "'в чём разница между TCP и UDP' -> COMPLEX\n'что лучше для новичка: python или js, и почему' -> COMPLEX")
        note = f"\n[attached files: {len(files)}]" if files else ""
        msgs = [{"role": "system", "content": sysm}, {"role": "user", "content": text[:700] + note}]
        out = ""
        try:
            for kind, val in cancellable_stream(lambda:fast.client.chat_stream(fast.model, msgs, None, self.active_cancel, max_tokens=8),self.active_cancel):
                if kind == "token":
                    out += val
        except Exception as e:
            log.info("классификация быстрой моделью не удалась: %s", e)
            return None
        up = out.upper()
        return "complex" if "COMPLEX" in up else ("simple" if "SIMPLE" in up else None)

    def complexity(self, text, files, fast):
        """simple | complex. Сначала дешёвые признаки (без модели), неясное решает быстрая модель.
        Быстрая модель оставляет себе только команды ПК и короткие ответы; объяснения, код и «сделай бота» сразу идут умной."""
        t = text.strip()
        n_words = len(t.split())
        big_files = sum(1 for f in files if f.get("kind") != "image" and f.get("size", 0) > 30_000)
        if FORCE_SMART.search(t) or len(t) > 350 or big_files or len(files) >= 3:
            return "complex", "признаки: длинный запрос / файлы"
        if CODE_LIKE.search(t):
            return "complex", "признаки: код в запросе"
        if BUILD.search(t):
            return "complex", "признаки: нужно что-то создать"
        if CODE_OPS.search(t) and re.search(r"\.(py|js|ts|json|html|css|bat|ps1|cpp|cs|java)\b|код|скрипт|программ|функци|файл", t, re.I):
            return "complex", "признаки: правка кода"
        if MATH.search(t) and n_words > 4:
            return "complex", "признаки: задача / доказательство"
        if EXPLAIN.search(t) and not LIGHT.search(t):
            return "complex", "признаки: объяснение / рассказ"
        if HARD.search(t) and (len(t) > 70 or MULTI.search(t)):
            return "complex", "признаки: сложный глагол + длина"
        if DEFINE.search(t) and n_words <= 6:
            return "simple", "признаки: короткое определение"
        if ACTION_HINT.search(t) and len(t) <= 90 and not HARD.search(t):
            return "simple", "признаки: команда ПК"
        if FILE_HINT.search(t) and len(t) <= 90 and not MULTI.search(t) and not CODE_OPS.search(t):
            return "simple", "признаки: простая операция с файлом"
        if len(t) <= 40 and not HARD.search(t) and not files:
            return "simple", "признаки: короткая реплика"
        c = self._classify(t, files, fast)
        if c:
            return c, "быстрая модель"
        # классификатор не ответил: длинное лучше отдать умной, короткое — быстрой
        return ("complex" if len(t) > 120 else "simple"), "запасное правило"

    # ---- вложения ----
    def _compose(self, text, files, ep):
        """-> (текст сообщения пользователя, картинки base64). Мелкие текстовые файлы вставляем сразу, остальные читаются функциями."""
        if not files:
            return text, [], False
        parts, images, budget = [], [], 12000
        inline = True
        for f in files:
            path, name = f["path"], f.get("name") or os.path.basename(f["path"])
            self.tools.files.grants.add(path)
            if f.get("kind") == "image":
                inline = False
                if ep.vision and f.get("size", 0) < 8_000_000:
                    import base64
                    try:
                        with open(path, "rb") as fh:
                            images.append(base64.b64encode(fh.read()).decode())
                        parts.append(f"[Прикреплено изображение: {name}]")
                        continue
                    except OSError:
                        pass
                parts.append(f"[Прикреплено изображение «{name}» ({path}), но выбранная модель не умеет смотреть картинки. "
                             f"Скажите об этом пользователю и предложите модель со зрением.]")
                continue
            body, note = extract_text(path)
            if body is None:
                inline = False
                parts.append(f"[Прикреплён файл {name} ({path}): {note}]")
            elif len(body) <= min(6000, budget):
                budget -= len(body)
                parts.append(f"[Прикреплён файл {name} ({path})]\n```\n{body}\n```")
            else:
                inline = False
                parts.append(f"[Прикреплён большой файл {name} ({path}), {len(body)} символов — читайте его кусками через read_file "
                             f"или ищите через search_in_files]")
        return (text + "\n\n" if text else "") + "\n\n".join(parts), images, inline

    # ---- основной цикл ----
    def regenerate(self, text, cancel):
        """Generate another answer without dispatching commands or executing tools."""
        self.active_cancel = cancel
        ep = self.brain.endpoint("smart")
        history = self.history
        for i in reversed(range(len(history))):
            if history[i] == {"role":"user", "content":text}:
                history = history[:i]
                break
        messages = [{"role":"system", "content":self.system_prompt(()) +
                     " Answer in text only. Do not claim to perform actions."}]
        if self.cfg["history_limit"]:
            messages.extend(history[-int(self.cfg["history_limit"]):])
        messages.append({"role":"user", "content":text})
        stream = cancellable_stream(lambda: ep.client.chat_stream(ep.model, messages, None, cancel), cancel)
        answer = "".join(value for kind,value in stream if kind == "token").strip()
        if cancel.is_set():
            return
        if not answer:
            raise LLMError(self.tools.t("Модель не вернула текст.", "The model returned no text."))
        self._say_result(answer)
        self._remember(text,answer)

    def respond(self, text, cancel, files=None):
        self.active_cancel = cancel
        self.rules.context = self.context
        self.spoken = 0
        files = files or []
        self.tools.desktop_ok, self.tools.pending_images = None, None
        # 0) паки команд, свои команды, составные фразы («включи песню X на ютубе и поставь громкость 50»)
        started = time.monotonic()
        forced = None
        if cancel.is_set():
            return
        if not files:
            if text.strip().lower().rstrip("?! .") in ("что ты умеешь", "что умеешь", "what can you do"):
                en = self.cfg.get("language") == "en" or text.lower().startswith("what")
                skills = ["answer questions", "work with files", "calculate", "set timers and reminders"] if en else [
                    "отвечать на вопросы", "работать с файлами", "считать", "ставить таймеры и напоминания"]
                for enabled, ru, eng in (
                    (self.cfg.get("cmd_enabled"), "выполнять быстрые команды", "run quick commands"),
                    (self.cfg.get("voice_enabled"), "озвучивать ответы", "read replies aloud"),
                    (not self.cfg.get("private"), "запоминать факты", "remember facts"),
                    (self.cfg.get("agent_desktop"), "управлять рабочим столом с разрешения", "control the desktop with permission")):
                    if enabled:
                        skills.append(eng if en else ru)
                answer = ("I can " if en else "Я умею ") + ", ".join(skills) + "."
            else:
                resolved, answer = self.context.resolve(text, self.tools)
            if answer:
                if hasattr(cancel,"result"):
                    cancel.result = outcome(answer)
                if hasattr(cancel,"timings"):
                    cancel.timings["routing"] = time.monotonic()-started
                chatlog.route("мгновенно","локальное вычисление или контекст")
                self._say_result(answer)
                self._remember(text,answer)
                return
            if isinstance(resolved,tuple):
                forced = resolved
            else:
                text = resolved
            try:
                h = None if forced else self.rules.handle(text, cancel)
            except Exception:
                log.exception("быстрые команды")
                raise
            if cancel.is_set():
                return
            if h:
                chatlog.route("команды", "паки команд / свои команды" + (f" · {h[1]}" if len(h) > 1 and h[1] else ""))
                out = h[0]
                if re.match(r"(Включаю|Открываю YouTube Music|Ищу «)", out):
                    pid, per = personas.current(self.cfg)
                    out = (out + " " + greet.flavor("play_music", self.cfg, pid, per.get("title"))).strip()
                self._say_result(out)
                self._remember(text, out)
                return
        # 1) мгновенные команды (не для сообщений с вложениями)
        r = None if files else forced or route(text)
        if hasattr(cancel,"timings"):
            cancel.timings["routing"] = time.monotonic()-started
        if r:
            tool, args, soft = r
            if tool == "__stop__":
                chatlog.route("мгновенно", "стоп")
                self.on_stop()
                return
            if tool == "__say__":
                _, per = personas.current(self.cfg)
                out = args["text"].format(t=self.cfg.get("user_title") or per.get("title") or "сэр")
                chatlog.route("мгновенно", "команда без объекта → уточнение")
                self._say_result(out)
                self._remember(text, out)
                return
            chatlog.route("мгновенно", f"встроенное правило → {tool}")
            self.context.before(tool,args,self.tools)
            if tool=="close_previous":
                res = self.context.close(self.tools)
                if hasattr(cancel,"result"):
                    cancel.result = outcome(res)
            else:
                res = self.tools.call(tool,args)
            if cancel.is_set():
                return
            if res is None and soft:
                pm = PLAY_VERB.match(re.sub(r"\b(пожалуйста|плиз)\b", " ", norm(text)).strip())
                if pm and not DEVICE.search(pm.group(1)):          # «включи The Black Keys»: это не приложение, а музыка
                    tool, args = "play_music", {"query": pm.group(1).strip()}
                    chatlog.route("мгновенно", "не приложение и не сайт → музыка")
                    res = self.tools.call(tool, args)
            if res is not None:
                self.ui("addTool", tool, args, "")
                pid, per = personas.current(self.cfg)
                if tool in greet.TOOL_KIND and not str(res).startswith(ERR_PREFIX):
                    res = (str(res) + " " + greet.flavor(tool, self.cfg, pid, per.get("title"))).strip()
                if tool == "list_dir" and "\n" in str(res):
                    lines = str(res).splitlines()
                    names = [re.sub(r"\s+\(.*$", "", x).rstrip("/") for x in lines[1:7]]
                    self._say_result(str(res), lines[0] + (". Первые: " + ", ".join(names) + "." if names else ""))
                else:
                    self._say_result(res)
                self._remember(text, res)
                return
        # 1б) приветствие в духе фильма
        if not files and self._greet(text):
            return
        # 2) выбор модели
        smart = self.brain.endpoint("smart")
        ep, can_escalate = smart, False
        if self.brain.dual():
            fast = self.brain.endpoint("fast")
            c, why = self.complexity(text, files, fast)
            log.info("сложность запроса: %s (%s)", c, why)
            chatlog.route("модель", f"сложность: {c} ({why}) → {(fast if c == 'simple' else smart).label}")
            if c == "simple":
                ep, can_escalate = fast, bool(self.cfg["auto_escalate"])
            else:
                self.ui("toast", f"Сложная задача — отвечает умная модель: {smart.label}", "info")
        if not self.brain.dual():
            chatlog.route("модель", f"{smart.label} (одна модель)")
        if cancel.is_set():
            return
        msgs = None
        final = ""
        while True:
            try:
                msgs, final, esc = self._run(ep, msgs, text, files, cancel, can_escalate)
            except LLMError as e:
                if can_escalate and ep.role == "fast":
                    log.warning("быстрая модель не справилась (%s) — передаю умной", e)
                    esc, final = True, ""
                else:
                    raise
            if not esc:
                break
            self.ui("toast", f"Передаю задачу умной модели: {smart.label}", "info")
            chatlog.flag("ESCALATE", f"быстрая модель не справилась, передано умной ({ep.label} → {smart.label})", "info")
            log.info("эскалация: %s -> %s", ep.label, smart.label)
            ep, can_escalate = smart, False
            if msgs is not None:
                msgs.append({"role": "user", "content": "(Предыдущая модель не справилась с задачей. Продолжи с того места и доведи её до конца.)"})
        label = text + (f" [файлы: {', '.join(f.get('name') or os.path.basename(f['path']) for f in files)}]" if files else "")
        if cancel.is_set():
            return
        if final.strip():
            self._remember(label, final.strip())
        elif not cancel.is_set():
            chatlog.flag("EMPTY", "модель вернула пустой ответ")
            raise LLMError("Модель вернула пустой ответ. Попробуйте переформулировать или выберите другую модель.")
