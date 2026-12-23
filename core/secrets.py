"""Хранилище API-ключей. В Windows ключи шифруются DPAPI: расшифровать их может только ваша учётная запись."""
import base64
import sys

from .storage import BASE, read_json, write_json
from .log import log

PATH = BASE / "secrets.json"
WIN = sys.platform == "win32"


def _blob(data):
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
    buf = ctypes.create_string_buffer(data, len(data))
    return BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf, BLOB


def _dpapi(data, protect):
    import ctypes
    inb, keep, BLOB = _blob(data)
    out = BLOB()
    crypt = ctypes.windll.crypt32
    if protect:
        ok = crypt.CryptProtectData(ctypes.byref(inb), "assistant", None, None, None, 0, ctypes.byref(out))
    else:
        ok = crypt.CryptUnprotectData(ctypes.byref(inb), None, None, None, None, 0, ctypes.byref(out))
    if not ok:
        raise OSError("DPAPI error")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


class Secrets:
    def __init__(self, path=None):
        self.path = path or PATH
        self._d = read_json(self.path, {})

    def _save(self):
        write_json(self.path, self._d)

    def get(self, name):
        e = self._d.get(name)
        if not e:
            return ""
        try:
            raw = base64.b64decode(e["d"])
            if e.get("v") == "dpapi":
                raw = _dpapi(raw, False)
            return raw.decode("utf-8")
        except Exception:
            log.warning("ключ «%s» не удалось расшифровать (другая учётная запись Windows?)", name)
            return ""

    def set(self, name, value):
        value = (value or "").strip()
        if not value:
            return self.delete(name)
        raw = value.encode("utf-8")
        try:
            if WIN:
                self._d[name] = {"v": "dpapi", "d": base64.b64encode(_dpapi(raw, True)).decode()}
            else:
                raise OSError("no dpapi")
        except Exception:
            self._d[name] = {"v": "b64", "d": base64.b64encode(raw).decode()}      # не Windows: хотя бы не открытым текстом
        self._save()

    def delete(self, name):
        if self._d.pop(name, None) is not None:
            self._save()

    def has(self, name):
        return bool(self.get(name))

    def mask(self, name):
        k = self.get(name)
        if not k:
            return ""
        return (k[:3] + "…" + k[-4:]) if len(k) > 12 else "•••••"
