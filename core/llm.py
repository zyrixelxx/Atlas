"""Клиент локальной модели через Ollama + каталог небольших моделей."""
import json
import os
import re
import subprocess
import socket
import threading
from pathlib import Path
import sys
import time

import requests

from .log import log

# size — размер весов (ГБ, квантование по умолчанию в Ollama), tools — умеет вызывать функции,
# ru — качество русского (1–3)
CATALOG = [
    {"id": "qwen2.5:1.5b", "size": 1.0, "tools": True, "ru": 1, "note": "Самая лёгкая. Для слабых видеокарт, простые команды"},
    {"id": "qwen3:1.7b", "size": 1.4, "think": True, "tools": True, "ru": 2, "note": "Маленькая, но неплохо понимает русский"},
    {"id": "llama3.2:3b", "size": 2.0, "tools": True, "ru": 1, "note": "Быстрая, лучше на английском"},
    {"id": "qwen2.5:3b", "size": 1.9, "tools": True, "ru": 2, "note": "Хороший баланс скорости и ума для 4 ГБ"},
    {"id": "qwen3:4b-instruct-2507-q4_K_M", "size": 2.5, "tools": True, "ru": 3,
     "note": "Лучший выбор для 6 ГБ: умная, быстрая, не рассуждает вслух"},
    {"id": "qwen3:4b", "size": 2.5, "tools": True, "ru": 3, "think": True,
     "note": "Умная, но любит долго рассуждать вслух — лучше instruct-версия выше"},
    {"id": "gemma3:4b", "size": 3.3, "tools": False, "ru": 3, "note": "Красивый русский, без вызова функций (команды работают через роутер)"},
    {"id": "phi4-mini", "size": 2.5, "tools": True, "ru": 1, "note": "Логика и код, русский слабее"},
    {"id": "qwen2.5:7b", "size": 4.7, "tools": True, "ru": 3, "note": "Надёжно вызывает функции, хороший русский"},
    {"id": "qwen3:8b", "size": 5.2, "think": True, "tools": True, "ru": 3, "note": "Рекомендуем для 8–12 ГБ: ум + инструменты"},
    {"id": "llama3.1:8b", "size": 4.9, "tools": True, "ru": 2, "note": "Универсальная классика"},
    {"id": "gemma3:12b", "size": 8.1, "tools": False, "ru": 3, "note": "Очень живой язык, нужно 12+ ГБ"},
    {"id": "qwen2.5:14b", "size": 9.0, "tools": True, "ru": 3, "note": "Для 16 ГБ: почти как облачные"},
    {"id": "qwen3:14b", "size": 9.3, "think": True, "tools": True, "ru": 3, "note": "Для 16 ГБ: самый умный в списке"},
]


THINK_CAPABLE = re.compile(r"(qwen3|deepseek-r1|qwq|magistral|phi4-reasoning|cogito|smollm3|gpt-oss)", re.I)
# закрывают </think> без <think>; сюда же — любые «размышляющие» модели по названию
ORPHAN_PRONE = re.compile(r"(deepseek-r1|qwq|magistral|phi4-reasoning|cogito|r1\b|reason|think|exaone-deep|"
                          r"openthinker|skywork-or1|glm-z1)", re.I)


def thinks(name):
    """Модель по умолчанию рассуждает (qwen3 без instruct, deepseek-r1 и т.п.)."""
    low = name.lower()
    if "instruct" in low or "2507" in low:
        return False
    return bool(THINK_CAPABLE.search(low) or ORPHAN_PRONE.search(low))


class LLMError(Exception):
    pass


class ToolsUnsupported(LLMError):
    pass


def _tag(name):
    return name if ":" in name else name + ":latest"


def fit_label(size_gb, vram_gb, num_ctx):
    if not vram_gb:
        return "unknown"
    need = size_gb * 1.08 + 0.35 + num_ctx / 4096 * 0.3
    if need <= vram_gb * 0.88:
        return "ok"
    if need <= vram_gb * 0.98:
        return "tight"
    return "no"


