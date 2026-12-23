"""Окна, клавиатура, мышь и экран Windows (только ctypes, без лишних зависимостей).

Главное, что тут решено: когда команду дали текстом, активным окном является само приложение-ассистент.
Нажатия клавиш и клики должны уходить в ПРЕДЫДУЩЕЕ окно (браузер, редактор…), поэтому перед ними вызывается focus_target().
"""
import base64
import io
import os
import sys
import time

WIN = sys.platform == "win32"
OWN_PID = os.getpid()

if WIN:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)      # координаты в реальных пикселях экрана
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass
    ULONG_PTR = ctypes.c_size_t

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


def _need_win():
    if not WIN:
        raise RuntimeError("доступно только в Windows")


# ---------------- клавиши ----------------
VK = {"ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "windows": 0x5B,
      "tab": 0x09, "enter": 0x0D, "return": 0x0D, "esc": 0x1B, "escape": 0x1B, "space": 0x20, "backspace": 0x08,
      "delete": 0x2E, "del": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23, "pageup": 0x21, "pgup": 0x21,
      "pagedown": 0x22, "pgdn": 0x22, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "capslock": 0x14,
      "printscreen": 0x2C, "prtsc": 0x2C, "menu": 0x5D,
      "playpause": 0xB3, "nexttrack": 0xB0, "prevtrack": 0xB1, "mediastop": 0xB2,
      "volumeup": 0xAF, "volumedown": 0xAE, "volumemute": 0xAD,
      ",": 0xBC, "comma": 0xBC, ".": 0xBE, "period": 0xBE, "-": 0xBD, "minus": 0xBD, "=": 0xBB, "plus": 0xBB,
      "equals": 0xBB, "/": 0xBF, ";": 0xBA, "'": 0xDE, "`": 0xC0, "[": 0xDB, "]": 0xDD, "\\": 0xDC}
for _i in range(1, 25):
    VK["f%d" % _i] = 0x6F + _i
EXTENDED = {0x2D, 0x2E, 0x24, 0x23, 0x21, 0x22, 0x25, 0x26, 0x27, 0x28, 0x5B, 0x5D, 0x2C}
MODS = {"ctrl", "control", "shift", "alt", "win", "windows"}
KEY_ALIASES = {"контрол": "ctrl", "шифт": "shift", "альт": "alt", "энтер": "enter", "пробел": "space", "таб": "tab"}


def parse_keys(keys):
    """'ctrl+shift+t' -> [0x11, 0x10, 0x54]"""
    codes = []
    for k in str(keys).lower().replace(" ", "").split("+"):
        if not k:
            continue
        k = KEY_ALIASES.get(k, k)
        if k in VK:
            codes.append(VK[k])
        elif len(k) == 1 and k.isascii() and k.isalnum():
            codes.append(ord(k.upper()))
        else:
            raise ValueError(f"неизвестная клавиша «{k}» в «{keys}»")
    if not codes:
        raise ValueError("пустое сочетание клавиш")
    return codes


def _send(inputs):
    arr = (INPUT * len(inputs))(*inputs)
    sent = user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))
    if sent != len(inputs):
        raise RuntimeError("Windows не принял ввод (возможно, активно окно с повышенными правами)")


def _key_input(vk, up=False, scan=0, unicode=False):
    flags = 0
    if up:
        flags |= 0x0002
    if unicode:
        flags |= 0x0004
    elif vk in EXTENDED:
        flags |= 0x0001
    i = INPUT(type=1)
    i.u.ki = KEYBDINPUT(0 if unicode else vk, scan, flags, 0, 0)
    return i


def key_combo(keys, hold=0.0):
    """Нажать сочетание клавиш: все вниз по порядку, потом вверх в обратном."""
    _need_win()
    codes = parse_keys(keys)
    _send([_key_input(c) for c in codes])
    if hold:
        time.sleep(hold)
    _send([_key_input(c, up=True) for c in reversed(codes)])


def type_text(text, delay=0.004):
    """Напечатать текст (любые символы, включая кириллицу)."""
    _need_win()
    for ch in str(text):
        if ch in "\r":
            continue
        if ch == "\n":
            key_combo("enter")
            continue
        if ch == "\t":
            key_combo("tab")
            continue
        data = ch.encode("utf-16-le")
        units = [int.from_bytes(data[i:i + 2], "little") for i in range(0, len(data), 2)]
        ev = []
        for u in units:
            ev.append(_key_input(0, scan=u, unicode=True))
        for u in units:
            ev.append(_key_input(0, up=True, scan=u, unicode=True))
        _send(ev)
        time.sleep(delay)


# ---------------- мышь ----------------
def screen_size():
    _need_win()
    return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


def _mouse(flags, data=0):
    i = INPUT(type=0)
    i.u.mi = MOUSEINPUT(0, 0, data & 0xFFFFFFFF, flags, 0, 0)
    return i


