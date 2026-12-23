"""Durable user data. Never overwrite the source during migration."""
import json
import os
import shutil
import sqlite3
from contextlib import closing
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = Path(os.environ.get("ASSISTANT_DATA") or
            (ROOT if (ROOT / "portable.flag").exists() else
             Path(os.environ.get("LOCALAPPDATA", ROOT)) / "Assistant"))
BASE.mkdir(exist_ok=True, parents=True)
issues = []
lock = threading.RLock()


def migrate(source, target):
    marker = target / ".imported"
    if source == target or marker.exists():
        return
    for name in ("config", "apps", "secrets", "memory", "history", "commands", "schedule"):
        old = source / (name + ".json")
        dest = target / old.name
        if old.exists() and not dest.exists():
            shutil.copy2(old, dest)
    for name in ("uploads", "logs", "trash", "backups"):
        if (source / name).is_dir() and not (target / name).exists():
            shutil.copytree(source / name, target / name)
    marker.touch()


if not os.environ.get("ASSISTANT_DATA"):
    migrate(ROOT, BASE)


def backup(path, number):
    return path.with_name(path.name + ".bak" + str(number))


def read_json(path, default, check=None):
    if not path.exists() and not backup(path, 1).exists():
        return default
    for i in range(6):
        try:
            data = json.loads((backup(path, i) if i else path).read_text(encoding="utf-8-sig"))
            if isinstance(data, type(default)) and (check is None or check(data)):
                if i:
                    issues.append(f"{path.name} восстановлен из копии {i}")
                return data
        except (ValueError, OSError):
            continue
    issues.append(f"Нет исправной копии {path.name}. Проверьте файл в {path.parent}")
    return default


def write_json(path, value):
    with lock:
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as f:
                tmp = Path(f.name)
                json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)
                f.flush()
                os.fsync(f.fileno())
            if path.exists():
                try:
                    previous = json.loads(path.read_text(encoding="utf-8-sig"))
                    if not isinstance(previous, type(value)):
                        raise ValueError()
                except ValueError:
                    shutil.copy2(path, path.with_name(path.name+".damaged"))
                else:
                    if previous == value:
                        return
                    for i in range(4, 0, -1):
                        if backup(path, i).exists():
                            backup(path, i).replace(backup(path, i + 1))
                    shutil.copy2(path, backup(path, 1))
            tmp.replace(path)
        except Exception as exc:
            issues.append(f"Ошибка сохранения {path.name} ({type(exc).__name__})")
            raise OSError(issues[-1]) from exc
        finally:
            if "tmp" in locals():
                tmp.unlink(missing_ok=True)

def valid_db(path):
    if not path.exists() or not path.stat().st_size:
        return False
    try:
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
            return (db.execute("PRAGMA quick_check").fetchone()==("ok",)
                    and db.execute("SELECT 1 FROM meta WHERE key='import'").fetchone() is not None)
    except sqlite3.OperationalError as e:
        if "locked" in str(e):
            raise
        return False
    except sqlite3.DatabaseError:
        return False


def snapshot(path):
    """Keep up to five consistent startup snapshots. Restore only a verified database."""
    with lock:
        if not path.exists() and not backup(path,1).exists():
            return
        if not valid_db(path):
            source = next((backup(path,i) for i in range(1,6) if valid_db(backup(path,i))),None)
            if source:
                if path.exists():
                    shutil.copy2(path,path.with_suffix(".sqlite3.damaged"))
                shutil.copy2(source,path)
                issues.append("База диалогов восстановлена из резервной копии.")
            elif path.exists() and path.stat().st_size:
                raise ValueError(f"Не удалось открыть историю. Проверьте {path}")
            return
        if backup(path,1).exists() and backup(path,1).stat().st_mtime >= path.stat().st_mtime:
            return
        tmp=path.with_suffix(".sqlite3.tmp")
        with closing(sqlite3.connect(path)) as src, closing(sqlite3.connect(tmp)) as dest:
            src.backup(dest)
        if not valid_db(tmp):
            raise ValueError("Не удалось проверить копию истории")
        for i in range(4,0,-1):
            if backup(path,i).exists():
                backup(path,i).replace(backup(path,i+1))
        tmp.replace(backup(path,1))
