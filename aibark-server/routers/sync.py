import logging
from typing import Optional

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from ..core.key_resolver import resolve_key, KeyType
from ..models.db import MessageDB

logger = logging.getLogger(__name__)
router = APIRouter()

_db: Optional[MessageDB] = None


def init_db(db: MessageDB):
    global _db
    _db = db


@router.get("/sync/messages")
async def sync_messages(
    user_key: str = Query(..., description="用户 key（AU_ 前缀）"),
    since: Optional[float] = Query(None, description="Unix 时间戳，仅返回此时间之后的消息"),
    group: Optional[str] = Query(None, description="仅同步指定 group 的消息"),
    limit: int = Query(500, ge=1, le=5000, description="最大返回条数"),
):
    """
    Incremental sync endpoint for desktop/CLI clients.
    - If `since` is provided, returns messages created after that timestamp.
    - If `since` is omitted, returns all messages (full sync).
    """
    if not _db:
        return JSONResponse({"code": 500, "message": "DB not initialized"}, status_code=500)

    resolved = resolve_key(user_key)
    if resolved["key_type"] == KeyType.DEVICE:
        return JSONResponse(
            {"code": 400, "message": "sync requires AU_ or AG_ key"},
            status_code=400,
        )

    if since is not None:
        messages = _db.get_messages_since(user_key, since=since, group_name=group, limit=limit)
    else:
        messages = _db.get_all_messages(user_key, group_name=group, limit=limit)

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