def click(x, y, button="left", double=False):
    _need_win()
    w, h = screen_size()
    x, y = max(0, min(w - 1, int(x))), max(0, min(h - 1, int(y)))
    user32.SetCursorPos(x, y)
    time.sleep(0.04)
    down, up = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}.get(button, (0x0002, 0x0004))
    for _ in range(2 if double else 1):
        _send([_mouse(down)])
        time.sleep(0.03)
        _send([_mouse(up)])
        time.sleep(0.06)


def scroll(amount):
    """amount > 0 — вверх, < 0 — вниз (в «щелчках» колеса)."""
    _need_win()
    _send([_mouse(0x0800, int(amount) * 120)])


# ---------------- окна ----------------
def _proc_name(pid):
    h = kernel32.OpenProcess(0x1000, False, pid)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(520)
        n = wintypes.DWORD(520)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
            return os.path.splitext(os.path.basename(buf.value))[0].lower()
    finally:
        kernel32.CloseHandle(h)
    return ""


def _info(hwnd):
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return {"hwnd": int(hwnd), "title": buf.value, "pid": pid.value, "proc": _proc_name(pid.value)}


def foreground():
    if not WIN:
        return {"hwnd": 0, "title": "", "pid": 0, "proc": ""}
    h = user32.GetForegroundWindow()
    return _info(h) if h else {"hwnd": 0, "title": "", "pid": 0, "proc": ""}


def window_list(include_own=False, limit=40):
    """Видимые окна верхнего уровня в порядке «сверху вниз»."""
    if not WIN:
        return []
    out = []
    cloaked = wintypes.DWORD()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        try:
            if not user32.IsWindowVisible(hwnd) or user32.GetWindowTextLengthW(hwnd) == 0:
                return True
            if user32.GetWindowLongW(hwnd, -20) & 0x80:          # WS_EX_TOOLWINDOW
                return True
            try:
                ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)
                if cloaked.value:
                    return True
            except Exception:
                pass
            info = _info(hwnd)
            if info["title"] in ("Program Manager", "Settings") and info["proc"] in ("explorer", ""):
                return True
            if not include_own and info["pid"] == OWN_PID:
                return True
            info["minimized"] = bool(user32.IsIconic(hwnd))
            out.append(info)
        except Exception:
            pass
        return len(out) < limit
    user32.EnumWindows(cb, 0)
    return out


def target_window():
    """Окно, с которым пользователь работает: активное, а если активен сам ассистент — предыдущее."""
    fg = foreground()
    if fg["pid"] != OWN_PID and fg["hwnd"]:
        return fg
    for w in window_list():
        if not w.get("minimized"):
            return w
    return fg


def activate(hwnd):
    _need_win()
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)
    user32.keybd_event(0x12, 0, 0, 0)                  # «нажатие Alt» снимает запрет Windows на смену активного окна
    user32.keybd_event(0x12, 0, 2, 0)
    user32.SetForegroundWindow(hwnd)
    for _ in range(12):
        if user32.GetForegroundWindow() == hwnd:
            return True
        time.sleep(0.05)
    return False


def focus_target():
    """Если активно окно ассистента — переключиться на предыдущее. Возвращает информацию об окне, которое получит ввод."""
    if not WIN:
        return {"hwnd": 0, "title": "", "pid": 0, "proc": ""}
    fg = foreground()
    if fg["pid"] == OWN_PID:
        t = target_window()
        if t["hwnd"] and t["pid"] != OWN_PID:
            activate(t["hwnd"])
            time.sleep(0.15)
            return t
    return fg


def find_window(name):
    """Окно по части заголовка или имени процесса."""
    n = (name or "").lower().strip()
    for w in window_list():
        if n and (n in w["title"].lower() or n == w["proc"] or n in w["proc"]):
            return w
    return None


def window_op(op, hwnd=None):
    _need_win()
    hwnd = hwnd or focus_target()["hwnd"]
    if not hwnd:
        raise RuntimeError("нет подходящего окна")
    code = {"minimize": 6, "maximize": 3, "restore": 9}.get(op)
    if code:
        user32.ShowWindow(hwnd, code)
    elif op == "close":
        user32.PostMessageW(hwnd, 0x0010, 0, 0)         # WM_CLOSE
    else:
        raise ValueError("неизвестная операция с окном")


# ---------------- экран ----------------
def screenshot(max_w=1280):
    """-> (png в base64, коэффициент масштаба, (ширина, высота) картинки). Нужен пакет pillow."""
    from PIL import ImageGrab
    img = ImageGrab.grab()
    full_w = img.width
    scale = 1.0
    if img.width > max_w:
        scale = max_w / img.width
        img = img.resize((max_w, int(img.height * scale)))
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode(), scale, (img.width, img.height), full_w
