"""Журнал диалога: что вы сказали, кто отвечал, что модель выдала, какие функции вызвала и что они вернули.

Файлы в папке logs/ (новый на каждый день, хранятся 14 дней):
  dialog-ГГГГ-ММ-ДД.txt     — весь ход разговора по порядку, читается в обычном Блокноте
  problems-ГГГГ-ММ-ДД.txt   — только запросы, где замечено что-то подозрительное или вы нажали кнопку-метку
  dialog-ГГГГ-ММ-ДД.jsonl   — то же машинным видом + ПОЛНЫЕ сообщения, отправленные модели (для разбора)

Подозрительное помечается автоматически (⚠): ответ «готово» без вызова функции, ответ без поиска на вопрос о фактах,
ссылка не из результатов поиска, ошибка функции, выдуманная функция, зацикливание, иероглифы, не тот язык, рассуждения вслух…
Ничто здесь не меняет поведение ассистента — это только запись. Любая ошибка внутри журнала молча гасится.
"""
import collections
import datetime
import hashlib
import json
import re
import threading
import time

from .config import BASE
from .log import log

LOG_DIR = BASE / "logs"
KEEP_DAYS = 14
BAR = "═" * 78
MARK_NAMES = {"bred": "бредит", "lie": "врёт", "wrong": "сделал не так"}
URL_RE = re.compile(r"https?://[^\s)\]>»\"'`]+", re.I)
CODE_RE = re.compile(r"```.*?```", re.S)
CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
PRESENT_CLAIM = re.compile(r"\b(открываю|запускаю|включаю|проверяю|выполняю|отправляю|ставлю|закрываю)\b", re.I)
EXTRA_CLAIM = re.compile(r"\b(открыл|запустил|включил|выключил|поставил|установил|нашёл|нашел|отправил|выполнил|изменил|"
                         r"opened|launched|turned|installed|found|sent|executed|changed)\w*", re.I)
MD_RE = re.compile(r"(^\s*([-*•]|\d+\.)\s+\S)|\*\*\S|^#{1,4}\s", re.M)


def _clip(s, n):
    s = str(s)
    return s if len(s) <= n else s[:n] + f"… [ещё {len(s) - n} симв.]"


def _ind(s, pad="      "):
    lines = str(s).splitlines() or [""]
    return "\n".join(pad + ln for ln in lines)


def _args_str(args, n=400):
    try:
        return _clip(json.dumps(args, ensure_ascii=False), n)
    except Exception:
        return _clip(repr(args), n)


class Turn:
    def __init__(self, n, text, source, files):
        self.n, self.text, self.source, self.files = n, text, source, list(files or [])
        self.t0 = time.time()
        self.start = datetime.datetime.now()
        self.route = ""                 # команды | мгновенно | модель
        self.offered, self.groups = set(), set()
        self.calls = []                 # (имя, аргументы, результат)
        self.final = ""
        self.flags = []                 # (код, текст, уровень)
        self.mids = set()
        self.marks = []
        self.models = []
        self.first_token = None
        self.llm_calls = 0
        self.cancelled = False
        self.errored = False
        self.ended = False

    def since(self):
        return f"+{time.time() - self.t0:.1f}с"

    @property
    def warns(self):
        return [f for f in self.flags if f[2] == "warn"]


