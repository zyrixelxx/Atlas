"""Мелкие помощники: транслит, поиск имени, нарезка речи на фразы."""
import difflib
import re

_TR = dict(zip("абвгдезийклмнопрстуфхъыьэ",
               ["a", "b", "v", "g", "d", "e", "z", "i", "y", "k", "l", "m", "n", "o",
                "p", "r", "s", "t", "u", "f", "h", "", "y", "", "e"]))
_TR.update({"ж": "zh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch", "ю": "yu", "я": "ya", "ё": "e"})


def translit(s):
    s = s.lower().replace("дж", "j")
    return "".join(_TR.get(ch, ch) for ch in s)


def norm(text):
    t = text.lower().replace("ё", "е")
    t = re.sub(r"[^\w\s\-%.:/]", " ", t, flags=re.U)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def has_cyrillic(text, ratio=0.3):
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return False
    cyr = sum(1 for c in letters if "а" <= c.lower() <= "я" or c.lower() == "ё")
    return cyr / len(letters) >= ratio


def _sim(a, b):
    return difflib.SequenceMatcher(None, a, b).ratio()


def name_variants(name):
    n = norm(name)
    return {n, translit(n)} | ({"джарвис", "жарвис", "jarvis"} if translit(n) == "jarvis" else set())


def strip_name(text, name):
    """Ищет имя ассистента в начале/конце фразы. Возвращает (найдено, остаток)."""
    words = text.split()
    if not words:
        return False, text
    variants = name_variants(name)
    cand = list(range(min(4, len(words)))) + [len(words) - 1, len(words) - 2]
    for i in cand:
        if i < 0 or i >= len(words):
            continue
        w = norm(words[i])
        if not w:
            continue
        if any(_sim(w, v) >= 0.72 or _sim(translit(w), translit(v)) >= 0.78 for v in variants):
            rest = " ".join(words[:i] + words[i + 1:]).strip(" ,.!?-—")
            return True, rest
    return False, text


EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200d]")


