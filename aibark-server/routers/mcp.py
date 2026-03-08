"""
MCP (Model Context Protocol) Streamable HTTP endpoint.

Implements a native MCP server compatible with Claude Code, VS Code, etc.
Exposes a 'notify' tool matching Bark's MCP interface.
The endpoint format is /mcp/{key}, where key can be a device key, AU_ user key, or AG_ group key.

Message flow for AU_/AG_ keys:
  route_message (keyword/mapping/fallback) → apply group default_params → save DB → push Bark → notify hub
AI handler is skipped since MCP clients are AI agents themselves.
"""
import json
import logging
from typing import Any, Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from core.key_resolver import resolve_key, KeyType
from core.ai_router import route_message
from core.bark_client import forward_to_bark, forward_to_bark_multi
from core.config_manager import get_admin, get_users, get_prompts
from models.db import MessageDB

logger = logging.getLogger(__name__)
router = APIRouter()

SUPPORTED_PROTOCOL_VERSIONS = ["2025-06-18", "2025-03-26", "2024-11-05"]
LATEST_PROTOCOL_VERSION = "2025-03-26"

_server_version = "unknown"
_db: Optional[MessageDB] = None
_hub = None

BARK_OPTIONAL_KEYS = frozenset({
    "level", "sound", "call", "badge", "icon", "image",
    "isArchive", "volume", "copy", "autoCopy", "action", "ciphertext",
    "subtitle",
})


def init_version(version: str):
    global _server_version
    _server_version = version


def init_db(db: MessageDB):
    global _db
    _db = db


def init_hub(hub):
    global _hub
    _hub = hub


NOTIFY_TOOL = {
    "name": "notify",
    "description": "Send a notification to a device via Bark",
    "inputSchema": {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Notification title"},
            "subtitle": {"type": "string", "description": "Notification subtitle"},
            "body": {"type": "string", "description": "Notification content"},
            "markdown": {
                "type": "string",
                "description": "Basic Markdown notification content. Overrides body.",
            },
            "level": {
                "type": "string",
                "description": "Notification level",
                "enum": ["critical", "active", "timeSensitive", "passive"],
            },
            "volume": {
                "type": "number",
                "description": "Alert volume for important notification (0-10)",
                "default": 5,
                "minimum": 0,
                "maximum": 10,
            },
            "badge": {"type": "number", "description": "Badge number"},
            "call": {
                "type": "string",
                "description": "Set to '1' to repeat the notification ringtone",
            },
            "sound": {"type": "string", "description": "Notification sound"},
            "icon": {"type": "string", "description": "Notification icon URL"},
            "image": {"type": "string", "description": "Notification image URL"},
            "group": {"type": "string", "description": "Notification group"},
            "isArchive": {
                "type": "string",
                "description": "Set to '1' to save the notification or any other value to skip saving",
            },
            "url": {"type": "string", "description": "Click action URL"},
            "copy": {"type": "string", "description": "Text to copy on copy action"},
        },
    },
}


def _jsonrpc_response(msg_id: Any, result: dict) -> JSONResponse:
    return JSONResponse(
        {"jsonrpc": "2.0", "id": msg_id, "result": result},
        headers={"Content-Type": "application/json"},
    )


def _jsonrpc_error(msg_id: Any, code: int, message: str) -> JSONResponse:
    return JSONResponse(
        {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}},
        headers={"Content-Type": "application/json"},
    )


def _negotiate_version(client_version: str) -> str:
    if client_version in SUPPORTED_PROTOCOL_VERSIONS:
        return client_version
    return LATEST_PROTOCOL_VERSION


def _build_message_url(msg_id: str) -> str:
    admin = get_admin()
    base = admin.get("server_url", "").rstrip("/")
    return f"{base}/message/{msg_id}" if base else ""


