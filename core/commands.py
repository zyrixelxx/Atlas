"""Движок быстрых команд: паки + свои команды, составные фразы, привязка к активному окну, подтверждения.

Фраза -> (разбивка на части «… и поставь …») -> поиск команды -> действия. Нейросеть не нужна.
Если хоть одна часть фразы не распознана, всё уходит модели как раньше.
"""
import copy
import difflib
import re
import threading
import time
import uuid

from . import packs as packmod
from .english import PACK_NAMES, PHRASES
from . import winctl
from .tasks import outcome
from .storage import BASE, read_json, write_json
from .log import log
from .router import route, words_to_digits
from .util import norm

STORE = BASE / "commands.json"

VERBS = ("поставь|сделай|включи|выключи|открой|запусти|найди|поищи|убавь|прибавь|добавь|переключи|закрой|сверни|разверни|останови|"
         "скажи|нажми|пауза|продолжи|следующий|предыдущий|громче|тише|заблокируй|покажи|перемотай|верни|обнови|сохрани|"
         "play|open|set|turn|stop|pause|next|close|launch|mute|unmute|lock|search|find")
SPLIT = re.compile(r"\s*;\s*|\s+(?:(?:и|а|да)\s+)?(?:потом|затем|после этого|а после)\s+|\s+и\s+(?=(?:%s)(?:\s|$))" % VERBS)
YES = re.compile(r"^(да|ага|угу|давай|выполняй|подтверждаю|разрешаю|конечно|yes|yeah|ok|okay|sure|confirm)\b")
NO = re.compile(r"^(нет|не надо|не нужно|отмена|отмени|стоп|не делай|no|nope|cancel|stop)\b")


_CASE2 = ("ом", "ем", "ой", "ей", "ам", "ям", "ов", "ев", "ым", "им", "ою", "ею", "ах", "ях")
_CASE1 = "уюаяеиы"


def stem_names(text):
    """«с Иваном» -> «иван»: поиск в мессенджерах идёт по началу имени, а в речи имя стоит в падеже.
    Усекаем только русские слова от 4 букв; лишняя отрезанная буква поиску не мешает (он по префиксу)."""
    out = []
    for w in str(text).split():
        if len(w) >= 4 and re.fullmatch(r"[а-яё\-]+", w.lower()):
            low = w.lower()
            if low.endswith(_CASE2) and len(w) - 2 >= 3:
                w = w[:-2]
            elif low[-1] in _CASE1 and len(w) - 1 >= 3:
                w = w[:-1]
        out.append(w)
    return " ".join(out)


# ---------------------------------------------------------------- шаблоны фраз
class _Parser:
    TOK = re.compile(r"\{\w+\}|\(|\)|\[|\]|\||[^\s()\[\]{}|]+")

    def __init__(self, tpl):
        self.t = self.TOK.findall(tpl.lower().replace("ё", "е"))
        self.i = 0

    def alt(self, closer=None):
        seqs = [[]]
        while self.i < len(self.t):
            tok = self.t[self.i]
            if tok == closer:
                break
            self.i += 1
            if tok == "|":
                seqs.append([])
            elif tok in ("(", "["):
                inner = self.alt(")" if tok == "(" else "]")
                self.i += 1                                                 # закрывающая скобка
                seqs[-1].append(("opt" if tok == "[" else "grp", inner))
            elif tok.startswith("{"):
                seqs[-1].append(("slot", tok[1:-1]))
            elif tok in (")", "]"):
                continue
            else:
                seqs[-1].append(("w", tok))
        return seqs


def _rx_seq(seq):
    out = ""
    for idx, (kind, val) in enumerate(seq):
        sp = "" if idx == 0 else r"\s+"
        if kind == "w":
            out += sp + re.escape(val)
        elif kind == "slot":
            out += sp + (r"(?P<%s>\d{1,3})" % val if val == "n" else r"(?P<%s>.+?)" % val)
        elif kind == "grp":
            out += sp + "(?:" + "|".join(_rx_seq(s) for s in val) + ")"
        else:                                                               # opt
            body = "|".join(_rx_seq(s) for s in val)
            out += ("(?:" + (r"\s+" if idx else "") + "(?:" + body + "))?")
    return out


