"""Windows desktop entry point."""
import faulthandler
import os
import sys
import threading
# GUI launchers provide no console streams.
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
# A smoke run must never load or execute existing jobs.
if "--smoke" in sys.argv:
    import tempfile
    _profile = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    os.environ["ASSISTANT_DATA"] = _profile.name

import webview
from core.log import log
from app.desktop import Desktop
from app.api import Api, UI_DIR, BASE

_crash_file = None


def main():
    global _crash_file
    try:
        _crash_file = open(BASE / "crash.log", "a", buffering=1)
        faulthandler.enable(_crash_file)      # при аварийном падении (не Python-ошибка) тут будет след
    except Exception:
        pass

    def hook(args):
        log.error("необработанная ошибка в потоке %s", args.thread.name if args.thread else "?",
                  exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
    threading.excepthook = hook
    smoke = "--smoke" in sys.argv
    try:
        api = Api()
    except Exception as exc:
        log.exception("startup")
        print(f"Не удалось загрузить профиль {BASE}. {exc}",file=sys.stderr)
        raise SystemExit(1) from exc
    if smoke:
        api._cfg["tray"] = False
        api._cfg["hotkey"] = ""
        api._cfg["voice_enabled"] = False
        api._cfg["private"] = True
        api._cfg["setup_done"] = False
        api._bootstrap = lambda: None
        api._ensure_voice_pack = lambda: None
    window = webview.create_window("Ассистент", url=str(UI_DIR / "index.html"), js_api=api,
                                   hidden=smoke, width=1360, height=840, min_size=(390, 410), background_color="#050a12")
    api._window = window
    window.events.closed += api._shutdown
    api._desktop = Desktop(api)
    window.events.closed += api._desktop.close
    window.events.loaded += api._desktop.configure
    # Краш страницы WebView2 (STATUS_ACCESS_VIOLATION) чаще всего из-за графического драйвера/GPU-процесса Edge:
    # по умолчанию рисуем программно (аватар — обычный canvas 2D, ему GPU не нужен). Свои флаги: переменная WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS,
    # вернуть GPU: python main.py --gpu
    if "--gpu" not in sys.argv:
        os.environ.setdefault("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "--disable-gpu --disable-gpu-compositing --disable-features=CalculateNativeWinOcclusion")
    log.info("WebView2 аргументы: %s", os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "(по умолчанию)"))
    if smoke:
        from app.smoke import run
        webview.start(run, window)
        if not run.passed:
            sys.exit(1)
        return
    webview.start(debug="--debug" in sys.argv, http_server="--http" in sys.argv)


if __name__ == "__main__":
    main()
