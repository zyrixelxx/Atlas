"""Короткие сигналы: «услышал», «начал слушать», «ошибка». Без них непонятно, работает ли микрофон."""
import threading

import numpy as np

SR = 22050


def _tone(freq, dur, vol=0.16):
    t = np.arange(int(SR * dur)) / SR
    env = np.minimum(1, np.minimum(t / 0.01, (dur - t) / 0.03))
    return (np.sin(2 * np.pi * freq * t) * env * vol).astype(np.float32)


KINDS = {
    "ok": [(880, .07), (1320, .09)],
    "start": [(660, .08)],
    "error": [(330, .18)],
    "alarm": [(988, .14), (1319, .14), (988, .14), (1319, .14), (988, .14), (1319, .26)],
}


def beep(kind="ok"):
    def run():
        try:
            from . import audio
            data = np.concatenate([_tone(f, d) for f, d in KINDS[kind]])
            audio.play(data, SR, interrupt=False)
        except Exception:
            pass
    threading.Thread(target=run, daemon=True).start()
