"""Файловые инструменты ассистента (как у Claude Code): читать, создавать, править, переносить, удалять.
Безопасность: свободно работает в «безопасных зонах» (Рабочий стол, Документы, Загрузки, Картинки, Музыка, Видео,
папка ассистента и добавленные вами). Всё вне их, удаление и перезапись спрашивают разрешение. Перед правкой
делается копия в backups/, последнее изменение можно отменить. Системные папки Windows и файл с ключами недоступны."""
import difflib
import fnmatch
import os
import re
import shutil
import sys
import time
import zipfile
from pathlib import Path

from .storage import BASE, ROOT
from .log import log

WIN = sys.platform == "win32"
MAX_READ = 14000                      # символов за один read_file
MAX_BYTES = 2_000_000                 # больше этого читаем только начало
SKIP_DIRS = {"node_modules", ".git", ".venv", "__pycache__", "appdata", "$recycle.bin", "system volume information"}
RISKY_EXT = {".exe", ".bat", ".cmd", ".ps1", ".vbs", ".reg", ".lnk", ".dll", ".msi", ".scr", ".com", ".hta", ".sys"}
DENY_NAMES = {"secrets.json"}
KNOWN_GUIDS = {
    "desktop": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641", "documents": "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
    "downloads": "374DE290-123F-4565-9164-39C4925E467B", "pictures": "33E28130-4E1E-4676-835A-98395C3BC3BB",
    "music": "4BD8D571-6D19-48D3-BE97-422220080E43", "videos": "18989B1D-99B5-42FD-8BE7-A6BB6C6CB1D0",
}
ALIASES = {
    "desktop": ("рабочий стол", "рабочем столе", "рабочего стола", "рабочему столу", "десктоп", "desktop", "стол"),
    "documents": ("мои документы", "документы", "документах", "документов", "documents", "docs"),
    "downloads": ("загрузки", "загрузках", "загрузок", "downloads", "скачанное"),
    "pictures": ("изображения", "картинки", "картинках", "фото", "pictures", "images"),
    "music": ("музыка", "музыке", "музыку", "music"),
    "videos": ("видео", "videos"),
    "home": ("домашняя папка", "домашней папке", "home", "~"),
    "assistant": ("папка ассистента", "папке ассистента", "assistant"),
}


def known_folder(key):
    """Реальный путь системной папки (учитывает перенос Рабочего стола в OneDrive)."""
    if WIN and key in KNOWN_GUIDS:
        try:
            import ctypes
            import uuid
            from ctypes import wintypes

            class GUID(ctypes.Structure):
                _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]
            g = GUID.from_buffer_copy(uuid.UUID(KNOWN_GUIDS[key]).bytes_le)
            out = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(out)) == 0:
                p = out.value
                ctypes.windll.ole32.CoTaskMemFree(out)
                if p:
                    return Path(p)
        except Exception as e:
            log.debug("known_folder: %s", e)
    home = Path.home()
    names = {"desktop": "Desktop", "documents": "Documents", "downloads": "Downloads", "pictures": "Pictures",
             "music": "Music", "videos": "Videos"}
    return home / names[key] if key in names else home


def _recycle(path):
    """В корзину Windows (можно восстановить). Не получилось — в папку trash рядом с ассистентом."""
    if WIN:
        try:
            import ctypes
            from ctypes import wintypes

            class OP(ctypes.Structure):
                _pack_ = 1 if ctypes.sizeof(ctypes.c_void_p) == 4 else 0
                _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                            ("pTo", wintypes.LPCWSTR), ("fFlags", wintypes.WORD), ("aborted", wintypes.BOOL),
                            ("maps", ctypes.c_void_p), ("title", wintypes.LPCWSTR)]
            op = OP()
            op.wFunc, op.pFrom, op.pTo = 3, str(path) + "\0", None
            op.fFlags = 0x40 | 0x10 | 0x04 | 0x400          # ALLOWUNDO | NOCONFIRMATION | SILENT | NOERRORUI
            if ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) == 0 and not op.aborted:
                return "в корзину"
        except Exception as e:
            log.debug("recycle: %s", e)
    trash = BASE / "trash"
    trash.mkdir(exist_ok=True)
    dest = trash / f"{time.strftime('%Y%m%d-%H%M%S')}_{Path(path).name}"
    shutil.move(str(path), str(dest))
    return f"в папку {dest}"


