"""Настройки активного профиля."""
import copy
import threading

from .storage import BASE, read_json, write_json, issues
CONFIG_PATH = BASE / "config.json"

DEFAULTS = {
    "ui_language": "ru",
    # ассистент
    "assistant_name": "Джарвис",
    "user_title": "сэр",
    "language": "ru",            # ru | en
    "city": "Киев",
    "confirm_commands": True,     # спрашивать разрешение перед командами в консоли
    "extra_prompt": "",
    "persona": "jarvis",          # id персонажа (core/personas.py)
    "personas": {},               # правки заготовок и свои персонажи: {id: {name, title, prompt, voice}}
    # быстрые команды
    "cmd_enabled": True,          # паки команд и свои команды работают без нейросети
    "cmd_packs_off": [],          # выключенные паки
    "cmd_disabled": [],           # выключенные отдельные команды паков
    "cmd_confirm_danger": True,   # спрашивать перед выключением, перезагрузкой, спящим режимом, выходом
    "music_source": "youtube",    # что значит «включи музыку»: youtube | spotify | yandex | media | custom
    "music_url": "",
    "agent_desktop": False,       # большие модели могут смотреть на экран и управлять мышью/клавиатурой (с разрешением на каждую задачу)
    "chat_log": False,             # журнал диалога в папке logs/ (запросы, ответы, функции, подозрительное)
    "greet": True,                # живое приветствие и сухие ремарки Джарвиса
    "greet_news": True,           # на «привет / я вернулся / просыпайся» открывать новости
    "quips": 0.3,                 # шанс сухой ремарки после команды (0 — выкл.)
    "history_limit": 8,           # меньше истории — быстрее первый ответ
    # модель
    "ollama_url": "http://127.0.0.1:11434",
    "model": "",
    "vram_only": True,            # все слои только в видеопамять (num_gpu=999)
    "vram_manual": False,         # задать объём видеопамяти вручную
    "vram_override_gb": 0,        # этот объём, если включён vram_manual
    "mem_mode": "gpu_ram",        # при выключенном «только видеопамять»: gpu_ram — видео + оперативная | ram — только оперативная
    "ram_use_gb": 4,              # сколько оперативной памяти можно отдать модели
    "num_ctx": 4096,
    "temperature": 0.5,
    "max_tokens": 500,
    "show_thinking": False,       # показывать «размышления» модели (свёрнуто, не озвучиваются)
    "keep_alive": "30m",
    # облачные модели и режим «быстрая + умная»
    "main_provider": "ollama",    # ollama | openai | deepseek | gemini | anthropic | custom — основная («умная») модель
    "cloud_models": {},           # {провайдер: имя модели} для основной модели
    "dual_mode": False,           # быстрая модель разбирает запрос, сложное передаёт основной
    "fast_provider": "ollama",
    "fast_model": "",
    "auto_escalate": True,        # при ошибках быстрой модели сами передавать задачу умной
    "max_steps": 8,               # шагов (вызовов функций) на одну задачу
    "base_urls": {},              # свой адрес API для провайдера (прокси): {"openai": "https://..."}
    "custom_base_url": "",        # адрес «другого» OpenAI-совместимого провайдера (OpenRouter, LM Studio...)
    # файлы и интернет
    "file_confirm": "risky",      # risky — спрашивать про опасное | all — про любую запись | never — не спрашивать про чтение вне зон
    "file_roots": [],             # дополнительные безопасные папки
    "search_backend": "auto",     # auto | duckduckgo | bing | brave | searxng
    "searxng_url": "",
    # источники для поиска (Настройки → Источники)
    "news_edition": "UA:ru",      # редакция Google News: страна:язык
    "news_feeds": [{"name": "BBC Русская служба", "url": "https://feeds.bbci.co.uk/russian/rss.xml"}],   # свои RSS-ленты
    "tg_channels": [],            # [{"name": "как называть вслух", "channel": "имя_канала"}]
    "wiki_lang": "auto",          # auto | ru | uk | en
    # голос
    "voice_enabled": True,
    "voice_profile": "jarvis",    # jarvis | friday | ultron
    "voice_models": {},           # {"jarvis": {"ru": "...", "en": "..."}}
    "voice_speed": 1.0,
    "voice_pitch": 0.0,           # полутона
    "voice_fx": 1.0,              # сила эффекта голоса 0..1.5
    "voice_volume": 1.0,
    "voice_max_sentences": 20,    # больше этого количества предложений вслух не читаем (остальное — в чате)
    # распознавание речи
    "stt_engine": "whisper",       # google — облако Google (точнее, нужен интернет) | whisper — локально
    "stt_model": "small",         # tiny | base | small | medium | large-v3-turbo (локальный запасной движок)
    "stt_language": "ru",         # ru | en | auto
    "stt_device": "cpu",          # cpu | cuda (cuda займёт видеопамять)
    "mic_device": None,
    "wake_mode": "name",           # off — реагировать на любую речь | name — только по имени (+25 с диалога)
    "mic_mode": "auto",           # auto — по голосу | ptt — удерживать кнопку и говорить
    "sounds": True,               # короткие сигналы «услышал»
    # внешний вид
    "theme": "arc",
    "accent": "",
    "avatar_visible": True, "wide_chat": False, "text_size": 16,
    "avatar_fps": 0, "eco": False, "preload_whisper": True, "preload_piper": True,
    "avatar_animated": True,
    "avatar_type": "reactor",     # reactor | sphere | face | facesphere
    "reactor_shape": "auto",      # для реактора: auto (по голосу) | jarvis | friday | ultron
    "face_kind": "auto",          # auto — по эмоциям | smile | cat | calm | happy | robot | cool | wow | kawaii | sad
    "private": False, "setup_done": False, "pause_ms": 720, "pronunciation": {},
    "short_speech": True, "hotkey": "<ctrl>+<alt>+a", "tray": True,
    "config_version": 7,
}


