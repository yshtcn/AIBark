"""
Cloudflare Turnstile CAPTCHA verification.

Tracks failed login/key attempts per IP. After a configurable threshold
(default 2), requires a valid Turnstile token. If turnstile is not
configured (site_key/secret_key empty), the feature is silently disabled.
"""
import time
import logging
from typing import Optional

import httpx

from core.config_manager import get_admin

logger = logging.getLogger(__name__)

SITEVERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
FAILURE_THRESHOLD = 2
WINDOW_SECONDS = 600  # 10-minute sliding window

_fail_tracker: dict[str, list[float]] = {}


def _get_turnstile_config(config_dir: Optional[str] = None) -> tuple[str, str]:
    admin = get_admin(config_dir)
    ts = admin.get("turnstile", {})
    return ts.get("site_key", ""), ts.get("secret_key", "")


def is_turnstile_enabled(config_dir: Optional[str] = None) -> bool:
    site_key, secret_key = _get_turnstile_config(config_dir)
    return bool(site_key and secret_key)


def get_turnstile_site_key(config_dir: Optional[str] = None) -> str:
    site_key, _ = _get_turnstile_config(config_dir)
    return site_key


def record_failure(client_ip: str):
    """Record a failed attempt for an IP."""
    now = time.time()
    if client_ip not in _fail_tracker:
        _fail_tracker[client_ip] = []
    _fail_tracker[client_ip].append(now)
    cutoff = now - WINDOW_SECONDS
    _fail_tracker[client_ip] = [t for t in _fail_tracker[client_ip] if t > cutoff]


def clear_failures(client_ip: str):
    """Clear failure records on successful login."""
    _fail_tracker.pop(client_ip, None)


def needs_captcha(client_ip: str, config_dir: Optional[str] = None) -> bool:
    """Check if this IP needs CAPTCHA verification (≥ threshold failures in window)."""
    if not is_turnstile_enabled(config_dir):
        return False
    now = time.time()
    cutoff = now - WINDOW_SECONDS
    attempts = [t for t in _fail_tracker.get(client_ip, []) if t > cutoff]
    return len(attempts) >= FAILURE_THRESHOLD


async def verify_turnstile_token(
    token: str,
    client_ip: str = "",
    config_dir: Optional[str] = None,
) -> bool:
    """Verify a Turnstile response token via Cloudflare's siteverify API."""
    _, secret_key = _get_turnstile_config(config_dir)
    if not secret_key:
        return True

    if not token:
        return False

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            data = {"secret": secret_key, "response": token}
            if client_ip:
                data["remoteip"] = client_ip
            resp = await client.post(SITEVERIFY_URL, data=data)
            result = resp.json()
            success = result.get("success", False)
            if not success:
                logger.info("Turnstile verification failed: %s", result.get("error-codes", []))
            return success
    except Exception:
        logger.exception("Turnstile siteverify request failed")
        return True  # fail-open on network errors
