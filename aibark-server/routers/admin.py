import logging
import secrets
from typing import Optional

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse

from core.config_manager import (
    get_admin, get_users, get_groups, get_prompts, get_models_config,
    save_config, reload_config,
)
from models.db import MessageDB

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/admin")

_db: Optional[MessageDB] = None
_sessions: dict[str, dict] = {}


def init_db(db: MessageDB):
    global _db
    _db = db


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
    """Login with admin_key, returns session token."""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"code": 400, "message": "Invalid request"}, status_code=400)

    admin_key = body.get("admin_key", "")
    admin = get_admin()

    if admin_key and admin_key == admin.get("admin_key"):
        token = secrets.token_hex(32)
        _sessions[token] = {"type": "admin_key"}
        return JSONResponse({"code": 200, "token": token})

    return JSONResponse({"code": 401, "message": "Invalid admin key"}, status_code=401)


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
    safe_users = {}
    for uid, data in users.items():
        safe_users[uid] = {
            "aibark_key": data.get("aibark_key"),
            "nickname": data.get("nickname"),
            "tag": data.get("tag", []),
            "bark_url_count": len(data.get("bark_url", [])),
        }
    return JSONResponse({"code": 200, "data": safe_users})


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
    safe_config = {
        "model_Group": config.get("model_Group", {}),
        "default_Router": config.get("default_Router"),
        "default_MessageHandler": config.get("default_MessageHandler"),
        "models": {
            name: {"model": m.get("model"), "API_type": m.get("API_type")}
            for name, m in config.get("models", {}).items()
        },
    }
    return JSONResponse({"code": 200, "data": safe_config})


@router.post("/models")
async def update_models(request: Request, auth=Depends(_require_auth)):
    if isinstance(auth, JSONResponse):
        return auth
    try:
        data = await request.json()
    except Exception:
        return JSONResponse({"code": 400, "message": "Invalid JSON"}, status_code=400)

    save_config("models", data)
    reload_config("models")
    return JSONResponse({"code": 200, "message": "Models config updated"})


@router.get("/settings")
async def get_settings(auth=Depends(_require_auth)):
    if isinstance(auth, JSONResponse):
        return auth
    admin = get_admin()
    safe = {
        "server_url": admin.get("server_url", ""),
        "bark_server": admin.get("bark_server", ""),
        "admin_key": admin.get("admin_key", ""),
        "setup_completed": admin.get("setup_completed", False),
        "oauth2_enabled": admin.get("oauth2", {}).get("enabled", False),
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
    save_config("admin", admin)
    reload_config("admin")
    return JSONResponse({"code": 200, "message": "Settings updated"})


@router.get("/messages")
async def list_messages(
    user_key: Optional[str] = None,
    group: Optional[str] = None,
    limit: int = 100,
    auth=Depends(_require_auth),
):
    if isinstance(auth, JSONResponse):
        return auth
    if not _db:
        return JSONResponse({"code": 500, "message": "DB not initialized"}, status_code=500)

    messages = _db.get_all_messages(user_key=user_key, group_name=group, limit=limit)

    return JSONResponse({"code": 200, "data": messages, "count": len(messages)})