class ChatLog:
    def __init__(self):
        self.cfg = None
        self._lock = threading.RLock()
        self.turn = None
        self._n = 0
        self._prompts = set()
        self._hist = collections.OrderedDict()        # номер запроса -> Turn (для меток)
        self._mid = collections.OrderedDict()         # id сообщения в окне -> номер запроса
        self._started = False

    # ---------------- служебное ----------------
    def configure(self, cfg):
        self.cfg = cfg

    @property
    def enabled(self):
        try:
            return bool(self.cfg and self.cfg.get("chat_log") and not self.cfg.get("private"))
        except Exception:
            return False

    @staticmethod
    def _day():
        return datetime.date.today().isoformat()

    def path(self, kind="dialog"):
        return LOG_DIR / f"{kind}-{self._day()}.txt"

    def _append(self, path, text):
        if not self.enabled:
            return
        try:
            LOG_DIR.mkdir(exist_ok=True)
            with open(path, "a", encoding="utf-8") as f:
                f.write(text if text.endswith("\n") else text + "\n")
        except Exception as e:
            log.debug("chatlog: %s", e)

    def _w(self, text):
        self._append(self.path("dialog"), text)

    def _j(self, ev, **data):
        t = self.turn
        rec = {"ts": datetime.datetime.now().isoformat(timespec="milliseconds"), "turn": t.n if t else None, "ev": ev}
        rec.update(data)
        try:
            LOG_DIR.mkdir(exist_ok=True)
            with open(LOG_DIR / f"dialog-{self._day()}.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
        except Exception as e:
            log.debug("chatlog: %s", e)

    def _clean_old(self):
        try:
            limit = time.time() - KEEP_DAYS * 86400
            for p in LOG_DIR.glob("*-????-??-??.*"):
                if p.stat().st_mtime < limit:
                    p.unlink()
        except Exception:
            pass

    def _head(self):
        if self._started:
            return
        self._started = True
        self._clean_old()
        self._w(f"\n{BAR}\nСЕССИЯ  {datetime.datetime.now():%Y-%m-%d %H:%M:%S}\n{BAR}")

    # ---------------- события ----------------
    def session_info(self, text):
        """Один раз при запуске: какие модели выбраны."""
        if not self.enabled:
            return
        with self._lock:
            try:
                self._head()
                self._w(f"настройки: {text}")
                self._j("session", info=text)
            except Exception:
                pass

    def begin(self, text, source="text", files=()):
        if not self.enabled:
            self.turn = None
            return
        with self._lock:
            if self.turn is not None and not self.turn.ended:
                self.end()
            try:
                self._head()
                self._n += 1
                t = self.turn = Turn(self._n, text, source, [f.get("name") or f.get("path", "?") for f in files or []])
                self._hist[t.n] = t
                while len(self._hist) > 300:
                    self._hist.popitem(last=False)
                src = "голос" if source == "voice" else "текст"
                self._w(f"\n{BAR}\n#{t.n}  {t.start:%H:%M:%S}  ({src})\nВЫ: {text}")
                if t.files:
                    self._w(f"    файлы: {', '.join(t.files)}")
                self._j("request", text=text, source=source, files=t.files)
            except Exception:
                self.turn = None

    def mid(self, mid):
        """Запомнить, какому запросу принадлежит сообщение ассистента в окне (для кнопок-меток)."""
        t = self.turn
        if not t:
            return
        try:
            t.mids.add(mid)
            self._mid[mid] = t.n
            while len(self._mid) > 600:
                self._mid.popitem(last=False)
        except Exception:
            pass

    def route(self, kind, detail=""):
        t = self.turn
        if not t:
            return
        with self._lock:
            t.route = kind
            self._w(f"  ── маршрут: {kind}" + (f" — {detail}" if detail else ""))
            self._j("route", kind=kind, detail=detail)

    def note(self, text):
        """Обычная строка в журнал (с отметкой времени, если нет активного запроса)."""
        if not self.enabled:
            return
        with self._lock:
            try:
                t = self.turn
                if t:
                    self._w(f"  ── {t.since()}  {text}")
                else:
                    self._head()
                    self._w(f"[{datetime.datetime.now():%H:%M:%S}] {text}")
                self._j("note", text=text)
            except Exception:
                pass

    def said(self, text):
        """Ассистент заговорил сам, не отвечая на запрос (таймер, расписание, «Слушаю»)."""
        if self.turn is None and self.enabled:
            self.note(f"АССИСТЕНТ (без запроса): {text}")

    def llm_call(self, ep_label, model, step, offered, groups, msgs):
        t = self.turn
        if not t:
            return
        with self._lock:
            try:
                t.llm_calls += 1
                label = ep_label if model in ep_label else f"{ep_label} → подмена на {model}"
                if label not in t.models:
                    t.models.append(label)
                t.offered |= set(offered)
                t.groups |= set(groups)
                sysm = next((m.get("content", "") for m in msgs if m.get("role") == "system"), "")
                h = hashlib.md5(sysm.encode("utf-8", "ignore")).hexdigest()[:6]
                hist = sum(1 for m in msgs if m.get("role") in ("user", "assistant") and not m.get("tool_calls")) - 1
                self._w(f"  ── {t.since()}  вызов модели {label} · шаг {step} · функций предложено: {len(offered)}"
                        f"{' (' + ', '.join(sorted(groups)) + ')' if groups else ''} · сообщений истории: {max(hist, 0)} · промт [{h}]")
                if h not in self._prompts:
                    self._prompts.add(h)
                    self._w(f"      СИСТЕМНЫЙ ПРОМТ [{h}] (показан один раз):\n{_ind(sysm, '        | ')}")
                last = next((m for m in reversed(msgs) if m.get("role") == "user"), None)
                if last is not None and step > 1:
                    self._w(f"      (в модель дописано: {_clip(last.get('content', ''), 300)})")
                slim = [{k: (v if k != "images" else f"[{len(v)} изобр.]") for k, v in m.items()} for m in msgs]
                self._j("llm_call", model=model, label=label, step=step, offered=sorted(offered), groups=sorted(groups),
                        messages=slim)
            except Exception:
                pass

    def llm_out(self, model, step, text, think, calls, t_first, t_total):
        t = self.turn
        if not t:
            return
        with self._lock:
            try:
                if t.first_token is None and t_first:
                    t.first_token = t_first
                self._w(f"      ← ответ модели (первый токен {t_first:.1f} с, всего {t_total:.1f} с)")
                if think and think.strip():
                    self._w(f"      МЫСЛИ МОДЕЛИ:\n{_ind(_clip(think.strip(), 2500), '        ~ ')}")
                if text and text.strip():
                    self._w(f"      ТЕКСТ МОДЕЛИ:\n{_ind(_clip(text.strip(), 3500), '        > ')}")
                for c in calls or []:
                    fn = c.get("function", {})
                    self._w(f"      ВЫЗЫВАЕТ: {fn.get('name', '?')} {_args_str(fn.get('arguments', {}))}")
                if not (text and text.strip()) and not calls and not (think and think.strip()):
                    self._w("      (модель ничего не вернула)")
                self._j("llm_out", model=model, step=step, text=text, think=think, calls=calls, t_first=round(t_first, 2),
                        t_total=round(t_total, 2))
            except Exception:
                pass

    def tool(self, name, args, result, dt=0.0):
        """Вызов функции — любой: от модели, от быстрых команд или мгновенного роутера."""
        t = self.turn
        if not t:
            return
        with self._lock:
            try:
                res = "" if result is None else str(result)
                t.calls.append((name, args, res))
                self._w(f"  ── {t.since()}  ФУНКЦИЯ {name} {_args_str(args)}  [{dt:.1f} с]\n      → {_clip(res, 1200) if res else '(пусто)'}")
                self._j("tool", name=name, args=args, result=_clip(res, 20000), dt=round(dt, 2))
                from .agent import ERR_PREFIX
                if res.startswith(("Неизвестная функция", "Unknown function")):
                    self.flag("HALLU_TOOL", f"модель вызвала несуществующую функцию «{name}»")
                elif res.startswith(("Неверные аргументы", "Bad arguments")):
                    self.flag("BAD_ARGS", f"неверные аргументы функции «{name}»: {_clip(_args_str(args), 160)} → {_clip(res, 160)}")
                elif res.startswith(ERR_PREFIX):
                    self.flag("TOOL_ERR", f"функция «{name}» вернула ошибку: {_clip(res, 200)}")
            except Exception:
                pass

    def flag(self, code, text, level="warn"):
        t = self.turn
        if not t:
            return
        with self._lock:
            try:
                if any(f[0] == code and f[1] == text for f in t.flags):
                    return
                t.flags.append((code, text, level))
                self._w(f"  {'⚠' if level == 'warn' else 'ℹ'} {t.since()}  [{code}] {text}")
                self._j("flag", code=code, text=text, level=level)
            except Exception:
                pass

    def final(self, text):
        t = self.turn
        if not t:
            return
        with self._lock:
            try:
                t.final = (t.final + "\n" + text).strip() if t.final and text not in t.final else (text or t.final)
                self._w(f"ОТВЕТ: {text}")
                self._j("final", text=text)
            except Exception:
                pass

    def error(self, text):
        t = self.turn
        with self._lock:
            try:
                if t:
                    t.errored = True
                    self._w(f"  ✖ {t.since()}  ОШИБКА: {text}")
                    self._j("error", text=text)
                    self.flag("ERROR", _clip(text, 300))
                else:
                    self.note(f"ОШИБКА: {text}")
            except Exception:
                pass

    def cancelled(self):
        t = self.turn
        if t and not t.ended:
            t.cancelled = True
            self.note("остановлено пользователем")

    # ---------------- итог запроса ----------------
    def end(self):
        t = self.turn
        if not t:
            return
        with self._lock:
            try:
                t.ended = True
                self._analyze(t)
                dur = time.time() - t.t0
                warns = t.warns
                self._w(f"  ── итого {dur:.1f} с · маршрут: {t.route or '—'} · моделей: {', '.join(t.models) or 'нет'} · функций: {len(t.calls)}"
                        f" · замечаний: {len(warns)}")
                self._j("end", dur=round(dur, 2), route=t.route, models=t.models, calls=len(t.calls), flags=t.flags,
                        cancelled=t.cancelled)
                if warns:
                    self._problem_block(t)
            except Exception as e:
                log.debug("chatlog.end: %s", e)
            finally:
                self.turn = None

    def _analyze(self, t):
        """Эвристики «бредит / врёт / делает не так». Только пометки, ничего не исправляют."""
        try:
            from . import agent as A
        except Exception:
            return
        fin = t.final or ""
        plain = CODE_RE.sub(" ", fin)
        model_turn = t.route == "модель"
        calls_n = len(t.calls)
        # 1. заявил о выполнении, не вызвав функций
        claim = A.CLAIM.search(plain) or EXTRA_CLAIM.search(plain) or PRESENT_CLAIM.search(plain)
        if model_turn and not calls_n and claim:
            self.flag("LIE", "ответ звучит как «сделано/делаю», но ни одна функция не вызывалась — действие НЕ выполнено")
        # 1б. функции были, но все вернули пусто, а модель всё равно рапортует об успехе
        elif model_turn and calls_n and claim and all(not str(c[2]).strip() or str(c[2]).strip() == "(пусто)" for c in t.calls):
            self.flag("LIE", "функция вернула пустой результат, а в ответе «открываю/готово» — действие, скорее всего, НЕ выполнено")
        # 1в. в блоке кода выдуманная «команда» вместо реальной
        if model_turn and not calls_n and CODE_RE.search(fin) and re.search(r"[А-ЯЁ]{4,}\s+[А-ЯЁ]{3,}", " ".join(CODE_RE.findall(fin))):
            self.flag("FAKE_CMD", "в блоке кода выдуманная «команда», а не настоящая команда оболочки")
        # 2. просили действие, а модель ответила словами
        if (model_turn and t.offered and not calls_n and not t.errored and "?" not in plain
                and (A.ACTION_HINT.search(t.text) or A.FILE_HINT.search(t.text)) and not A.WEB_HINT.search(t.text)):
            self.flag("NO_ACTION", "просили действие, функция не вызвана — модель ответила только текстом (возможно, ничего не сделала)")
        # 3. вопрос о фактах без поиска
        if model_turn and (t.offered & A.WEB_NAMES) and not any(c[0] in A.WEB_NAMES for c in t.calls) and plain.strip():
            if A.WEB_HINT.search(t.text):
                self.flag("NO_SEARCH", "вопрос о фактах, поиск в интернете не использован — ответ из головы модели, мог быть выдуман")
        # 4. ссылки, которых не было ни в запросе, ни в результатах функций
        if plain.strip():
            known = t.text + " " + " ".join(c[2] for c in t.calls)
            bad = [u.rstrip(".,;:") for u in URL_RE.findall(plain) if u.rstrip(".,;:").lower() not in known.lower()]
            if bad:
                self.flag("URL_MADE_UP", f"ссылка не из результатов поиска (возможно, выдумана): {', '.join(bad[:3])}")
        # 5. успех заявлен, а все функции вернули ошибку
        if calls_n and A.CLAIM.search(plain) and all(str(c[2]).startswith(A.ERR_PREFIX) for c in t.calls):
            self.flag("CLAIM_AFTER_ERR", "в ответе «готово/создано», хотя все вызванные функции вернули ошибку")
        # 6. зацикливание функций
        seen = collections.Counter((c[0], json.dumps(c[1], sort_keys=True, ensure_ascii=False, default=str)) for c in t.calls)
        for (name, _), n in seen.items():
            if n >= 3:
                self.flag("LOOP_TOOL", f"функция «{name}» вызвана {n} раза подряд с теми же аргументами")
        # 7. язык и мусор в тексте
        if plain.strip():
            if CJK_RE.search(plain):
                self.flag("CJK", "в ответе иероглифы — модель «поплыла»")
            cyr = len(re.findall(r"[а-яё]", plain, re.I))
            lat = len(re.findall(r"[a-z]", plain, re.I))
            try:
                lang = self.cfg.get("language", "ru") if self.cfg is not None else "ru"
            except Exception:
                lang = "ru"
            if lang == "ru" and cyr + lat >= 40 and cyr / max(cyr + lat, 1) < 0.3:
                self.flag("LANG", "ответ не на русском")
            if lang == "ru" and re.search(r"[іїєґІЇЄҐ]", plain):
                self.flag("UKR", "в русском ответе украинские буквы (і/ї/є)", "info")
            parts = [re.sub(r"\W+", " ", s).strip().lower() for s in re.split(r"[.!?\n]+", plain)]
            rep = collections.Counter(p for p in parts if len(p) > 12)
            if rep and rep.most_common(1)[0][1] >= 3:
                self.flag("REPEAT", f"зацикливание: фраза повторена {rep.most_common(1)[0][1]} раза «{_clip(rep.most_common(1)[0][0], 60)}»")
            if MD_RE.search(plain) and model_turn:
                self.flag("MARKDOWN", "разметка/списки в ответе, который читается вслух", "info")
        # 8. скорость
        dur = time.time() - t.t0
        if model_turn and dur > 25:
            self.flag("SLOW", f"запрос обрабатывался {dur:.0f} с")
        elif model_turn and t.first_token and t.first_token > 8:
            self.flag("SLOW_FIRST", f"первый токен только через {t.first_token:.1f} с", "info")
        # 9. пустой ответ
        if model_turn and not fin.strip() and not t.cancelled and not t.errored:
            self.flag("EMPTY", "пустой ответ")

    def _problem_block(self, t, mark=None):
        lines = [f"{BAR}", f"#{t.n}  {t.start:%H:%M:%S}  ({'голос' if t.source == 'voice' else 'текст'})  маршрут: {t.route or '—'}"
                 f" · модели: {', '.join(t.models) or '—'}", f"ВЫ: {_clip(t.text, 600)}"]
        for n, a, r in t.calls[:8]:
            lines.append(f"    функция {n} {_args_str(a, 200)} → {_clip(r, 200)}")
        lines.append(f"ОТВЕТ: {_clip(t.final or '(пусто)', 900)}")
        for code, text, level in t.flags:
            if level == "warn":
                lines.append(f"  ⚠ [{code}] {text}")
        if mark:
            lines.append(f"  ◄◄ МЕТКА ПОЛЬЗОВАТЕЛЯ: {mark}")
        lines.append(f"  (подробности: dialog-{self._day()}.txt, искать «#{t.n}»)")
        self._append(self.path("problems"), "\n".join(lines) + "\n")

    # ---------------- метки пользователя ----------------
    def mark(self, mid, kind):
        """Кнопка под ответом: бредит / врёт / сделал не так."""
        with self._lock:
            try:
                name = MARK_NAMES.get(kind, kind)
                n = self._mid.get(mid)
                t = self._hist.get(n) if n else None
                if not t:
                    self.note(f"МЕТКА ПОЛЬЗОВАТЕЛЯ: {name} (запрос не найден в памяти сессии)")
                    return False
                t.marks.append(name)
                self._w(f"\n[{datetime.datetime.now():%H:%M:%S}] ◄◄ МЕТКА ПОЛЬЗОВАТЕЛЯ к #{t.n}: {name}\n")
                self._j("mark", turn_marked=t.n, kind=kind)
                self._problem_block(t, mark=name)
                return True
            except Exception:
                return False


chatlog = ChatLog()
