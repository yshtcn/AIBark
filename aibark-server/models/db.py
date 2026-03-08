import sqlite3
import time
import json
import uuid
from pathlib import Path
from contextlib import contextmanager
from typing import Optional


DEFAULT_DATA_DIR = Path(__file__).parent.parent / "data"

STATUS_PENDING = "pending"
STATUS_PROCESSING = "processing"
STATUS_COMPLETED = "completed"
STATUS_FAILED = "failed"

PUSH_PENDING = "pending"
PUSH_SENT = "sent"
PUSH_FAILED = "failed"
PUSH_SKIPPED = "skipped"


class MessageDB:
    def __init__(self, data_dir: Optional[str] = None):
        self.data_dir = Path(data_dir) if data_dir else DEFAULT_DATA_DIR
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "messages.db"
        self._init_db()
        self._migrate_db()

    def _init_db(self):
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS user_preferences (
                    user_key TEXT PRIMARY KEY,
                    preferences TEXT NOT NULL DEFAULT '{}',
                    updated_at REAL NOT NULL
                );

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
                    status TEXT NOT NULL DEFAULT 'completed',
                    push_status TEXT NOT NULL DEFAULT 'sent',
                    error_message TEXT NOT NULL DEFAULT '',
                    retry_count INTEGER NOT NULL DEFAULT 0,
                    processing_context TEXT NOT NULL DEFAULT '{}',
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
                CREATE INDEX IF NOT EXISTS idx_messages_status
                    ON messages(status);
                CREATE INDEX IF NOT EXISTS idx_messages_push_status
                    ON messages(push_status);
            """)

    def _migrate_db(self):
        """Add new columns for existing databases."""
        with self._connect() as conn:
            columns = {
                row[1]
                for row in conn.execute("PRAGMA table_info(messages)").fetchall()
            }
            migrations = {
                "status": "TEXT NOT NULL DEFAULT 'completed'",
                "push_status": "TEXT NOT NULL DEFAULT 'sent'",
                "error_message": "TEXT NOT NULL DEFAULT ''",
                "retry_count": "INTEGER NOT NULL DEFAULT 0",
                "processing_context": "TEXT NOT NULL DEFAULT '{}'",
                "is_read": "INTEGER NOT NULL DEFAULT 0",
                "model_used": "TEXT NOT NULL DEFAULT ''",
                "bark_message_id": "TEXT",
            }
            for col_name, col_def in migrations.items():
                if col_name not in columns:
                    conn.execute(
                        f"ALTER TABLE messages ADD COLUMN {col_name} {col_def}"
                    )

            for idx_sql in [
                "CREATE INDEX IF NOT EXISTS idx_messages_status ON messages(status)",
                "CREATE INDEX IF NOT EXISTS idx_messages_push_status ON messages(push_status)",
                "CREATE INDEX IF NOT EXISTS idx_messages_is_read ON messages(is_read)",
            ]:
                conn.execute(idx_sql)

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    # ── Save methods ──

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
        status: str = STATUS_COMPLETED,
        push_status: str = PUSH_SENT,
    ) -> str:
        msg_id = uuid.uuid4().hex
        now = time.time()
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO messages
                   (id, user_key, group_name, title, subtitle, body,
                    original_title, original_body, bark_params, ai_processed,
                    status, push_status, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    msg_id, user_key, group_name, title, subtitle, body,
                    original_title, original_body, bark_params,
                    1 if ai_processed else 0,
                    status, push_status, now, now,
                ),
            )
        return msg_id

    def save_pending_message(
        self,
        user_key: str,
        original_title: str,
        original_body: str,
        processing_context: dict,
    ) -> str:
        """Save a message that needs async AI processing."""
        msg_id = uuid.uuid4().hex
        now = time.time()
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO messages
                   (id, user_key, group_name, title, subtitle, body,
                    original_title, original_body, bark_params, ai_processed,
                    status, push_status, processing_context,
                    created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    msg_id, user_key, "", original_title, "", original_body,
                    original_title, original_body, "{}",
                    0,
                    STATUS_PENDING, PUSH_PENDING,
                    json.dumps(processing_context, ensure_ascii=False),
                    now, now,
                ),
            )
        return msg_id

    # ── Update methods ──

    def update_message_processed(
        self,
        msg_id: str,
        group_name: str,
        title: str,
        subtitle: str,
        body: str,
        bark_params: str,
        ai_processed: bool,
        status: str = STATUS_COMPLETED,
        error_message: str = "",
        model_used: str = "",
    ):
        now = time.time()
        with self._connect() as conn:
            conn.execute(
                """UPDATE messages SET
                    group_name = ?, title = ?, subtitle = ?, body = ?,
                    bark_params = ?, ai_processed = ?,
                    status = ?, error_message = ?, model_used = ?, updated_at = ?
                   WHERE id = ?""",
                (
                    group_name, title, subtitle, body,
                    bark_params, 1 if ai_processed else 0,
                    status, error_message, model_used, now, msg_id,
                ),
            )

    def update_message_status(
        self,
        msg_id: str,
        status: Optional[str] = None,
        push_status: Optional[str] = None,
        error_message: Optional[str] = None,
    ):
        now = time.time()
        updates = ["updated_at = ?"]
        params: list = [now]
        if status is not None:
            updates.append("status = ?")
            params.append(status)
        if push_status is not None:
            updates.append("push_status = ?")
            params.append(push_status)
        if error_message is not None:
            updates.append("error_message = ?")
            params.append(error_message)

        params.append(msg_id)
        with self._connect() as conn:
            conn.execute(
                f"UPDATE messages SET {', '.join(updates)} WHERE id = ?",
                params,
            )

    def update_bark_message_id(self, msg_id: str, bark_message_id: Optional[str]):
        """Store Bark server message ID for update/recall."""
        now = time.time()
        with self._connect() as conn:
            conn.execute(
                "UPDATE messages SET bark_message_id = ?, updated_at = ? WHERE id = ?",
                (bark_message_id, now, msg_id),
            )

    def increment_retry(self, msg_id: str):
        now = time.time()
        with self._connect() as conn:
            conn.execute(
                """UPDATE messages SET
                    retry_count = retry_count + 1,
                    status = ?,
                    error_message = '',
                    updated_at = ?
                   WHERE id = ?""",
                (STATUS_PENDING, now, msg_id),
            )

    def delete_message(self, msg_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM messages WHERE id = ?", (msg_id,))
            return cursor.rowcount > 0

    def delete_messages_batch(self, msg_ids: list) -> int:
        """Delete multiple messages by ID list. Returns count of deleted rows."""
        if not msg_ids:
            return 0
        placeholders = ",".join("?" * len(msg_ids))
        with self._connect() as conn:
            cursor = conn.execute(
                f"DELETE FROM messages WHERE id IN ({placeholders})", msg_ids
            )
            return cursor.rowcount

    def mark_as_read(self, msg_id: str):
        """Mark a message as read (e.g. when the detail page is opened)."""
        now = time.time()
        with self._connect() as conn:
            conn.execute(
                "UPDATE messages SET is_read = 1, updated_at = ? WHERE id = ?",
                (now, msg_id),
            )

    def mark_all_read_for_user(self, user_key: str):
        """Mark all messages for a user as read (for sync/read all)."""
        now = time.time()
        with self._connect() as conn:
            conn.execute(
                "UPDATE messages SET is_read = 1, updated_at = ? WHERE user_key = ?",
                (now, user_key),
            )

    def update_processing_context(self, msg_id: str, extra: dict):
        """Merge extra fields into the existing processing_context JSON."""
        now = time.time()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT processing_context FROM messages WHERE id = ?", (msg_id,)
            ).fetchone()
            if not row:
                return
            try:
                ctx = json.loads(row[0] or "{}")
            except json.JSONDecodeError:
                ctx = {}
            ctx.update(extra)
            conn.execute(
                "UPDATE messages SET processing_context = ?, updated_at = ? WHERE id = ?",
                (json.dumps(ctx, ensure_ascii=False), now, msg_id),
            )

    def recover_stuck_messages(self, timeout_seconds: float = 300):
        """Reset messages stuck in 'processing' for longer than timeout."""
        cutoff = time.time() - timeout_seconds
        with self._connect() as conn:
            cursor = conn.execute(
                """UPDATE messages SET status = ?, error_message = ?, updated_at = ?
                   WHERE status = ? AND updated_at < ?""",
                (
                    STATUS_PENDING,
                    "自动恢复：处理超时",
                    time.time(),
                    STATUS_PROCESSING,
                    cutoff,
                ),
            )
            if cursor.rowcount > 0:
                import logging
                logging.getLogger(__name__).warning(
                    "Recovered %d stuck messages", cursor.rowcount,
                )

    def update_message_content(
        self,
        msg_id: str,
        title: Optional[str] = None,
        body: Optional[str] = None,
        group_name: Optional[str] = None,
    ):
        """Admin edits message content before requeue."""
        now = time.time()
        updates = ["updated_at = ?"]
        params: list = [now]
        if title is not None:
            updates.append("original_title = ?")
            params.append(title)
            updates.append("title = ?")
            params.append(title)
        if body is not None:
            updates.append("original_body = ?")
            params.append(body)
            updates.append("body = ?")
            params.append(body)
        if group_name is not None:
            updates.append("group_name = ?")
            params.append(group_name)

        params.append(msg_id)
        with self._connect() as conn:
            conn.execute(
                f"UPDATE messages SET {', '.join(updates)} WHERE id = ?",
                params,
            )

    # ── Query methods ──

    def get_message(self, msg_id: str) -> Optional[dict]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM messages WHERE id = ?", (msg_id,)
            ).fetchone()
            return dict(row) if row else None

    def get_pending_messages(self, limit: int = 10) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT * FROM messages
                   WHERE status = ?
                   ORDER BY created_at ASC LIMIT ?""",
                (STATUS_PENDING, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_messages_by_status(
        self,
        status: Optional[str] = None,
        push_status: Optional[str] = None,
        limit: int = 100,
    ) -> list[dict]:
        query = "SELECT * FROM messages WHERE 1=1"
        params: list = []
        if status:
            query += " AND status = ?"
            params.append(status)
        if push_status:
            query += " AND push_status = ?"
            params.append(push_status)
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]

    def get_queue_stats(self) -> dict:
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT status, COUNT(*) as cnt
                   FROM messages GROUP BY status"""
            ).fetchall()
            stats = {r["status"]: r["cnt"] for r in rows}

            push_rows = conn.execute(
                """SELECT push_status, COUNT(*) as cnt
                   FROM messages GROUP BY push_status"""
            ).fetchall()
            push_stats = {r["push_status"]: r["cnt"] for r in push_rows}

        return {
            "status": {
                "pending": stats.get(STATUS_PENDING, 0),
                "processing": stats.get(STATUS_PROCESSING, 0),
                "completed": stats.get(STATUS_COMPLETED, 0),
                "failed": stats.get(STATUS_FAILED, 0),
            },
            "push_status": {
                "pending": push_stats.get(PUSH_PENDING, 0),
                "sent": push_stats.get(PUSH_SENT, 0),
                "failed": push_stats.get(PUSH_FAILED, 0),
                "skipped": push_stats.get(PUSH_SKIPPED, 0),
            },
            "total": sum(stats.values()),
        }

    def get_messages_since(
        self,
        user_key: str,
        since: Optional[float] = None,
        group_name: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 500,
    ) -> list[dict]:
        query = "SELECT * FROM messages WHERE user_key = ?"
        params: list = [user_key]

        if since is not None:
            query += " AND updated_at > ?"
            params.append(since)
        if group_name:
            query += " AND group_name = ?"
            params.append(group_name)
        if status:
            query += " AND status = ?"
            params.append(status)

        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)

        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]

    def get_all_messages(
        self,
        user_key: Optional[str] = None,
        group_name: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 1000,
    ) -> list[dict]:
        if user_key:
            return self.get_messages_since(
                user_key, since=None, group_name=group_name,
                status=status, limit=limit,
            )

        query = "SELECT * FROM messages WHERE 1=1"
        params: list = []
        if group_name:
            query += " AND group_name = ?"
            params.append(group_name)
        if status:
            query += " AND status = ?"
            params.append(status)
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)

        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]

    # ── User preferences ──

    def get_user_preferences(self, user_key: str) -> dict:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT preferences FROM user_preferences WHERE user_key = ?",
                (user_key,),
            ).fetchone()
            if row:
                try:
                    return json.loads(row[0])
                except (json.JSONDecodeError, TypeError):
                    return {}
            return {}

    def save_user_preferences(self, user_key: str, preferences: dict):
        now = time.time()
        pref_json = json.dumps(preferences, ensure_ascii=False)
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO user_preferences (user_key, preferences, updated_at)
                   VALUES (?, ?, ?)
                   ON CONFLICT(user_key) DO UPDATE SET preferences = ?, updated_at = ?""",
                (user_key, pref_json, now, pref_json, now),
            )

    def get_recent_history(
        self, user_key: str, group_name: Optional[str] = None, count: int = 20
    ) -> list[dict]:
        query = "SELECT * FROM messages WHERE user_key = ? AND status = ?"
        params: list = [user_key, STATUS_COMPLETED]
        if group_name:
            query += " AND group_name = ?"
            params.append(group_name)
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(count)
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]
