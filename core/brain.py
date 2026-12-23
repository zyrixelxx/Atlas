"""Выбор модели для роли: «умная» (основная) и «быстрая». Каждая может быть локальной (Ollama) или облачной."""
import re

from .llm import LLMError
from .providers import CLOUD, PROVIDERS, VISION_LOCAL, Cloud

BIG_LOCAL = re.compile(r"(?<![\d.])(7|8|9|12|14|27|32|70)b", re.I)


class Endpoint:
    def __init__(self, role, provider, model, client):
        self.role, self.provider, self.model, self.client = role, provider, model, client
        self.local = provider == "ollama"
        self.cloud = not self.local
        self.label = (model if self.local else f"{PROVIDERS[provider]['label'].split(' (')[0]} · {model}")
        self.vision = bool(VISION_LOCAL.search(model)) if self.local else bool(PROVIDERS[provider].get("vision"))
        self.big = self.cloud or bool(BIG_LOCAL.search(model))       # такой модели можно давать все функции сразу

    @property
    def key(self):
        return (self.provider, self.model)


class Brain:
    def __init__(self, cfg, ollama, secrets):
        self.cfg, self.ollama, self.secrets = cfg, ollama, secrets
        self._clouds = {}

    def cloud(self, pid):
        if pid not in self._clouds:
            self._clouds[pid] = Cloud(self.cfg, self.secrets, pid)
        return self._clouds[pid]

    def _provider(self, role):
        p = self.cfg["main_provider"] if role == "smart" else self.cfg["fast_provider"]
        return p if p == "ollama" or p in CLOUD else "ollama"

    def model_name(self, role, provider=None):
        provider = provider or self._provider(role)
        if role == "fast":
            return self.cfg["fast_model"] or ("" if provider == "ollama" else PROVIDERS[provider].get("fast", ""))
        if provider == "ollama":
            return self.cfg["model"]
        return (self.cfg["cloud_models"] or {}).get(provider) or PROVIDERS[provider].get("smart", "")

    def endpoint(self, role="smart"):
        prov = self._provider(role)
        model = self.model_name(role, prov)
        if not model:
            raise LLMError("Не выбрана модель. Откройте настройки → Модель." if role == "smart"
                           else "Не выбрана быстрая модель. Настройки → Модель → «Быстрая модель».")
        return Endpoint(role, prov, model, self.ollama if prov == "ollama" else self.cloud(prov))

    def dual(self):
        """Режим «быстрая + умная» включён и настроен (быстрая не совпадает с умной)."""
        if not self.cfg["dual_mode"]:
            return False
        try:
            return self.endpoint("fast").key != self.endpoint("smart").key
        except LLMError:
            return False

    def uses_ollama(self):
        return self._provider("smart") == "ollama" or (self.cfg["dual_mode"] and self._provider("fast") == "ollama")
