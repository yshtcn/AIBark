"""
MCP (Model Context Protocol) Streamable HTTP endpoint.

Implements a native MCP server compatible with Claude Code, VS Code, etc.
Exposes a 'notify' tool matching Bark's MCP interface.
The endpoint format is /mcp/{key}, where key can be a device key, AU_ user key, or AG_ group key.
"""
import json
import logging
from typing import Any, Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from core.key_resolver import resolve_key, KeyType
from core.bark_client import forward_to_bark, forward_to_bark_multi
from core.config_manager import get_admin, get_users
from models.db import MessageDB

logger = logging.getLogger(__name__)
router = APIRouter()

SUPPORTED_PROTOCOL_VERSIONS = ["2025-06-18", "2025-03-26", "2024-11-05"]
LATEST_PROTOCOL_VERSION = "2025-03-26"

_server_version = "unknown"
_db: Optional[MessageDB] = None
_hub = None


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

SENDER_PARAM_KEYS = {
    "level", "sound", "call", "badge", "icon", "image",
    "isArchive", "volume", "copy", "autoCopy", "action", "ciphertext",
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


async def _handle_notify(key: str, arguments: dict) -> dict:
    """Execute the notify tool: resolve key, save to DB, push to Bark, notify clients."""
    resolved = resolve_key(key)
    params = {k: v for k, v in arguments.items() if v is not None}

    raw_title = params.get("title", "")
    raw_subtitle = params.get("subtitle", "")
    raw_body = params.get("body", "")
    group = params.get("group", "general")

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

    # AU_ / AG_ key path: save to DB, push, notify hub
    server_targets = resolved.get("server_targets", {})
    if not server_targets:
        return {
            "content": [{"type": "text", "text": "Error: No device keys found for this key"}],
            "isError": True,
        }

    key_type = resolved["key_type"]
    user_key = resolved.get("original_key", key)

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

    push_params = dict(params)
    push_params["group"] = group

    sender_params_str = json.dumps(
        {k: v for k, v in push_params.items()
         if k not in ("title", "subtitle", "body", "group")},
        ensure_ascii=False,
    )

    # Save message to DB
    msg_id = None
    if _db:
        for target_uk in target_user_keys:
            msg_id = _db.save_message(
                user_key=target_uk,
                group_name=group,
                title=raw_title,
                subtitle=raw_subtitle,
                body=raw_body,
                original_title=raw_title,
                original_body=raw_body,
                bark_params=sender_params_str,
                ai_processed=False,
            )

        if msg_id:
            msg_url = _build_message_url(msg_id)
            if msg_url:
                push_params["url"] = msg_url
            push_params["id"] = msg_id

    push_params.pop("device_key", None)
    push_params.pop("device_keys", None)

    results = await forward_to_bark_multi(server_targets, push_params)

    if _db and msg_id and any(r.get("success") for r in results):
        _db.update_bark_message_id(msg_id, msg_id)

    # Notify connected clients for real-time sync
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
