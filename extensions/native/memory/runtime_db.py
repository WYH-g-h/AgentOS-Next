# extensions/native/memory/runtime_db.py
"""
运行时状态 SQLite 库（workspace/.runtime/state.db）。
替代旧的 memory/sessions/*.json 与 memory/traces/*.json。

表：
  sessions(session_id TEXT PK, name TEXT, created_at REAL, updated_at REAL,
           message_count INTEGER, tool_call_count INTEGER, token_total INTEGER)
  messages(id INTEGER PK AUTOINCREMENT, session_id TEXT, role TEXT,
           content TEXT, created_at REAL)
  traces(id INTEGER PK AUTOINCREMENT, session_id TEXT, step INTEGER,
         role TEXT, content TEXT, tool_calls TEXT, tool_call_id TEXT,
         tool_name TEXT, created_at REAL)

WAL 模式：读不阻塞写、写不阻塞读（跨连接）；崩溃恢复更安全。
单连接 + check_same_thread=False 仍需外部锁（sqlite3 连接对象非线程安全），
_lock 串行化本进程内的所有访问；WAL 的收益主要在跨进程/崩溃恢复/文件锁定。
"""
import json
import os
import sqlite3
import threading
import time

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    name TEXT NOT NULL DEFAULT '新对话',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    message_count INTEGER NOT NULL DEFAULT 0,
    tool_call_count INTEGER NOT NULL DEFAULT 0,
    token_total INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, id);
