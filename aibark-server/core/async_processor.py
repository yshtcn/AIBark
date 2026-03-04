"""
Background async processor for AI message handling.

Flow: pending messages → AI route → AI handle → update DB → Bark push
Falls back to raw content if AI fails, ensuring messages always get delivered.
"""
import asyncio
import json
import logging
from typing import Optional

from models.db import (
    MessageDB,
    STATUS_PENDING, STATUS_PROCESSING, STATUS_COMPLETED, STATUS_FAILED,
    PUSH_SENT, PUSH_FAILED,
)
from core.ai_router import route_message, route_message_ai
from core.ai_handler import handle_message
from core.bark_client import forward_to_bark
from core.config_manager import get_admin, get_users

logger = logging.getLogger(__name__)

MAX_RETRIES = 3
POLL_INTERVAL = 3.0
SENDER_PARAM_KEYS = {"level", "sound", "call", "badge", "icon", "image", "isArchive", "volume", "copy", "autoCopy", "action", "ciphertext"}


class AsyncProcessor:
    def __init__(self, db: MessageDB, config_dir: Optional[str] = None):
        self.db = db
        self.config_dir = config_dir
        self._event = asyncio.Event()
        self._running = False
        self._task: Optional[asyncio.Task] = None

    async def start(self):
        self._running = True
        self._task = asyncio.create_task(self._worker_loop())
        logger.info("AsyncProcessor started")

    async def stop(self):
        self._running = False
        self._event.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("AsyncProcessor stopped")

    def notify(self):
        """Wake the worker when a new message is enqueued."""
        self._event.set()

    async def _worker_loop(self):
        while self._running:
            try:
                pending = self.db.get_pending_messages(limit=5)
                for msg in pending:
                    if not self._running:
                        break
                    await self._process_one(msg)
            except Exception:
                logger.exception("Worker loop error")

            self._event.clear()
            try:
                await asyncio.wait_for(self._event.wait(), timeout=POLL_INTERVAL)
            except asyncio.TimeoutError:
                pass

    async def _process_one(self, msg: dict):
        msg_id = msg["id"]
        self.db.update_message_status(msg_id, status=STATUS_PROCESSING)

        context = json.loads(msg.get("processing_context", "{}"))
        raw_title = msg.get("original_title", "")
        raw_subtitle = context.get("raw_subtitle", "")
        raw_body = msg.get("original_body", "")
        device_keys = context.get("device_keys", [])
        bark_server = context.get("bark_server", "")
        sender_params = context.get("sender_params", {})
        skip_ai = context.get("skip_ai", False)
        use_history = context.get("use_history", False)
        specified_group = context.get("specified_group")
        user_data = context.get("user_data", {})
        user_key = msg.get("user_key", "")
        key_type = context.get("key_type", "")
        user_ids = context.get("user_ids", [])

        ai_processed = False
        push_params: dict = {}
        group = "general"
        error_message = ""

        if not skip_ai:
            try:
                ai_result, group, ai_processed = await self._do_ai(
                    raw_title, raw_subtitle, raw_body,
                    sender_params, specified_group,
                    user_data, user_key, use_history,
                )
                push_params = ai_result
            except Exception as e:
                logger.exception("AI processing failed for %s: %s", msg_id, e)
                error_message = str(e)
                ai_processed = False
                push_params = {}

        if not push_params:
            push_params["title"] = raw_title
            push_params["body"] = raw_body
            if raw_subtitle:
                push_params["subtitle"] = raw_subtitle
            group = specified_group or "general"

        push_params["group"] = group
        for k, v in sender_params.items():
            if k not in push_params:
                push_params[k] = v

        bark_params_str = json.dumps(
            {k: v for k, v in push_params.items()
             if k not in ("title", "subtitle", "body", "group")},
            ensure_ascii=False,
        )

        self.db.update_message_processed(
            msg_id,
            group_name=group,
            title=push_params.get("title", raw_title),
            subtitle=push_params.get("subtitle", ""),
            body=push_params.get("body", raw_body),
            bark_params=bark_params_str,
            ai_processed=ai_processed,
            status=STATUS_COMPLETED,
            error_message=error_message,
        )

        # Save copies for other users in a group push
        if key_type == "group" and user_ids:
            self._save_group_copies(
                msg, user_ids, user_key, group,
                push_params, raw_title, raw_body, bark_params_str, ai_processed,
            )

        msg_url = self._build_message_url(msg_id)
        if msg_url:
            push_params["url"] = msg_url

        push_params.pop("device_key", None)
        push_params.pop("device_keys", None)

        if device_keys and bark_server:
            try:
                await forward_to_bark(bark_server, device_keys, push_params)
                self.db.update_message_status(msg_id, push_status=PUSH_SENT)
                logger.info("Pushed message %s to %d devices", msg_id, len(device_keys))
            except Exception as e:
                logger.exception("Push failed for %s: %s", msg_id, e)
                self.db.update_message_status(
                    msg_id, push_status=PUSH_FAILED, error_message=str(e),
                )
        else:
            self.db.update_message_status(msg_id, push_status=PUSH_FAILED,
                                          error_message="No device keys or bark server")

    async def _do_ai(
        self,
        raw_title: str,
        raw_subtitle: str,
        raw_body: str,
        sender_params: dict,
        specified_group: Optional[str],
        user_data: dict,
        user_key: str,
        use_history: bool,
    ) -> tuple[dict, str, bool]:
        """Run AI routing + handling. Returns (push_params, group, ai_processed)."""
        route_result = route_message(raw_title, raw_body, specified_group)

        if route_result["source"] == "pending_ai":
            route_result = await route_message_ai(raw_title, raw_body, user_data)

        handler_group = route_result["handler_group"]
        bark_group = route_result["bark_group"]

        history = None
        if use_history:
            history = self.db.get_recent_history(user_key, count=20)

        ai_result = await handle_message(
            handler_group=handler_group,
            raw_title=raw_title,
            raw_subtitle=raw_subtitle,
            raw_body=raw_body,
            original_params=sender_params,
            user_data=user_data,
            history=history,
            config_dir=self.config_dir,
        )

        ai_processed = ai_result.pop("ai_processed", True)
        push_params: dict = {}

        push_params["title"] = ai_result.get("title", raw_title)
        push_params["body"] = ai_result.get("body", raw_body)
        if ai_result.get("subtitle"):
            push_params["subtitle"] = ai_result["subtitle"]
        elif raw_subtitle:
            push_params["subtitle"] = raw_subtitle

        for k in SENDER_PARAM_KEYS:
            if k in ai_result:
                push_params[k] = ai_result[k]

        group = bark_group or handler_group or "general"
        return push_params, group, ai_processed

    def _save_group_copies(
        self, msg: dict, user_ids: list, primary_user_key: str,
        group: str, push_params: dict, raw_title: str, raw_body: str,
        bark_params_str: str, ai_processed: bool,
    ):
        users_config = get_users()
        for uid in user_ids:
            ud = users_config.get(uid, {})
            ak = ud.get("aibark_key")
            if ak and ak != primary_user_key:
                self.db.save_message(
                    user_key=ak,
                    group_name=group,
                    title=push_params.get("title", raw_title),
                    subtitle=push_params.get("subtitle", ""),
                    body=push_params.get("body", raw_body),
                    original_title=raw_title,
                    original_body=raw_body,
                    bark_params=bark_params_str,
                    ai_processed=ai_processed,
                )

    @staticmethod
    def _build_message_url(msg_id: str) -> str:
        admin = get_admin()
        base = admin.get("server_url", "").rstrip("/")
        return f"{base}/message/{msg_id}" if base else ""
