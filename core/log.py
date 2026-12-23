"""Журнал assistant.log — сюда пишутся ошибки и события микрофона. Присылайте его при проблемах."""
import logging
import sys
from logging.handlers import RotatingFileHandler

from .config import BASE

class Technical(logging.Formatter):
    def format(self, record):
        # Format only stable event identifiers, never args, exception messages or user data.
        event = f"{record.module}.{record.funcName}.{record.lineno}"
        kind = record.exc_info[0].__name__ if record.exc_info and record.exc_info[0] else ""
        return f"{self.formatTime(record, '%Y-%m-%d %H:%M:%S')} {record.levelname} {event} {kind}"


log = logging.getLogger("assistant")
if not log.handlers:
    log.setLevel(logging.INFO)
    fmt = Technical()
    try:
        fh = RotatingFileHandler(BASE / "assistant.log", maxBytes=600_000, backupCount=1, encoding="utf-8")
        fh.setFormatter(fmt)
        log.addHandler(fh)
    except Exception:
        pass
    try:
        sys.stderr.reconfigure(errors="replace")   # кириллица в консоли Windows
    except Exception:
        pass
    sh = logging.StreamHandler(sys.stderr)
    sh.setFormatter(fmt)
    log.addHandler(sh)
