"""Инструменты ассистента: громкость, приложения, браузер, погода, консоль и т.д."""
import ctypes
import datetime
import difflib
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import webbrowser
from pathlib import Path

import requests

from . import winctl
from .tasks import outcome
from .chatlog import chatlog
from .config import BASE
from .files import FILE_SCHEMAS, FileOps
from .sources import SOURCE_SCHEMAS, Sources
from .util import translit
from .web import WEB_SCHEMAS, WebOps

WIN = sys.platform == "win32"
NO_WINDOW = 0x08000000 if WIN else 0

# ---------- сайты и приложения ----------
SITES = {
    "ютуб": "https://www.youtube.com", "youtube": "https://www.youtube.com",
    "гугл": "https://www.google.com", "google": "https://www.google.com",
    "гитхаб": "https://github.com", "github": "https://github.com",
    "вк": "https://vk.com", "вконтакте": "https://vk.com", "vk": "https://vk.com",
    "яндекс": "https://ya.ru", "yandex": "https://ya.ru",
    "почта": "https://mail.google.com", "gmail": "https://mail.google.com", "джимейл": "https://mail.google.com",
    "твитч": "https://www.twitch.tv", "twitch": "https://www.twitch.tv",
    "нетфликс": "https://www.netflix.com", "netflix": "https://www.netflix.com",
    "реддит": "https://www.reddit.com", "reddit": "https://www.reddit.com",
    "википедия": "https://ru.wikipedia.org", "wikipedia": "https://wikipedia.org",
    "чат gpt": "https://chatgpt.com", "chatgpt": "https://chatgpt.com", "клод": "https://claude.ai", "claude": "https://claude.ai",
    "телеграм веб": "https://web.telegram.org", "карты": "https://www.google.com/maps",
    "переводчик": "https://translate.google.com", "диск": "https://drive.google.com",
}

_FILLER_RE = re.compile(r"^(?:(?:ну|вот|там|типа|допустим|например|скажем|давай|давайте|пожалуйста|плиз|какую нибудь|какую-нибудь|"
                        r"что нибудь|что-нибудь|мне|нам|вот эту|эту|песню|трек|композицию|группы|группу|исполнителя|от)\s+)+", re.I)


def clean_query(q):
    """Убирает из начала поискового запроса слова-паразиты («допустим», «ну», «пожалуйста»…)."""
    q = (q or "").strip()
    prev = None
    while prev != q:
        prev = q
        q = _FILLER_RE.sub("", q).strip()
    return re.sub(r"\s+(?:пожалуйста|плиз)$", "", q, flags=re.I).strip()


def _case_variants(n):
    """«википедию» → «википедия», «почту» → «почта», «карты» без изменений."""
    out = [n]
    for end, rep in (("ю", "я"), ("у", "а"), ("ой", "а"), ("ы", "а")):
        if n.endswith(end) and len(n) > 3:
            out.append(n[:-len(end)] + rep)
    return out