def _apply_group_defaults(push_params: dict, sender_params: dict, default_params: dict):
    """Apply group default_params with priority: sender > default."""
    for key in BARK_OPTIONAL_KEYS:
        if key in push_params:
            continue
        if key in sender_params and sender_params[key] is not None and str(sender_params[key]) != "":
            push_params[key] = sender_params[key]
        elif key in default_params and default_params[key] is not None and str(default_params[key]) != "":
            push_params[key] = default_params[key]


async def _handle_notify(key: str, arguments: dict) -> dict:
    """
    Execute the notify tool:
    1. Resolve key
    2. Route message to determine group (keyword/mapping, no AI)
    3. Apply group's default_params
    4. Save to DB, push to Bark, notify hub
    """
    resolved = resolve_key(key)
    params = {k: v for k, v in arguments.items() if v is not None}

    raw_title = params.get("title", "")
    raw_subtitle = params.get("subtitle", "")
    raw_body = params.get("body", "")
    specified_group = params.get("group")

    # Separate sender-specified Bark optional params from content params
    sender_params = {}
    for k in BARK_OPTIONAL_KEYS:
        if k in params and params[k] is not None and str(params[k]) != "":
            sender_params[k] = params[k]

    if resolved["key_type"] == KeyType.DEVICE:
        admin = get_admin()
        bark_server = admin.get("bark_server", "https://api.day.app")
        results = await forward_to_bark(bark_server, [key], params)
        all_ok = all(r.get("success") for r in results)
        if all_ok:
            return {"content": [{"type": "text", "text": "Notification sent successfully"}]}
        errors = [r.get("error", "Unknown error") for r in results if not r.get("success")]
        return {
            "content": [{"type": "text", "text": f"Failed to send notification: {'; '.join(errors)}"}],
            "isError": True,
        }

    # AU_ / AG_ key path: route → apply defaults → save DB → push → notify
    server_targets = resolved.get("server_targets", {})
    if not server_targets:
        return {
            "content": [{"type": "text", "text": "Error: No device keys found for this key"}],
            "isError": True,
        }

    key_type = resolved["key_type"]
    user_key = resolved.get("original_key", key)

    # Step 1: Route message (synchronous: specified → mapping → keyword → fallback to general)
    route_result = route_message(raw_title, raw_body, specified_group)
    handler_group = route_result.get("handler_group")
    bark_group = route_result.get("bark_group")

    if not handler_group:
        handler_group = "general"
    if not bark_group:
        bark_group = handler_group

    logger.info(
        "MCP notify routed: group=%s bark_group=%s source=%s key=%s",
        handler_group, bark_group, route_result.get("source"), key[:12],
    )

    # Step 2: Get group config and apply default_params
    prompts_config = get_prompts()
    group_config = prompts_config.get("groups", {}).get(handler_group, {})
    default_params = group_config.get("default_params", {})

    push_params = {
        "title": raw_title,
        "body": raw_body,
        "group": bark_group,
    }
    if raw_subtitle:
        push_params["subtitle"] = raw_subtitle
    if params.get("markdown"):
        push_params["markdown"] = params["markdown"]

    _apply_group_defaults(push_params, sender_params, default_params)

    # Resolve target user keys for group notifications
    if key_type == KeyType.GROUP:
        target_user_keys = []
        users_config = get_users()
        for uid in resolved.get("user_ids", []):
            ud = users_config.get(uid, {})
            ak = ud.get("aibark_key")
            if ak:
                target_user_keys.append(ak)
        if not target_user_keys:
            target_user_keys = [user_key]
    else:
        target_user_keys = [user_key]

    bark_params_str = json.dumps(
        {k: v for k, v in push_params.items()
         if k not in ("title", "subtitle", "body", "group")},
        ensure_ascii=False,
    )

    # Build relay_steps for traceability (matches async_processor format)
    relay_steps = [
        {
            "step": 1,
            "name": "路由",
            "source": route_result.get("source", ""),
            "handler_group": handler_group,
            "bark_group": bark_group,
            "model": "",
            "input": {"title": raw_title, "body": raw_body, "specified_group": specified_group},
        },
        {
            "step": 2,
            "name": "MCP直发",
            "group": handler_group,
            "model": "",
            "ai_processed": False,
            "source": "mcp",
            "output": {"title": raw_title, "body": raw_body, "subtitle": raw_subtitle},
        },
        {
            "step": 3,
            "name": "Bark 推送",
            "push_urls": [f"{s.rstrip('/')}/push" for s in server_targets],
            "device_count": sum(len(ks) for ks in server_targets.values()),
            "payload": push_params,
        },
    ]

    # Step 3: Save to DB
    msg_id = None
    if _db:
        for target_uk in target_user_keys:
            msg_id = _db.save_message(
                user_key=target_uk,
                group_name=bark_group,
                title=raw_title,
                subtitle=raw_subtitle,
                body=raw_body,
                original_title=raw_title,
                original_body=raw_body,
                bark_params=bark_params_str,
                ai_processed=False,
            )

        if msg_id:
            msg_url = _build_message_url(msg_id)
            if msg_url:
                push_params["url"] = msg_url
            push_params["id"] = msg_id
            _db.update_processing_context(msg_id, {"relay_steps": relay_steps})

    push_params.pop("device_key", None)
    push_params.pop("device_keys", None)

    # Step 4: Push to Bark
    results = await forward_to_bark_multi(server_targets, push_params)

    if _db and msg_id and any(r.get("success") for r in results):
        _db.update_bark_message_id(msg_id, msg_id)

    # Step 5: Notify connected clients for real-time sync
    if _hub:
        for target_uk in target_user_keys:
            _hub.notify(target_uk)

    all_ok = all(r.get("success") for r in results)
    if all_ok:
        return {"content": [{"type": "text", "text": "Notification sent successfully"}]}

    errors = [r.get("error", "Unknown error") for r in results if not r.get("success")]
    return {
        "content": [{"type": "text", "text": f"Failed to send notification: {'; '.join(errors)}"}],
        "isError": True,
    }


