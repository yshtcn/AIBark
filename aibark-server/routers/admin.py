import json
import logging
import secrets
from typing import Optional

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse

from core.bark_client import forward_to_bark_multi
from core.config_manager import (
    get_admin, get_users, get_groups, get_prompts, get_models_config,
    save_config, reload_config,
)
from models.db import MessageDB, STATUS_PENDING

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/admin")

_db: Optional[MessageDB] = None
_processor = None
_sessions: dict[str, dict] = {}


def init_db(db: MessageDB):
    global _db
    _db = db


def init_processor(processor):
    global _processor
    _processor = processor


def _verify_token(authorization: str = Header(None)) -> bool:
    if not authorization:
        return False
    token = authorization.replace("Bearer ", "")
    return token in _sessions


def _require_auth(authorization: str = Header(...)):
    if not _verify_token(authorization):
        return JSONResponse({"code": 401, "message": "Unauthorized"}, status_code=401)
    return True


@router.post("/login")
async def login(request: Request):
    """Login with admin_key, returns session token. Requires Turnstile after repeated failures."""
    from core.turnstile import (
        needs_captcha, record_failure, clear_failures,
        verify_turnstile_token, is_turnstile_enabled, get_turnstile_site_key,
    )

    client_ip = request.client.host if request.client else "unknown"

    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"code": 400, "message": "Invalid request"}, status_code=400)

    if needs_captcha(client_ip):
        turnstile_token = body.get("turnstile_token", "")
        if not turnstile_token:
            return JSONResponse({
                "code": 429, "message": "captcha_required",
                "turnstile_site_key": get_turnstile_site_key(),
            }, status_code=429)
        if not await verify_turnstile_token(turnstile_token, client_ip):
            return JSONResponse({"code": 403, "message": "验证码校验失败"}, status_code=403)

    admin_key = body.get("admin_key", "")
    admin = get_admin()

    if admin_key and admin_key == admin.get("admin_key"):
        clear_failures(client_ip)
        token = secrets.token_hex(32)
        _sessions[token] = {"type": "admin_key"}
        return JSONResponse({"code": 200, "token": token})

    record_failure(client_ip)
    resp: dict = {"code": 401, "message": "Invalid admin key"}
    if needs_captcha(client_ip) and is_turnstile_enabled():
        resp["captcha_required"] = True
        resp["turnstile_site_key"] = get_turnstile_site_key()
    return JSONResponse(resp, status_code=401)


@router.post("/logout")
async def logout(authorization: str = Header(None)):
    if authorization:
        token = authorization.replace("Bearer ", "")
        _sessions.pop(token, None)
    return JSONResponse({"code": 200, "message": "Logged out"})


@router.get("/users")
async def list_users(auth=Depends(_require_auth)):
    if isinstance(auth, JSONResponse):
        return auth
    users = get_users()
    return JSONResponse({"code": 200, "data": users})


@router.post("/users")
async def update_users(request: Request, auth=Depends(_require_auth)):
    if isinstance(auth, JSONResponse):
        return auth
    try:
        data = await request.json()
    except Exception:
        return JSONResponse({"code": 400, "message": "Invalid JSON"}, status_code=400)

    save_config("users", data)
    reload_config("users")
    return JSONResponse({"code": 200, "message": "Users updated"})


@router.get("/groups")
async def list_groups(auth=Depends(_require_auth)):
    if isinstance(auth, JSONResponse):
        return auth
    return JSONResponse({"code": 200, "data": get_groups()})


@router.post("/groups")
async def update_groups(request: Request, auth=Depends(_require_auth)):
    if isinstance(auth, JSONResponse):
        return auth
    try:
        data = await request.json()
    except Exception:
        return JSONResponse({"code": 400, "message": "Invalid JSON"}, status_code=400)

    save_config("groups", data)
    reload_config("groups")
    return JSONResponse({"code": 200, "message": "Groups updated"})


@router.get("/prompts")
async def list_prompts(auth=Depends(_require_auth)):
    if isinstance(auth, JSONResponse):
        return auth
    return JSONResponse({"code": 200, "data": get_prompts()})


@router.post("/prompts")
async def update_prompts(request: Request, auth=Depends(_require_auth)):
    if isinstance(auth, JSONResponse):
        return auth
    try:
        data = await request.json()
    except Exception:
        return JSONResponse({"code": 400, "message": "Invalid JSON"}, status_code=400)

    save_config("prompts", data)
    reload_config("prompts")
    return JSONResponse({"code": 200, "message": "Prompts updated"})


