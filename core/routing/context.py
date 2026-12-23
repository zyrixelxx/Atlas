import re
from .calendar import calendar
from .calculator import calculate
from ..util import norm
from ..router import words_to_digits, route
from .. import winctl


class Context:
    def __init__(self):
        self.last = self.undo = self.window = self.pending = None
        self.file_action = None

    def resolve(self, text, tools):
        t = words_to_digits(norm(text).strip("."))
        if self.pending:
            verb,self.pending = self.pending,None
            if t in ("отмена","не надо"):
                return None,"Отменено."
            if not route(text) and len(t.split()) <= 4 and not (calendar(text) or calculate(text)):
                text = verb+" "+text
                t = norm(text)
        if t in ("открой","включи","запусти","найди","покажи"):
            self.pending = t
            return None,"Что именно? Назовите объект."
        if t in ("повтори","повтори последнее"):
            return None,self.last or "Пока нечего повторять."
        if t in ("отмени последнее","верни как было"):
            if self.file_action and tools.files.undo and self.file_action is tools.files.undo[-1]:
                action,self.file_action = self.file_action,None
                target = action.get("path") or action.get("dst")
                if not tools.confirm(f"Отменить последнее изменение файла {target}?",True,"file"):
                    return None,"Отменено."
                return ("undo_last_change",{},False),None
            if self.undo is None:
                return None,"Нет обратимого действия."
            v,self.undo = self.undo,None
            return ("set_volume",dict(level=v),False),None
        if t in ("закрой его","закрой ее","закрой это"):
            return ("close_previous",{},False),None
        m = re.fullmatch(r"(?:сделай )?еще на (\d+)",t)
        if m:
            if self.undo is None:
                return None,"Что изменить?"
            return ("change_volume",dict(delta=self.direction*int(m[1])),False),None
        result = calendar(text) or calculate(text.rstrip("."))
        if result:
            return None,result
        return text,None

    def before(self, tool, args, tools):
        self.undo = self.file_action = None
        if tool in ("set_volume","change_volume"):
            try:
                self.undo = tools._get_vol()
                self.direction = -1 if args.get("delta",args.get("level",self.undo)-self.undo)<0 else 1
            except Exception:
                self.undo = self.file_action = None
        if tool == "open_target":
            self.window = args.get("name")

    def close(self, tools):
        name = self.window
        if not name:
            return "Укажите окно для закрытия."
        wins = [w for w in winctl.window_list() if name.lower() in (w["title"]+" "+w["proc"]).lower()]
        if len(wins)!=1:
            return "Укажите точное окно. Однозначного совпадения нет."
        w = wins[0]
        if not tools.confirm("Закрыть "+w["title"]+"?", True, "action"):
            return "Отменено."
        winctl.window_op("close",w["hwnd"])
        self.window = None
        return "Запрос на закрытие отправлен."
