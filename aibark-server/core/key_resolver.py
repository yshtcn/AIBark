import logging
from typing import Optional
from urllib.parse import urlparse

from core.config_manager import get_users, get_groups

logger = logging.getLogger(__name__)

USER_KEY_PREFIX = "AU_"
GROUP_KEY_PREFIX = "AG_"


class KeyType:
    DEVICE = "device"
    USER = "user"
    GROUP = "group"


def detect_key_type(key: str) -> str:
    if key.startswith(USER_KEY_PREFIX):
        return KeyType.USER
    if key.startswith(GROUP_KEY_PREFIX):
        return KeyType.GROUP
    return KeyType.DEVICE


def extract_device_key_from_url(bark_url: str) -> Optional[str]:
    """Extract device key from a full Bark URL like https://api.day.app/XXXXX"""
    parsed = urlparse(bark_url)
    parts = parsed.path.strip("/").split("/")
    return parts[0] if parts and parts[0] else None


def _build_server_targets(bark_urls: list[str]) -> dict[str, list[str]]:
    """
    Group device keys by their Bark server origin.
    Returns: {"https://server1": ["key1", "key2"], "https://server2": ["key3"]}
    """
    targets: dict[str, list[str]] = {}
    for url in bark_urls:
        dk = extract_device_key_from_url(url)
        if not dk:
            continue
        parsed = urlparse(url)
        server = f"{parsed.scheme}://{parsed.netloc}"
        targets.setdefault(server, []).append(dk)
    return targets


def resolve_user_key(user_key: str, config_dir: Optional[str] = None) -> dict:
    """
    Resolve an AU_ user key to user info and device keys grouped by server.
    """
    users = get_users(config_dir)
    for user_id, user_data in users.items():
        if user_data.get("aibark_key") == user_key:
            bark_urls = user_data.get("bark_url", [])
            server_targets = _build_server_targets(bark_urls)
            return {
                "user_id": user_id,
                "server_targets": server_targets,
                "user_data": user_data,
            }

    logger.warning("User key not found: %s", user_key)
    return {"user_id": None, "server_targets": {}, "user_data": {}}


def resolve_group_key(group_key: str, config_dir: Optional[str] = None) -> dict:
    """
    Resolve an AG_ group key to all member device keys grouped by server.
    """
    groups = get_groups(config_dir)
    for group_id, group_data in groups.items():
        if group_data.get("aibark_key") == group_key:
            user_ids = group_data.get("user_ids", [])
            server_targets: dict[str, list[str]] = {}
            users = get_users(config_dir)
            for uid in user_ids:
                user_data = users.get(uid, {})
                user_targets = _build_server_targets(user_data.get("bark_url", []))
                for server, keys in user_targets.items():
                    server_targets.setdefault(server, []).extend(keys)

            return {
                "group_id": group_id,
                "server_targets": server_targets,
                "user_ids": user_ids,
                "group_data": group_data,
            }

    logger.warning("Group key not found: %s", group_key)
    return {"group_id": None, "server_targets": {}, "user_ids": [], "group_data": {}}


def resolve_key(key: str, config_dir: Optional[str] = None) -> dict:
    """
    Resolve any key type to target information.
    Returns a dict with key_type + server_targets (server → device_keys mapping).
    """
    key_type = detect_key_type(key)

    if key_type == KeyType.USER:
        result = resolve_user_key(key, config_dir)
        result["key_type"] = KeyType.USER
        result["original_key"] = key
        return result

    if key_type == KeyType.GROUP:
        result = resolve_group_key(key, config_dir)
        result["key_type"] = KeyType.GROUP
        result["original_key"] = key
        return result

    return {
        "key_type": KeyType.DEVICE,
        "original_key": key,
        "server_targets": {},
    }