@router.get("/models")
async def list_models(auth=Depends(_require_auth)):
    if isinstance(auth, JSONResponse):
        return auth
    config = get_models_config()
    return JSONResponse({"code": 200, "data": config})


def _validate_model_groups(data: dict) -> Optional[str]:
    """Validate model_Group nesting rules. Returns error message or None."""
    groups = data.get("model_Group", {})
    models = data.get("models", {})
    if not groups:
        return None

    for gname, gcfg in groups.items():
        gtype = gcfg.get("type", "random")
        members = gcfg.get("models", [])

        if gtype == "random":
            for m in members:
                if m in groups:
                    return (
                        f"random 组 '{gname}' 中不允许引用其他组（发现 '{m}'）。"
                        f"仅 fallback 组可以嵌套 random 组。"
                    )
        elif gtype == "fallback":
            for m in members:
                if m in groups:
                    ref_type = groups[m].get("type", "random")
                    if ref_type != "random":
                        return (
                            f"fallback 组 '{gname}' 引用了 '{m}'（类型: {ref_type}），"
                            f"仅允许引用 random 类型的组。"
                        )
                    if m == gname:
                        return f"组 '{gname}' 不能引用自身。"
    return None


@router.post("/models")
async def update_models(request: Request, auth=Depends(_require_auth)):
    if isinstance(auth, JSONResponse):
        return auth
    try:
        data = await request.json()
    except Exception:
        return JSONResponse({"code": 400, "message": "Invalid JSON"}, status_code=400)

    err = _validate_model_groups(data)
    if err:
        return JSONResponse({"code": 400, "message": err}, status_code=400)

    save_config("models", data)
    reload_config("models")
    return JSONResponse({"code": 200, "message": "Models config updated"})


@router.get("/settings")
async def get_settings(auth=Depends(_require_auth)):
    if isinstance(auth, JSONResponse):
        return auth
    admin = get_admin()
    ts = admin.get("turnstile", {})
    safe = {
        "server_url": admin.get("server_url", ""),
        "bark_server": admin.get("bark_server", ""),
        "admin_key": admin.get("admin_key", ""),
        "setup_completed": admin.get("setup_completed", False),
        "oauth2_enabled": admin.get("oauth2", {}).get("enabled", False),
        "turnstile_site_key": ts.get("site_key", ""),
        "turnstile_secret_key": "***" if ts.get("secret_key") else "",
    }
    return JSONResponse({"code": 200, "data": safe})


@router.post("/settings")
async def update_settings(request: Request, auth=Depends(_require_auth)):
    if isinstance(auth, JSONResponse):
        return auth
    try:
        data = await request.json()
    except Exception:
        return JSONResponse({"code": 400, "message": "Invalid JSON"}, status_code=400)

    admin = get_admin()
    if "server_url" in data:
        admin["server_url"] = data["server_url"]
    if "bark_server" in data:
        admin["bark_server"] = data["bark_server"]
    if "turnstile_site_key" in data or "turnstile_secret_key" in data:
        ts = admin.setdefault("turnstile", {})
        if "turnstile_site_key" in data:
            ts["site_key"] = data["turnstile_site_key"]
        if "turnstile_secret_key" in data and data["turnstile_secret_key"] != "***":
            ts["secret_key"] = data["turnstile_secret_key"]
    save_config("admin", admin)
    reload_config("admin")
    return JSONResponse({"code": 200, "message": "Settings updated"})


@router.get("/messages")
async def list_messages(
    user_key: Optional[str] = None,
    group: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 100,
    auth=Depends(_require_auth),
):
    if isinstance(auth, JSONResponse):
        return auth
    if not _db:
        return JSONResponse({"code": 500, "message": "DB not initialized"}, status_code=500)

    messages = _db.get_all_messages(
        user_key=user_key, group_name=group, status=status, limit=limit,
    )

    return JSONResponse({"code": 200, "data": messages, "count": len(messages)})


# ── Queue management ──

@router.get("/queue/stats")
async def queue_stats(auth=Depends(_require_auth)):
    if isinstance(auth, JSONResponse):
        return auth
    if not _db:
        return JSONResponse({"code": 500, "message": "DB not initialized"}, status_code=500)

    stats = _db.get_queue_stats()
    return JSONResponse({"code": 200, "data": stats})


