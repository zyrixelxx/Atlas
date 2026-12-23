"""Облачные модели по API-ключу: ChatGPT, DeepSeek, Gemini (общий OpenAI-протокол) и Claude (Anthropic).
Интерфейс тот же, что у локальной Ollama: chat_stream(model, messages, tools, cancel) отдаёт
("token", текст), ("think", текст) и ("tools", [вызовы функций]). Сообщения — в формате Ollama (его использует агент)."""
import json
import re

import requests

from .llm import LLMError, ToolsUnsupported
from .log import log

PROVIDERS = {
    "ollama": {"label": "Локальная (Ollama)", "kind": "ollama"},
    "openai": {"label": "ChatGPT (OpenAI)", "kind": "openai", "base": "https://api.openai.com/v1",
               "smart": "gpt-5.6-sol", "fast": "gpt-5.6-luna", "models": ["gpt-5.6-sol", "gpt-5.6-terra", "gpt-5.6-luna", "gpt-6-astra"],
               "vision": True, "tokens": "max_completion_tokens", "temp": False,
               "key_url": "https://platform.openai.com/api-keys"},
    "deepseek": {"label": "DeepSeek", "kind": "openai", "base": "https://api.deepseek.com",
                 "smart": "deepseek-v4-pro", "fast": "deepseek-v4-flash", "models": ["deepseek-v4-pro", "deepseek-v4-flash"],
                 "vision": False, "tokens": "max_tokens", "temp": True,
                 "key_url": "https://platform.deepseek.com/api_keys"},
    "gemini": {"label": "Gemini (Google)", "kind": "openai", "base": "https://generativelanguage.googleapis.com/v1beta/openai",
               "smart": "gemini-flash-latest", "fast": "gemini-3.1-flash-lite",
               "models": ["gemini-flash-latest", "gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.1-flash-lite"],
               "vision": True, "tokens": "max_tokens", "temp": True, "key_url": "https://aistudio.google.com/apikey"},
    "anthropic": {"label": "Claude (Anthropic)", "kind": "anthropic", "base": "https://api.anthropic.com",
                  "smart": "claude-sonnet-5-5", "fast": "claude-haiku-5-5",
                  "models": ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"],
                  "vision": True, "temp": True, "key_url": "https://console.anthropic.com/settings/keys"},
    "custom": {"label": "Другой (OpenAI-совместимый)", "kind": "openai", "base": "", "smart": "", "fast": "", "models": [],
               "vision": False, "tokens": "max_tokens", "temp": True, "optional_key": True,
               "key_url": ""},
}
CLOUD = [k for k, v in PROVIDERS.items() if v["kind"] != "ollama"]
NOT_CHAT = re.compile(r"(embed|imagen|veo|tts|image|live|aqa|audio|transcribe|moderation|whisper|dall-e|sora|realtime|"
                      r"search-preview|computer-use|robotics|lyria)", re.I)
VISION_LOCAL = re.compile(r"(llava|vision|gemma3|qwen2\.5vl|qwen3-vl|qwen2-vl|minicpm-v|moondream|bakllava|granite3\.2-vision|"
                          r"llama4|mistral-small3)", re.I)
# Минимальный лимит ответа для облака: «думающие» модели тратят часть лимита на рассуждения
CLOUD_MIN_TOKENS = 4096


def _mime(b64):
    return ("image/png" if b64.startswith("iVBOR") else "image/jpeg" if b64.startswith("/9j/") else
            "image/gif" if b64.startswith("R0lG") else "image/webp" if b64.startswith("UklG") else "image/png")


def _args(a):
    if isinstance(a, dict):
        return a
    try:
        v = json.loads(a or "{}")
        return v if isinstance(v, dict) else {}
    except Exception:
        return {}