CREATE TABLE IF NOT EXISTS traces (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    step INTEGER NOT NULL DEFAULT 0,
    role TEXT NOT NULL,
    content TEXT,
    tool_calls TEXT,
    tool_call_id TEXT,
    tool_name TEXT,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_traces_session ON traces(session_id, id);
CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    tool TEXT NOT NULL,
    args_json TEXT,
    signature TEXT NOT NULL,
    reason TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    decision TEXT,
    scope TEXT,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_approvals_signature ON approvals(signature);
CREATE INDEX IF NOT EXISTS idx_approvals_status ON approvals(status);
"""


class RuntimeDB:
    """线程安全的 SQLite 访问层。sqlite3 连接 check_same_thread=False 共享，
    用 RLock 串行化写操作；WAL 模式让跨连接读不阻塞写。"""

    def __init__(self, db_path: str):
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self.db_path = db_path
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False, timeout=5.0)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(_SCHEMA)
            # WAL：读不阻塞写、写不阻塞读（跨连接）；崩溃恢复更安全
            self._conn.execute("PRAGMA journal_mode=WAL")
            # 写冲突时等最多 5s（而非立即 database is locked）
            self._conn.execute("PRAGMA busy_timeout=5000")
            self._conn.commit()

    def close(self):
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass

    # ---------- sessions ----------

    def create_session(self, session_id: str, name: str = "新对话"):
        now = time.time()
        with self._lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO sessions(session_id, name, created_at, updated_at) VALUES (?,?,?,?)",
                (session_id, name, now, now),
            )
            self._conn.commit()

    def list_sessions(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT session_id, name, updated_at, message_count, tool_call_count, token_total "
                "FROM sessions ORDER BY updated_at DESC"
            ).fetchall()
        return [
            {
                "id": r["session_id"],
                "name": r["name"],
                "mtime": r["updated_at"],
                "message_count": r["message_count"],
                "tool_call_count": r["tool_call_count"],
                "token_total": r["token_total"],
            }
            for r in rows
        ]

    def delete_session(self, session_id: str):
        with self._lock:
            self._conn.execute("DELETE FROM messages WHERE session_id=?", (session_id,))
            self._conn.execute("DELETE FROM traces WHERE session_id=?", (session_id,))
            self._conn.execute("DELETE FROM sessions WHERE session_id=?", (session_id,))
            self._conn.commit()

    def get_session_name(self, session_id: str):
        with self._lock:
            r = self._conn.execute(
                "SELECT name FROM sessions WHERE session_id=?", (session_id,)
            ).fetchone()
        return r["name"] if r else None

    def rename_session(self, session_id: str, name: str):
        with self._lock:
            self._conn.execute(
                "UPDATE sessions SET name=?, updated_at=? WHERE session_id=?",
                (name, time.time(), session_id),
            )
            self._conn.commit()

    # ---------- messages ----------

    def save_messages(self, session_id: str, items: list[dict]):
        """items: [{"role": "user"|"assistant", "content": str}, ...] 整段覆盖。"""
        now = time.time()
        with self._lock:
            self._conn.execute("DELETE FROM messages WHERE session_id=?", (session_id,))
            for it in items:
                self._conn.execute(
                    "INSERT INTO messages(session_id, role, content, created_at) VALUES (?,?,?,?)",
                    (session_id, it["role"], it["content"], now),
                )
            self._conn.execute(
                "UPDATE sessions SET updated_at=? WHERE session_id=?",
                (now, session_id),
            )
            self._conn.commit()

    def load_messages(self, session_id: str) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT role, content FROM messages WHERE session_id=? ORDER BY id",
                (session_id,),
            ).fetchall()
        return [{"role": r["role"], "content": r["content"]} for r in rows]

    # ---------- traces ----------

    def save_traces(self, session_id: str, items: list[dict]):
        """items: 每条含 role/content（+可选 tool_calls/tool_call_id/tool_name）。整段覆盖。"""
        now = time.time()
        with self._lock:
            self._conn.execute("DELETE FROM traces WHERE session_id=?", (session_id,))
            for i, it in enumerate(items):
                tc = it.get("tool_calls")
                self._conn.execute(
                    "INSERT INTO traces(session_id, step, role, content, tool_calls, tool_call_id, tool_name, created_at) "
                    "VALUES (?,?,?,?,?,?,?,?)",
                    (
                        session_id, i, it.get("role", "assistant"),
                        it.get("content") or "",
                        json.dumps(tc, ensure_ascii=False) if tc else None,
                        it.get("tool_call_id"),
                        it.get("name"),
                        now,
                    ),
                )
            self._conn.commit()

    def load_traces(self, session_id: str) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT step, role, content, tool_calls, tool_call_id, tool_name "
                "FROM traces WHERE session_id=? ORDER BY id",
                (session_id,),
            ).fetchall()
        out = []
        for r in rows:
            item = {"role": r["role"], "content": r["content"]}
            if r["tool_calls"]:
                item["tool_calls"] = json.loads(r["tool_calls"])
            if r["tool_call_id"]:
                item["tool_call_id"] = r["tool_call_id"]
            if r["tool_name"]:
                item["name"] = r["tool_name"]
            out.append(item)
        return out

    # ---------- 统计 ----------

    def update_stats(self, session_id: str, message_count: int, tool_call_count: int, token_total: int):
        with self._lock:
            self._conn.execute(
                "UPDATE sessions SET updated_at=?, message_count=?, tool_call_count=?, token_total=? "
                "WHERE session_id=?",
                (time.time(), message_count, tool_call_count, token_total, session_id),
            )
            self._conn.commit()

    # ---------- approvals ----------

    def create_approval(self, session_id, tool, args_json, signature, reason) -> int:
        now = time.time()
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO approvals(session_id, tool, args_json, signature, reason, status, created_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (session_id, tool, args_json, signature, reason, "pending", now),
            )
            self._conn.commit()
            return cur.lastrowid

    def get_approval(self, approval_id: int):
        with self._lock:
            r = self._conn.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone()
        return dict(r) if r else None

    def list_approvals(self, status: str | None = "pending") -> list[dict]:
        with self._lock:
            if status:
                rows = self._conn.execute(
                    "SELECT * FROM approvals WHERE status=? ORDER BY id DESC", (status,)
                ).fetchall()
            else:
                rows = self._conn.execute("SELECT * FROM approvals ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]

    def decide_approval(self, approval_id: int, decision: str, scope: str) -> bool:
        """decision: allow|deny；scope: once|always|never_ask。"""
        # status：once → approved_once/denied_once；always/never_ask → allowed/denied
        if scope == "once":
            status = "approved_once" if decision == "allow" else "denied_once"
        else:
            status = "allowed" if decision == "allow" else "denied"
        with self._lock:
            cur = self._conn.execute(
                "UPDATE approvals SET status=?, decision=?, scope=? WHERE id=?",
                (status, decision, scope, approval_id),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def find_decision_by_signature(self, signature: str):
        """查某签名是否已有 always 决策（allowed/denied）。返回最近一条的 decision 或 None。"""
        with self._lock:
            r = self._conn.execute(
                "SELECT decision, status, scope FROM approvals WHERE signature=? AND status IN ('allowed','denied') "
                "ORDER BY id DESC LIMIT 1",
                (signature,),
            ).fetchone()
        return dict(r) if r else None

    def find_once_decision(self, signature: str):
        """查最近一条未消费的 once 决策（approved_once/denied_once）。"""
        with self._lock:
            r = self._conn.execute(
                "SELECT id, decision, status FROM approvals WHERE signature=? AND status IN ('approved_once','denied_once') "
                "ORDER BY id DESC LIMIT 1",
                (signature,),
            ).fetchone()
        return dict(r) if r else None

    def consume_once(self, approval_id: int):
        """标记 once 决策已消费（下次同 sig 再问）。"""
        with self._lock:
            self._conn.execute(
                "UPDATE approvals SET status='consumed' WHERE id=?",
                (approval_id,),
            )
            self._conn.commit()