def _decode(raw):
    """-> (текст, кодировка). BOM сохраняем только если он был в файле."""
    try:
        return raw.decode("utf-8-sig"), ("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8")
    except Exception:
        pass
    try:
        return raw.decode("cp1251"), "cp1251"
    except Exception:
        return raw.decode("latin-1"), "latin-1"


def _xml_text(xml):
    xml = re.sub(r"</w:p>|</a:p>|<w:br/>", "\n", xml)
    xml = re.sub(r"<[^>]+>", "", xml)
    return re.sub(r"\n{3,}", "\n\n", xml.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')).strip()


def extract_text(path):
    """Текст из файла: обычный текст, docx, pptx, xlsx (упрощённо), pdf. -> (текст | None, пояснение)."""
    p = Path(path)
    ext = p.suffix.lower()
    try:
        if ext == ".docx":
            with zipfile.ZipFile(p) as z:
                return _xml_text(z.read("word/document.xml").decode("utf-8", "replace")), ""
        if ext == ".pptx":
            with zipfile.ZipFile(p) as z:
                names = sorted((n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml", n)),
                               key=lambda n: int(re.findall(r"\d+", n)[0]))
                return "\n\n".join(f"[Слайд {i}]\n" + _xml_text(z.read(n).decode("utf-8", "replace")) for i, n in enumerate(names, 1)), ""
        if ext == ".xlsx":
            with zipfile.ZipFile(p) as z:
                if "xl/sharedStrings.xml" not in z.namelist():
                    return "", "в таблице нет текста"
                s = z.read("xl/sharedStrings.xml").decode("utf-8", "replace")
                return " | ".join(_xml_text(x) for x in re.findall(r"<si>(.*?)</si>", s, re.S)), "ячейки с текстом, без структуры строк"
        if ext == ".pdf":
            try:
                from pypdf import PdfReader
            except Exception:
                return None, "для PDF нужна библиотека pypdf (pip install pypdf)"
            r = PdfReader(str(p))
            return "\n\n".join((pg.extract_text() or "") for pg in r.pages[:60]).strip(), f"страниц: {len(r.pages)}"
        if ext in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".mp3", ".mp4", ".zip", ".rar", ".7z", ".exe", ".dll"):
            return None, f"это не текстовый файл ({ext})"
        with open(p, "rb") as f:
            raw = f.read(MAX_BYTES)
        if b"\0" in raw[:4096]:
            return None, "бинарный файл"
        return _decode(raw)[0], ""
    except Exception as e:
        return None, f"не удалось прочитать: {e}"


class FileOps:
    def __init__(self, cfg, confirm_cb, ui_cb, folders=None, base=None):
        self.cfg, self.confirm, self.ui = cfg, confirm_cb, ui_cb
        self.base = Path(base) if base else BASE
        self._folders = folders or {}
        self.grants = set()                       # файлы, прикреплённые к сообщению: доступны для чтения и правки
        self.undo = []
        self.bdir = self.base / "backups"
        self._clean_backups()

    # ---------- пути ----------
    def folder(self, key):
        if key in self._folders:
            return Path(self._folders[key])
        if key == "assistant":
            return self.base
        return known_folder(key)

    def t(self, ru, en):
        return ru if self.cfg.get("language", "ru") == "ru" else en

    def resolve(self, raw):
        s = os.path.expandvars((raw or "").strip().strip('"').strip("'").strip())
        if not s:
            return self.folder("desktop")
        s = re.sub(r"^(?:на|в|во|из|с|со)\s+", "", s, flags=re.I)
        low = s.lower().replace("\\", "/")
        for key, names in ALIASES.items():
            for a in sorted(names, key=len, reverse=True):
                if low == a or low.startswith(a + "/"):
                    rest = s.replace("\\", "/")[len(a):].lstrip("/")
                    return self.folder(key) / rest if rest else self.folder(key)
        if s.startswith("~"):
            return Path.home() / s[1:].lstrip("/\\")
        p = Path(s)
        if not p.is_absolute() and not (WIN and re.match(r"^[A-Za-z]:", s)):
            return self.folder("desktop") / s                    # относительный путь — от Рабочего стола
        return p

    def roots(self):
        keys = ("desktop", "documents", "downloads", "pictures", "music", "videos", "assistant")
        r = [self.folder(k) for k in keys] + [Path(x) for x in (self.cfg.get("file_roots") or []) if x]
        return [Path(os.path.realpath(x)) for x in r]

    @staticmethod
    def _under(p, root):
        try:
            return os.path.commonpath([str(p).lower(), str(root).lower()]) == str(root).lower()
        except ValueError:
            return False

    def _real(self, p):
        return Path(os.path.realpath(p))

    def _denied(self, rp):
        if any(rp.name.lower()==n or rp.name.lower().startswith(n+".") for n in DENY_NAMES) and any(self._under(rp,self._real(p)) for p in (self.base,ROOT)):
            return self.t("Этот файл хранит ключи, доступ закрыт.", "That file holds keys; access denied.")
        if WIN:
            low = str(rp).lower()
            for env in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData"):
                v = os.environ.get(env)
                if v and self._under(rp, Path(os.path.realpath(v))) and low != v.lower():
                    return self.t("Системные папки Windows закрыты для файловых инструментов.", "System folders are off limits.")
        if rp.parent == rp:
            return self.t("Корень диска трогать нельзя.", "Cannot touch a drive root.")
        return None

    def _inside(self, rp):
        if any(self._under(rp, r) for r in self.roots()):
            return True
        return any(rp == self._real(g) or self._under(rp, self._real(g)) for g in self.grants)

    def _ask(self, text, danger=False):
        ok = bool(self.confirm(text, danger))
        return ok

    def _gate(self, rp, what, write=True, force=False, danger=False):
        """None — можно; строка — отказ (и её вернём модели)."""
        d = self._denied(rp)
        if d:
            return d
        need = force
        if write and not self._inside(rp):
            need, what = True, what + self.t(" (ВНЕ безопасных зон)", " (OUTSIDE safe zones)")
        if write and self.cfg.get("file_confirm") == "all":
            need = True
        if not write and not self._inside(rp) and self.cfg.get("file_confirm") != "never":
            need, what = True, what + self.t(" (чтение вне безопасных зон)", " (read outside safe zones)")
        if need and not self._ask(f"{what}: {rp}", danger):
            return self.t("Отклонено пользователем.", "Denied by the user.")
        return None

    # ---------- резервные копии ----------
    def _clean_backups(self):
        try:
            if self.bdir.exists():
                for f in self.bdir.iterdir():
                    if f.is_file() and time.time() - f.stat().st_mtime > 14 * 86400:
                        f.unlink()
        except Exception:
            pass

    def _backup(self, rp):
        self.bdir.mkdir(exist_ok=True)
        dst = self.bdir / f"{time.strftime('%Y%m%d-%H%M%S')}_{rp.name}"
        shutil.copy2(rp, dst)
        return dst

    def _push(self, entry):
        self.undo.append(entry)
        del self.undo[:-30]

    def _show(self, title, text):
        try:
            self.ui("console", title, text[:4000], 0, "Файл")
        except Exception:
            pass

    @staticmethod
    def _diff(a, b, name):
        d = list(difflib.unified_diff(a.splitlines(), b.splitlines(), name, name, lineterm="", n=2))
        add = sum(1 for x in d if x.startswith("+") and not x.startswith("+++"))
        rem = sum(1 for x in d if x.startswith("-") and not x.startswith("---"))
        return "\n".join(d[:80]) + ("\n…" if len(d) > 80 else ""), add, rem

    # ---------- инструменты ----------
    def tool_list_dir(self, path=""):
        p = self.resolve(path)
        rp = self._real(p)
        g = self._gate(rp, self.t("Показать содержимое папки", "List folder"), write=False)
        if g:
            return g
        if not p.exists():
            return self.t(f"Папки нет: {p}", f"No such folder: {p}")
        if p.is_file():
            return self.t(f"Это файл: {p} ({p.stat().st_size} байт)", f"That is a file: {p}")
        items = sorted(p.iterdir(), key=lambda x: (x.is_file(), x.name.lower()))
        lines = []
        for x in items[:80]:
            try:
                st = x.stat()
                lines.append(f"{x.name}/" if x.is_dir() else f"{x.name}  ({st.st_size} B, {time.strftime('%Y-%m-%d', time.localtime(st.st_mtime))})")
            except OSError:
                lines.append(x.name)
        more = f"\n… ещё {len(items) - 80}" if len(items) > 80 else ""
        return f"{p}  — {len(items)} шт.\n" + "\n".join(lines) + more if items else self.t(f"{p}: папка пуста", f"{p}: empty")

    def tool_read_file(self, path, start_line=1, end_line=0):
        p = self.resolve(path)
        rp = self._real(p)
        g = self._gate(rp, self.t("Прочитать файл", "Read file"), write=False)
        if g:
            return g
        if p.is_dir():
            return self.t(f"{p} — папка. Используйте list_dir.", f"{p} is a folder; use list_dir.")
        if not p.exists():
            return self.t(f"Файла нет: {p}", f"No such file: {p}")
        text, note = extract_text(p)
        if text is None:
            return f"{p}: {note}"
        lines = text.splitlines()
        a = max(1, int(start_line or 1))
        b = int(end_line or 0) or len(lines)
        out, used = [], 0
        for i in range(a, min(b, len(lines)) + 1):
            row = f"{i}: {lines[i - 1]}"
            if used + len(row) > MAX_READ:
                out.append(self.t(f"… обрезано. Продолжение: start_line={i}", f"… truncated. Continue with start_line={i}"))
                break
            out.append(row)
            used += len(row) + 1
        head = f"{p} · строк: {len(lines)}" + (f" · {note}" if note else "")
        return head + "\n" + ("\n".join(out) if out else self.t("(пусто)", "(empty)"))

    def _write(self, path, content, append):
        p = self.resolve(path)
        rp = self._real(p)
        exists = p.exists()
        if exists and p.is_dir():
            return self.t(f"{p} — папка, а не файл.", f"{p} is a folder.")
        risky_ext = rp.suffix.lower() in RISKY_EXT
        what = self.t("Дописать в файл", "Append to file") if append else (
            self.t("Перезаписать существующий файл", "Overwrite existing file") if exists else self.t("Создать файл", "Create file"))
        force = risky_ext or (exists and not append and self.cfg.get("file_confirm", "risky") != "never" and p.stat().st_size > 0)
        g = self._gate(rp, what, force=force, danger=risky_ext)
        if g:
            return g
        old = None
        if exists:
            old = _decode(p.read_bytes())[0]
            bk = self._backup(rp)
            self._push({"act": "restore", "path": str(rp), "backup": str(bk)})
        else:
            p.parent.mkdir(parents=True, exist_ok=True)
            self._push({"act": "created", "path": str(rp)})
        enc = "utf-8"
        if append and old is not None:
            content = old + ("" if old.endswith("\n") or not old else "\n") + content
        p.write_text(content, encoding=enc, newline="")
        if old is not None:
            d, add, rem = self._diff(old, content, p.name)
            self._show(f"{'append' if append else 'write'}_file {p}", d or "(без изменений)")
            return self.t(f"Файл обновлён: {p} (+{add} −{rem} строк).", f"Updated {p} (+{add} -{rem}).")
        self._show(f"write_file {p}", "\n".join("+ " + l for l in content.splitlines()[:60]))
        return self.t(f"Файл создан: {p} ({len(content.splitlines())} строк).", f"Created {p}.")

    def tool_write_file(self, path, content):
        return self._write(path, content, False)

    def tool_append_file(self, path, content):
        return self._write(path, content, True)

    def tool_edit_file(self, path, old, new, replace_all=False):
        p = self.resolve(path)
        rp = self._real(p)
        if not p.exists() or p.is_dir():
            return self.t(f"Файла нет: {p}", f"No such file: {p}")
        if not old:
            return self.t("Укажите old — точный фрагмент, который нужно заменить.", "Provide `old`: the exact text to replace.")
        g = self._gate(rp, self.t("Изменить файл", "Edit file"), force=rp.suffix.lower() in RISKY_EXT, danger=rp.suffix.lower() in RISKY_EXT)
        if g:
            return g
        raw = p.read_bytes()
        text, enc = _decode(raw)
        crlf = "\r\n" in text
        if crlf:
            old, new = old.replace("\r\n", "\n").replace("\n", "\r\n"), new.replace("\r\n", "\n").replace("\n", "\r\n")
        n = text.count(old)
        if n == 0:
            first = next((l.strip() for l in old.splitlines() if l.strip()), "")
            near = difflib.get_close_matches(first, [l.strip() for l in text.splitlines()], n=2, cutoff=0.6) if first else []
            hint = self.t("\nПохожие строки в файле: ", "\nSimilar lines: ") + " | ".join(near) if near else ""
            return self.t("Фрагмент old не найден (нужно точное совпадение, включая пробелы). Прочитайте файл заново (read_file)."
                          + hint, "`old` not found (exact match needed). Re-read the file." + hint)
        if n > 1 and not replace_all:
            return self.t(f"Фрагмент встречается {n} раз. Добавьте окружающие строки, чтобы он был уникальным, или replace_all=true.",
                          f"`old` occurs {n} times; add context or use replace_all=true.")
        bk = self._backup(rp)
        self._push({"act": "restore", "path": str(rp), "backup": str(bk)})
        res = text.replace(old, new) if replace_all else text.replace(old, new, 1)
        p.write_bytes(res.encode("utf-8" if enc == "latin-1" else enc))
        d, add, rem = self._diff(text, res, p.name)
        self._show(f"edit_file {p}", d)
        return self.t(f"Изменено: {p} (+{add} −{rem} строк, замен: {n if replace_all else 1}).", f"Edited {p} (+{add} -{rem}).")

    def tool_make_dir(self, path):
        p = self.resolve(path)
        rp = self._real(p)
        if p.exists():
            return self.t(f"Папка уже есть: {p}", f"Already exists: {p}") if p.is_dir() else self.t(f"{p} — это файл.", f"{p} is a file.")
        g = self._gate(rp, self.t("Создать папку", "Create folder"))
        if g:
            return g
        p.mkdir(parents=True, exist_ok=True)
        self._push({"act": "created", "path": str(rp)})
        return self.t(f"Папка создана: {p}", f"Folder created: {p}")

    def tool_move_path(self, src, dst):
        s, d = self.resolve(src), self.resolve(dst)
        if not s.exists():
            return self.t(f"Не найдено: {s}", f"Not found: {s}")
        if d.is_dir() and not (d == s):
            d = d / s.name
        rs, rd = self._real(s), self._real(d)
        if d.exists():
            g = self._gate(rd, self.t("Заменить существующий файл при перемещении", "Replace existing on move"), force=True)
            if g:
                return g
            if d.is_file():
                self._push({"act": "restore", "path": str(rd), "backup": str(self._backup(rd))})
        g = self._gate(rs, self.t("Переместить/переименовать", "Move/rename"))
        if g:
            return g
        g = self._gate(rd, self.t("Положить сюда", "Move into"))
        if g:
            return g
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(s), str(d))
        self._push({"act": "move", "src": str(rs), "dst": str(rd)})
        return self.t(f"Перемещено: {s} → {d}", f"Moved: {s} -> {d}")

    def tool_copy_path(self, src, dst):
        s, d = self.resolve(src), self.resolve(dst)
        if not s.exists():
            return self.t(f"Не найдено: {s}", f"Not found: {s}")
        if d.is_dir():
            d = d / s.name
        g = self._gate(self._real(s), self.t("Скопировать из", "Copy from"), write=False)
        g = g or self._gate(self._real(d), self.t("Скопировать в", "Copy to"), force=d.exists())
        if g:
            return g
        if s.is_dir():
            shutil.copytree(s, d, dirs_exist_ok=True)
        else:
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(s, d)
        self._push({"act": "created", "path": str(self._real(d))})
        return self.t(f"Скопировано: {s} → {d}", f"Copied: {s} -> {d}")

    def tool_delete_path(self, path):
        p = self.resolve(path)
        rp = self._real(p)
        if not p.exists():
            return self.t(f"Не найдено: {p}", f"Not found: {p}")
        if rp in self.roots():
            return self.t("Корневые пользовательские папки удалять нельзя.", "Cannot delete a root user folder.")
        g = self._gate(rp, self.t("УДАЛИТЬ (в корзину)", "DELETE (to recycle bin)"), force=True, danger=True)
        if g:
            return g
        where = _recycle(p)
        return self.t(f"Удалено ({where}): {p}", f"Deleted ({where}): {p}")

    def _walk(self, start, limit_depth=6):
        start = Path(start)
        base_depth = len(start.parts)
        for dp, dns, fns in os.walk(start):
            dns[:] = [d for d in dns if d.lower() not in SKIP_DIRS and not d.startswith(".")]
            if len(Path(dp).parts) - base_depth >= limit_depth:
                dns[:] = []
            yield Path(dp), dns, fns

    def tool_find_files(self, pattern, path=""):
        pat = (pattern or "").strip()
        if not pat:
            return self.t("Укажите шаблон имени.", "Provide a name pattern.")
        if not any(c in pat for c in "*?["):
            pat = f"*{pat}*"
        starts = [self.resolve(path)] if path else [self.folder(k) for k in ("desktop", "documents", "downloads")]
        found = []
        for s in starts:
            if not s.exists():
                continue
            g = self._gate(self._real(s), self.t("Искать в папке", "Search in"), write=False)
            if g:
                return g
            for dp, dns, fns in self._walk(s):
                for n in dns + fns:
                    if fnmatch.fnmatch(n.lower(), pat.lower()):
                        found.append(dp / n)
                if len(found) >= 40:
                    break
            if len(found) >= 40:
                break
        return ("\n".join(str(f) + ("/" if f.is_dir() else "") for f in found[:40]) +
                (self.t("\n… (показаны первые 40)", "\n… (first 40)") if len(found) >= 40 else "")) if found else self.t("Ничего не найдено.", "Nothing found.")

    def tool_search_in_files(self, text, path="", glob="*"):
        needle = (text or "").lower()
        if not needle:
            return self.t("Укажите текст для поиска.", "Provide text to search.")
        start = self.resolve(path) if path else self.folder("documents")
        g = self._gate(self._real(start), self.t("Искать текст в", "Search text in"), write=False)
        if g:
            return g
        hits = []
        files = [start] if start.is_file() else (f for dp, _, fns in self._walk(start, 5) for f in (dp / n for n in fns))
        for f in files:
            if not fnmatch.fnmatch(f.name.lower(), (glob or "*").lower()) or f.suffix.lower() in (".png", ".jpg", ".exe", ".dll", ".zip", ".mp3", ".mp4"):
                continue
            try:
                if f.stat().st_size > 1_000_000:
                    continue
                raw = f.read_bytes()
                if b"\0" in raw[:2048]:
                    continue
                for i, line in enumerate(_decode(raw)[0].splitlines(), 1):
                    if needle in line.lower():
                        hits.append(f"{f}:{i}: {line.strip()[:140]}")
                        if len(hits) >= 30:
                            break
            except OSError:
                continue
            if len(hits) >= 30:
                break
        return "\n".join(hits) if hits else self.t("Совпадений нет.", "No matches.")

    def tool_open_path(self, path):
        p = self.resolve(path)
        if not p.exists():
            return self.t(f"Не найдено: {p}", f"Not found: {p}")
        g = self._gate(self._real(p), self.t("Открыть", "Open"), write=False, force=p.suffix.lower() in RISKY_EXT, danger=p.suffix.lower() in RISKY_EXT)
        if g:
            return g
        if WIN:
            os.startfile(str(p))                                   # noqa: S606
        else:
            import subprocess
            subprocess.Popen(["xdg-open", str(p)])
        return self.t(f"Открываю: {p}", f"Opening: {p}")

    def tool_undo_last_change(self):
        if not self.undo:
            return self.t("Отменять нечего.", "Nothing to undo.")
        e = self.undo.pop()
        try:
            if e["act"] == "restore":
                shutil.copy2(e["backup"], e["path"])
                return self.t(f"Вернул прежнюю версию: {e['path']}", f"Restored: {e['path']}")
            if e["act"] == "move":
                shutil.move(e["dst"], e["src"])
                return self.t(f"Вернул на место: {e['src']}", f"Moved back: {e['src']}")
            if e["act"] == "created":
                p = Path(e["path"])
                if p.is_dir():
                    p.rmdir()
                elif p.exists():
                    _recycle(p)
                return self.t(f"Убрал созданное: {p}", f"Removed: {p}")
        except Exception as ex:
            return self.t(f"Не удалось отменить: {ex}", f"Undo failed: {ex}")
        return ""