@router.get("/queue/messages")
async def queue_messages(
    status: Optional[str] = None,
    push_status: Optional[str] = None,
    limit: int = 50,
    auth=Depends(_require_auth),
):
    if isinstance(auth, JSONResponse):
        return auth
    if not _db:
        return JSONResponse({"code": 500, "message": "DB not initialized"}, status_code=500)

    messages = _db.get_messages_by_status(
        status=status, push_status=push_status, limit=limit,
    )
    return JSONResponse({"code": 200, "data": messages, "count": len(messages)})


@router.post("/queue/retry/{msg_id}")
async def retry_message(msg_id: str, auth=Depends(_require_auth)):
    if isinstance(auth, JSONResponse):
        return auth
    if not _db:
        return JSONResponse({"code": 500, "message": "DB not initialized"}, status_code=500)

    msg = _db.get_message(msg_id)
    if not msg:
        return JSONResponse({"code": 404, "message": "Message not found"}, status_code=404)

    _db.increment_retry(msg_id)
    if _processor:
        _processor.notify()

    return JSONResponse({"code": 200, "message": "Retry queued"})


@router.post("/queue/retry-all")
async def retry_all_failed(auth=Depends(_require_auth)):
    if isinstance(auth, JSONResponse):
        return auth
    if not _db:
        return JSONResponse({"code": 500, "message": "DB not initialized"}, status_code=500)

    from models.db import STATUS_FAILED
    failed = _db.get_messages_by_status(status=STATUS_FAILED, limit=500)
    count = 0
    for msg in failed:
        _db.increment_retry(msg["id"])
        count += 1

    if _processor and count > 0:
        _processor.notify()

    return JSONResponse({"code": 200, "message": f"{count} 条消息已加入重试队列"})


@router.delete("/queue/batch")
async def delete_queue_messages_batch(request: Request, auth=Depends(_require_auth)):
    """Batch delete multiple messages by ID list."""
    if isinstance(auth, JSONResponse):
        return auth
    if not _db:
        return JSONResponse({"code": 500, "message": "DB not initialized"}, status_code=500)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"code": 400, "message": "Invalid JSON"}, status_code=400)
    ids = body.get("ids", [])
    if not isinstance(ids, list) or not ids:
        return JSONResponse({"code": 400, "message": "ids 字段不能为空"}, status_code=400)
    deleted = _db.delete_messages_batch(ids)
    return JSONResponse({"code": 200, "message": f"已删除 {deleted} 条记录", "data": {"deleted": deleted}})


@router.delete("/queue/{msg_id}")
async def delete_queue_message(msg_id: str, auth=Depends(_require_auth)):
    if isinstance(auth, JSONResponse):
        return auth
    if not _db:
        return JSONResponse({"code": 500, "message": "DB not initialized"}, status_code=500)

    if _db.delete_message(msg_id):
        return JSONResponse({"code": 200, "message": "已删除"})
    return JSONResponse({"code": 404, "message": "Message not found"}, status_code=404)


@router.post("/queue/skip/{msg_id}")
async def skip_ai_push_raw(msg_id: str, auth=Depends(_require_auth)):
    """Skip AI processing: push the raw content directly."""
    if isinstance(auth, JSONResponse):
        return auth
    if not _db or not _processor:
        return JSONResponse({"code": 500, "message": "Service not ready"}, status_code=500)

    msg = _db.get_message(msg_id)
    if not msg:
        return JSONResponse({"code": 404, "message": "Message not found"}, status_code=404)

    await _processor.skip_and_push_raw(msg_id)
    return JSONResponse({"code": 200, "message": "已跳过 AI，原文推送完成"})


