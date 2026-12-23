"""Обработка голоса: питч, металлический «цифровой» оттенок, кольцевая модуляция, эхо."""
import numpy as np

try:
    from scipy import signal
except Exception:  # scipy необязателен, но без него эффекты беднее
    signal = None

# pitch — сдвиг в полутонах, который применяется ВСЕГДА (профиль голоса)
PRESETS = {
    "jarvis": dict(pitch=0.0, hp=90, lp=9500, echo=[(9, .22), (21, .13)], ring=None, drive=1.5, air=0.40),
    "friday": dict(pitch=0.0, hp=110, lp=10500, echo=[(17, .10), (43, .10), (79, .07)], ring=None, drive=1.15, air=0.28),
    "ultron": dict(pitch=-2.5, hp=70, lp=6500, echo=[(27, .36), (58, .22)], ring=(46, .30), drive=3.2, air=0.0),
    "none": dict(pitch=0.0, hp=0, lp=0, echo=[], ring=None, drive=0, air=0.0),
}


def preset_pitch(name):
    return PRESETS.get(name, PRESETS["none"])["pitch"]


def _filt(x, sr, fc, kind):
    if signal is None or fc <= 0 or fc >= sr / 2:
        return x
    sos = signal.butter(2, fc, kind, fs=sr, output="sos")
    return signal.sosfilt(sos, x).astype(np.float32)


def resample_ratio(x, ratio):
    """ratio>1 — выше и короче, ratio<1 — ниже и длиннее."""
    if abs(ratio - 1.0) < 1e-3 or len(x) < 4:
        return x
    idx = np.arange(0, len(x) - 1, ratio)
    return np.interp(idx, np.arange(len(x)), x).astype(np.float32)


def process(x, sr, preset, amount, ratio):
    x = resample_ratio(x.astype(np.float32), ratio)
    p = PRESETS.get(preset, PRESETS["none"])
    amount = max(0.0, float(amount))
    if preset == "none" or amount == 0:
        return _norm(x)
    y = x
    if p["hp"]:
        y = _filt(y, sr, p["hp"], "highpass")
    if p["lp"]:
        y = _filt(y, sr, p["lp"], "lowpass")
    if p["air"]:
        y = y + _filt(x, sr, 3000, "highpass") * p["air"]
    if p["ring"]:
        hz, mix = p["ring"]
        t = np.arange(len(y)) / sr
        y = y * (1 - mix) + y * np.sin(2 * np.pi * hz * t).astype(np.float32) * mix
    if p["echo"]:
        out = y.copy()
        for ms, g in p["echo"]:
            d = int(sr * ms / 1000)
            if 0 < d < len(y):
                out[d:] += y[:-d] * g
        y = out
    if p["drive"]:
        d = p["drive"]
        y = np.tanh(y * d) / np.tanh(d)
    y = _norm(y)
    x = _norm(x)
    return _norm(x * (1 - min(amount, 1.0)) + y * min(amount, 1.0) + (y - x) * max(0.0, amount - 1.0))


def _norm(x, peak=0.9):
    m = float(np.max(np.abs(x))) if len(x) else 0.0
    return (x / m * peak).astype(np.float32) if m > 1e-6 else x.astype(np.float32)
