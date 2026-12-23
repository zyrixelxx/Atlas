"""Запись действий: клики мышью и нажатия клавиш превращаются в список действий команды.

Остановка: кнопка в окне ассистента или клавиша F8. Клики по самому окну ассистента не записываются.
Нужен пакет pynput (pip install pynput).
"""
import threading
import time


class Recorder:
    def __init__(self, own_rect=None):
        self.events = []                  # (t, kind, data)
        self.active = False
        self.t0 = 0.0
        self._ml = self._kl = None
        self._mods = set()
        self._own_rect = own_rect         # функция -> (x, y, w, h) окна ассистента
        self._done = threading.Event()
        self.result = None

    def start(self):
        try:
            from pynput import keyboard, mouse
        except ImportError:
            raise RuntimeError("Для записи нужен пакет pynput: pip install pynput (или перезапустите run.bat)")
        self.events, self._mods = [], set()
        self.t0 = time.time()
        self.active = True
        self._keyboard = keyboard

        def on_click(x, y, button, pressed):
            if not pressed or not self.active:
                return
            r = self._own_rect() if self._own_rect else None
            if r and r[0] <= x <= r[0] + r[2] and r[1] <= y <= r[1] + r[3]:
                return
            self.events.append((time.time(), "click", {"x": int(x), "y": int(y), "button": button.name if button.name in ("left", "right", "middle") else "left"}))

        def on_scroll(x, y, dx, dy):
            if self.active and dy:
                self.events.append((time.time(), "scroll", {"amount": int(dy)}))

        def name_of(key):
            if isinstance(key, keyboard.KeyCode):
                if key.char and ord(key.char) >= 32:
                    return key.char
                vk = getattr(key, "vk", None)
                return chr(vk).lower() if vk and 48 <= vk <= 90 else None
            n = key.name or ""
            for a, b in (("ctrl_l", "ctrl"), ("ctrl_r", "ctrl"), ("shift_l", "shift"), ("shift_r", "shift"), ("alt_l", "alt"),
                         ("alt_r", "alt"), ("alt_gr", "alt"), ("cmd_l", "win"), ("cmd_r", "win"), ("cmd", "win"), ("page_up", "pageup"),
                         ("page_down", "pagedown"), ("caps_lock", "capslock"), ("print_screen", "printscreen")):
                if n == a:
                    return b
            return n

        def on_press(key):
            if not self.active:
                return
            if key == keyboard.Key.f8:
                self.stop()
                return False
            n = name_of(key)
            if not n:
                return
            if n in ("ctrl", "shift", "alt", "win"):
                self._mods.add(n)
                return
            self.events.append((time.time(), "key", {"key": n, "mods": sorted(self._mods, key=["ctrl", "alt", "shift", "win"].index)}))

        def on_release(key):
            self._mods.discard(name_of(key))

        self._ml = mouse.Listener(on_click=on_click, on_scroll=on_scroll)
        self._kl = keyboard.Listener(on_press=on_press, on_release=on_release)
        self._ml.start()
        self._kl.start()

    def stop(self):
        """-> список действий для команды."""
        was = self.active
        self.active = False
        for lst in (self._ml, self._kl):
            try:
                if lst:
                    lst.stop()
            except Exception:
                pass
        self._done.set()
        if was:
            self.result = self.actions()
        return self.result or []

    def actions(self):
        ev = list(self.events)
        # клик по кнопке «Стоп» в самом окне отфильтрован по координатам; на случай остановки по F8 — ничего лишнего не остаётся
        out, buf, last_t = [], "", None

        def flush():
            nonlocal buf
            if buf:
                out.append({"type": "type", "text": buf})
                buf = ""

        for t, kind, d in ev:
            gap = t - last_t if last_t else 0
            last_t = t
            if gap >= 0.8 and (out or buf):
                flush()
                out.append({"type": "wait", "seconds": round(min(gap, 10), 1)})
            if kind == "key":
                mods, k = d["mods"], d["key"]
                plain = not mods or mods == ["shift"]
                if plain and len(k) == 1:
                    buf += k                                  # pynput уже отдаёт «A» при зажатом Shift
                elif not mods and k == "space":
                    buf += " "
                elif not mods and k == "enter":
                    buf += "\n"
                else:
                    flush()
                    out.append({"type": "hotkey", "keys": "+".join(mods + [k])})
            elif kind == "click":
                flush()
                prev = out[-1] if out else None
                if prev and prev.get("type") == "click" and (prev["x"], prev["y"], prev["button"]) == (d["x"], d["y"], d["button"]) and gap < 0.5:
                    prev["double"] = True
                else:
                    out.append({"type": "click", "x": d["x"], "y": d["y"], "button": d["button"], "double": False})
            elif kind == "scroll":
                flush()
                if out and out[-1].get("type") == "scroll" and gap < 0.6:
                    out[-1]["amount"] += d["amount"]
                else:
                    out.append({"type": "scroll", "amount": d["amount"]})
        flush()
        while out and out[-1]["type"] == "wait":
            out.pop()
        return out