@router.post("/send")
async def admin_send_message(request: Request, auth=Depends(_require_auth)):
    """Send a message from admin to a user/group (by aibark key)."""
    if isinstance(auth, JSONResponse):
        return auth
    if not _db or not _processor:
        return JSONResponse({"code": 500, "message": "Service not ready"}, status_code=500)

    try:
        data = await request.json()
    except Exception:
        return JSONResponse({"code": 400, "message": "Invalid JSON"}, status_code=400)

    recipient_key = (data.get("recipient_key") or "").strip()
    title = (data.get("title") or "").strip()
    body = (data.get("body") or "").strip()
    group = (data.get("group") or "").strip()
    use_ai = data.get("ai", True)

    if not recipient_key:
        return JSONResponse({"code": 400, "message": "收件人 key 不能为空"}, status_code=400)
    if not body and not title:
        return JSONResponse({"code": 400, "message": "消息内容不能为空"}, status_code=400)

    from core.key_resolver import resolve_key, KeyType
    from core.config_manager import get_users

    resolved = resolve_key(recipient_key)
    key_type = resolved.get("key_type")
    server_targets = resolved.get("server_targets", {})

    if not server_targets:
        return JSONResponse(
            {"code": 400, "message": f"无法找到收件人 '{recipient_key}' 的设备信息"},
            status_code=400,
        )

    if key_type == KeyType.GROUP:
        users_config = get_users()
        target_user_keys = []
        for uid in resolved.get("user_ids", []):
            ud = users_config.get(uid, {})
            ak = ud.get("aibark_key")
            if ak:
                target_user_keys.append(ak)
        if not target_user_keys:
            target_user_keys = [recipient_key]
    else:
        target_user_keys = [recipient_key]

    primary_user_key = target_user_keys[0]

    processing_context = {
        "server_targets": server_targets,
        "sender_params": {},
        "skip_ai": not use_ai,
        "use_history": False,
        "specified_group": group or None,
        "key_type": str(key_type),
        "original_key": recipient_key,
        "user_data": resolved.get("user_data", {}),
        "user_ids": resolved.get("user_ids", []),
        "raw_subtitle": "",
        "extra_params": {},
        "sent_by": "admin",
    }

    msg_id = _db.save_pending_message(
        user_key=primary_user_key,
        original_title=title,
        original_body=body,
        processing_context=processing_context,
    )

    _processor.notify()

    return JSONResponse({
        "code": 200,
        "message": "消息已发送",
        "data": {"id": msg_id, "status": "queued"},
    })


@router.post("/queue/edit/{msg_id}")
async def edit_and_requeue(msg_id: str, request: Request, auth=Depends(_require_auth)):
    """Edit message content and re-queue for processing."""
    if isinstance(auth, JSONResponse):
        return auth
    if not _db:
        return JSONResponse({"code": 500, "message": "DB not initialized"}, status_code=500)

    msg = _db.get_message(msg_id)
    if not msg:
        return JSONResponse({"code": 404, "message": "Message not found"}, status_code=404)

    try:
        data = await request.json()
    except Exception:
        return JSONResponse({"code": 400, "message": "Invalid JSON"}, status_code=400)

    _db.update_message_content(
        msg_id,
        title=data.get("title"),
        body=data.get("body"),
        group_name=data.get("group_name"),
    )

    action = data.get("action", "requeue")
    update_to_bark = data.get("update_to_bark", False)
    if action == "requeue":
        _db.increment_retry(msg_id)
        if _processor:
            _processor.notify()
        return JSONResponse({"code": 200, "message": "已修改并重新排队"})
    elif action == "skip":
        if _processor:
            await _processor.skip_and_push_raw(msg_id, update_to_bark=update_to_bark)
        return JSONResponse({"code": 200, "message": "已修改并原文推送"})
    else:
        return JSONResponse({"code": 200, "message": "已修改（未重新处理）"})


@router.post("/queue/recall/{msg_id}")
async def recall_message(msg_id: str, auth=Depends(_require_auth)):
    """Recall message from Bark (delete notification via id+delete)."""
    if isinstance(auth, JSONResponse):
        return auth
    if not _db:
        return JSONResponse({"code": 500, "message": "DB not initialized"}, status_code=500)
    msg = _db.get_message(msg_id)
    if not msg:
        return JSONResponse({"code": 404, "message": "Message not found"}, status_code=404)
    bark_message_id = msg.get("bark_message_id")
    if not bark_message_id:
        return JSONResponse({"code": 400, "message": "该消息无 Bark ID，无法召回"}, status_code=400)
    try:
        context = json.loads(msg.get("processing_context", "{}"))
        server_targets = context.get("server_targets", {})
        if not server_targets:
            old_keys = context.get("device_keys", [])
            old_server = context.get("bark_server", "")
            if old_keys and old_server:
                server_targets = {old_server: old_keys}
        if not server_targets:
            return JSONResponse({"code": 400, "message": "无推送目标，无法召回"}, status_code=400)
        params = {"id": str(bark_message_id), "delete": "1"}
        results = await forward_to_bark_multi(server_targets, params)
        failures = [r for r in results if not r.get("success")]
        if failures:
            return JSONResponse(
                {"code": 500, "message": f"召回失败: {len(failures)}/{len(results)} 个目标失败"},
                status_code=500,
            )
        return JSONResponse({"code": 200, "message": "已从 Bark 召回"})
    except Exception as e:
        logger.exception("Recall failed for %s: %s", msg_id, e)
        return JSONResponse({"code": 500, "message": str(e)}, status_code=500)
