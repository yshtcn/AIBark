import logging
from typing import Optional

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse
from fastapi import Request

from core.key_resolver import resolve_key, KeyType
from core.notification_hub import NotificationHub
from models.db import MessageDB

logger = logging.getLogger(__name__)
router = APIRouter()

_db: Optional[MessageDB] = None
_hub: Optional[NotificationHub] = None


def init_db(db: MessageDB):
    global _db
    _db = db


def init_hub(hub: NotificationHub):
    global _hub
    _hub = hub


@router.get("/sync/messages")
async def sync_messages(
    user_key: str = Query(..., description="用户 key（AU_ 前缀）"),
    since: Optional[float] = Query(None, description="Unix 时间戳，仅返回此时间之后的消息"),
    group: Optional[str] = Query(None, description="仅同步指定 group 的消息"),
    status: Optional[str] = Query(None, description="按状态筛选：pending/processing/completed/failed"),
    include_pending: bool = Query(False, description="是否包含待处理的消息"),
    limit: int = Query(500, ge=1, le=5000, description="最大返回条数"),
):
    """
    Incremental sync endpoint for desktop/CLI clients.
    - If `since` is provided, returns messages created after that timestamp.
    - If `since` is omitted, returns all messages (full sync).
    - If `include_pending` is true, also returns pending/processing messages.
    - If `status` is set, only returns messages with that status.
    """
    if not _db:
        return JSONResponse({"code": 500, "message": "DB not initialized"}, status_code=500)

    resolved = resolve_key(user_key)
    if resolved["key_type"] == KeyType.DEVICE:
        return JSONResponse(
            {"code": 400, "message": "sync requires AU_ or AG_ key"},
            status_code=400,
        )

    if status:
        messages = _db.get_messages_since(
            user_key, since=since, group_name=group, status=status, limit=limit,
        )
    elif since is not None:
        messages = _db.get_messages_since(
            user_key, since=since, group_name=group, limit=limit,
        )
    else:
        messages = _db.get_all_messages(user_key, group_name=group, limit=limit)

    if include_pending and not status:
        pending = _db.get_messages_since(
            user_key, since=since, group_name=group, status="pending", limit=limit,
        )
        processing = _db.get_messages_since(
            user_key, since=since, group_name=group, status="processing", limit=limit,
        )
        existing_ids = {m["id"] for m in messages}
        for m in pending + processing:
            if m["id"] not in existing_ids:
                messages.append(m)
        messages.sort(key=lambda x: x.get("created_at", 0), reverse=True)

    groups_set = sorted({m["group_name"] for m in messages if m.get("group_name")})

    return JSONResponse({
        "code": 200,
        "data": {
            "messages": messages,
            "groups": groups_set,
            "count": len(messages),
            "full_sync": since is None,
        },
    })


@router.get("/sync/groups")
async def sync_groups(
    user_key: str = Query(..., description="用户 key（AU_ 前缀）"),
):
    """Return all groups that have messages for this user."""
    if not _db:
        return JSONResponse({"code": 500, "message": "DB not initialized"}, status_code=500)

    all_msgs = _db.get_all_messages(user_key, limit=10000)
    groups_info: dict = {}
    for msg in all_msgs:
        g = msg.get("group_name", "")
        if g not in groups_info:
            groups_info[g] = {"name": g, "latest_at": msg["created_at"], "count": 0}
        groups_info[g]["count"] += 1
        if msg["created_at"] > groups_info[g]["latest_at"]:
            groups_info[g]["latest_at"] = msg["created_at"]

    sorted_groups = sorted(groups_info.values(), key=lambda x: x["latest_at"], reverse=True)

    return JSONResponse({"code": 200, "data": sorted_groups})