def _variants(seq, limit=300):
    outs = [[]]
    for kind, val in seq:
        if kind == "w":
            outs = [o + [val] for o in outs]
        elif kind == "slot":
            return []
        else:
            opts = []
            for s in val:
                opts += _variants(s, limit) or ([] if any(k == "slot" for k, _ in s) else [[]])
            if kind == "opt":
                opts.append([])
            if not opts:
                return []
            outs = [o + p for o in outs for p in opts][:limit]
    return outs


# Пары слов с противоположным смыслом: нечёткое совпадение не должно превращать одно в другое.
_ANTONYMS = [frozenset(p) for p in (
    ("включи", "выключи"), ("включай", "выключай"), ("включить", "выключить"), ("вкл", "выкл"),
    ("открой", "закрой"), ("открыть", "закрыть"), ("громче", "тише"), ("погромче", "потише"),
    ("больше", "меньше"), ("выше", "ниже"), ("вперёд", "назад"), ("вперед", "назад"), ("вверх", "вниз"),
    ("следующий", "предыдущий"), ("следующая", "предыдущая"), ("следующее", "предыдущее"),
    ("запусти", "останови"), ("добавь", "убери"), ("прибавь", "убавь"), ("подними", "опусти"),
    ("разверни", "сверни"), ("включи", "отключи"), ("увеличь", "уменьши"), ("блокируй", "разблокируй"),
    ("заблокируй", "разблокируй"), ("начни", "закончи"), ("играй", "стоп"), ("пауза", "продолжи"),
)]


def _opposite(a, b):
    """True, если во фразах есть слова-антонимы («включи» ↔ «выключи», «не …»)."""
    wa, wb = a.split(), b.split()
    sa, sb = set(wa) - set(wb), set(wb) - set(wa)
    for x in sa:
        for y in sb:
            if frozenset((x, y)) in _ANTONYMS or x == "вы" + y or y == "вы" + x or x == "не" + y or y == "не" + x:
                return True
    return ("не" in sa) != ("не" in sb) and bool(sa | sb)


class Phrase:
    def __init__(self, tpl):
        self.tpl = tpl
        seqs = _Parser(tpl).alt()
        self.rx = re.compile(r"^\s*(?:" + "|".join(_rx_seq(s) for s in seqs) + r")\s*$")
        self.has_slot = "{" in tpl
        self.vars = []
        if not self.has_slot:
            for s in seqs:
                for v in _variants(s):
                    self.vars.append(" ".join(v))
            self.vars = list(dict.fromkeys(self.vars))[:300]

    def match(self, text, fuzzy=True):
        m = self.rx.match(text)
        if m:
            return {k: v.strip() for k, v in m.groupdict().items() if v}, 1.0
        if fuzzy and self.vars and len(text) >= 6:
            # «выключи музыку» на 96% похоже на «включи музыку», но означает обратное: такие пары не склеиваем
            cands = [v for v in self.vars if not _opposite(text, v)]
            best = max((difflib.SequenceMatcher(None, text, v).ratio() for v in cands), default=0)
            if best >= 0.9:
                return {}, best
        return None


# ---------------------------------------------------------------- хранилище
def _fresh_id():
    return "u-" + uuid.uuid4().hex[:8]