def to_openai(messages):
    out, pending, n = [], [], 0
    for m in messages:
        role = m.get("role")
        if role == "assistant" and m.get("tool_calls"):
            calls, pending = [], []
            for c in m["tool_calls"]:
                fn = c.get("function", {})
                n += 1
                cid = f"call_{n}"
                pending.append((cid, fn.get("name", "")))
                calls.append({"id": cid, "type": "function", "function": {
                    "name": fn.get("name", ""), "arguments": json.dumps(_args(fn.get("arguments")), ensure_ascii=False)}})
            out.append({"role": "assistant", "content": m.get("content") or None, "tool_calls": calls})
        elif role == "tool":
            idx = next((i for i, (_, nm) in enumerate(pending) if nm == m.get("tool_name")), 0 if pending else None)
            if idx is None:
                out.append({"role": "user", "content": "Tool result: " + str(m.get("content", ""))})
            else:
                cid, _ = pending.pop(idx)
                out.append({"role": "tool", "tool_call_id": cid, "content": str(m.get("content", "")) or "ok"})
        elif role == "user" and m.get("images"):
            parts = [{"type": "text", "text": m.get("content", "") or "Опиши изображение."}]
            for b in m["images"]:
                parts.append({"type": "image_url", "image_url": {"url": f"data:{_mime(b)};base64,{b}"}})
            out.append({"role": "user", "content": parts})
        else:
            out.append({"role": role, "content": m.get("content", "")})
    return out


def to_anthropic(messages):
    """-> (system, messages): роли строго чередуются, результаты функций идут блоками tool_result в сообщении пользователя."""
    system, out, pending, n = [], [], [], 0

    def push(role, blocks):
        if out and out[-1]["role"] == role:
            out[-1]["content"].extend(blocks)
        else:
            out.append({"role": role, "content": list(blocks)})
    for m in messages:
        role = m.get("role")
        if role == "system":
            system.append(m.get("content", ""))
        elif role == "assistant":
            blocks = []
            if m.get("content"):
                blocks.append({"type": "text", "text": m["content"]})
            pending = []
            for c in m.get("tool_calls") or []:
                fn = c.get("function", {})
                n += 1
                cid = f"toolu_{n:04d}"
                pending.append((cid, fn.get("name", "")))
                blocks.append({"type": "tool_use", "id": cid, "name": fn.get("name", ""), "input": _args(fn.get("arguments"))})
            if blocks:
                push("assistant", blocks)
        elif role == "tool":
            idx = next((i for i, (_, nm) in enumerate(pending) if nm == m.get("tool_name")), 0 if pending else None)
            if idx is None:
                push("user", [{"type": "text", "text": "Tool result: " + str(m.get("content", ""))}])
            else:
                cid, _ = pending.pop(idx)
                push("user", [{"type": "tool_result", "tool_use_id": cid, "content": str(m.get("content", "")) or "ok"}])
        else:
            blocks = []
            for b in m.get("images") or []:
                blocks.append({"type": "image", "source": {"type": "base64", "media_type": _mime(b), "data": b}})
            blocks.append({"type": "text", "text": m.get("content", "") or "Опиши изображение."})
            push("user", blocks)
    while out and out[0]["role"] != "user":
        out.pop(0)
    return "\n\n".join(s for s in system if s), out