def _merge(base, patch):
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v
    return base


def valid_config(data):
    for name, value in data.items():
        default=DEFAULTS.get(name)
        if default is None:
            continue
        if isinstance(default,float):
            if type(value) not in (int,float):
                return False
        elif not isinstance(value,type(default)):
            return False
    return True


class Config(dict):
    def __init__(self):
        super().__init__(copy.deepcopy(DEFAULTS))
        self._lock = threading.RLock()
        self.load()

    def load(self):
        try:
            data = read_json(CONFIG_PATH, {}, valid_config)
            if data:
                data.setdefault("setup_done", True)
                if data.get("config_version", 1) < 2:      # старый конфиг: сбросить то, что мешало голосу
                    data["wake_mode"] = "off"
                    data["temperature"] = 0.5
                    data["config_version"] = 2
                if data.get("config_version", 1) < 3:      # ускорение: короткая история, без показа размышлений
                    data["history_limit"] = min(int(data.get("history_limit", 8)), 8)
                    data["show_thinking"] = False
                    data["config_version"] = 3
                if data.get("config_version", 1) < 4:      # озвучка обрывалась на 6-м предложении: теперь 20
                    if int(data.get("voice_max_sentences", 6)) <= 6:
                        data["voice_max_sentences"] = 20
                    data["config_version"] = 4
                if data.get("config_version", 1) < 5:      # новые настройки памяти и аватара
                    try:
                        if float(data.get("vram_override_gb", 0) or 0) > 0:
                            data["vram_manual"] = True
                    except Exception:
                        pass
                    st = data.pop("avatar_style", "auto")
                    if st in ("face", "facesphere", "sphere"):
                        data["avatar_type"], data["reactor_shape"] = st, "auto"
                    else:
                        data["avatar_type"] = "reactor"
                        data["reactor_shape"] = st if st in ("jarvis", "friday", "ultron") else "auto"
                    data["face_kind"] = "auto"
                    data["config_version"] = 5
                if data.get("config_version", 1) < 6:      # облако, файлы, интернет: новые настройки подтянутся из DEFAULTS
                    data["config_version"] = 6
                if data.get("config_version", 1) < 7:      # персонажи и команды: персонаж берём по голосу, как было раньше
                    if data.get("voice_profile") in ("friday", "ultron"):
                        data["persona"] = data["voice_profile"]
                    data["config_version"] = 7
                _merge(self, data)
        except (ValueError, TypeError) as exc:
            issues.append(f"Ошибка настроек {type(exc).__name__}. Используются стандартные значения.")

    def save(self):
        with self._lock:
            write_json(CONFIG_PATH, dict(self))

    def update(self, patch):
        with self._lock:
            before = copy.deepcopy(dict(self))
            _merge(self, {k: v for k, v in patch.items() if k in DEFAULTS})
            if "pronunciation" in patch:
                self["pronunciation"] = patch["pronunciation"]
            try:
                self.save()
            except OSError:
                self.clear()
                dict.update(self, before)
                raise
