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


def resolve_user_key(user_key: str, config_dir: Optional[str] = None) -> dict:
    """
    Resolve an AU_ user key to user info and device keys.
    Returns: {"user_id": str, "device_keys": list[str], "bark_server": str}
    """
    users = get_users(config_dir)
    for user_id, user_data in users.items():
        if user_data.get("aibark_key") == user_key:
            bark_urls = user_data.get("bark_url", [])
            device_keys = []
            bark_server = ""
            for url in bark_urls:
                dk = extract_device_key_from_url(url)
                if dk:
                    device_keys.append(dk)
                if not bark_server:
                    parsed = urlparse(url)
                    bark_server = f"{parsed.scheme}://{parsed.netloc}"
            return {
                "user_id": user_id,
                "device_keys": device_keys,
                "bark_server": bark_server,
                "user_data": user_data,
            }

    logger.warning("User key not found: %s", user_key)
    return {"user_id": None, "device_keys": [], "bark_server": "", "user_data": {}}


def resolve_group_key(group_key: str, config_dir: Optional[str] = None) -> dict:
    """
    Resolve an AG_ group key to all member device keys.
    Returns: {"group_id": str, "device_keys": list[str], "bark_server": str, "user_ids": list[str]}
    """
    groups = get_groups(config_dir)
    for group_id, group_data in groups.items():
        if group_data.get("aibark_key") == group_key:
            user_ids = group_data.get("user_ids", [])
            all_device_keys = []
            bark_server = ""
            users = get_users(config_dir)
            for uid in user_ids:
                user_data = users.get(uid, {})
                for url in user_data.get("bark_url", []):
                    dk = extract_device_key_from_url(url)
                    if dk:
                        all_device_keys.append(dk)
                    if not bark_server:
                        parsed = urlparse(url)
                        bark_server = f"{parsed.scheme}://{parsed.netloc}"

            return {
                "group_id": group_id,
                "device_keys": all_device_keys,
                "bark_server": bark_server,
                "user_ids": user_ids,
                "group_data": group_data,
            }

    logger.warning("Group key not found: %s", group_key)
    return {"group_id": None, "device_keys": [], "bark_server": "", "user_ids": [], "group_data": {}}


def resolve_key(key: str, config_dir: Optional[str] = None) -> dict:
    """
    Resolve any key type to target information.
    Returns a dict with key_type + resolved device_keys.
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
        "device_keys": [key],
        "bark_server": "",
    }