class Cloud:
    def __init__(self, cfg, secrets, pid):
        self.cfg, self.secrets, self.pid = cfg, secrets, pid
        self.spec = PROVIDERS[pid]

    @property
    def label(self):
        return self.spec["label"]

    @property
    def base(self):
        b = (self.cfg.get("base_urls") or {}).get(self.pid)
        if self.pid == "custom":
            b = b or self.cfg.get("custom_base_url")
        return (b or self.spec.get("base") or "").rstrip("/")

    def _key(self):
        k = self.secrets.get(self.pid)
        if not k and not self.spec.get("optional_key"):
            raise LLMError(f"Не задан API-ключ для «{self.label}». Откройте настройки → Модель → API-ключи.")
        return k

    def _headers(self):
        k = self._key()
        if self.spec["kind"] == "anthropic":
            return {"x-api-key": k, "anthropic-version": "2023-06-01", "content-type": "application/json"}
        h = {"Content-Type": "application/json"}
        if k:
            h["Authorization"] = "Bearer " + k
        return h

    def _limit(self, max_tokens):
        return max(CLOUD_MIN_TOKENS, int(max_tokens or 0))

    def _fail(self, status, text, model):
        msg = text
        try:
            j = json.loads(text)
            if isinstance(j, list) and j:
                j = j[0]
            e = j.get("error", j)
            msg = (e.get("message") if isinstance(e, dict) else str(e)) or text
        except Exception:
            pass
        low = (msg or "").lower()
        if status in (401, 403):
            return LLMError(f"{self.label}: ключ не принят (проверьте его в настройках → Модель → API-ключи). {msg[:120]}")
        if status == 402 or "insufficient" in low or "balance" in low or "quota" in low:
            return LLMError(f"{self.label}: не хватает средств или исчерпана квота. {msg[:140]}")
        if status == 429:
            return LLMError(f"{self.label}: слишком много запросов, подождите немного. {msg[:120]}")
        if status == 404:
            return LLMError(f"{self.label}: модель «{model}» не найдена. Нажмите ↻ в настройках, чтобы увидеть доступные.")
        if "tool" in low and ("support" in low or "not allowed" in low or "invalid" in low and "function" in low):
            return ToolsUnsupported(msg)
        return LLMError(f"{self.label}: HTTP {status}: {msg[:220]}")

    def _post(self, url, body, headers):
        try:
            r = requests.post(url, json=body, headers=headers, stream=True, timeout=(10, 120))
        except requests.exceptions.ConnectionError:
            raise LLMError(f"{self.label}: нет соединения с {self.base}. Проверьте интернет (или прокси/адрес в настройках).")
        except requests.exceptions.Timeout:
            raise LLMError(f"{self.label}: сервер не отвечает.")
        return r

    # ---------- общий вход ----------
    def chat_stream(self, model, messages, tools=None, cancel=None, max_tokens=None):
        if not model:
            raise LLMError(f"Не выбрана модель для «{self.label}». Настройки → Модель.")
        if self.spec["kind"] == "anthropic":
            yield from self._stream_anthropic(model, messages, tools, cancel, max_tokens)
        else:
            yield from self._stream_openai(model, messages, tools, cancel, max_tokens)

    # ---------- OpenAI-протокол ----------
    def _stream_openai(self, model, messages, tools, cancel, max_tokens):
        body = {"model": model, "messages": to_openai(messages), "stream": True,
                self.spec.get("tokens", "max_tokens"): self._limit(max_tokens)}
        if self.spec.get("temp", True):
            body["temperature"] = float(self.cfg.get("temperature", 0.5))
        if tools:
            body["tools"] = tools
        r = self._post(self.base + "/chat/completions", body, self._headers())
        if r.status_code != 200:
            txt = r.text
            r.close()
            raise self._fail(r.status_code, txt, model)
        acc, last = {}, 0
        try:
            for raw in r.iter_lines():
                if cancel is not None and cancel.is_set():
                    return
                if not raw:
                    continue
                line = raw.decode("utf-8", "replace")
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                try:
                    j = json.loads(payload)
                except Exception:
                    continue
                if j.get("error"):
                    raise self._fail(int(j["error"].get("code") or 500) if str(j["error"].get("code", "")).isdigit() else 500,
                                     json.dumps(j), model)
                ch = (j.get("choices") or [{}])[0]
                d = ch.get("delta") or {}
                th = d.get("reasoning_content") or d.get("reasoning")
                if th:
                    yield ("think", th)
                if d.get("content"):
                    yield ("token", d["content"])
                for tc in d.get("tool_calls") or []:
                    fn = tc.get("function") or {}
                    idx = tc.get("index")
                    if idx is None:
                        idx = len(acc) if (tc.get("id") or fn.get("name")) else last
                    last = idx
                    a = acc.setdefault(idx, {"name": "", "args": ""})
                    if fn.get("name"):
                        a["name"] += fn["name"]
                    if fn.get("arguments"):
                        a["args"] += fn["arguments"] if isinstance(fn["arguments"], str) else json.dumps(fn["arguments"])
        finally:
            r.close()
        calls = [{"function": {"name": a["name"], "arguments": _args(a["args"])}} for _, a in sorted(acc.items()) if a["name"]]
        if calls:
            yield ("tools", calls)

    # ---------- Anthropic ----------
    def _stream_anthropic(self, model, messages, tools, cancel, max_tokens):
        system, msgs = to_anthropic(messages)
        body = {"model": model, "max_tokens": self._limit(max_tokens), "stream": True, "messages": msgs}
        if system:
            body["system"] = system
        if self.spec.get("temp", True):
            body["temperature"] = max(0.0, min(1.0, float(self.cfg.get("temperature", 0.5))))
        if tools:
            body["tools"] = [{"name": t["function"]["name"], "description": t["function"].get("description", ""),
                              "input_schema": t["function"].get("parameters") or {"type": "object", "properties": {}}} for t in tools]
        r = self._post(self.base + "/v1/messages", body, self._headers())
        if r.status_code != 200:
            txt = r.text
            r.close()
            raise self._fail(r.status_code, txt, model)
        acc = {}
        try:
            for raw in r.iter_lines():
                if cancel is not None and cancel.is_set():
                    return
                if not raw:
                    continue
                line = raw.decode("utf-8", "replace")
                if not line.startswith("data:"):
                    continue
                try:
                    j = json.loads(line[5:].strip())
                except Exception:
                    continue
                t = j.get("type")
                if t == "content_block_start":
                    b = j.get("content_block") or {}
                    if b.get("type") == "tool_use":
                        acc[j.get("index", len(acc))] = {"name": b.get("name", ""), "json": ""}
                elif t == "content_block_delta":
                    d = j.get("delta") or {}
                    if d.get("type") == "text_delta" and d.get("text"):
                        yield ("token", d["text"])
                    elif d.get("type") == "thinking_delta" and d.get("thinking"):
                        yield ("think", d["thinking"])
                    elif d.get("type") == "input_json_delta":
                        a = acc.get(j.get("index"))
                        if a is not None:
                            a["json"] += d.get("partial_json", "")
                elif t == "error":
                    raise LLMError(f"{self.label}: " + str((j.get("error") or {}).get("message", "ошибка")))
                elif t == "message_stop":
                    break
        finally:
            r.close()
        calls = [{"function": {"name": a["name"], "arguments": _args(a["json"])}} for _, a in sorted(acc.items()) if a["name"]]
        if calls:
            yield ("tools", calls)

    # ---------- сервис ----------
    def list_models(self):
        h = self._headers()
        if self.spec["kind"] == "anthropic":
            r = requests.get(self.base + "/v1/models?limit=100", headers=h, timeout=15)
        else:
            r = requests.get(self.base + "/models", headers=h, timeout=15)
        if r.status_code != 200:
            raise self._fail(r.status_code, r.text, "")
        data = r.json().get("data") or r.json().get("models") or []
        ids = []
        for m in data:
            i = (m.get("id") or m.get("name") or "").replace("models/", "")
            if i and not NOT_CHAT.search(i):
                ids.append(i)
        return sorted(set(ids))

    def test(self, model):
        """Короткий пробный запрос: (ok, сообщение)."""
        try:
            text = ""
            for k, v in self.chat_stream(model, [{"role": "user", "content": "Reply with one word: ok"}], None, None, 64):
                if k == "token":
                    text += v
                if len(text) > 40:
                    break
            return True, (text.strip() or "ответ получен")[:60]
        except LLMError as e:
            return False, str(e)
        except Exception as e:
            log.exception("test provider")
            return False, f"{type(e).__name__}: {e}"
