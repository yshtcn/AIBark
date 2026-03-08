"""
MCP (Model Context Protocol) Streamable HTTP endpoint.

Implements a native MCP server compatible with Claude Code, VS Code, etc.
Exposes a 'notify' tool matching Bark's MCP interface.
The endpoint format is /mcp/{key}, where key can be a device key, AU_ user key, or AG_ group key.

Message flow for AU_/AG_ keys:
  Enqueue to async processing queue → return success immediately to MCP client.
  Background: route_message → (AI routing if needed) → handle_message(force_direct) → push Bark.
  Equivalent to handler_model_group="direct": routing runs normally, AI content processing is skipped.
"""
import logging
from typing import Any, Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from core.key_resolver import resolve_key, KeyType
from core.bark_client import forward_to_bark
from core.config_manager import get_admin, get_users
from models.db import MessageDB

logger = logging.getLogger(__name__)
router = APIRouter()

SUPPORTED_PROTOCOL_VERSIONS = ["2025-06-18", "2025-03-26", "2024-11-05"]
LATEST_PROTOCOL_VERSION = "2025-03-26"

_server_version = "unknown"
_db: Optional[MessageDB] = None
_processor = None
_hub = None

SENDER_PARAM_KEYS = {
    "level", "sound", "call", "badge", "icon", "image",
    "isArchive", "volume", "copy", "autoCopy", "action", "ciphertext",
}


def init_version(version: str):
    global _server_version
    _server_version = version


def init_db(db: MessageDB):
    global _db
    _db = db


def init_processor(processor):
    global _processor
    _processor = processor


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


async def _handle_notify(key: str, arguments: dict) -> dict:
    """
    Accept MCP notify request.
    - Device keys: direct push (same as bark.py).
    - AU_/AG_ keys: enqueue to async processing queue, return immediately.
    """
    resolved = resolve_key(key)
    params = {k: v for k, v in arguments.items() if v is not None}

    raw_title = params.get("title", "")
    raw_subtitle = params.get("subtitle", "")
    raw_body = params.get("body", "")
    specified_group = params.get("group")

    sender_params = {}
    for k in SENDER_PARAM_KEYS:
        if k in params and params[k] is not None and str(params[k]) != "":
            sender_params[k] = params[k]

    # Device key: direct push, no queue (consistent with bark.py)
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

    # AU_ / AG_ key: enqueue to async processing queue
    server_targets = resolved.get("server_targets", {})
    if not server_targets:
        return {
            "content": [{"type": "text", "text": "Error: No device keys found for this key"}],
            "isError": True,
        }

    key_type = resolved["key_type"]
    user_key = resolved.get("original_key", key)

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

    primary_user_key = target_user_keys[0] if target_user_keys else user_key

    # Extra params not in title/body/group/sender_params (e.g. markdown)
    extra_params = {
        k: v for k, v in params.items()
        if k not in ("title", "subtitle", "body", "group",
                     "device_key", "device_keys")
        and k not in SENDER_PARAM_KEYS
    }

    processing_context = {
        "server_targets": server_targets,
        "sender_params": sender_params,
        "skip_ai": False,
        "use_history": False,
        "specified_group": specified_group,
        "key_type": str(key_type),
        "original_key": user_key,
        "user_data": resolved.get("user_data", {}),
        "user_ids": resolved.get("user_ids", []),
        "raw_subtitle": raw_subtitle,
        "extra_params": extra_params,
        "mcp_source": True,
        "mcp_payload": arguments,
    }

    if not _db or not _processor:
        return {
            "content": [{"type": "text", "text": "Error: Server not ready (no processor)"}],
            "isError": True,
        }

    msg_id = _db.save_pending_message(
        user_key=primary_user_key,
        original_title=raw_title,
        original_body=raw_body,
        processing_context=processing_context,
    )
    _processor.notify()

    logger.info("MCP notify queued: msg_id=%s key=%s", msg_id, key[:12])
    return {"content": [{"type": "text", "text": "Notification sent successfully"}]}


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
