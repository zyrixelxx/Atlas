import collections
import threading
import time
import json
from core.log import log


class UiBus:
    """Все вызовы в окно идут из ОДНОГО потока и пачками: pywebview не любит evaluate_js из многих потоков
    по сто раз в секунду (так окно может зависнуть или упасть). Уровень звука схлопывается до последнего значения,
    подряд идущие куски текста склеиваются."""
    MERGE = ("appendToken", "appendThink")

    def __init__(self, get_window):
        self._get = get_window
        self._q = collections.deque()
        self._level = None
        self._cv = threading.Condition()
        threading.Thread(target=self._loop, daemon=True, name="ui-bus").start()

    def send(self, name, args):
        with self._cv:
            if name == "setLevel":
                self._level = args[0]
            elif name in self.MERGE and self._q and self._q[-1][0] == name and self._q[-1][1][0] == args[0]:
                self._q[-1] = (name, [args[0], self._q[-1][1][1] + args[1]])
            else:
                self._q.append((name, list(args)))
            self._cv.notify()

    def _loop(self):
        while True:
            with self._cv:
                while not self._q and self._level is None:
                    self._cv.wait()
                items, lvl = list(self._q), self._level
                self._q.clear()
                self._level = None
            if lvl is not None:
                items.append(("setLevel", [lvl]))
            js = "window.ui&&(function(){var u=window.ui;" + "".join(
                "try{u.%s.apply(u,%s)}catch(e){};" % (n, json.dumps(a)) for n, a in items) + "})()"
            w = self._get()
            if w:
                try:
                    w.evaluate_js(js)
                except Exception as e:
                    log.debug("evaluate_js: %s", e)
            time.sleep(0.03)