@router.post("/sync/read")
async def sync_read(
    request: Request,
    user_key: str = Query(..., description="用户 key（AU_/AG_）"),
):
    """Mark message(s) as read for client; body: { \"msg_id\": \"id\" } or { \"msg_ids\": [\"id1\", \"id2\"] } or { \"all\": true }."""
    if not _db:
        return JSONResponse({"code": 500, "message": "DB not initialized"}, status_code=500)
    resolved = resolve_key(user_key)
    if resolved["key_type"] == KeyType.DEVICE:
        return JSONResponse(
            {"code": 400, "message": "sync requires AU_ or AG_ key"},
            status_code=400,
        )
    try:
        body = await request.json() or {}
    except Exception:
        body = {}
    if body.get("all"):
        _db.mark_all_read_for_user(user_key)
        return JSONResponse({"code": 200, "message": "ok"})
    msg_id = body.get("msg_id")
    msg_ids = body.get("msg_ids")
    if msg_id:
        msg_ids = [msg_id]
    if not msg_ids:
        return JSONResponse({"code": 400, "message": "missing msg_id, msg_ids, or all"}, status_code=400)
    for mid in msg_ids:
        if mid:
            _db.mark_as_read(mid)
    return JSONResponse({"code": 200, "message": "ok"})


@router.get("/sync/queue")
async def sync_queue(
    user_key: str = Query(..., description="用户 key（AU_ 前缀）"),
):
    """Return pending/processing messages for a user (for Windows client status display)."""
    if not _db:
        return JSONResponse({"code": 500, "message": "DB not initialized"}, status_code=500)

    resolved = resolve_key(user_key)
    if resolved["key_type"] == KeyType.DEVICE:
        return JSONResponse(
            {"code": 400, "message": "sync requires AU_ or AG_ key"},
            status_code=400,
        )

    pending = _db.get_messages_since(user_key, status="pending", limit=50)
    processing = _db.get_messages_since(user_key, status="processing", limit=50)
    failed = _db.get_messages_since(user_key, status="failed", limit=50)

    return JSONResponse({
        "code": 200,
        "data": {
            "pending": pending,
            "processing": processing,
            "failed": failed,
            "counts": {
                "pending": len(pending),
                "processing": len(processing),
                "failed": len(failed),
            },
        },
    })


@router.get("/sync/preferences")
async def get_preferences(
    user_key: str = Query(..., description="用户 key（AU_ 前缀）"),
):
    """Get user preferences (pinned groups, etc.)."""
    if not _db:
        return JSONResponse({"code": 500, "message": "DB not initialized"}, status_code=500)
    resolved = resolve_key(user_key)
    if resolved["key_type"] == KeyType.DEVICE:
        return JSONResponse(
            {"code": 400, "message": "sync requires AU_ or AG_ key"}, status_code=400,
        )
    prefs = _db.get_user_preferences(user_key)
    return JSONResponse({"code": 200, "data": prefs})


@router.put("/sync/preferences")
async def save_preferences(
    request: Request,
    user_key: str = Query(..., description="用户 key（AU_ 前缀）"),
):
    """Save user preferences. Body: JSON object with preference keys."""
    if not _db:
        return JSONResponse({"code": 500, "message": "DB not initialized"}, status_code=500)
    resolved = resolve_key(user_key)
    if resolved["key_type"] == KeyType.DEVICE:
        return JSONResponse(
            {"code": 400, "message": "sync requires AU_ or AG_ key"}, status_code=400,
        )
    try:
        body = await request.json()
        if not isinstance(body, dict):
            return JSONResponse({"code": 400, "message": "body must be JSON object"}, status_code=400)
    except Exception:
        return JSONResponse({"code": 400, "message": "invalid JSON"}, status_code=400)

    existing = _db.get_user_preferences(user_key)
    existing.update(body)
    _db.save_user_preferences(user_key, existing)
    return JSONResponse({"code": 200, "message": "ok", "data": existing})


@router.get("/sync/wait")
async def sync_wait(
    user_key: str = Query(..., description="用户 key（AU_ 前缀）"),
    timeout: int = Query(300, ge=10, le=600, description="长轮询超时秒数"),
):
    """
    Long-poll endpoint. Blocks until a new message is ready for this user
    or the timeout expires. Returns immediately with notified=true/false.
    Client should sync after receiving either response, then reconnect.
    """
    if not _hub:
        return JSONResponse({"code": 500, "message": "Hub not initialized"}, status_code=500)

    resolved = resolve_key(user_key)
    if resolved["key_type"] == KeyType.DEVICE:
        return JSONResponse(
            {"code": 400, "message": "long-poll requires AU_ or AG_ key"},
            status_code=400,
        )

    notified = await _hub.wait(user_key, timeout=float(timeout))

    return JSONResponse({
        "code": 200,
        "data": {
            "notified": notified,
            "active_waiters": _hub.active_waiters,
        },
    })
