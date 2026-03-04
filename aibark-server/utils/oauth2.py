"""
OAuth2 external login integration.

When enabled in admin.json, allows the admin to bind an external OAuth2 account
for login instead of using the raw admin_key.
"""
import logging
from typing import Optional
from urllib.parse import urlencode

import httpx

from ..core.config_manager import get_admin

logger = logging.getLogger(__name__)


def is_oauth2_enabled() -> bool:
    admin = get_admin()
    return admin.get("oauth2", {}).get("enabled", False)


def get_authorize_url(state: str = "") -> Optional[str]:
    """Build the OAuth2 authorization URL for redirect."""
    admin = get_admin()
    oauth = admin.get("oauth2", {})
    if not oauth.get("enabled"):
        return None

    params = {
        "client_id": oauth["client_id"],
        "redirect_uri": oauth["redirect_uri"],
        "response_type": "code",
        "scope": oauth.get("scope", "openid profile"),
    }
    if state:
        params["state"] = state

    return f"{oauth['authorize_url']}?{urlencode(params)}"


async def exchange_code(code: str) -> Optional[dict]:
    """Exchange authorization code for tokens."""
    admin = get_admin()
    oauth = admin.get("oauth2", {})
    if not oauth.get("enabled"):
        return None

    payload = {
        "grant_type": "authorization_code",
        "client_id": oauth["client_id"],
        "client_secret": oauth["client_secret"],
        "code": code,
        "redirect_uri": oauth["redirect_uri"],
    }

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(oauth["token_url"], data=payload)
            resp.raise_for_status()
            return resp.json()
    except Exception as e:
        logger.exception("OAuth2 token exchange failed: %s", e)
        return None


async def get_userinfo(access_token: str) -> Optional[dict]:
    """Fetch user info from the OAuth2 provider."""
    admin = get_admin()
    oauth = admin.get("oauth2", {})
    if not oauth.get("enabled") or not oauth.get("userinfo_url"):
        return None

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                oauth["userinfo_url"],
                headers={"Authorization": f"Bearer {access_token}"},
            )
            resp.raise_for_status()
            return resp.json()
    except Exception as e:
        logger.exception("OAuth2 userinfo fetch failed: %s", e)
        return None
