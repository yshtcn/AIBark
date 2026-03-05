import time
import logging
from typing import Optional, Callable

import httpx

from .cache import LocalCache

logger = logging.getLogger(__name__)


class SyncService:
    def __init__(
        self,
        server_url: str,
        user_key: str,
        cache: LocalCache,
        on_new_messages: Optional[Callable[[list[dict]], None]] = None,
    ):
        self.server_url = server_url.rstrip("/")
        self.user_key = user_key
        self.cache = cache
        self.on_new_messages = on_new_messages

    async def sync_incremental(self) -> list[dict]:
        """Pull new messages since last sync, including pending ones."""
        since = self.cache.get_last_sync_time(self.user_key)
        messages = await self._fetch_messages(since=since, include_pending=True)

        if messages:
            self.cache.upsert_messages(messages)
            now = time.time()
            self.cache.set_last_sync_time(self.user_key, now)

            completed = [m for m in messages if m.get("status", "completed") == "completed"]
            pending = [m for m in messages if m.get("status") in ("pending", "processing")]
            logger.info("Incremental sync: %d completed, %d pending", len(completed), len(pending))

            if self.on_new_messages and completed:
                self.on_new_messages(completed)

        return messages

    async def sync_full(self) -> list[dict]:
        """Full sync: clear local cache and re-fetch everything."""
        self.cache.clear_all()
        messages = await self._fetch_messages(since=None, limit=5000)

        if messages:
            self.cache.upsert_messages(messages)
            now = time.time()
            self.cache.set_last_sync_time(self.user_key, now)
            logger.info("Full sync: %d messages", len(messages))

            if self.on_new_messages:
                self.on_new_messages(messages)

        return messages

    async def _fetch_messages(
        self,
        since: Optional[float] = None,
        group: Optional[str] = None,
        limit: int = 500,
        include_pending: bool = False,
    ) -> list[dict]:
        url = f"{self.server_url}/sync/messages"
        params: dict = {"user_key": self.user_key, "limit": limit}
        if since:
            params["since"] = since
        if group:
            params["group"] = group
        if include_pending:
            params["include_pending"] = "true"

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.get(url, params=params)
                resp.raise_for_status()
                data = resp.json()
                return data.get("data", {}).get("messages", [])
        except Exception as e:
            logger.exception("Sync failed: %s", e)
            return []

    async def fetch_groups(self) -> list[dict]:
        url = f"{self.server_url}/sync/groups"
        params = {"user_key": self.user_key}

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(url, params=params)
                resp.raise_for_status()
                data = resp.json()
                return data.get("data", [])
        except Exception as e:
            logger.exception("Fetch groups failed: %s", e)
            return []

    async def mark_read(self, msg_id: str) -> bool:
        """Mark one message as read on server. Returns True on success."""
        url = f"{self.server_url}/sync/read"
        params = {"user_key": self.user_key}
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    url, params=params, json={"msg_id": msg_id}
                )
                return resp.status_code == 200 and (resp.json() or {}).get("code") == 200
        except Exception as e:
            logger.exception("Mark read failed: %s", e)
            return False

    async def mark_read_batch(self, msg_ids: list[str]) -> bool:
        """Mark multiple messages as read on server."""
        if not msg_ids:
            return True
        url = f"{self.server_url}/sync/read"
        params = {"user_key": self.user_key}
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    url, params=params, json={"msg_ids": msg_ids}
                )
                return resp.status_code == 200 and (resp.json() or {}).get("code") == 200
        except Exception as e:
            logger.exception("Mark read batch failed: %s", e)
            return False

    async def mark_all_read(self) -> bool:
        """Mark all messages as read on server."""
        url = f"{self.server_url}/sync/read"
        params = {"user_key": self.user_key}
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    url, params=params, json={"all": True}
                )
                return resp.status_code == 200 and (resp.json() or {}).get("code") == 200
        except Exception as e:
            logger.exception("Mark all read failed: %s", e)
            return False
