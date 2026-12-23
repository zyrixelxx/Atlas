"""Единственная точка вывода звука. sounddevice.play/stop не потокобезопасны,
а звук играют сразу несколько потоков (голос, сигналы, остановка) — всё идёт через один замок."""
import threading
import time

_lock = threading.RLock()
_busy_until = 0.0


def play(data, sr, interrupt=True):
    """interrupt=False — не перебивать то, что уже играет (для коротких сигналов)."""
    global _busy_until
    import sounddevice as sd
    with _lock:
        if not interrupt and time.time() < _busy_until:
            return False
        sd.play(data, sr)
        _busy_until = time.time() + len(data) / sr
        return True


def stop():
    global _busy_until
    with _lock:
        _busy_until = 0.0
        try:
            import sounddevice as sd
            sd.stop()
        except Exception:
            pass