SEARCH = {
    "google": "https://www.google.com/search?q={}", "youtube": "https://www.youtube.com/results?search_query={}",
    "yandex": "https://yandex.ru/search/?text={}", "wikipedia": "https://ru.wikipedia.org/w/index.php?search={}",
    "github": "https://github.com/search?q={}", "maps": "https://www.google.com/maps/search/{}",
}
# "!" — запускать напрямую (системная утилита), иначе — сначала искать ярлык в меню «Пуск»
APP_ALIASES = {
    "блокнот": "!notepad", "notepad": "!notepad", "калькулятор": "!calc", "calculator": "!calc", "calc": "!calc",
    "пейнт": "!mspaint", "пэйнт": "!mspaint", "paint": "!mspaint", "проводник": "!explorer", "explorer": "!explorer",
    "диспетчер задач": "!taskmgr", "task manager": "!taskmgr", "командная строка": "!cmd", "cmd": "!cmd",
    "консоль": "!cmd", "терминал": "!wt", "terminal": "!wt", "powershell": "!powershell", "пауэршелл": "!powershell",
    "параметры": "!ms-settings:", "настройки": "!ms-settings:", "settings": "!ms-settings:",
    "панель управления": "!control", "control panel": "!control", "ножницы": "!snippingtool",
    "браузер": "@browser", "browser": "@browser",
    "хром": "chrome", "гугл хром": "chrome", "chrome": "chrome", "файрфокс": "firefox", "firefox": "firefox",
    "эдж": "edge", "edge": "edge", "дискорд": "discord", "стим": "steam", "ворд": "word", "эксель": "excel",
    "пауэрпоинт": "powerpoint", "обс": "obs", "спотифай": "spotify", "телеграм": "telegram", "телега": "telegram",
    "вскод": "visual studio code", "код": "visual studio code", "vscode": "visual studio code",
    # мессенджеры и звонки
    "телеграмм": "telegram", "telegram": "telegram", "тг": "telegram", "вацап": "whatsapp", "ватсап": "whatsapp",
    "вотсап": "whatsapp", "whatsapp": "whatsapp", "discord": "discord", "вайбер": "viber", "viber": "viber",
    "скайп": "skype", "skype": "skype", "зум": "zoom", "zoom": "zoom", "тимс": "teams", "тимз": "teams", "teams": "teams",
    # игры и музыка
    "steam": "steam", "эпик геймс": "epic games launcher", "epic games": "epic games launcher", "эпик": "epic games launcher",
    "батлнет": "battle.net", "battle.net": "battle.net", "spotify": "spotify", "яндекс музыка": "яндекс музыка",
    "влс": "vlc media player", "vlc": "vlc media player", "плеер": "vlc media player",
    # работа и творчество
    "ноушен": "notion", "notion": "notion", "обсидиан": "obsidian", "obsidian": "obsidian", "фигма": "figma", "figma": "figma",
    "фотошоп": "adobe photoshop", "photoshop": "adobe photoshop", "блендер": "blender", "blender": "blender",
    "пайчарм": "pycharm", "pycharm": "pycharm", "капкут": "capcut", "capcut": "capcut", "давинчи": "davinci resolve",
    "аутлук": "outlook", "outlook": "outlook", "ворд пад": "wordpad", "7зип": "7-zip file manager", "7zip": "7-zip file manager",
    # настройки и системные утилиты Windows ("!" — запуск напрямую)
    "блютуз": "!ms-settings:bluetooth", "bluetooth": "!ms-settings:bluetooth",
    "вайфай": "!ms-settings:network-wifi", "wifi": "!ms-settings:network-wifi", "вай фай": "!ms-settings:network-wifi",
    "настройки звука": "!ms-settings:sound", "настройки экрана": "!ms-settings:display", "ночной свет": "!ms-settings:nightlight",
    "центр обновления": "!ms-settings:windowsupdate", "удаление программ": "!ms-settings:appsfeatures",
    "автозагрузка": "!ms-settings:startupapps", "хранилище": "!ms-settings:storagesense", "электропитание": "!ms-settings:powersleep",
    "принтеры": "!ms-settings:printers", "персонализация": "!ms-settings:personalization",
    "диспетчер устройств": "!devmgmt.msc", "управление дисками": "!diskmgmt.msc", "службы": "!services.msc",
    "очистка диска": "!cleanmgr", "монитор ресурсов": "!resmon", "сведения о системе": "!msinfo32",
    "брандмауэр": "!wf.msc", "планировщик заданий": "!taskschd.msc", "просмотр событий": "!eventvwr.msc",
    # папки пользователя
    "загрузки": "!shell:Downloads", "документы": "!shell:Personal", "картинки": "!shell:My Pictures",
    "папка видео": "!shell:My Video", "папка музыка": "!shell:My Music", "корзина": "!shell:RecycleBinFolder",
}
# Если приложение не найдено в меню «Пуск» — открываем веб-версию (и говорим об этом).
APP_WEB = {
    "telegram": "https://web.telegram.org", "discord": "https://discord.com/app", "whatsapp": "https://web.whatsapp.com",
    "spotify": "https://open.spotify.com", "teams": "https://teams.microsoft.com", "skype": "https://web.skype.com",
    "notion": "https://www.notion.so", "figma": "https://www.figma.com", "outlook": "https://outlook.live.com",
    "яндекс музыка": "https://music.yandex.ru",
}
HOTKEY_CODES = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "tab": 0x09, "enter": 0x0D, "esc": 0x1B,
                "f4": 0x73, "f5": 0x74, "space": 0x20}
MEDIA_KEYS = {"play_pause": 0xB3, "next": 0xB0, "prev": 0xB1, "stop": 0xB2,
              "vol_up": 0xAF, "vol_down": 0xAE, "mute": 0xAD}
DANGEROUS = re.compile(r"(format\s+[a-z]:|rd\s+/s|rmdir\s+/s|del\s+/[sfq]|rm\s+-rf|remove-item.*-recurse|diskpart|"
                       r"shutdown|reg\s+delete|bcdedit|cipher\s+/w|mkfs|dd\s+if=)", re.I)


def _press(keys):
    if not WIN:
        raise RuntimeError("доступно только в Windows")
    codes = []
    for k in keys.lower().split("+"):
        k = k.strip()
        codes.append(HOTKEY_CODES.get(k) or (ord(k.upper()) if len(k) == 1 else None))
    if None in codes:
        raise ValueError(f"неизвестная клавиша в «{keys}»")
    u = ctypes.windll.user32
    for c in codes:
        u.keybd_event(c, 0, 0, 0)
    for c in reversed(codes):
        u.keybd_event(c, 0, 2, 0)


def _media(key_name, times=1):
    if not WIN:
        raise RuntimeError("доступно только в Windows")
    u = ctypes.windll.user32
    for _ in range(times):
        u.keybd_event(MEDIA_KEYS[key_name], 0, 0, 0)
        u.keybd_event(MEDIA_KEYS[key_name], 0, 2, 0)