class Store:
    def __init__(self):
        self.lock = threading.RLock()
        self.user = []
        self.load()

    def load(self):
        self.user = read_json(STORE, {}, lambda d:isinstance(d.get("commands"),list)
                              and all(isinstance(x,dict) and x.get("id") for x in d["commands"])).get("commands", [])

    def save(self):
        with self.lock:
            write_json(STORE, {"version": 1, "commands": self.user})

    def put(self, cmd):
        cmd = self.clean(cmd)
        with self.lock:
            updated = [cmd if c["id"] == cmd["id"] else c for c in self.user]
            if cmd not in updated:
                updated.append(cmd)
            write_json(STORE, {"version":1,"commands":updated})
            self.user = updated
        return cmd

    def delete(self, cid):
        with self.lock:
            updated = [c for c in self.user if c["id"] != cid]
            write_json(STORE, {"version":1,"commands":updated})
            self.user = updated

    @staticmethod
    def clean(c):
        when = c.get("when") or {}
        return {
            "id": c.get("id") or _fresh_id(),
            "name": (c.get("name") or "Команда").strip()[:60],
            "phrases": [p.strip() for p in c.get("phrases", []) if str(p).strip()],
            "actions": [a for a in c.get("actions", []) if isinstance(a, dict) and a.get("type")],
            "confirm": bool(c.get("confirm")),
            "enabled": c.get("enabled", True) is not False,
            "when": {"proc": str(when.get("proc", "")).strip().lower(), "title": str(when.get("title", "")).strip().lower()},
            "say": str(c.get("say", "")).strip(),
        }