def _fn(name, desc, props=None, req=()):
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": props or {}, "required": list(req)}}}


_S = {"type": "string"}
PATH_HINT = ("Path. May start with an alias: «Рабочий стол»/Desktop, «Документы»/Documents, «Загрузки»/Downloads, "
             "«Картинки»/Pictures, «Музыка»/Music, «Видео»/Videos, or be a full path like D:\\work\\a.txt. "
             "A path without alias is relative to the Desktop.")
FILE_SCHEMAS = [
    _fn("list_dir", "List the contents of a folder.", {"path": {"type": "string", "description": PATH_HINT}}),
    _fn("read_file", "Read a text file (also docx, pptx, pdf) with line numbers. Long files: use start_line/end_line.",
        {"path": {"type": "string", "description": PATH_HINT}, "start_line": {"type": "integer"}, "end_line": {"type": "integer"}}, ["path"]),
    _fn("write_file", "Create a file (or overwrite it) with the given full text content.",
        {"path": {"type": "string", "description": PATH_HINT}, "content": _S}, ["path", "content"]),
    _fn("append_file", "Append text to the end of a file (creates it if missing). Use it to write long files in several parts.",
        {"path": {"type": "string", "description": PATH_HINT}, "content": _S}, ["path", "content"]),
    _fn("edit_file", "Edit an existing file: replace the exact text `old` with `new`. Read the file first; `old` must match exactly and be unique.",
        {"path": {"type": "string", "description": PATH_HINT}, "old": _S, "new": _S, "replace_all": {"type": "boolean"}}, ["path", "old", "new"]),
    _fn("make_dir", "Create a folder (with parents).", {"path": {"type": "string", "description": PATH_HINT}}, ["path"]),
    _fn("move_path", "Move or rename a file or folder.", {"src": _S, "dst": _S}, ["src", "dst"]),
    _fn("copy_path", "Copy a file or folder.", {"src": _S, "dst": _S}, ["src", "dst"]),
    _fn("delete_path", "Delete a file or folder (goes to the recycle bin; the user is asked to confirm).",
        {"path": {"type": "string", "description": PATH_HINT}}, ["path"]),
    _fn("find_files", "Find files/folders by name pattern (e.g. *.pdf or part of a name). Empty path = Desktop, Documents, Downloads.",
        {"pattern": _S, "path": _S}, ["pattern"]),
    _fn("search_in_files", "Search for text inside files of a folder; returns file:line: text.",
        {"text": _S, "path": _S, "glob": {"type": "string", "description": "file mask, e.g. *.py"}}, ["text"]),
    _fn("open_path", "Open a file or folder with the default application / in Explorer.", {"path": {"type": "string", "description": PATH_HINT}}, ["path"]),
    _fn("undo_last_change", "Undo the last file change made by the assistant (restore the previous version, move back, remove created)."),
]
FILE_TOOL_NAMES = {s["function"]["name"] for s in FILE_SCHEMAS}
