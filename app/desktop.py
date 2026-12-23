"""Desktop integration lives only while the webview is running."""
import threading


class Desktop:
    def __init__(self, api):
        self.api = api
        self.icon = self.keys = None

    def show(self):
        w = self.api._window
        w.show()
        w.restore()
        self.api._ui("focusInput")

    def close(self):
        if self.icon:
            self.icon.stop()
            self.icon = None
        if self.keys:
            self.keys.stop()
            self.keys = None

    def configure(self):
        self.close()
        key = self.api._cfg["hotkey"].strip()
        if key:
            try:
                from pynput.keyboard import GlobalHotKeys
                self.keys = GlobalHotKeys({key:self.show})
                self.keys.start()
            except Exception:
                self.keys = None
                self.api._notify("Не удалось назначить сочетание клавиш","error")
        if self.api._cfg["tray"]:
            try:
                import pystray
                from PIL import Image, ImageDraw
                img = Image.new("RGB",(64,64),"#071424")
                pen = ImageDraw.Draw(img)
                pen.ellipse((6,6,58,58),outline="#45dcff",width=6)
                pen.ellipse((22,22,42,42),fill="#a5efff")
                menu = pystray.Menu(pystray.MenuItem("Открыть", self.show, default=True),
                                    pystray.MenuItem("Остановить",self.api.stop),
                                    pystray.MenuItem("Выход",lambda: self.api._window.destroy()))
                self.icon = pystray.Icon("Assistant",img,"Ассистент",menu)
                threading.Thread(target=self.icon.run,daemon=True).start()
            except Exception:
                self.icon = None
                self.api._notify("Не удалось создать значок в трее","error")
