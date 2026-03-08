"""
Background async processor for AI message handling.

Flow: pending messages → AI route → AI handle → update DB → Bark push
On AI failure: mark as FAILED, let admin decide (retry/skip/edit/delete).
"""
import asyncio
import json
import time
import logging
from typing import Optional

from models.db import (
    MessageDB,
    STATUS_PENDING, STATUS_PROCESSING, STATUS_COMPLETED, STATUS_FAILED,
    PUSH_SENT, PUSH_FAILED, PUSH_PENDING,
)
from core.ai_router import route_message, route_message_ai
from core.ai_handler import handle_message
from core.bark_client import forward_to_bark, forward_to_bark_multi
from core.config_manager import get_admin, get_users, get_prompts

logger = logging.getLogger(__name__)

MAX_RETRIES = 5
POLL_INTERVAL = 3.0
STUCK_TIMEOUT = 300  # 5 minutes
SENDER_PARAM_KEYS = {"level", "sound", "call", "badge", "icon", "image", "isArchive", "volume", "copy", "autoCopy", "action", "ciphertext"}


class AsyncProcessor:
    def __init__(self, db: MessageDB, config_dir: Optional[str] = None, hub=None):
        self.db = db
        self.config_dir = config_dir
        self._hub = hub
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
                self.db.recover_stuck_messages(STUCK_TIMEOUT)

                pending = self.db.get_pending_messages(limit=5)
                for msg in pending:
                    if not self._running:
                        break
                    if msg.get("retry_count", 0) >= MAX_RETRIES:
                        self.db.update_message_status(
                            msg["id"],
                            status=STATUS_FAILED,
                            error_message=f"超过最大重试次数 ({MAX_RETRIES})",
                        )
                        continue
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
        try:
            self.db.update_message_status(msg_id, status=STATUS_PROCESSING)

            context = json.loads(msg.get("processing_context", "{}"))
            raw_title = msg.get("original_title", "")
            raw_subtitle = context.get("raw_subtitle", "")
            raw_body = msg.get("original_body", "")
            sender_params = context.get("sender_params", {})
            skip_ai = context.get("skip_ai", False)
            specified_group = context.get("specified_group")
            user_data = context.get("user_data", {})
            user_key = msg.get("user_key", "")
            key_type = context.get("key_type", "")
            user_ids = context.get("user_ids", [])

            # Backward compat: old messages have device_keys+bark_server, new ones have server_targets
            server_targets = context.get("server_targets", {})
            if not server_targets:
                old_keys = context.get("device_keys", [])
                old_server = context.get("bark_server", "")
                if old_keys and old_server:
                    server_targets = {old_server: old_keys}

            mcp_source = context.get("mcp_source", False)
            mcp_payload = context.get("mcp_payload")
            extra_params = context.get("extra_params", {})

            # ── AI Processing ──
            relay_steps: list = []
            if skip_ai:
                push_params, group, ai_processed = self._build_raw_params(
                    raw_title, raw_subtitle, raw_body, sender_params, specified_group,
                )
                model_used = ""
                relay_steps = [{"step": 1, "name": "原文透传", "source": "skip_ai", "group": group, "model": None}]
            else:
                push_params, group, ai_processed, model_used, relay_steps = await self._do_ai(
                    raw_title, raw_subtitle, raw_body,
                    sender_params, specified_group,
                    user_data, user_key,
                    force_direct_handler=mcp_source,
                )

            # MCP: prepend inbound payload step + merge extra params (e.g. markdown)
            if mcp_source:
                relay_steps.insert(0, {
                    "step": 0,
                    "name": "MCP 入站",
                    "source": "mcp",
                    "payload": mcp_payload or {},
                })
                for k, v in extra_params.items():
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
                model_used=model_used,
            )

            # ── Step 3: Build Bark push preview ──
            if server_targets:
                step3_payload = dict(push_params)
                step3_msg_url = self._build_message_url(msg_id)
                if step3_msg_url:
                    step3_payload["url"] = step3_msg_url
                step3_payload.pop("device_key", None)
                step3_payload.pop("device_keys", None)
                if "id" not in step3_payload:
                    step3_payload["id"] = msg_id
                relay_steps.append({
                    "step": 3,
                    "name": "Bark 推送",
                    "push_urls": [f"{s.rstrip('/')}/push" for s in server_targets],
                    "device_count": sum(len(ks) for ks in server_targets.values()),
                    "payload": step3_payload,
                })

            # Save relay steps to processing_context for later inspection
            if relay_steps:
                self.db.update_processing_context(msg_id, {"relay_steps": relay_steps})

            if key_type == "group" and user_ids:
                self._save_group_copies(
                    msg, user_ids, user_key, group,
                    push_params, raw_title, raw_body, bark_params_str, ai_processed,
                )

            # ── Push to Bark ──
            await self._do_push(msg_id, push_params, server_targets)

            # Build Web Push payload
            wp_payload = {
                "title": push_params.get("title", raw_title),
                "body": push_params.get("body", raw_body),
                "group": group,
                "msg_id": msg_id,
                "url": self._build_message_url(msg_id),
            }
            self._notify_clients(user_key, key_type, user_ids, web_push_payload=wp_payload)

        except Exception as e:
            logger.exception("Processing failed for message %s", msg_id)
            self.db.update_message_status(
                msg_id,
                status=STATUS_FAILED,
                error_message=str(e),
            )
            self._notify_clients(user_key, key_type, user_ids)

    def _notify_clients(self, user_key: str, key_type: str, user_ids: list,
                         web_push_payload: dict | None = None):
        if not self._hub:
            return
        self._hub.notify(user_key)

        all_keys = [user_key]
        if key_type == "group" and user_ids:
            users = get_users(self.config_dir)
            for uid in user_ids:
                ak = users.get(uid, {}).get("aibark_key")
                if ak and ak != user_key:
                    self._hub.notify(ak)
                    all_keys.append(ak)

        if web_push_payload:
            asyncio.ensure_future(self._send_web_push(all_keys, web_push_payload))

    async def _do_ai(
        self,
        raw_title: str,
        raw_subtitle: str,
        raw_body: str,
        sender_params: dict,
        specified_group: Optional[str],
        user_data: dict,
        user_key: str,
        force_direct_handler: bool = False,
    ) -> tuple[dict, str, bool, str, list]:
        """
        Run AI relay pipeline: routing → handling.
        Step 1 (Router AI) outputs JSON → passed as context to Step 2 (Handler AI).
        Raises on failure (caller decides fallback).

        When force_direct_handler=True (MCP), routing runs normally but
        handler uses 'direct' mode (skip AI content processing, apply default_params).

        Returns: (push_params, group, ai_processed, model_used, relay_steps)
        """
        relay_steps: list[dict] = []

        # ── Step 1: Route ──
        route_result = route_message(raw_title, raw_body, specified_group, self.config_dir)

        if route_result["source"] == "pending_ai":
            route_result = await route_message_ai(
                raw_title, raw_body, user_data,
                config_dir=self.config_dir,
                specified_group_hint=specified_group,
            )

        handler_group = route_result["handler_group"]
        bark_group = route_result["bark_group"]
        router_model = route_result.get("model_used", "")

        # Read use_history from group config (not from push request params)
        prompts_config = get_prompts(self.config_dir)
        group_config = prompts_config.get("groups", {}).get(handler_group, {})
        use_history: bool = bool(group_config.get("use_history", False))

        route_debug = route_result.pop("_debug", {})
        relay_steps.append({
            "step": 1,
            "name": "路由",
            "source": route_result.get("source", ""),
            "handler_group": handler_group,
            "bark_group": bark_group,
            "model": router_model,
            "input": {"title": raw_title, "body": raw_body, "specified_group": specified_group},
            "debug": route_debug,
        })

        history = None
        if use_history:
            history = self.db.get_recent_history(
                user_key,
                group_name=bark_group or handler_group,
                count=20,
            )

        # ── Step 2: Handle (receives route_context as relay input) ──
        ai_result = await handle_message(
            handler_group=handler_group,
            raw_title=raw_title,
            raw_subtitle=raw_subtitle,
            raw_body=raw_body,
            original_params=sender_params,
            user_data=user_data,
            history=history,
            route_context=route_result,
            config_dir=self.config_dir,
            force_direct=force_direct_handler,
        )

        ai_processed = ai_result.pop("ai_processed", True)
        handler_model = ai_result.pop("model_used", "")
        handler_debug = ai_result.pop("_debug", {})

        step2_name = "直发" if handler_model == "direct" else "处理"
        relay_steps.append({
            "step": 2,
            "name": step2_name,
            "group": handler_group,
            "model": handler_model if handler_model != "direct" else "",
            "ai_processed": ai_processed,
            "source": "direct" if handler_model == "direct" else "",
            "output": {
                "title": ai_result.get("title", raw_title),
                "body": ai_result.get("body", raw_body),
                "subtitle": ai_result.get("subtitle", raw_subtitle),
            },
            "debug": handler_debug,
        })

        # Combine model labels: "router:xxx, handler:yyy"
        model_parts = []
        if router_model:
            model_parts.append(f"router:{router_model}")
        if handler_model and handler_model != "direct":
            model_parts.append(f"handler:{handler_model}")
        combined_model = ", ".join(model_parts)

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
        push_params["group"] = group
        for k, v in sender_params.items():
            if k not in push_params:
                push_params[k] = v

        return push_params, group, ai_processed, combined_model, relay_steps

    @staticmethod
    def _build_raw_params(
        raw_title: str, raw_subtitle: str, raw_body: str,
        sender_params: dict, specified_group: Optional[str],
    ) -> tuple[dict, str, bool]:
        push_params: dict = {"title": raw_title, "body": raw_body}
        if raw_subtitle:
            push_params["subtitle"] = raw_subtitle
        group = specified_group or "general"
        push_params["group"] = group
        for k, v in sender_params.items():
            if k not in push_params:
                push_params[k] = v
        return push_params, group, False

    async def _do_push(
        self, msg_id: str, push_params: dict,
        server_targets: dict[str, list[str]],
    ):
        msg_url = self._build_message_url(msg_id)
        if msg_url:
            push_params["url"] = msg_url

        push_params.pop("device_key", None)
        push_params.pop("device_keys", None)

        if not server_targets:
            self.db.update_message_status(
                msg_id, push_status=PUSH_FAILED,
                error_message="No device keys or bark server",
            )
            return

        is_new_push = "id" not in push_params
        if is_new_push:
            push_params["id"] = msg_id

        try:
            total_keys = sum(len(keys) for keys in server_targets.values())
            results = await forward_to_bark_multi(server_targets, push_params)
            failures = [r for r in results if not r.get("success")]
            if failures:
                logger.warning("Push partially failed for %s: %d/%d failed",
                               msg_id, len(failures), len(results))
                self.db.update_message_status(
                    msg_id, push_status=PUSH_SENT,
                    error_message=f"{len(failures)}/{len(results)} server(s) failed",
                )
            else:
                self.db.update_message_status(msg_id, push_status=PUSH_SENT)
                logger.info("Pushed message %s to %d devices across %d servers",
                            msg_id, total_keys, len(server_targets))
            if is_new_push and any(r.get("success") for r in results):
                self.db.update_bark_message_id(msg_id, msg_id)
        except Exception as e:
            logger.exception("Push failed for %s: %s", msg_id, e)
            self.db.update_message_status(
                msg_id, push_status=PUSH_FAILED, error_message=str(e),
            )

    async def skip_and_push_raw(self, msg_id: str, update_to_bark: bool = False):
        """Admin action: skip AI, push raw content directly. If update_to_bark and msg has bark_message_id, push with id to update existing Bark notification."""
        msg = self.db.get_message(msg_id)
        if not msg:
            return

        context = json.loads(msg.get("processing_context", "{}"))
        raw_title = msg.get("original_title", "")
        raw_subtitle = context.get("raw_subtitle", "")
        raw_body = msg.get("original_body", "")
        sender_params = context.get("sender_params", {})
        specified_group = context.get("specified_group")

        server_targets = context.get("server_targets", {})
        if not server_targets:
            old_keys = context.get("device_keys", [])
            old_server = context.get("bark_server", "")
            if old_keys and old_server:
                server_targets = {old_server: old_keys}

        push_params, group, _ = self._build_raw_params(
            raw_title, raw_subtitle, raw_body, sender_params, specified_group,
        )
        if update_to_bark and msg.get("bark_message_id"):
            push_params["id"] = str(msg.get("bark_message_id"))

        bark_params_str = json.dumps(
            {k: v for k, v in push_params.items()
             if k not in ("title", "subtitle", "body", "group")},
            ensure_ascii=False,
        )

        self.db.update_message_processed(
            msg_id,
            group_name=group,
            title=raw_title,
            subtitle=raw_subtitle,
            body=raw_body,
            bark_params=bark_params_str,
            ai_processed=False,
            status=STATUS_COMPLETED,
        )

        await self._do_push(msg_id, push_params, server_targets)

        user_key = msg.get("user_key", "")
        if self._hub and user_key:
            self._hub.notify(user_key)

        wp_payload = {
            "title": push_params.get("title", raw_title),
            "body": push_params.get("body", raw_body),
            "group": group,
            "msg_id": msg_id,
            "url": self._build_message_url(msg_id),
        }
        await self._send_web_push([user_key], wp_payload)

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

    async def _send_web_push(self, user_keys: list[str], payload: dict):
        """Send Web Push notifications to all subscribed browsers for the given user keys."""
        try:
            from core.webpush_manager import send_web_push_many
            results = await send_web_push_many(user_keys, payload, self.config_dir)
            for uk, res_list in results.items():
                ok = sum(1 for r in res_list if r.get("success"))
                fail = len(res_list) - ok
                if ok:
                    logger.info("Web Push sent to %s: %d ok, %d failed", uk, ok, fail)
        except ImportError:
            logger.debug("pywebpush not installed, skipping web push")
        except Exception:
            logger.warning("Web Push send failed", exc_info=True)

    @staticmethod
    def _build_message_url(msg_id: str) -> str:
        admin = get_admin()
        base = admin.get("server_url", "").rstrip("/")
        return f"{base}/message/{msg_id}" if base else ""
