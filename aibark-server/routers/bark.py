import json
import logging
from typing import Any, Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from core.key_resolver import resolve_key, KeyType
from core.bark_client import forward_to_bark, forward_to_bark_multi
from core.config_manager import get_admin, get_users
from models.db import MessageDB

logger = logging.getLogger(__name__)
router = APIRouter()

_db: Optional[MessageDB] = None
_processor = None
_hub = None
_config_dir = None

SENDER_PARAM_KEYS = {"level", "sound", "call", "badge", "icon", "image", "isArchive", "volume", "copy", "autoCopy", "action", "ciphertext"}


def init_db(db: MessageDB):
    global _db
    _db = db


def init_processor(processor):
    global _processor
    _processor = processor


def init_hub(hub):
    global _hub
    _hub = hub


def init_config_dir(config_dir):
    global _config_dir
    _config_dir = config_dir


def _build_message_url(msg_id: str) -> str:
    admin = get_admin()
    base = admin.get("server_url", "").rstrip("/")
    return f"{base}/message/{msg_id}" if base else f"/message/{msg_id}"


async def _extract_params(request: Request, path_parts: dict) -> dict[str, Any]:
    """Extract Bark params from path segments, query params, and request body.
    Priority: POST body > query params > path segments."""
    params: dict[str, Any] = {}
    params.update(path_parts)

    # Always read query params (lower priority)
    for k, v in request.query_params.items():
        params[k] = v

    # For POST/PUT etc, read body and override query params (higher priority)
    if request.method != "GET":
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
    """Core push handler: resolve key → enqueue for async AI or push directly."""
    resolved = resolve_key(key)
    key_type = resolved["key_type"]

    skip_ai = str(params.pop("ai", "1")) == "0"
    use_history = str(params.pop("ai_history", "0")) == "1"

    # Direct device key: passthrough to Bark, no AI
    if key_type == KeyType.DEVICE:
        admin = get_admin()
        bark_server = admin.get("bark_server", "https://api.day.app")
        result = await forward_to_bark(bark_server, [key], params)
        return JSONResponse({"code": 200, "message": "success", "data": result})

    server_targets = resolved.get("server_targets", {})
    if not server_targets:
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

    primary_user_key = target_user_keys[0] if target_user_keys else resolved.get("original_key", key)

    # ── Skip AI: synchronous path ──
    if skip_ai:
        push_params = dict(params)
        group = push_params.get("group", "general")
        push_params["group"] = group

        msg_id = None
        if _db:
            save_kwargs = dict(
                group_name=group,
                title=raw_title,
                subtitle=raw_subtitle,
                body=raw_body,
                original_title=raw_title,
                original_body=raw_body,
                bark_params=json.dumps(
                    {k: v for k, v in push_params.items()
                     if k not in ("title", "subtitle", "body", "group")},
                    ensure_ascii=False,
                ),
                ai_processed=False,
            )
            for target_uk in target_user_keys:
                msg_id = _db.save_message(user_key=target_uk, **save_kwargs)

            if msg_id:
                push_params["url"] = _build_message_url(msg_id)
                push_params["id"] = msg_id

        push_params.pop("device_key", None)
        push_params.pop("device_keys", None)

        result = await forward_to_bark_multi(server_targets, push_params)
        if _db and msg_id and any(r.get("success") for r in result):
            _db.update_bark_message_id(msg_id, msg_id)
        if _hub:
            for target_uk in target_user_keys:
                _hub.notify(target_uk)

        try:
            from core.webpush_manager import send_web_push_many
            wp_payload = {
                "title": raw_title, "body": raw_body,
                "group": group, "msg_id": msg_id,
                "url": _build_message_url(msg_id) if msg_id else "",
            }
            await send_web_push_many(target_user_keys, wp_payload, config_dir=_config_dir)
        except ImportError:
            logger.debug("pywebpush not installed, skipping web push")
        except Exception:
            logger.warning("Web push failed in bark skip_ai path", exc_info=True)

        return JSONResponse({"code": 200, "message": "success", "data": result})

    # ── AI enabled: async path ──
    if _db and _processor:
        processing_context = {
            "server_targets": server_targets,
            "sender_params": sender_params,
            "skip_ai": False,
            "use_history": use_history,
            "specified_group": specified_group,
            "key_type": str(key_type),
            "original_key": resolved.get("original_key", key),
            "user_data": resolved.get("user_data", {}),
            "user_ids": resolved.get("user_ids", []),
            "raw_subtitle": raw_subtitle,
            "extra_params": {
                k: v for k, v in params.items()
                if k not in ("title", "subtitle", "body", "group",
                             "device_key", "device_keys", "ai", "ai_history")
                and k not in SENDER_PARAM_KEYS
            },
        }

        msg_id = _db.save_pending_message(
            user_key=primary_user_key,
            original_title=raw_title,
            original_body=raw_body,
            processing_context=processing_context,
        )

        _processor.notify()

        return JSONResponse({
            "code": 200,
            "message": "success",
            "data": {"id": msg_id, "status": "queued"},
        })

    # Fallback: no DB or processor, push raw content directly
    push_params = dict(params)
    push_params.setdefault("group", "general")
    push_params.pop("device_key", None)
    push_params.pop("device_keys", None)
    result = await forward_to_bark_multi(server_targets, push_params)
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


@router.api_route("/{key}", methods=["GET", "POST"])
@router.api_route("/{key}/", methods=["GET", "POST"])
async def push_with_key_only(request: Request, key: str):
    """/:key — all params from query string or POST body."""
    params = await _extract_params(request, {})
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