def _endpoint():
    from ctypes import POINTER, cast
    from comtypes import CLSCTX_ALL, CoInitialize
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
    try:
        CoInitialize()
    except Exception:
        pass
    dev = AudioUtilities.GetSpeakers()
    if hasattr(dev, "EndpointVolume"):
        return dev.EndpointVolume
    iface = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return cast(iface, POINTER(IAudioEndpointVolume))


from .information import Information
from .reminders import Reminders


class Tools(Information, Reminders):
    def __init__(self, cfg, confirm_cb, ui_cb, memory=None, secrets=None):
        self.cfg = cfg
        self.task = None
        self.on_change = None
        self._cache = {}
        self.memory = memory
        self.files = FileOps(cfg, lambda text, danger=False: confirm_cb(text, danger, "file"), ui_cb)
        self.web = WebOps(cfg, secrets, ui_cb)
        self.sources = Sources(cfg, secrets, ui_cb)
        self.scheduler = None             # Scheduler, подставляется из main.py
        self.confirm = confirm_cb         # (command) -> bool
        self.ui = ui_cb
        self._lnk = None
        self.user_apps = self._load_user_apps()

    # --- служебное ---
    def t(self, ru, en):
        return ru if self.cfg["language"] == "ru" else en

    @property
    def title(self):
        return self.cfg["user_title"] or ""

    def _sir(self):
        return (", " + self.title) if self.title else ""

    def _load_user_apps(self):
        p = BASE / "apps.json"
        if not p.exists():
            try:
                p.write_text(json.dumps({"пример": "C:\\Path\\To\\App.exe"}, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception:
                pass
            return {}
        try:
            return {k.lower(): v for k, v in json.loads(p.read_text(encoding="utf-8")).items()}
        except Exception:
            return {}

    def call(self, name, args):
        started = time.monotonic()
        task = self.task
        if task and task.is_set():
            return "Отменено."
        if task:
            self.ui("step", task.steps + 1, name)
        ttl = {"get_rate":900, "get_weather":300, "news_brief":120}.get(name,0)
        key = (name, self.cfg.get("city"), self.cfg.get("language"), json.dumps(args,sort_keys=True))
        cacheable = ttl and not args.get("open") and not self.cfg.get("private")
        if cacheable and self._cache.get(key,(0,))[0] > started:
            res = self._cache[key][1]
        else:
            before = self.files.undo[-1] if self.files.undo else None
            res = self._call(name,args)
            if self.on_change and self.files.undo and self.files.undo[-1] is not before:
                self.on_change(self.files.undo[-1])
            if cacheable and res and outcome(res).status=="success":
                if len(self._cache)>=64:
                    self._cache.pop(next(iter(self._cache)))
                self._cache[key] = started+ttl,res
        elapsed = time.monotonic()-started
        if task:
            if task.is_set():
                return "Отменено."
            task.timings[f"step_{task.steps+1}_{name}"] = elapsed
            task.result = outcome(res,task.steps)
            task.result.data = {"tool": name}
            if task.result.status=="success":
                task.steps += 1
                if name in ("get_weather","set_timer","list_timers","system_info","list_dir","search_files","find_files"):
                    self.ui("card",name,str(res)[:900])
        chatlog.tool(name,args,res,elapsed)
        return res

    def _call(self, name, args):
        fn = getattr(self, "tool_" + name, None) or getattr(self.files, "tool_" + name, None) or getattr(self.web, "tool_" + name, None) \
            or getattr(self.sources, "tool_" + name, None)
        if not fn:
            return self.t(f"Неизвестная функция {name}.", f"Unknown function {name}.")
        try:
            return fn(**(args or {}))
        except TypeError as e:
            return self.t(f"Неверные аргументы: {e}", f"Bad arguments: {e}")
        except Exception as e:
            return self.t(f"Не получилось: {e}", f"Failed: {e}")

    # --- громкость ---
    def _get_vol(self):
        return round(_endpoint().GetMasterVolumeLevelScalar() * 100)

    def tool_set_volume(self, level):
        level = max(0, min(100, int(float(level))))
        try:
            _endpoint().SetMasterVolumeLevelScalar(level / 100, None)
        except Exception:
            _media("vol_down", 50)
            _media("vol_up", level // 2)
        if abs(self._get_vol()-level)>1:
            return "Не удалось подтвердить громкость."
        return self.t(f"Громкость {level} процентов{self._sir()}.", f"Volume set to {level} percent.")

    def tool_change_volume(self, delta):
        delta = int(float(delta))
        try:
            ep = _endpoint()
            cur = round(ep.GetMasterVolumeLevelScalar() * 100)
            new = max(0, min(100, cur + delta))
            ep.SetMasterVolumeLevelScalar(new / 100, None)
        except Exception:
            _media("vol_up" if delta > 0 else "vol_down", max(1, abs(delta) // 2))
            return self.t("Отправлена команда громкости.", "Volume command sent.")
        if abs(self._get_vol()-new)>1:
            return "Не удалось подтвердить громкость."
        return self.t(f"Громкость {new} процентов{self._sir()}.", f"Volume {new} percent.")

    def tool_set_mute(self, muted):
        muted = muted if isinstance(muted, bool) else str(muted).lower() in ("true", "1", "yes", "да")
        try:
            ep = _endpoint()
            ep.SetMute(1 if muted else 0, None)
        except Exception:
            if self._muted_state() != muted:
                _media("mute")
        if bool(_endpoint().GetMute()) != muted:
            return "Не удалось подтвердить состояние звука."
        return self.t("Звук выключен." if muted else "Звук включён.", "Muted." if muted else "Unmuted.")

    def _muted_state(self):
        try:
            return bool(_endpoint().GetMute())
        except Exception:
            return False

    def tool_media_control(self, action):
        if action not in ("play_pause", "next", "prev", "stop"):
            return self.t("Неизвестное действие.", "Unknown action.")
        _media(action)
        return self.t("Команда отправлена.", "Command sent.")

    def tool_hotkey(self, keys):
        if WIN:
            winctl.focus_target()
            winctl.key_combo(keys)
        else:
            _press(keys)
        return self.t("Команда отправлена.", "Command sent.")

    def tool_lock_screen(self):
        if WIN:
            ctypes.windll.user32.LockWorkStation()
        return self.t("Компьютер заблокирован.", "Locked.")

    # --- браузер ---
    def tool_open_url(self, url):
        if not re.match(r"^[a-z]+://", url):
            url = "https://" + url
        webbrowser.open_new_tab(url)
        return self.t("Открываю.", "Opening.")

    def tool_web_search(self, query, engine="google"):
        tpl = SEARCH.get(engine, SEARCH["google"])
        webbrowser.open_new_tab(tpl.format(urllib.parse.quote_plus(query)))
        return self.t(f"Ищу «{query}».", f"Searching “{query}”.")

    # --- приложения ---
    def _scan_lnk(self):
        if self._lnk is not None:
            return self._lnk
        idx = {}
        roots = [os.environ.get("ProgramData", ""), os.environ.get("APPDATA", "")]
        for r in roots:
            base = Path(r) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
            if base.exists():
                for p in base.rglob("*.lnk"):
                    idx.setdefault(p.stem.lower(), str(p))
        self._lnk = idx
        return idx

    def _find_lnk(self, name):
        idx = self._scan_lnk()
        if not idx:
            return None
        cands = {name.lower(), translit(name)}
        for c in cands:
            if c in idx:
                return idx[c]
        for c in cands:
            hits = [k for k in idx if k.startswith(c) or (len(c) > 3 and c in k)]
            if hits:
                return idx[min(hits, key=len)]
        best, score = None, 0.0
        for k in idx:
            for c in cands:
                s = difflib.SequenceMatcher(None, c, k).ratio()
                if s > score:
                    best, score = k, s
        return idx[best] if best and score >= 0.86 and len(name) >= 4 else None

    def _launch(self, target):
        if WIN:
            os.startfile(target)
        else:
            subprocess.Popen(["xdg-open", target])

    def _open_app(self, name):
        n = name.lower().strip()
        if n in self.user_apps:
            self._launch(self.user_apps[n])
            return True
        alias = APP_ALIASES.get(n)
        if alias == "@browser":
            webbrowser.open_new_tab("about:blank")
            return True
        if alias and alias.startswith("!"):
            self._launch(alias[1:])
            return True
        path = self._find_lnk(alias or n)
        if path:
            self._launch(path)
            return True
        return False

    def tool_open_target(self, name, hint=""):
        n = re.sub(r"\s+", " ", name.lower().strip())
        if hint != "app":
            for v in _case_variants(n):
                if v in SITES:
                    webbrowser.open_new_tab(SITES[v])
                    return self.t(f"Открываю {name}.", f"Opening {name}.")
            if re.match(r"^[\w\-]+(\.[\w\-]+)+(/\S*)?$", n):
                webbrowser.open_new_tab("https://" + n)
                return self.t(f"Открываю {n}.", f"Opening {n}.")
        if hint != "site" and WIN and self._open_app(n):
            return self.t(f"Запускаю {name}{self._sir()}.", f"Launching {name}.")
        n = next((v for v in _case_variants(n) if v in APP_ALIASES or v in APP_WEB), n)
        web = APP_WEB.get(APP_ALIASES.get(n, n))
        if hint != "site" and web:
            webbrowser.open_new_tab(web)
            return self.t(f"Приложение {name} не нашёл, открываю веб-версию.", f"{name} app not found, opening the web version.")
        if hint == "site":
            webbrowser.open_new_tab("https://www.google.com/search?q=" + urllib.parse.quote_plus(name))
            return self.t("Открываю поиск.", "Opening search.")
        return None   # не нашли — пусть решает модель

    def _yt_first(self, query):
        """id первого найденного видео (без API-ключа): разбираем страницу результатов."""
        try:
            r = requests.get("https://www.youtube.com/results", params={"search_query": query, "sp": "EgIQAQ=="}, timeout=7,
                             headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
                                      "Accept-Language": "ru,en;q=0.8"}, cookies={"CONSENT": "YES+1", "SOCS": "CAI"})
            m = re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})"', r.text)
            return m.group(1) if m else None
        except Exception:
            return None

    def tool_play_youtube(self, query=""):
        q = clean_query(query)
        if not q:
            webbrowser.open_new_tab("https://music.youtube.com")
            return self.t("Открываю YouTube Music.", "Opening YouTube Music.")
        vid = self._yt_first(q)
        if vid:
            webbrowser.open_new_tab(f"https://www.youtube.com/watch?v={vid}")
            return self.t(f"Включаю «{q}» на ютубе.", f"Playing “{q}” on YouTube.")
        webbrowser.open_new_tab(SEARCH["youtube"].format(urllib.parse.quote_plus(q)))
        return self.t(f"Открыл поиск «{q}» на ютубе: сам выбрать видео не удалось.", f"Opened a YouTube search for “{q}”.")

    def tool_play_music(self, query=""):
        """«Включи музыку» / «включи песню X» без указания сайта: источник выбран в настройках (Команды → Музыка)."""
        q = (query or "").strip()
        q = clean_query(q)
        ql = q.lower().strip(" .!?")
        if ql in ("дальше", "далее", "следующую", "следующий", "следующее", "другую", "другой", "потом", "next"):
            _media("next")                                   # «включи музыку дальше» — это не название песни
            return self.t("Переключаю.", "Skipping.")
        if ql in ("это", "её", "ее", "эту", "его", "то", "этот", "эта", "она", "оно"):
            return self.t(f"Что именно включить{self._sir()}? Назовите исполнителя или песню.", "What should I play?")
        src = self.cfg.get("music_source", "youtube")
        if src == "spotify":
            if q:
                try:
                    self._launch("spotify:search:" + urllib.parse.quote(q))
                except Exception:
                    webbrowser.open_new_tab("https://open.spotify.com/search/" + urllib.parse.quote(q))
                return self.t(f"Ищу «{q}» в Spotify.", f"Searching “{q}” in Spotify.")
            self._open_app("spotify")
            time.sleep(3)
            if WIN:
                _media("play_pause")
            return self.t("Запускаю Spotify.", "Starting Spotify.")
        if src == "yandex":
            webbrowser.open_new_tab("https://music.yandex.ru/search?text=" + urllib.parse.quote_plus(q) if q else "https://music.yandex.ru/home")
            return self.t(f"Открываю Яндекс Музыку{(': ' + q) if q else ''}.", "Opening Yandex Music.")
        if src == "custom" and self.cfg.get("music_url"):
            url = self.cfg["music_url"]
            webbrowser.open_new_tab(url.replace("{query}", urllib.parse.quote_plus(q)) if "{query}" in url else url)
            return self.t("Включаю вашу музыку.", "Opening your music.")
        if src == "media" and not q:
            if WIN:
                _media("play_pause")
            return self.t("Продолжаю воспроизведение.", "Resuming playback.")
        return self.tool_play_youtube(q)

    # --- питание и окна ---
    def tool_power(self, op, confirmed=False):
        names = {"shutdown": "Выключить компьютер", "restart": "Перезагрузить компьютер", "sleep": "Перейти в спящий режим",
                 "logoff": "Выйти из системы"}
        if op in names and not confirmed and self.cfg.get("cmd_confirm_danger", True):
            if not self.confirm(names[op], True, "action"):
                return self.t("Отклонено.", "Denied.")
        if not WIN:
            return self.t("Доступно только в Windows.", "Windows only.")
        if op == "lock":
            ctypes.windll.user32.LockWorkStation()
            return self.t("Блокирую.", "Locking.")
        if op == "sleep":
            subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"], creationflags=NO_WINDOW)
            return self.t("Перехожу в спящий режим.", "Sleeping.")
        flags = {"shutdown": ["/s", "/t", "5"], "restart": ["/r", "/t", "5"], "logoff": ["/l"], "cancel": ["/a"]}.get(op)
        if not flags:
            return self.t("Неизвестная операция питания.", "Unknown power op.")
        subprocess.run(["shutdown"] + flags, creationflags=NO_WINDOW)
        return {"shutdown": self.t("Выключаю через пять секунд.", "Shutting down in 5s."),
                "restart": self.t("Перезагружаю через пять секунд.", "Restarting in 5s."),
                "logoff": self.t("Выхожу из системы.", "Logging off."),
                "cancel": self.t("Отменил.", "Cancelled.")}[op]

    def tool_window_control(self, op):
        winctl.window_op(op)
        return self.t({"minimize": "Свернул.", "maximize": "Развернул.", "restore": "Восстановил.", "close": "Закрываю."}.get(op, "Готово."), "Done.")

    def tool_focus_window(self, name):
        w = winctl.find_window(name)
        if not w:
            # название могло прийти по-русски («телеграм») — пробуем транслит и алиасы приложений
            alias = APP_ALIASES.get(name.lower().strip(), "")
            w = winctl.find_window(alias.lstrip("!")) or winctl.find_window(translit(name))
        if not w:
            return self.t(f"Не нашёл открытого окна «{name}».", f"No window “{name}”.")
        winctl.activate(w["hwnd"])
        return self.t(f"Переключаюсь на {w['title'][:40]}.", "Switched.")

    def tool_list_windows(self):
        ws = winctl.window_list()
        return "\n".join(f"{w['title'][:70]} ({w['proc']})" for w in ws[:15]) or self.t("Окон не найдено.", "No windows.")

    # --- управление мышью, клавиатурой и экраном (для больших моделей; на каждую задачу спрашивает разрешение) ---
    desktop_ok = None
    pending_images = None
    shot_scale = 1.0

    def _desktop_gate(self, raw=False):
        if raw:
            return None
        if not self.cfg.get("agent_desktop", False):
            return self.t("Управление мышью и клавиатурой выключено: включите его в Настройки → Команды.", "Desktop control is disabled in settings.")
        if self.desktop_ok is None:
            self.desktop_ok = bool(self.confirm("Ассистент хочет управлять мышью и клавиатурой, чтобы выполнить эту задачу. Разрешить на эту задачу?", True, "action"))
        return None if self.desktop_ok else self.t("Пользователь не разрешил управлять мышью и клавиатурой.", "Denied by the user.")

    def tool_screen_look(self):
        err = self._desktop_gate()
        if err:
            return err
        if not WIN:
            return self.t("Доступно только в Windows.", "Windows only.")
        winctl.focus_target()
        try:
            b64, scale, (w, h), _ = winctl.screenshot()
        except ImportError:
            return self.t("Не хватает пакета pillow: pip install pillow", "pillow is missing")
        self.pending_images = [b64]
        self.shot_scale = scale
        return self.t(f"Скриншот получен: {w}x{h} пикселей, он показан ниже. Координаты для кликов указывай в пикселях этой картинки.",
                      f"Screenshot {w}x{h} attached below. Use its pixel coordinates for clicks.")

    def tool_mouse_click(self, x, y, button="left", double=False, raw=False):
        err = self._desktop_gate(raw)
        if err:
            return err
        k = 1.0 if raw else (self.shot_scale or 1.0)
        winctl.click(float(x) / k, float(y) / k, button, bool(double))
        return self.t("Клик выполнен.", "Clicked.")

    def tool_type_text(self, text, raw=False):
        err = self._desktop_gate(raw)
        if err:
            return err
        winctl.type_text(text)
        return self.t("Напечатал.", "Typed.")

    def tool_scroll_screen(self, amount=-5, raw=False):
        err = self._desktop_gate(raw)
        if err:
            return err
        winctl.scroll(int(float(amount)))
        return self.t("Прокрутил.", "Scrolled.")

    def tool_wait(self, seconds=1):
        delay = max(0.0,min(15.0,float(seconds)))
        if self.task:
            if self.task.wait(delay):
                return "Отменено."
        else:
            time.sleep(delay)
        return self.t("Подождал.", "Waited.")

    def tool_remember(self, text):
        if self.cfg.get("private"):
            return "Запись памяти отключена."
        self.memory.add(text)
        return self.t(f"Запомнил{self._sir()}.", "Noted.")

    def tool_recall(self):
        if not self.memory.facts:
            return self.t("Пока ничего не помню о вас.", "I don't remember anything yet.")
        return self.t("Я помню: ", "I remember: ") + "; ".join(self.memory.facts[-8:]) + "."

    def tool_forget_all(self):
        self.memory.clear()
        return self.t("Память очищена.", "Memory cleared.")


    # --- таймеры, напоминания, расписание ---
    @staticmethod
    def _decode(b):
        for enc in ("utf-8", "cp866", "cp1251"):
            try:
                return b.decode(enc).strip()
            except Exception:
                continue
        return b.decode("utf-8", "replace").strip()

    def _powercfg(self, *args):
        p = subprocess.run(["powercfg", *args], capture_output=True, timeout=10, creationflags=NO_WINDOW)
        return p.returncode, self._decode(p.stdout + p.stderr)

    def tool_set_power_mode(self, mode):
        """mode: saver | balanced | performance | status — схема электропитания Windows."""
        if not WIN:
            return self.t("Схемы питания есть только в Windows.", "Windows only.")
        names = {"saver": ("SCHEME_MAX", "экономия энергии"), "balanced": ("SCHEME_BALANCED", "сбалансированная"),
                 "performance": ("SCHEME_MIN", "высокая производительность")}
        if mode == "status":
            code, out = self._powercfg("/getactivescheme")
            m = re.search(r"\(([^)]+)\)\s*$", out.strip())
            return self.t(f"Сейчас схема питания: {m.group(1)}.", f"Power plan: {m.group(1)}.") if m else out[:200]
        if mode not in names:
            return self.t("Режимы питания: экономия, сбалансированный, производительность.", "Modes: saver, balanced, performance.")
        alias, label = names[mode]
        code, out = self._powercfg("/setactive", alias)
        if code != 0 and mode == "performance":                       # на многих ПК схема «высокая производительность» скрыта — создаём её
            c2, o2 = self._powercfg("/duplicatescheme", "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c")
            g = re.search(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", o2)
            if c2 == 0 and g:
                code, out = self._powercfg("/setactive", g.group(0))
        if code != 0:
            return self.t(f"Схема «{label}» недоступна на этом компьютере.", f"Power plan «{label}» is not available here.")
        return self.t(f"Включил схему питания «{label}»{self._sir()}.", f"Power plan set: {label}.")

    def _ps(self, script, timeout=12):
        full = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", "$ErrorActionPreference='Stop'; " + script]
        p = subprocess.run(full, capture_output=True, timeout=timeout, creationflags=NO_WINDOW)
        return p.returncode, self._decode(p.stdout + p.stderr)

    def _get_brightness(self):
        code, out = self._ps("(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightness | Select-Object -First 1).CurrentBrightness")
        if code != 0 or not out.strip().isdigit():
            return None
        return int(out.strip())

    def tool_set_brightness(self, level):
        if not WIN:
            return self.t("Яркость меняется только в Windows.", "Windows only.")
        level = max(0, min(100, int(float(level))))
        code, out = self._ps(f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods | Select-Object -First 1).WmiSetBrightness(1,{level})")
        if code != 0:
            return self.t("Яркость программно не меняется: так бывает на обычных мониторах (кнопками на мониторе) — работает на ноутбуках.",
                          "Brightness cannot be set from software on this display.")
        return self.t(f"Яркость {level} процентов.", f"Brightness {level} percent.")

    def tool_change_brightness(self, delta):
        if not WIN:
            return self.t("Яркость меняется только в Windows.", "Windows only.")
        cur = self._get_brightness()
        if cur is None:
            return self.t("Яркость программно не меняется: так бывает на обычных мониторах (кнопками на мониторе) — работает на ноутбуках.",
                          "Brightness cannot be changed from software on this display.")
        return self.tool_set_brightness(cur + int(float(delta)))

    # --- консоль ---
    def _audit(self, command, status):
        try:
            if self.cfg.get("private"):
                return
            with open(BASE / "commands.log", "a", encoding="utf-8") as f:
                f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}\t{status}\n")
        except Exception:
            pass

    def tool_run_command(self, command):
        command = command.strip()
        danger = bool(DANGEROUS.search(command))
        if self.cfg["confirm_commands"] or danger:
            if not self.confirm(command, danger):
                self._audit(command, "DENIED")
                return self.t("Команда отклонена пользователем.", "Command denied by the user.")
        self._audit(command, "RUN")
        if WIN:
            full = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                    "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + command]
        else:
            full = ["bash", "-lc", command]
        try:
            p = subprocess.run(full, capture_output=True, timeout=45, creationflags=NO_WINDOW)
        except subprocess.TimeoutExpired:
            return self.t("Ошибка выполнения. Время ожидания превысило 45 секунд.", "Command timed out after 45s.")
        out = (p.stdout + p.stderr)
        text = None
        for enc in ("utf-8", "cp866", "cp1251"):
            try:
                text = out.decode(enc)
                break
            except Exception:
                continue
        text = (text or out.decode("utf-8", "replace")).strip()
        self.ui("console", command, text[:4000], p.returncode)
        if p.returncode:
            return self.t(f"Ошибка выполнения, код {p.returncode}. ",f"Failed with code {p.returncode}. ")+text[:1500]
        if not text:
            return self.t("Команда выполнена, вывода нет.", "Done, no output.")
        return (text[:1500] + ("…" if len(text) > 1500 else "")) + f"\n(exit {p.returncode})"


def _fn(name, desc, props=None, req=()):
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": props or {}, "required": list(req)}}}


SCHEMAS = [
    _fn("set_volume", "Set the PC master volume to an exact level.", {"level": {"type": "integer", "description": "0-100"}}, ["level"]),
    _fn("change_volume", "Raise or lower the PC volume by a relative amount.", {"delta": {"type": "integer", "description": "negative = quieter"}}, ["delta"]),
    _fn("set_mute", "Mute or unmute PC sound.", {"muted": {"type": "boolean"}}, ["muted"]),
    _fn("open_target", "Open a website by name (youtube, github...) or launch an application (notepad, discord, chrome...).",
        {"name": {"type": "string"}}, ["name"]),
    _fn("open_url", "Open a URL in a new browser tab.", {"url": {"type": "string"}}, ["url"]),
    _fn("web_search", "Open a search results page in a NEW BROWSER TAB (only when the user wants to see the browser or names a site like youtube). To find out facts use search_internet instead.", {"query": {"type": "string"},
        "engine": {"type": "string", "enum": ["google", "youtube", "yandex", "wikipedia", "github", "maps"]}}, ["query"]),
    _fn("get_weather", "Get current weather or tomorrow's forecast for a city. Empty city = user's default city.",
        {"city": {"type": "string"}, "tomorrow": {"type": "boolean"}}),
    _fn("get_rate", "Official exchange rate of a currency to hryvnia (NBU). ALWAYS use this for any currency/exchange-rate question, never answer from memory.",
        {"currency": {"type": "string", "description": "usd, eur, pln, gbp..."}, "amount": {"type": "number"}}),
    _fn("get_time", "Get the current time or date.", {"what": {"type": "string", "enum": ["time", "date"]}}),
    _fn("run_command", "Run a PowerShell command on the user's PC and return its output.", {"command": {"type": "string"}}, ["command"]),
    _fn("media_control", "Control media playback.", {"action": {"type": "string", "enum": ["play_pause", "next", "prev", "stop"]}}, ["action"]),
    _fn("hotkey", "Press a keyboard shortcut, e.g. ctrl+w, ctrl+t, win+d, f5.", {"keys": {"type": "string"}}, ["keys"]),
    _fn("system_info", "Report CPU, RAM and battery status."),
    _fn("remember", "Remember a fact about the user for future conversations.", {"text": {"type": "string"}}, ["text"]),
    _fn("lock_screen", "Lock the computer."),
    _fn("play_youtube", "Find a song/video by name and start playing it on YouTube. Use for 'play X on youtube'.", {"query": {"type": "string"}}, ["query"]),
    _fn("play_music", "Play music or a song with the user's chosen music service (empty query = just play music).", {"query": {"type": "string"}}),
    _fn("power", "Power control. shutdown/restart/sleep/logoff ask the user for confirmation.",
        {"op": {"type": "string", "enum": ["lock", "sleep", "shutdown", "restart", "logoff", "cancel"]}}, ["op"]),
    _fn("window_control", "Minimize, maximize, restore or close the window the user is working in.",
        {"op": {"type": "string", "enum": ["minimize", "maximize", "restore", "close"]}}, ["op"]),
    _fn("focus_window", "Bring an open window to the front by part of its title or program name.", {"name": {"type": "string"}}, ["name"]),
    _fn("list_windows", "List the open windows."),
    _fn("set_timer", "Start a countdown timer that announces itself when time is up.",
        {"seconds": {"type": "integer", "description": "duration in seconds"}, "label": {"type": "string", "description": "optional name"}}, ["seconds"]),
    _fn("set_reminder", "Set a reminder at a time. `when` is natural language: 'in 20 minutes', 'at 18:30', 'tomorrow at 9 am'. `text` = what to remind.",
        {"when": {"type": "string"}, "text": {"type": "string"}}, ["when"]),
    _fn("list_timers", "Tell how much time is left on active timers and reminders."),
    _fn("cancel_timer", "Cancel timers/reminders: 'all', or part of the name; empty = the nearest one.", {"which": {"type": "string"}}),
    _fn("schedule_task", "Add a recurring or one-time task to the user's schedule, e.g. when='every day at 9:00', task='open mail'.",
        {"when": {"type": "string"}, "task": {"type": "string", "description": "what to do, as a phrase the user could say"}}, ["when", "task"]),
    _fn("set_power_mode", "Switch the Windows power plan: saver, balanced or performance; status = tell the current one.",
        {"mode": {"type": "string", "enum": ["saver", "balanced", "performance", "status"]}}, ["mode"]),
    _fn("set_brightness", "Set screen brightness (laptop displays).", {"level": {"type": "integer", "description": "0-100"}}, ["level"]),
    _fn("change_brightness", "Make the screen brighter or dimmer by a relative amount.", {"delta": {"type": "integer", "description": "negative = dimmer"}}, ["delta"]),
]

DESKTOP_SCHEMAS = [
    _fn("screen_look", "Take a screenshot of the screen; the image is attached to the next message. Do this before clicking."),
    _fn("mouse_click", "Click at pixel coordinates of the last screenshot.",
        {"x": {"type": "integer"}, "y": {"type": "integer"}, "button": {"type": "string", "enum": ["left", "right"]},
         "double": {"type": "boolean"}}, ["x", "y"]),
    _fn("type_text", "Type text into the focused field using the keyboard.", {"text": {"type": "string"}}, ["text"]),
    _fn("scroll_screen", "Scroll the mouse wheel: positive = up, negative = down (clicks).", {"amount": {"type": "integer"}}, ["amount"]),
    _fn("wait", "Wait a few seconds for a program to react.", {"seconds": {"type": "number"}}, ["seconds"]),
]

SYSTEM_SCHEMAS = SCHEMAS
SCHEMAS = SYSTEM_SCHEMAS + FILE_SCHEMAS + WEB_SCHEMAS + SOURCE_SCHEMAS + DESKTOP_SCHEMAS