def speech_clean(text):
    """Оставляет только то, что нужно произносить: без кода, команд, ссылок, путей, разметки."""
    text = re.sub(r"<(think|thinking|reasoning)>.*?(</\1>|$)|<tool_call>.*?(</tool_call>|$)", " ", text, flags=re.S)
    text = re.sub(r"```.*?(```|$)", " ", text, flags=re.S)
    text = re.sub(r"`[^`]*`?", " ", text)
    text = re.sub(r"\{[^{}]*\"(?:name|arguments|command)\"[^{}]*\}", " ", text)
    text = re.sub(r"https?://\S+|www\.\S+", " ", text)
    text = re.sub(r"\b[A-Za-z]:\\[^\s,;]*", " ", text)
    text = re.sub(r"^\s*(?:\$|PS [^>\n]*>|>>>|[A-Za-z]:\\[^>\n]*>)\s.*$", " ", text, flags=re.M)
    text = re.sub(r"^\s*\|.*\|\s*$", " ", text, flags=re.M)
    text = re.sub(r"[*_#>~|]+", "", text)
    text = re.sub(r"^\s*[-•]\s+", "", text, flags=re.M)
    text = EMOJI.sub("", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


class SpeechChunker:
    """Режет поток текста на законченные фразы, чтобы озвучка начиналась сразу."""
    END = re.compile(r"(.+?[.!?…]+[\"')»]?)(\s+|$)|(.+?\n)", re.S)

    SOFT = re.compile(r"[,;:—–]\s")

    def __init__(self, min_len=14, soft_len=60):
        self.buf = ""
        self.min_len = min_len
        self.soft_len = soft_len
        self.emitted = False       # уже отдавали первую фразу

    def feed(self, tok):
        self.buf += tok
        out = []
        if "```" in self.buf:
            if self.buf.count("```") % 2 == 1:      # внутри блока кода — ждём закрытия
                return out
            self.buf = re.sub(r"```.*?```", " ", self.buf, flags=re.S)
        if self.buf.count("`") % 2 == 1:             # незакрытый `inline`
            return out
        while True:
            m = self.END.match(self.buf)
            if not m:
                break
            s = m.group(0)
            if len(s.strip()) < self.min_len and len(self.buf) > len(s):
                if not self.END.match(self.buf, len(s)):
                    break
            if not m.group(2) and not m.group(3) and m.end() >= len(self.buf):
                break
            self.buf = self.buf[m.end():]
            s = speech_clean(s)
            if s:
                out.append(s)
                self.emitted = True
        # первая фраза длинная и без точки — отдаём по запятой, чтобы голос начался раньше
        if not self.emitted and len(self.buf) >= self.soft_len and "`" not in self.buf:
            cut = [m.end() for m in self.SOFT.finditer(self.buf) if m.end() >= 30]
            if cut:
                s = speech_clean(self.buf[:cut[-1]])
                self.buf = self.buf[cut[-1]:]
                if s:
                    out.append(s)
                    self.emitted = True
        return out

    def flush(self):
        s = speech_clean(self.buf)
        self.buf = ""
        return [s] if s else []


class StreamParser:
    """Потоково делит ответ модели на: text (читаем и показываем), think (рассуждения — только показываем
    свёрнуто, не озвучиваем), tool (вызовы функций текстом <tool_call>).
    hold=True — для моделей, которые пишут рассуждения и закрывают их </think> без открывающего тега:
    пока не увидели </think>, текст придерживаем (до hold_limit символов)."""
    TAGS = {"<think>": ("think", "</think>"), "<thinking>": ("think", "</thinking>"),
            "<reasoning>": ("think", "</reasoning>"), "<tool_call>": ("tool", "</tool_call>")}

    def __init__(self, hold=False, hold_limit=3000):
        self.mode, self.close = "text", ""
        self.buf, self.held = "", ""
        self.hold, self.limit = hold, hold_limit

    @staticmethod
    def _tail(s, tags):
        n = 0
        for t in tags:
            for k in range(min(len(t) - 1, len(s)), 0, -1):
                if s.endswith(t[:k]):
                    n = max(n, k)
                    break
        return n

    def _text(self, t, out):
        if not t:
            return
        if self.hold:
            self.held += t
            if len(self.held) > self.limit:
                out.append(("text", self.held))
                self.held, self.hold = "", False
        else:
            out.append(("text", t))

    def feed(self, s):
        self.buf += s
        out = []
        while self.buf:
            if self.mode == "text":
                pos = [(self.buf.find(t), t) for t in self.TAGS if self.buf.find(t) >= 0]
                if self.hold:
                    comb = self.held + self.buf
                    j = comb.find("</think>")
                    if j >= 0 and (not pos or j < len(self.held) + min(p for p, _ in pos)):
                        out.append(("think", comb[:j]))
                        self.buf, self.held, self.hold = comb[j + 8:], "", False
                        continue
                if pos:
                    i, tag = min(pos)
                    self._text(self.buf[:i], out)
                    self.mode, self.close = self.TAGS[tag][0], self.TAGS[tag][1]
                    self.buf = self.buf[i + len(tag):]
                    continue
                tags = list(self.TAGS) + (["</think>"] if self.hold else [])
                k = self._tail(self.buf, tags)
                self._text(self.buf[:len(self.buf) - k], out)
                self.buf = self.buf[len(self.buf) - k:]
                break
            else:
                j = self.buf.find(self.close)
                if j >= 0:
                    out.append((self.mode, self.buf[:j]))
                    self.buf = self.buf[j + len(self.close):]
                    self.mode = "text"
                    continue
                k = self._tail(self.buf, [self.close])
                if len(self.buf) - k:
                    out.append((self.mode, self.buf[:len(self.buf) - k]))
                self.buf = self.buf[len(self.buf) - k:]
                break
        return out

    def flush(self):
        out = []
        if self.mode == "text":
            self._text(self.buf, out)
            if self.held:
                out.append(("text", self.held))
        elif self.buf:
            out.append((self.mode, self.buf))
        self.buf, self.held = "", ""
        return out


# Рассуждения «обычным текстом» без тегов: «Okay, the user is asking…», «Хм, пользователь спрашивает…».
# Нормальный ответ ассистента так не начинается никогда.
_LEAD = re.compile(
    r"^\s*(?:"
    r"(?:okay|ok|alright|hmm+|so|well|wait)[,.!]?\s+(?:so\s+)?(?:the user|they|i need|i should|i have to|let me|let's|first)|"
    r"the user (?:is|has|just|said|asked|wants|greeted|wrote|says|asks)|"
    r"let me (?:think|figure|see|check|start|break|recall|analy)|let's (?:see|think|break|figure)|"
    r"i need to (?:figure|think|answer|respond|understand|determine|recall)|"
    r"(?:хм+|так|итак|хорошо|ладно|окей|ну)[,.!]?\s+(?:пользовател|мне нужно|нужно|надо|давай(?:те)? подума|посмотрим|сначала)|"
    r"пользовател\w+\s+(?:спрашивает|просит|хочет|написал|сказал|поздоровал|интересуется|задал|пишет|говорит)|"
    r"мне (?:нужно|надо) (?:ответить|понять|определить|подумать|вспомнить|разобраться)|"
    r"тон:|(?:нужно|надо) (?:ответить|проверить|обратиться|учесть)|в (?:задании|правилах|инструкции)\b|"
    r"(?:хорошо|ладно|так|итак)[,.!]?\s+(?:мне|я должен|я должна|начн|проверю)|"
    r"сначала (?:мне )?(?:нужно|надо|стоит) (?:понять|подумать|вспомнить|разобраться)"
    r")", re.I)


# Слова-«следы» рассуждения о правилах и о запросе: один абзац с двумя такими словами — это мысли, а не ответ.
_META = re.compile(
    r"пользовател|в правилах|по правилам|правила\b|системн\w+ (?:промпт|сообщени)|инструкци|ответ на русском|"
    r"обращаться как|тон должен|нужно ответить|надо ответить|мне нужно|нужно проверить|сначала проверю|"
    r"\bthe user\b|system prompt|\bthe rules\b|according to the rules", re.I)


def looks_meta(par):
    """Абзац — рассуждение о задаче, а не реплика ассистента."""
    if "no_think" in par or _LEAD.match(par):
        return True
    return len({m.group(0).lower() for m in _META.finditer(par)}) >= 2


class ReasoningGuard:
    """Страховка: если ответ начинается как внутреннее рассуждение без тегов — это «think» (не озвучиваем).
    Модели, которые не умеют отключать рассуждения, пишут их несколькими абзацами подряд, поэтому после
    каждого абзаца-рассуждения следующий абзац проверяется заново (до `rechecks` раз), а не принимается
    на веру. Обычный ответ, который с первого абзаца нормальный, идёт потоком без задержек."""

    def __init__(self, probe=45, rechecks=12):
        self.state, self.buf, self.probe = "probe", "", probe
        self.rechecks = rechecks
        self.thought = ""                      # накопленные рассуждения (на случай, если ответа так и не будет)
        self.leaked = False                    # были ли вообще рассуждения без тегов

    def _think(self, chunk):
        self.thought += chunk
        return [("think", chunk)] if chunk else []

    def feed(self, text):
        if self.state == "pass":
            return [("text", text)]
        self.buf += text
        if self.state == "probe":
            if len(self.buf) < self.probe and "\n" not in self.buf:
                return []
            if _LEAD.match(self.buf):
                self.state, self.leaked = "think", True
            else:
                self.state, out, self.buf = "pass", [("text", self.buf)], ""
                return out
        out = []
        while True:
            i = self.buf.find("\n\n")
            if self.state == "think":
                if i < 0:
                    keep = "\n" if self.buf.endswith("\n") else ""     # возможная половина «\n\n»
                    chunk, self.buf = self.buf[:len(self.buf) - len(keep)], keep
                    return out + self._think(chunk)
                out += self._think(self.buf[:i])
                self.buf = self.buf[i + 2:].lstrip("\n")
                self.state = "recheck" if self.rechecks > 0 else "pass"
                self.rechecks -= 1
                if self.state == "pass":
                    rest, self.buf = self.buf, ""
                    return out + ([("text", rest)] if rest else [])
            else:                                                  # recheck: ждём конца абзаца целиком
                if i < 0:
                    return out
                par, self.buf = self.buf[:i], self.buf[i + 2:].lstrip("\n")
                if looks_meta(par):
                    out += self._think(par)
                    self.rechecks -= 1
                    if self.rechecks < 0:
                        self.state = "pass"
                        rest, self.buf = self.buf, ""
                        return out + ([("text", rest)] if rest else [])
                else:
                    self.state = "pass"
                    rest, self.buf = self.buf, ""
                    return out + [("text", par + ("\n\n" + rest if rest else ""))]

    def flush(self):
        out, b, self.buf = [], self.buf, ""
        if not b:
            return out
        if self.state == "probe":
            return [("text", b)] if not _LEAD.match(b) else self._think(b)
        if self.state == "recheck" and not looks_meta(b):
            return [("text", b)]
        return self._think(b)
