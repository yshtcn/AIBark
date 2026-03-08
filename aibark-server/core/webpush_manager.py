"""
Web Push (VAPID) manager for browser push notifications.

Manages VAPID keypair generation, subscription storage per user_key,
and sending Web Push notifications to subscribed browsers.
"""
import json
import os
import base64
import hashlib
import logging
import time
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# VAPID key files stored alongside other config
_VAPID_PRIVATE_KEY_FILE = "vapid_private.pem"
_VAPID_PUBLIC_KEY_FILE = "vapid_public.pem"
_SUBSCRIPTIONS_FILE = "webpush_subscriptions.json"


def _get_config_dir(config_dir: Optional[str] = None) -> Path:
    if config_dir:
        return Path(config_dir)
    return Path(os.environ.get("AIBARK_CONFIG_DIR", "config"))


def _generate_vapid_keys(config_dir: Optional[str] = None) -> tuple[bytes, bytes]:
    """Generate VAPID ECDSA P-256 keypair and save to config dir.
    Returns (private_key_pem, public_key_pem)."""
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import serialization

    private_key = ec.generate_private_key(ec.SECP256R1())
    private_pem = private_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    public_pem = private_key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )

    cdir = _get_config_dir(config_dir)
    cdir.mkdir(parents=True, exist_ok=True)
    (cdir / _VAPID_PRIVATE_KEY_FILE).write_bytes(private_pem)
    (cdir / _VAPID_PUBLIC_KEY_FILE).write_bytes(public_pem)
    logger.info("Generated new VAPID keypair in %s", cdir)
    return private_pem, public_pem


def get_vapid_keys(config_dir: Optional[str] = None) -> tuple[bytes, bytes]:
    """Load or generate VAPID keypair. Returns (private_pem, public_pem)."""
    cdir = _get_config_dir(config_dir)
    priv_path = cdir / _VAPID_PRIVATE_KEY_FILE
    pub_path = cdir / _VAPID_PUBLIC_KEY_FILE
    if priv_path.exists() and pub_path.exists():
        return priv_path.read_bytes(), pub_path.read_bytes()
    return _generate_vapid_keys(config_dir)


def get_vapid_public_key_b64(config_dir: Optional[str] = None) -> str:
    """Return the VAPID public key as uncompressed point in URL-safe base64
    (applicationServerKey format for PushManager.subscribe)."""
    from cryptography.hazmat.primitives.serialization import (
        load_pem_public_key, Encoding, PublicFormat,
    )

    _, pub_pem = get_vapid_keys(config_dir)
    pub_key = load_pem_public_key(pub_pem)

    raw = pub_key.public_bytes(
        encoding=Encoding.X962,
        format=PublicFormat.UncompressedPoint,
    )
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _load_subscriptions(config_dir: Optional[str] = None) -> dict:
    cdir = _get_config_dir(config_dir)
    path = cdir / _SUBSCRIPTIONS_FILE
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _save_subscriptions(data: dict, config_dir: Optional[str] = None):
    cdir = _get_config_dir(config_dir)
    cdir.mkdir(parents=True, exist_ok=True)
    (cdir / _SUBSCRIPTIONS_FILE).write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _sub_fingerprint(sub: dict) -> str:
    endpoint = sub.get("endpoint", "")
    return hashlib.sha256(endpoint.encode()).hexdigest()[:16]


def save_subscription(user_key: str, subscription: dict, config_dir: Optional[str] = None):
    """Save a browser push subscription for a user_key."""
    data = _load_subscriptions(config_dir)
    subs = data.get(user_key, [])
    fp = _sub_fingerprint(subscription)
    subs = [s for s in subs if _sub_fingerprint(s.get("subscription", {})) != fp]
    subs.append({
        "subscription": subscription,
        "created_at": time.time(),
    })
    data[user_key] = subs
    _save_subscriptions(data, config_dir)
    logger.info("Saved web push subscription for %s (total: %d)", user_key, len(subs))


def remove_subscription(user_key: str, endpoint: str, config_dir: Optional[str] = None):
    """Remove a subscription by endpoint."""
    data = _load_subscriptions(config_dir)
    subs = data.get(user_key, [])
    data[user_key] = [
        s for s in subs
        if s.get("subscription", {}).get("endpoint") != endpoint
    ]
    if not data[user_key]:
        del data[user_key]
    _save_subscriptions(data, config_dir)


def get_subscriptions(user_key: str, config_dir: Optional[str] = None) -> list[dict]:
    """Return all subscriptions for a user_key."""
    data = _load_subscriptions(config_dir)
    return [s.get("subscription", {}) for s in data.get(user_key, [])]


async def send_web_push(
    user_key: str,
    payload: dict,
    config_dir: Optional[str] = None,
) -> list[dict]:
    """Send Web Push to all subscriptions for a user_key.
    Returns list of results per subscription."""
    from pywebpush import webpush, WebPushException
    from core.config_manager import get_admin

    subs = get_subscriptions(user_key, config_dir)
    if not subs:
        logger.debug("No web push subscriptions for %s", user_key)
        return []

    cdir = _get_config_dir(config_dir)
    vapid_key_path = str(cdir / _VAPID_PRIVATE_KEY_FILE)

    admin = get_admin(config_dir)
    server_url = admin.get("server_url", "").rstrip("/")
    vapid_claims = {
        "sub": f"mailto:admin@{server_url.replace('https://', '').replace('http://', '').split('/')[0]}" if server_url else "mailto:admin@aibark.local",
    }

    payload_json = json.dumps(payload, ensure_ascii=False)
    results = []
    expired_endpoints = []

    logger.info("Sending web push to %s (%d subscriptions)", user_key, len(subs))

    for sub_info in subs:
        endpoint = sub_info.get("endpoint", "")
        try:
            webpush(
                subscription_info=sub_info,
                data=payload_json,
                vapid_private_key=vapid_key_path,
                vapid_claims=vapid_claims,
                content_encoding="aes128gcm",
            )
            results.append({"endpoint": endpoint, "success": True})
            logger.info("Web push OK → %s", endpoint[:80])
        except WebPushException as e:
            resp = getattr(e, "response", None)
            code = getattr(resp, "status_code", 0) if resp else 0
            if code in (404, 410):
                expired_endpoints.append(endpoint)
                logger.info("Removing expired subscription (HTTP %d): %s", code, endpoint[:60])
            else:
                logger.warning("Web push failed (HTTP %d) for %s: %s", code, endpoint[:60], e)
            results.append({"endpoint": endpoint, "success": False, "error": str(e)})
        except Exception as e:
            logger.warning("Web push error for %s: %s", endpoint[:60], e, exc_info=True)
            results.append({"endpoint": endpoint, "success": False, "error": str(e)})

    for ep in expired_endpoints:
        remove_subscription(user_key, ep, config_dir)

    return results


async def send_web_push_many(
    user_keys: list[str],
    payload: dict,
    config_dir: Optional[str] = None,
) -> dict[str, list[dict]]:
    """Send Web Push to multiple user_keys. Returns {user_key: [results]}."""
    all_results = {}
    for uk in user_keys:
        results = await send_web_push(uk, payload, config_dir)
        if results:
            all_results[uk] = results
    return all_results