# ---------------------------------------------------------------- движок
class Engine:
    def __init__(self, cfg, tools, ui, speak_cb=None):
        self.cfg, self.tools, self.ui = cfg, tools, ui
        self.store = Store()
        self._cache = {}
        self.recorder = None
        self.context = None

    # ---- разбор ----
    def _phrase(self, tpl):
        p = self._cache.get(tpl)
        if p is None:
            try:
                p = self._cache[tpl] = Phrase(tpl)
            except re.error:
                log.warning("плохой шаблон фразы: %s", tpl)
                p = self._cache[tpl] = None
        return p

    def _all(self):
        off = set(self.cfg.get("cmd_packs_off") or [])
        for c in self.store.user:
            if c.get("enabled", True):
                yield "user", c
        for pk in packmod.PACKS:
            if pk["id"] in off:
                continue
            for c in pk["commands"]:
                if c["id"] not in set(self.cfg.get("cmd_disabled") or []):
                    yield pk["id"], c

    @staticmethod
    def _when_ok(when, win):
        """-> None: условия нет; True/False: подходит ли активное окно."""
        if not when:
            return None
        procs, titles = when.get("proc") or [], when.get("title") or []
        if isinstance(procs, str):
            procs = [p for p in re.split(r"[,;]", procs) if p.strip()]
        if isinstance(titles, str):
            titles = [t for t in re.split(r"[,;]", titles) if t.strip()]
        if not procs and not titles:
            return None
        p, t = win.get("proc", ""), win.get("title", "").lower()
        return any(x.strip().lower() in p for x in procs) or any(x.strip().lower() in t for x in titles)

    def find(self, clause, win=None):
        """Лучшая команда для одной части фразы -> (command, slots) | None"""
        t1 = norm(clause)
        t2 = words_to_digits(t1)
        if not t1:
            return None
        win = win if win is not None else {"proc": "", "title": ""}
        best = None
        for src, c in self._all():
            ok = self._when_ok(c.get("when"), win)
            if ok is False:
                continue
            patterns = c.get("phrases", [])
            if src != "user" and c["id"] in PHRASES and re.search("[a-z]", t1):
                patterns = [PHRASES[c["id"]], *patterns]
            for tpl in patterns:
                p = self._phrase(tpl)
                if not p:
                    continue
                if src != "user" and tpl == PHRASES.get(c["id"]) and not p.rx.fullmatch(t1):
                    continue
                m = p.match(t1) or (p.match(t2) if "{n}" in tpl else None)
                if not m:
                    continue
                slots, score = m
                key = (1 if ok else 0, 1 if src == "user" else 0, score, -sum(len(v) for v in slots.values()))
                if best is None or key > best[0]:
                    if src != "user" and tpl == PHRASES.get(c["id"]):
                        c = dict(c, name=tpl.capitalize(), say="")
                    best = (key, c, slots)
        return (best[1], best[2]) if best else None

    def split(self, text):
        t = norm(text)
        parts = [p.strip() for clause in text.split(";") for p in SPLIT.split(norm(clause)) if p and p.strip()]
        return parts or ([t] if t else [])

    def plan(self, text):
        """-> список шагов [("cmd", command, slots) | ("route", tool, args)] или None, если что-то не распознано."""
        parts = self.split(text)
        if not parts:
            return None
        win = winctl.target_window() if winctl.WIN and self._needs_window() else {"proc": "", "title": ""}
        steps = []
        for part in parts:
            if len(parts)>1 and self.context and re.fullmatch(r"(?:закрой (?:его|ее|это)|(?:сделай )?еще на \d+)",words_to_digits(part)):
                steps.append(("context",part,None))
                continue
            f = self.find(part, win)
            if f:
                steps.append(("cmd", f[0], f[1]))
                continue
            r = route(part)
            if r and r[0] != "__stop__":
                steps.append(("route", r[0], r[1]))
                continue
            return None
        return steps

    def _needs_window(self):
        return any(c.get("when") for _, c in self._all())

    # ---- выполнение ----
    def handle(self, text, cancel=None):
        """Выполнить фразу. -> (текст ответа, список (имя, арг) для плашек) или None, если команда не распознана / оставлена модели."""
        if not self.cfg.get("cmd_enabled", True):
            return None
        steps = self.plan(text)
        if not steps:
            return None
        if len(steps) == 1 and steps[0][0] == "route":
            return None                                             # обычная одиночная команда — как раньше
        said, chips = [], []
        for kind, a, b in steps:
            if cancel is not None and cancel.is_set():
                return "Отменено.", chips
            if kind=="context":
                resolved,answer = self.context.resolve(a,self.tools)
                if answer or not isinstance(resolved,tuple):
                    said.append(answer or "Уточните действие.")
                    if hasattr(cancel,"result"):
                        cancel.result = outcome("Укажите объект.",len(said)-1)
                    break
                a,b,_ = resolved
                kind = "route"
            if kind == "route":
                self.ui("addTool", a, b)
                if a=="__say__":
                    said.append(b["text"].format(t=self.cfg.get("user_title") or "сэр"))
                    if hasattr(cancel,"result"):
                        cancel.result = outcome("Укажите объект.",len(said)-1)
                    break
                if self.context:
                    self.context.before(a,b,self.tools)
                if a=="close_previous":
                    r=self.context.close(self.tools)
                    if hasattr(cancel,"result"):
                        cancel.result=outcome(r,len(said))
                else:
                    r=self.tools.call(a,b)
                if r is None:
                    r = self.tools.t("Не нашёл, что открыть.", "Could not find it.")
                said.append(str(r))
                if outcome(r).status != "success":
                    if hasattr(cancel,"result") and cancel.result.status=="success":
                        cancel.result=outcome(r,len(said)-1)
                    break
                continue
            res = self.run_command(a, b, chips_cb=lambda n, v: self.ui("addTool", n, v), cancel=cancel)
            if res is None:                                         # пользователь отказал
                if hasattr(cancel,"result"):
                    cancel.result = outcome("Отменено.")
                said.append(self.tools.t("Отменено.", "Cancelled."))
                break
            said.append(res)
            if outcome(res).status != "success":
                break
        text_out = " ".join(s for s in said if s).strip()
        if hasattr(cancel,"result") and cancel.result.status=="partial":
            text_out = "Выполнено частично. " + text_out
            cancel.result.message = text_out
        return text_out or self.tools.t("Готово.", "Done."), chips

    @staticmethod
    def describe(cmd, slots, english=False):
        lines = []
        for a in cmd.get("actions", []):
            a = Engine.subst(a, slots)
            t = a["type"]
            if english:
                detail = {"power":"op","cmd":"command","launch":"target","open_url":"url",
                          "type":"text","hotkey":"keys","play_youtube":"query"}.get(t)
                lines.append(t.replace("_", " ").capitalize() + (": " + str(a.get(detail, "")) if detail else ""))
                continue
            lines.append({"power": lambda: {"shutdown": "Выключить компьютер", "restart": "Перезагрузить компьютер", "sleep": "Спящий режим",
                                            "logoff": "Выйти из системы", "lock": "Заблокировать", "cancel": "Отменить выключение"}.get(a.get("op"), a.get("op")),
                          "cmd": lambda: "Консоль: " + str(a.get("command", ""))[:120],
                          "launch": lambda: "Запустить: " + str(a.get("target", "")),
                          "open_url": lambda: "Открыть: " + str(a.get("url", "")),
                          "type": lambda: "Напечатать: " + str(a.get("text", ""))[:60],
                          "hotkey": lambda: "Клавиши: " + str(a.get("keys", "")),
                          "click": lambda: f"Клик ({a.get('x')}, {a.get('y')})",
                          "play_youtube": lambda: "Включить на ютубе: " + str(a.get("query", "")),
                          }.get(t, lambda: t)())
        return f"«{cmd.get('name', '')}»:\n• " + "\n• ".join(lines) if lines else cmd.get("name", "")

    def is_danger(self, cmd):
        if cmd.get("confirm") or cmd.get("danger"):
            return True
        return any(a.get("type") == "power" and a.get("op") in ("shutdown", "restart", "sleep", "logoff") for a in cmd.get("actions", []))

    @staticmethod
    def subst(action, slots):
        a = copy.copy(action)
        for k, v in list(a.items()):
            if isinstance(v, str):
                for sk, sv in slots.items():
                    v = v.replace("{" + sk + "}", sv)
                a[k] = v
        return a

    def run_command(self, cmd, slots, chips_cb=None, cancel=None, force=False):
        """Выполнить команду. -> фраза-ответ, None если пользователь отказал."""
        slots = slots or {}
        if cancel is not None and cancel.is_set():
            return "Отменено."
        if (self.is_danger(cmd) and (self.cfg.get("cmd_confirm_danger", True) or cmd.get("confirm"))) and not force:
            if not self.tools.confirm(self.describe(cmd, slots, self.cfg.get("ui_language") == "en"), True, "action"):
                return None
        if chips_cb:
            chips_cb("command", {"name": cmd.get("name", "")})
        out = []
        if not cmd.get("actions") and not cmd.get("say"):
            return "Нет действий для выполнения."
        for act in cmd.get("actions", []):
            if cancel is not None and cancel.is_set():
                return "Отменено."
            action = self.subst(act, slots)
            if action.get("type") == "wait" and cancel is not None:
                if cancel.wait(max(0, min(30,float(action.get("seconds",1))))):
                    return "Отменено."
                continue
            r = self.run_action(action)
            if cancel is not None and cancel.is_set():
                return "Отменено."
            if r and outcome(r).status != "success":
                if hasattr(cancel,"result") and cancel.result.status=="success":
                    cancel.result = outcome(r,len(out))
                return r
            if r:
                out.append(str(r))
        if cmd.get("say"):
            return self.subst({"s": cmd["say"]}, slots)["s"]
        if cmd.get("name") and not out:
            return self.tools.t("Готово.", "Done.")
        return " ".join(out[-2:]) if out else self.tools.t("Готово.", "Done.")

    def run_action(self, a):
        """Одно действие -> короткая фраза результата (или пусто)."""
        t, tl = a["type"], self.tools
        try:
            if t == "wait":
                time.sleep(max(0.0, min(30.0, float(a.get("seconds", 1)))))
                return ""
            if t == "speak":
                return str(a.get("text", ""))
            if t == "launch":
                return tl.call("open_target", {"name": a.get("target", ""), "hint": "app"}) or tl.t(f"Не нашёл {a.get('target')}.", "Not found.")
            if t == "open_url":
                return tl.call("open_url", {"url": a.get("url", "")})
            if t == "search":
                return tl.call("web_search", {"query": a.get("query", ""), "engine": a.get("engine", "google")})
            if t == "play_youtube":
                return tl.call("play_youtube", {"query": a.get("query", "")})
            if t == "play_music":
                return tl.call("play_music", {"query": a.get("query", "")})
            if t == "volume":
                return tl.call("set_volume", {"level": a.get("level", 50)})
            if t == "mute":
                return tl.call("set_mute", {"muted": bool(a.get("muted", True))})
            if t == "media":
                return tl.call("media_control", {"action": a.get("action", "play_pause")})
            if t == "hotkey":
                return tl.call("hotkey", {"keys": a.get("keys", "")})
            if t == "type":
                txt = a.get("text", "")
                if a.get("stem"):
                    txt = stem_names(txt)
                return tl.call("type_text", {"text": txt, "raw": True})
            if t == "click":
                return tl.call("mouse_click", {"x": a.get("x", 0), "y": a.get("y", 0), "button": a.get("button", "left"),
                                               "double": bool(a.get("double")), "raw": True})
            if t == "scroll":
                return tl.call("scroll_screen", {"amount": a.get("amount", -5), "raw": True})
            if t == "cmd":
                return tl.call("run_command", {"command": a.get("command", "")})
            if t == "power":
                return tl.call("power", {"op": a.get("op", "lock"), "confirmed": True})
            if t == "window":
                return tl.call("window_control", {"op": a.get("op", "minimize")})
            if t == "focus":
                return tl.call("focus_window", {"name": a.get("name", "")})
            return tl.t(f"Неизвестное действие «{t}».", f"Unknown action {t}.")
        except Exception as e:
            log.exception("действие %s", t)
            return tl.t(f"Не получилось: {e}", f"Failed: {e}")

    # ---- для интерфейса ----
    def state(self):
        off, dis = set(self.cfg.get("cmd_packs_off") or []), set(self.cfg.get("cmd_disabled") or [])
        packs = [{"id": p["id"], "name": p["name"], "desc": p["desc"], "on": p["id"] not in off,
                  "commands": [{"id": c["id"], "name": c["name"], "phrases": c["phrases"], "on": c["id"] not in dis,
                                "danger": bool(c.get("danger")), "when": bool(c.get("when"))} for c in p["commands"]]}
                 for p in packmod.PACKS]
        if self.cfg.get("ui_language") == "en":
            for pack in packs:
                pack["name"] = PACK_NAMES[pack["id"]]
                for cmd in pack["commands"]:
                    phrase = PHRASES[cmd["id"]]
                    cmd.update(name=phrase.capitalize(), phrases=[phrase])
                pack["desc"] = " · ".join(c["name"] for c in pack["commands"][:3])
        return {"packs": packs, "user": self.store.user, "recording": bool(self.recorder and self.recorder.active)}

    def test(self, text):
        """Что произойдёт на эту фразу (без выполнения)."""
        parts = self.split(text)
        if not parts:
            return []
        win = winctl.target_window() if winctl.WIN else {"proc": "", "title": ""}
        out = []
        for part in parts:
            if len(parts)>1 and re.fullmatch(r"(?:закрой (?:его|ее|это)|(?:сделай )?еще на \d+)",words_to_digits(part)):
                out.append({"part":part,"kind":"builtin","name":"По результату предыдущего шага",
                            "slots":{},"actions":[],"danger":part.startswith("закрой")})
                continue
            f = self.find(part, win)
            if f:
                c, slots = f
                acts = [self.describe({"actions": [a], "name": ""}, slots, self.cfg.get("ui_language") == "en").replace("«»:\n• ", "") for a in c.get("actions", [])]
                out.append({"part": part, "kind": "command", "name": c["name"], "slots": slots, "actions": acts, "danger": self.is_danger(c)})
                continue
            r = route(part)
            if r and r[0] != "__stop__":
                out.append({"part": part, "kind": "builtin", "name": r[0], "slots": r[1], "actions": [], "danger": False})
            else:
                out.append({"part": part, "kind": "model", "name": "", "slots": {}, "actions": [], "danger": False})
        return out
