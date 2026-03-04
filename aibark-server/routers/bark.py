import json
import logging
from typing import Any, Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from core.key_resolver import resolve_key, KeyType
from core.ai_router import route_message, route_message_ai
from core.ai_handler import handle_message
from core.bark_client import forward_to_bark
from core.config_manager import get_admin, get_users
from models.db import MessageDB

logger = logging.getLogger(__name__)
router = APIRouter()

_db: Optional[MessageDB] = None

SENDER_PARAM_KEYS = {"level", "sound", "call", "badge", "icon", "image", "isArchive", "volume", "copy", "autoCopy", "action", "ciphertext"}


def init_db(db: MessageDB):
    global _db
    _db = db


def _build_message_url(msg_id: str) -> str:
    admin = get_admin()
    base = admin.get("server_url", "").rstrip("/")
    return f"{base}/message/{msg_id}" if base else f"/message/{msg_id}"


async def _extract_params(request: Request, path_parts: dict) -> dict[str, Any]:
    """Extract Bark params from path segments, query params, and request body."""
    params: dict[str, Any] = {}
    params.update(path_parts)

    if request.method == "GET":
        for k, v in request.query_params.items():
            params[k] = v
    else:
        content_type = request.headers.get("content-type", "")
        if "json" in content_type:
            try:
                body = await request.json()
                params.update(body)
            except Exception:
                pass
        else:
            try:
                form = await request.form()
                params.update(form)
            except Exception:
                pass

    return params


async def _handle_push(key: str, params: dict[str, Any]) -> JSONResponse:
    """Core push handler: resolve key → route → AI handle → save → forward."""
    resolved = resolve_key(key)
    key_type = resolved["key_type"]

    skip_ai = str(params.pop("ai", "1")) == "0"
    use_history = str(params.pop("ai_history", "0")) == "1"
    params.pop("ai_tools", None)

    if key_type == KeyType.DEVICE:
        admin = get_admin()
        bark_server = admin.get("bark_server", "https://api.day.app")
        result = await forward_to_bark(bark_server, [key], params)
        return JSONResponse({"code": 200, "message": "success", "data": result})

    device_keys = resolved.get("device_keys", [])
    bark_server = resolved.get("bark_server", "")
    if not bark_server:
        admin = get_admin()
        bark_server = admin.get("bark_server", "https://api.day.app")

    if not device_keys:
        return JSONResponse(
            {"code": 400, "message": "No device keys found for this key"},
            status_code=400,
        )

    raw_title = params.get("title", "")
    raw_subtitle = params.get("subtitle", "")
    raw_body = params.get("body", "")
    specified_group = params.get("group")

    sender_params = {}
    for k in SENDER_PARAM_KEYS:
        if k in params and params[k] is not None and str(params[k]) != "":
            sender_params[k] = params[k]

    if not skip_ai:
        # Step 1: Route
        route_result = route_message(raw_title, raw_body, specified_group)

        if route_result["source"] == "pending_ai":
            user_data = resolved.get("user_data", {})
            route_result = await route_message_ai(raw_title, raw_body, user_data)

        handler_group = route_result["handler_group"]
        bark_group = route_result["bark_group"]

        logger.info("Route: handler_group=%s, bark_group=%s, source=%s",
                     handler_group, bark_group, route_result["source"])

        # Step 2: Handle with group-specific model & prompt
        history = None
        if use_history and _db:
            user_key = resolved.get("original_key", key)
            history = _db.get_recent_history(user_key, count=20)

        user_data = resolved.get("user_data", {})
        ai_result = await handle_message(
            handler_group=handler_group,
            raw_title=raw_title,
            raw_subtitle=raw_subtitle,
            raw_body=raw_body,
            original_params=sender_params,
            user_data=user_data,
            history=history,
        )

        ai_processed = ai_result.pop("ai_processed", True)

        push_params: dict[str, Any] = {}

        push_params["title"] = ai_result.get("title", raw_title)
        push_params["body"] = ai_result.get("body", raw_body)
        if ai_result.get("subtitle"):
            push_params["subtitle"] = ai_result["subtitle"]
        elif raw_subtitle:
            push_params["subtitle"] = raw_subtitle

        push_params["group"] = bark_group or handler_group or "general"

        for k in SENDER_PARAM_KEYS:
            if k in ai_result:
                push_params[k] = ai_result[k]

        for k, v in params.items():
            if k not in push_params and k not in ("title", "subtitle", "body", "group",
                                                    "device_key", "device_keys", "ai", "ai_history", "ai_tools"):
                push_params[k] = v

        group = push_params["group"]
    else:
        ai_processed = False
        push_params = dict(params)
        group = push_params.get("group", "general")
        push_params["group"] = group
        handler_group = group

    if _db:
        save_kwargs = dict(
            group_name=group,
            title=push_params.get("title", ""),
            subtitle=push_params.get("subtitle", ""),
            body=push_params.get("body", ""),
            original_title=raw_title,
            original_body=raw_body,
            bark_params=json.dumps(
                {k: v for k, v in push_params.items()
                 if k not in ("title", "subtitle", "body", "group")},
                ensure_ascii=False,
            ),
            ai_processed=ai_processed,
        )

        if key_type == KeyType.GROUP:
            target_user_keys = []
            users_config = get_users()
            for uid in resolved.get("user_ids", []):
                ud = users_config.get(uid, {})
                ak = ud.get("aibark_key")
                if ak:
                    target_user_keys.append(ak)
            if not target_user_keys:
                target_user_keys = [resolved.get("original_key", key)]
        else:
            target_user_keys = [resolved.get("original_key", key)]

        msg_id = None
        for target_uk in target_user_keys:
            msg_id = _db.save_message(user_key=target_uk, **save_kwargs)

        if msg_id:
            push_params["url"] = _build_message_url(msg_id)

    push_params.pop("device_key", None)
    push_params.pop("device_keys", None)

    result = await forward_to_bark(bark_server, device_keys, push_params)

    return JSONResponse({"code": 200, "message": "success", "data": result})


@router.api_route("/push", methods=["GET", "POST"])
async def push_endpoint(request: Request):
    """POST /push with device_key in body (Bark-compatible)."""
    params = await _extract_params(request, {})
    key = params.pop("device_key", None)
    if not key:
        return JSONResponse(
            {"code": 400, "message": "device_key is required"},
            status_code=400,
        )
    return await _handle_push(key, params)


@router.api_route("/{key}/{path_body}", methods=["GET", "POST"])
async def push_with_body(request: Request, key: str, path_body: str):
    """/:key/:body"""
    params = await _extract_params(request, {"body": path_body})
    return await _handle_push(key, params)


@router.api_route("/{key}/{path_title}/{path_body}", methods=["GET", "POST"])
async def push_with_title_body(
    request: Request, key: str, path_title: str, path_body: str
):
    """/:key/:title/:body"""
    params = await _extract_params(request, {"title": path_title, "body": path_body})
    return await _handle_push(key, params)


@router.api_route(
    "/{key}/{path_title}/{path_subtitle}/{path_body}", methods=["GET", "POST"]
)
async def push_with_title_subtitle_body(
    request: Request,
    key: str,
    path_title: str,
    path_subtitle: str,
    path_body: str,
):
    """/:key/:title/:subtitle/:body"""
    params = await _extract_params(
        request, {"title": path_title, "subtitle": path_subtitle, "body": path_body}
    )
    return await _handle_push(key, params)
