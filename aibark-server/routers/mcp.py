"""
MCP (Model Context Protocol) endpoint - compatible with Bark MCP.

Proxies MCP requests through AIBark's key resolution + AI processing pipeline.
The endpoint format is /mcp/{key}, matching Bark's MCP URL pattern.
"""
import logging
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from ..core.key_resolver import resolve_key, KeyType
from ..core.bark_client import proxy_raw_request
from ..core.config_manager import get_admin

logger = logging.getLogger(__name__)
router = APIRouter()


@router.api_route("/mcp/{key}", methods=["GET", "POST"])
@router.api_route("/mcp/{key}/{path:path}", methods=["GET", "POST"])
async def mcp_endpoint(request: Request, key: str, path: str = ""):
    """
    MCP endpoint that supports AU_/AG_/device keys.
    For device keys, proxies directly to Bark's MCP endpoint.
    For user/group keys, resolves to device keys and processes via AI pipeline.
    """
    resolved = resolve_key(key)

    if resolved["key_type"] == KeyType.DEVICE:
        admin = get_admin()
        bark_server = admin.get("bark_server", "https://api.day.app")
        mcp_path = f"mcp/{key}"
        if path:
            mcp_path += f"/{path}"

        body = None
        if request.method == "POST":
            try:
                body = await request.json()
            except Exception:
                body = {}

        result = await proxy_raw_request(
            bark_server=bark_server,
            path=mcp_path,
            method=request.method,
            body=body,
            headers=dict(request.headers),
        )
        return JSONResponse(result.get("response", {}), status_code=result.get("status_code", 200))

    device_keys = resolved.get("device_keys", [])
    if not device_keys:
        return JSONResponse({"error": "No device keys found"}, status_code=400)

    bark_server = resolved.get("bark_server", "")
    if not bark_server:
        admin = get_admin()
        bark_server = admin.get("bark_server", "https://api.day.app")

    first_key = device_keys[0]
    mcp_path = f"mcp/{first_key}"
    if path:
        mcp_path += f"/{path}"

    body = None
    if request.method == "POST":
        try:
            body = await request.json()
        except Exception:
            body = {}

    result = await proxy_raw_request(
        bark_server=bark_server,
        path=mcp_path,
        method=request.method,
        body=body,
        headers=dict(request.headers),
    )
    return JSONResponse(result.get("response", {}), status_code=result.get("status_code", 200))