@router.post("/mcp/{key}")
async def mcp_post(request: Request, key: str):
    """MCP Streamable HTTP POST handler - processes JSON-RPC messages."""
    try:
        body = await request.json()
    except Exception:
        return _jsonrpc_error(None, -32700, "Parse error")

    method = body.get("method")
    msg_id = body.get("id")
    params = body.get("params", {})

    if msg_id is None:
        logger.debug("MCP notification received: %s (key=%s)", method, key[:12])
        return Response(status_code=202)

    logger.info("MCP request: method=%s id=%s key=%s", method, msg_id, key[:12])

    if method == "initialize":
        client_version = params.get("protocolVersion", LATEST_PROTOCOL_VERSION)
        negotiated = _negotiate_version(client_version)
        return _jsonrpc_response(msg_id, {
            "protocolVersion": negotiated,
            "capabilities": {"tools": {}},
            "serverInfo": {
                "name": "AIBark MCP Server",
                "version": _server_version,
            },
        })

    if method == "ping":
        return _jsonrpc_response(msg_id, {})

    if method == "tools/list":
        return _jsonrpc_response(msg_id, {"tools": [NOTIFY_TOOL]})

    if method == "tools/call":
        tool_name = params.get("name")
        arguments = params.get("arguments", {})
        if tool_name != "notify":
            return _jsonrpc_error(msg_id, -32601, f"Unknown tool: {tool_name}")
        try:
            result = await _handle_notify(key, arguments)
            return _jsonrpc_response(msg_id, result)
        except Exception as e:
            logger.exception("MCP tools/call error: %s", e)
            return _jsonrpc_error(msg_id, -32603, f"Internal error: {e}")

    return _jsonrpc_error(msg_id, -32601, f"Method not found: {method}")


@router.get("/mcp/{key}")
async def mcp_get(request: Request, key: str):
    """SSE streaming is not supported - return 405."""
    return Response(status_code=405)


@router.delete("/mcp/{key}")
async def mcp_delete(request: Request, key: str):
    """Session termination - stateless server, always accept."""
    return Response(status_code=200)