class Ollama:
    def __init__(self, cfg):
        self.cfg = cfg
        self._server = None
        self._endpoint = None
        self._server_lock = threading.Lock()
        self._checked = None
        self._tags_lock = threading.Lock()
        self._tags = (None, 0, [])
        self._no_think_param = set()      # модели, которым Ollama не принимает параметр think
        self._ver = None                  # версия Ollama (кортеж), определяется один раз

    @property
    def url(self):
        if self._server and self._server.poll() is None:
            return self._endpoint
        return self.cfg["ollama_url"].rstrip("/")

    @property
    def using_profile_store(self):
        return self._endpoint is not None and self.url == self._endpoint

    def _local_store(self):
        """Use a separate loopback server only for a missing, locally installed model."""
        model = self.cfg.get("model", "")
        if (self.url != "http://127.0.0.1:11434" or not model or "cloud" in model.lower()
                or not re.fullmatch(r"[\w.-]+(?::[\w.-]+)?", model)):
            return
        name, _, tag = model.partition(":")
        root = Path.home() / ".ollama" / "models"
        manifest = root / "manifests/registry.ollama.ai/library" / name / (tag or "latest")
        with self._server_lock:
            if self._checked == model or self.url != "http://127.0.0.1:11434":
                return
            if not manifest.is_file():
                return
            try:
                check = requests.post(self.url + "/api/show", json={"model": model}, timeout=2)
                if check.ok:
                    self._checked = model
                if check.status_code != 404:
                    return
                data = json.loads(manifest.read_text(encoding="utf-8"))
                for item in [data["config"], *data["layers"]]:
                    if not re.fullmatch(r"sha256:[a-f0-9]{64}", item["digest"]):
                        return
                    if (root / "blobs" / item["digest"].replace(":", "-")).stat().st_size != item["size"]:
                        return
                with socket.socket() as sock:
                    sock.bind(("127.0.0.1", 0))
                    host = "127.0.0.1:%d" % sock.getsockname()[1]
                proc = subprocess.Popen(["ollama", "serve"], env=dict(os.environ,
                    OLLAMA_HOST=host, OLLAMA_MODELS=str(root), OLLAMA_NOPRUNE="1"),
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                for _ in range(100):
                    if proc.poll() is not None:
                        return
                    try:
                        if requests.get("http://" + host + "/api/version", timeout=.3).ok:
                            self._endpoint = "http://" + host
                            self._server = proc
                            log.info("OLLAMA_LOCAL_STORE")
                            return
                    except requests.RequestException:
                        pass
                    time.sleep(.1)
                proc.terminate()
            except (OSError, ValueError, KeyError, TypeError, requests.RequestException):
                log.warning("OLLAMA_STORE_UNAVAILABLE")

    def close(self):
        with self._server_lock:
            if self._server and self._server.poll() is None:
                self._server.terminate()
                self._server.wait(timeout=5)

    def alive(self):
        try:
            return requests.get(self.url + "/api/version", timeout=2).ok
        except Exception:
            return False

    def ensure_running(self):
        if self.alive():
            self._local_store()
            return True
        try:
            flags = 0x08000000 if sys.platform == "win32" else 0
            env = dict(os.environ)
            env.setdefault("OLLAMA_FLASH_ATTENTION", "1")        # быстрее и экономнее по видеопамяти
            env.setdefault("OLLAMA_KV_CACHE_TYPE", "q8_0")
            subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=flags, env=env)
        except Exception:
            return False
        for _ in range(20):
            time.sleep(0.5)
            if self.alive():
                self._local_store()
                return True
        return False

    def installed(self, wait=True):
        url = self.url
        source, expiry, items = self._tags
        if source == url and time.monotonic() < expiry:
            return list(items)
        if not self._tags_lock.acquire(blocking=wait):
            return list(items) if source == url else []
        try:
            source, expiry, items = self._tags
            if source == url and time.monotonic() < expiry:
                return list(items)
            r = requests.get(url + "/api/tags", timeout=5 if wait else .65)
            r.raise_for_status()
            result = [{"name": m["name"], "size_gb": round(m.get("size", 0) / 1024 ** 3, 1)}
                      for m in r.json()["models"]]
            self._tags = (url, time.monotonic()+30, result)
            return list(result)
        except (OSError, requests.RequestException, KeyError, TypeError, ValueError):
            log.warning("OLLAMA_TAGS_UNAVAILABLE")
            stale = items if source == url else []
            self._tags = (url, time.monotonic()+10, stale)
            return list(stale)
        finally:
            self._tags_lock.release()

    def pull(self, name, on_progress, cancel):
        try:
            r = requests.post(self.url + "/api/pull", json={"model": name, "stream": True},
                              stream=True, timeout=(5, 600))
        except Exception:
            raise LLMError("Ollama не запущена")
        if r.status_code != 200:
            raise LLMError(r.text[:300])
        last = 0
        for line in r.iter_lines():
            if cancel.is_set():
                r.close()
                raise LLMError("Загрузка отменена")
            if not line:
                continue
            j = json.loads(line)
            if "error" in j:
                raise LLMError(j["error"])
            if j.get("status") == "success":
                self._tags = (None, 0, [])
            now = time.time()
            if now - last > 0.25 or j.get("status") == "success":
                last = now
                on_progress(j.get("status", ""), j.get("completed", 0), j.get("total", 0))

    def delete(self, name):
        r = requests.delete(self.url + "/api/delete", json={"model": name}, timeout=20)
        if not r.ok:
            raise LLMError(r.text[:200])

        self._tags = (None, 0, [])

    def options(self):
        o = {"num_ctx": int(self.cfg["num_ctx"]), "temperature": float(self.cfg["temperature"]),
             "num_predict": int(self.cfg.get("max_tokens", 500)), "top_p": 0.9, "repeat_penalty": 1.05}
        if self.cfg["vram_only"]:
            o["num_gpu"] = 999        # все слои в видеопамять, без выгрузки в ОЗУ
        elif self.cfg.get("mem_mode") == "ram":
            o["num_gpu"] = 0          # видеокарта не используется: модель считается на процессоре
        return o

    def check_space(self, name):
        from urllib.parse import urlsplit
        from .capacity import require_space
        if urlsplit(self.url).hostname in ("127.0.0.1", "::1", "localhost"):
            root = Path.home() / ".ollama" / "models"
            if not self.using_profile_store:
                root = Path(os.environ.get("OLLAMA_MODELS") or root)
            size = next((m["size"] for m in CATALOG if _tag(m["id"]) == _tag(name)), 0)
            require_space(root, size * 2**30, self.cfg.get("ui_language") == "en")

    def warmup(self):
        """Заранее загрузить модель в видеопамять — первый ответ без долгой паузы."""
        m = self.cfg["model"]
        if not m or "cloud" in m.lower():
            return
        try:
            requests.post(self.url + "/api/generate", json={"model": m, "prompt": "", "stream": False,
                          "keep_alive": self.cfg["keep_alive"], "options": self.options()}, timeout=180)
        except Exception:
            pass

    def unload(self, model=None):
        m = model or self.cfg["model"]
        if not m or "cloud" in m.lower():
            return
        try:
            return requests.post(self.url + "/api/generate", json={"model": m, "keep_alive": 0}, timeout=5).ok
        except requests.RequestException:
            return False

    def ollama_version(self):
        if self._ver is None:
            self._ver = ()
            try:
                v = requests.get(self.url + "/api/version", timeout=3).json().get("version", "")
                self._ver = tuple(int(x) for x in re.findall(r"\d+", v)[:3])
                log.info("Ollama %s", v)
            except Exception:
                pass
        return self._ver

    def think_param_ok(self, model):
        """Ollama понимает параметр think с версии 0.9.0 (старая молча его игнорирует, и модель всё равно думает)."""
        v = self.ollama_version()
        return model not in self._no_think_param and (not v or v >= (0, 9, 0))

    def needs_soft_switch(self, model):
        """Приписка /no_think в сообщении нужна только тогда, когда параметром think отключить рассуждения нельзя."""
        return bool(re.match(r"qwen3", model, re.I)) and not self.think_param_ok(model)

    def chat_stream(self, model, messages, tools=None, cancel=None, max_tokens=None, response_format=None):
        opts = self.options()
        if max_tokens:
            opts["num_predict"] = int(max_tokens)      # агентные задачи (запись файлов) требуют длиннее обычного ответа
        if THINK_CAPABLE.search(model) or ORPHAN_PRONE.search(model):
            opts["num_predict"] += 1200       # рассуждения съедают лимит; без запаса ответ обрывается на полуслове
        payload = {"model": model, "messages": messages, "stream": True,
                   "options": opts, "keep_alive": self.cfg["keep_alive"]}
        if response_format:
            payload["format"] = response_format
        if THINK_CAPABLE.search(model) and self.think_param_ok(model):
            want = bool(self.cfg.get("show_thinking"))
            # gpt-oss нельзя выключить совсем — просим минимум; остальным просто think=false
            payload["think"] = ("low" if not want else "medium") if "gpt-oss" in model.lower() else want
        if tools:
            payload["tools"] = tools
        if model not in getattr(self, "_logged", set()):
            self._logged = getattr(self, "_logged", set()) | {model}
            log.info("модель %s: think=%s, soft_switch=%s", model, payload.get("think", "не передаётся"),
                     self.needs_soft_switch(model))
        r = None
        for attempt in (0, 1):
            try:
                r = requests.post(self.url + "/api/chat", json=payload, stream=True, timeout=(5, 600))
            except requests.exceptions.ConnectionError:
                raise LLMError("Ollama не запущена. Установите её с ollama.com или нажмите «Запустить» в настройках.")
            if r.status_code == 200:
                break
            txt = r.text
            if attempt == 0 and "think" in txt.lower() and "think" in payload:
                payload.pop("think")          # модель/старая Ollama не знает параметр — запоминаем, чтобы не тратить запрос
                self._no_think_param.add(model)
                continue
            if "does not support tools" in txt:
                raise ToolsUnsupported(txt)
            if "not found" in txt:
                raise LLMError(f"Модель «{model}» не скачана. Откройте настройки → Модель.")
            raise LLMError(self._friendly(txt))
        try:
            for line in r.iter_lines():
                if cancel is not None and cancel.is_set():
                    return
                if not line:
                    continue
                j = json.loads(line)
                if "error" in j:
                    raise LLMError(self._friendly(j["error"]))
                m = j.get("message") or {}
                if m.get("thinking"):
                    yield ("think", m["thinking"])
                if m.get("content"):
                    yield ("token", m["content"])
                if m.get("tool_calls"):
                    yield ("tools", m["tool_calls"])
                if j.get("done"):
                    break
        finally:
            r.close()

    @staticmethod
    def _friendly(txt):
        low = txt.lower()
        if "memory" in low or "cuda" in low or "alloc" in low:
            return ("Модель не поместилась в видеопамять. Выберите модель поменьше, уменьшите контекст "
                    "или выключите «Только видеопамять». (" + txt[:120] + ")")
        return txt[:300]
