"""SQLite dialogue archive, user facts and task outcomes."""
import re
import shutil
import sqlite3
import threading
from contextlib import contextmanager
from .storage import BASE, read_json, snapshot


class Memory:
    def __init__(self, cfg=None, base=BASE):
        self.cfg = cfg if cfg is not None else {}
        self.path = base.resolve() / "assistant.sqlite3"
        snapshot(self.path)
        self.lock = threading.RLock()
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS facts(text TEXT PRIMARY KEY, pinned INTEGER, kind TEXT);
                CREATE VIRTUAL TABLE IF NOT EXISTS messages USING fts5(role UNINDEXED, content, tokenize='unicode61');
                CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, state TEXT, elapsed REAL,
                    created TEXT DEFAULT CURRENT_TIMESTAMP, result TEXT);
                CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
            """)
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM meta WHERE key='import'").fetchone():
                for name in ("history", "memory"):
                    path = base / (name + ".json")
                    if path.exists():
                        if not path.with_suffix(".json.original").exists():
                            shutil.copy2(path, path.with_suffix(".json.original"))
                        for item in read_json(path, []):
                            if name == "history" and isinstance(item, dict) and item.get("role") in ("assistant", "user"):
                                db.execute("INSERT INTO messages VALUES (?,?)", (item["role"], str(item.get("content",""))))
                            elif name == "memory" and isinstance(item, str):
                                db.execute("INSERT OR IGNORE INTO facts VALUES (?,0,'fact')", (item,))
                db.execute("INSERT INTO meta VALUES ('import','1')")

    @contextmanager
    def db(self):
        with self.lock:
            db = sqlite3.connect(self.path, timeout=8)
            try:
                with db:
                    yield db
            finally:
                db.close()

    @property
    def private(self):
        return self.cfg.get("private", False)

    def history(self, query="", limit=60, archive=False):
        tokens = re.findall(r"\w+", query)[:12]
        with self.db() as db:
            sql = "SELECT role,content FROM messages"
            params = []
            if tokens:
                sql += " WHERE messages MATCH ?"
                params.append(" AND ".join('"' + x + '"*' for x in tokens))
            elif not archive:
                sql += " WHERE rowid > coalesce((SELECT CAST(value AS INT) FROM meta WHERE key='clear'),0)"
            rows = db.execute(sql+" ORDER BY rowid DESC LIMIT ?", (*params, limit)).fetchall()
            return [dict(role=r,content=c) for r,c in reversed(rows)]

    def append(self, user, reply):
        if not self.private:
            with self.db() as db:
                db.executemany("INSERT INTO messages VALUES (?,?)", [("user",user),("assistant",reply)])

    def clear_chat(self, erase=False):
        with self.db() as db:
            if erase:
                db.execute("DELETE FROM messages")
                db.execute("DELETE FROM tasks")
            db.execute("INSERT OR REPLACE INTO meta SELECT 'clear',coalesce(max(rowid),0) FROM messages")

    def task(self, ident, status, seconds, result):
        if not self.private:
            with self.db() as db:
                db.execute("INSERT OR REPLACE INTO tasks(id,state,elapsed,result) VALUES(?,?,?,?)",
                           (ident,status,seconds,result[:400]))

    def tasks(self):
        with self.db() as db:
            return db.execute("SELECT created,state,elapsed,result FROM tasks ORDER BY rowid DESC LIMIT 30").fetchall()

    def entries(self):
        with self.db() as db:
            return [dict(text=t,pinned=bool(p),kind=k) for t,p,k in db.execute(
                "SELECT text,pinned,kind FROM facts ORDER BY pinned DESC,rowid DESC")]

    @property
    def facts(self):
        return [f["text"] for f in reversed(self.entries())]

    @staticmethod
    def kind(text):
        return "preference" if re.search("люблю|предпочитаю|нравится|prefer",text,re.I) else "fact"

    def add(self, text):
        text = " ".join(text.split())[:300]
        if text and not self.private:
            kind = self.kind(text)
            with self.db() as db:
                db.execute("INSERT OR IGNORE INTO facts VALUES(?,0,?)", (text,kind))

    def set_all(self, items):
        if self.private and items:
            raise ValueError("В приватном режиме запись памяти отключена")
        with self.db() as db:
            existing = {f["text"]: f for f in self.entries()}
            db.execute("DELETE FROM facts")
            for item in items:
                f = item if isinstance(item,dict) else existing.get(item, {"text":item})
                text = " ".join(f["text"].split())[:300]
                if text:
                    db.execute("INSERT OR REPLACE INTO facts VALUES(?,?,?)",
                               (text,bool(f.get("pinned")),self.kind(text)))

    def clear(self):
        self.set_all([])

    def prompt(self):
        if self.private:
            return ""
        return "\n".join("- "+f["text"] for f in self.entries()[:20])
