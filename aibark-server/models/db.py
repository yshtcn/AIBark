import sqlite3
import time
import uuid
from pathlib import Path
from contextlib import contextmanager
from typing import Optional


DEFAULT_DATA_DIR = Path(__file__).parent.parent / "data"


class MessageDB:
    def __init__(self, data_dir: Optional[str] = None):
        self.data_dir = Path(data_dir) if data_dir else DEFAULT_DATA_DIR
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "messages.db"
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
                    original_body TEXT NOT NULL DEFAULT '',
                    original_title TEXT NOT NULL DEFAULT '',
                    bark_params TEXT NOT NULL DEFAULT '{}',
                    ai_processed INTEGER NOT NULL DEFAULT 1,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_messages_user_key
                    ON messages(user_key);
                CREATE INDEX IF NOT EXISTS idx_messages_group
                    ON messages(group_name);
                CREATE INDEX IF NOT EXISTS idx_messages_created
                    ON messages(created_at);
                CREATE INDEX IF NOT EXISTS idx_messages_user_created
                    ON messages(user_key, created_at);
            """)

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def save_message(
        self,
        user_key: str,
        group_name: str,
        title: str,
        subtitle: str,
        body: str,
        original_title: str,
        original_body: str,
        bark_params: str,
        ai_processed: bool = True,
    ) -> str:
        msg_id = uuid.uuid4().hex
        now = time.time()
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO messages
                   (id, user_key, group_name, title, subtitle, body,
                    original_title, original_body, bark_params, ai_processed,
                    created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    msg_id, user_key, group_name, title, subtitle, body,
                    original_title, original_body, bark_params,
                    1 if ai_processed else 0, now, now,
                ),
            )
        return msg_id

    def get_message(self, msg_id: str) -> Optional[dict]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM messages WHERE id = ?", (msg_id,)
            ).fetchone()
            return dict(row) if row else None

    def get_messages_since(
        self,
        user_key: str,
        since: Optional[float] = None,
        group_name: Optional[str] = None,
        limit: int = 500,
    ) -> list[dict]:
        query = "SELECT * FROM messages WHERE user_key = ?"
        params: list = [user_key]

        if since is not None:
            query += " AND created_at > ?"
            params.append(since)
        if group_name:
            query += " AND group_name = ?"
            params.append(group_name)

        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)

        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]

    def get_all_messages(
        self,
        user_key: Optional[str] = None,
        group_name: Optional[str] = None,
        limit: int = 1000,
    ) -> list[dict]:
        if user_key:
            return self.get_messages_since(user_key, since=None, group_name=group_name, limit=limit)

        query = "SELECT * FROM messages WHERE 1=1"
        params: list = []
        if group_name:
            query += " AND group_name = ?"
            params.append(group_name)
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)

        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]

    def get_recent_history(
        self, user_key: str, count: int = 20
    ) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT * FROM messages
                   WHERE user_key = ?
                   ORDER BY created_at DESC LIMIT ?""",
                (user_key, count),
            ).fetchall()
            return [dict(r) for r in rows]
