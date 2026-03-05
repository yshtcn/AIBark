import sys
import sqlite3
import time
from pathlib import Path
from contextlib import contextmanager
from typing import Optional


def _default_cache_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent / "data"
    return Path.home() / ".aibark"


DEFAULT_CACHE_DIR = _default_cache_dir()


class LocalCache:
    def __init__(self, cache_dir: Optional[str] = None):
        self.cache_dir = Path(cache_dir) if cache_dir else DEFAULT_CACHE_DIR
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.cache_dir / "cache.db"
        self._init_db()

    def _init_db(self):
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    user_key TEXT NOT NULL,
                    group_name TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL DEFAULT '',
                    subtitle TEXT NOT NULL DEFAULT '',
                    body TEXT NOT NULL DEFAULT '',
                    original_title TEXT NOT NULL DEFAULT '',
                    original_body TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'completed',
                    push_status TEXT NOT NULL DEFAULT 'sent',
                    ai_processed INTEGER NOT NULL DEFAULT 1,
                    created_at REAL NOT NULL,
                    server_url TEXT NOT NULL DEFAULT '',
                    is_read INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS sync_state (
                    user_key TEXT PRIMARY KEY,
                    last_sync_time REAL NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS group_prefs (
                    group_name TEXT PRIMARY KEY,
                    pinned INTEGER NOT NULL DEFAULT 0,
                    pin_order INTEGER NOT NULL DEFAULT 0
                );

                CREATE INDEX IF NOT EXISTS idx_msg_group
                    ON messages(group_name, created_at);
                CREATE INDEX IF NOT EXISTS idx_msg_user
                    ON messages(user_key, created_at);
                CREATE INDEX IF NOT EXISTS idx_msg_status
                    ON messages(status);
            """)
            self._migrate_db(conn)

    def _migrate_db(self, conn):
        columns = {row[1] for row in conn.execute("PRAGMA table_info(messages)").fetchall()}
        migrations = {
            "original_title": "TEXT NOT NULL DEFAULT ''",
            "original_body": "TEXT NOT NULL DEFAULT ''",
            "status": "TEXT NOT NULL DEFAULT 'completed'",
            "push_status": "TEXT NOT NULL DEFAULT 'sent'",
            "ai_processed": "INTEGER NOT NULL DEFAULT 1",
        }
        for col_name, col_def in migrations.items():
            if col_name not in columns:
                conn.execute(f"ALTER TABLE messages ADD COLUMN {col_name} {col_def}")

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def upsert_messages(self, messages: list[dict]):
        with self._connect() as conn:
            for msg in messages:
                server_read = 1 if msg.get("is_read") else 0
                conn.execute(
                    """INSERT OR REPLACE INTO messages
                       (id, user_key, group_name, title, subtitle, body,
                        original_title, original_body,
                        status, push_status, ai_processed,
                        created_at, server_url, is_read)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                               MAX(COALESCE((SELECT is_read FROM messages WHERE id = ?), 0), ?))""",
                    (
                        msg["id"], msg.get("user_key", ""), msg.get("group_name", ""),
                        msg.get("title", ""), msg.get("subtitle", ""),
                        msg.get("body", ""),
                        msg.get("original_title", ""), msg.get("original_body", ""),
                        msg.get("status", "completed"), msg.get("push_status", "sent"),
                        1 if msg.get("ai_processed", True) else 0,
                        msg.get("created_at", 0),
                        msg.get("server_url", ""), msg["id"], server_read,
                    ),
                )

    def get_messages_by_group(self, group_name: str, limit: int = 200) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM messages WHERE group_name = ? ORDER BY created_at DESC LIMIT ?",
                (group_name, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_messages_all(self, limit: int = 200) -> list[dict]:
        """All messages across groups, newest first."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM messages ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_messages_unread(self, limit: int = 200) -> list[dict]:
        """Unread messages only, newest first."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM messages WHERE is_read = 0 ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_totals(self) -> tuple[int, int]:
        """Return (total_message_count, total_unread_count)."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) as cnt, SUM(CASE WHEN is_read = 0 THEN 1 ELSE 0 END) as unread FROM messages"
            ).fetchone()
            return (row["cnt"] or 0, row["unread"] or 0)

    def get_all_groups(self) -> list[dict]:
        """Get all groups with message counts and latest message time, respecting pin order."""
        with self._connect() as conn:
            rows = conn.execute("""
                SELECT m.group_name, COUNT(*) as msg_count,
                       MAX(m.created_at) as latest_at,
                       SUM(CASE WHEN m.is_read = 0 THEN 1 ELSE 0 END) as unread_count,
                       COALESCE(g.pinned, 0) as pinned,
                       COALESCE(g.pin_order, 0) as pin_order
                FROM messages m
                LEFT JOIN group_prefs g ON m.group_name = g.group_name
                GROUP BY m.group_name
                ORDER BY pinned DESC, pin_order ASC, latest_at DESC
            """).fetchall()
            return [dict(r) for r in rows]

    def mark_read(self, msg_id: str):
        with self._connect() as conn:
            conn.execute("UPDATE messages SET is_read = 1 WHERE id = ?", (msg_id,))

    def mark_group_read(self, group_name: str):
        with self._connect() as conn:
            conn.execute(
                "UPDATE messages SET is_read = 1 WHERE group_name = ?", (group_name,)
            )

    def mark_all_read(self):
        """Mark all messages as read locally."""
        with self._connect() as conn:
            conn.execute("UPDATE messages SET is_read = 1")

    def toggle_pin(self, group_name: str, pinned: bool):
        with self._connect() as conn:
            if pinned:
                max_order = conn.execute(
                    "SELECT COALESCE(MAX(pin_order), 0) FROM group_prefs WHERE pinned = 1"
                ).fetchone()[0]
                conn.execute(
                    """INSERT OR REPLACE INTO group_prefs (group_name, pinned, pin_order)
                       VALUES (?, 1, ?)""",
                    (group_name, max_order + 1),
                )
            else:
                conn.execute(
                    "INSERT OR REPLACE INTO group_prefs (group_name, pinned, pin_order) VALUES (?, 0, 0)",
                    (group_name,),
                )

    def get_last_sync_time(self, user_key: str) -> float:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT last_sync_time FROM sync_state WHERE user_key = ?",
                (user_key,),
            ).fetchone()
            return row["last_sync_time"] if row else 0.0

    def set_last_sync_time(self, user_key: str, sync_time: float):
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO sync_state (user_key, last_sync_time) VALUES (?, ?)",
                (user_key, sync_time),
            )

    def get_pending_count(self) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) as cnt FROM messages WHERE status IN ('pending', 'processing')"
            ).fetchone()
            return row["cnt"] if row else 0

    def clear_all(self):
        """Full reset for full sync."""
        with self._connect() as conn:
            conn.execute("DELETE FROM messages")
            conn.execute("DELETE FROM sync_state")
