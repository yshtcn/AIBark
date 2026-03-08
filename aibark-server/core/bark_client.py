import logging
from typing import Any, Optional

import httpx

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 30.0


def _parse_bark_message_id(data: dict) -> Optional[str]:
    """Extract Bark message ID from server response (data.messageId or messageId)."""
    if not data or not isinstance(data, dict):
        return None
    inner = data.get("data") if isinstance(data.get("data"), dict) else {}
    out = inner.get("messageId") or data.get("messageId")
    if out is not None:
        out = str(out).strip() or None
    return out if out else None


async def forward_to_bark(
    bark_server: str,
    device_keys: list[str],
    params: dict[str, Any],
    timeout: float = DEFAULT_TIMEOUT,
) -> list[dict]:
    """
    Forward a push request to the real Bark server for multiple device keys.
    Uses device_keys batch endpoint if supported, otherwise sends individually.
    """
    results = []

    if not bark_server:
        logger.error("No bark_server specified, cannot forward")
        return [{"success": False, "error": "No bark server configured"}]

    payload = {k: v for k, v in params.items() if v is not None}

    if len(device_keys) > 1:
        result = await _push_batch(bark_server, device_keys, payload, timeout)
        results.append(result)
    elif len(device_keys) == 1:
        result = await _push_single(bark_server, device_keys[0], payload, timeout)
        results.append(result)
    else:
        logger.warning("No device keys to forward to")
        results.append({"success": False, "error": "No device keys"})

    return results


async def _push_batch(
    bark_server: str,
    device_keys: list[str],
    params: dict[str, Any],
    timeout: float,
) -> dict:
    """Push using device_keys array (batch endpoint)."""
    url = f"{bark_server.rstrip('/')}/push"
    payload = {**params, "device_keys": device_keys}
    payload.pop("device_key", None)

    logger.info("POST %s (batch, %d devices)", url, len(device_keys))
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(
                url,
                json=payload,
                headers={"Content-Type": "application/json; charset=utf-8"},
            )
            data = resp.json()
            bid = _parse_bark_message_id(data) if isinstance(data, dict) else None
            return {
                "success": resp.status_code == 200,
                "response": data,
                "device_keys": device_keys,
                "bark_message_id": bid,
                "push_url": url,
            }
    except Exception as e:
        logger.exception("Batch push failed: %s", e)
        return {"success": False, "error": str(e), "device_keys": device_keys, "push_url": url}


async def _push_single(
    bark_server: str,
    device_key: str,
    params: dict[str, Any],
    timeout: float,
) -> dict:
    """Push to a single device key."""
    url = f"{bark_server.rstrip('/')}/push"
    payload = {**params, "device_key": device_key}

    logger.info("POST %s (device=%s...)", url, device_key[:8])
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(
                url,
                json=payload,
                headers={"Content-Type": "application/json; charset=utf-8"},
            )
            data = resp.json()
            bid = _parse_bark_message_id(data) if isinstance(data, dict) else None
            return {
                "success": resp.status_code == 200,
                "response": data,
                "device_key": device_key,
                "bark_message_id": bid,
                "push_url": url,
            }
    except Exception as e:
        logger.exception("Single push failed to %s: %s", device_key, e)
        return {"success": False, "error": str(e), "device_key": device_key, "push_url": url}


async def forward_to_bark_multi(
    server_targets: dict[str, list[str]],
    params: dict[str, Any],
    timeout: float = DEFAULT_TIMEOUT,
) -> list[dict]:
    """
    Push to multiple Bark servers, each with their own device keys.
    server_targets: {"https://server1": ["key1"], "https://server2": ["key2"]}
    """
    if not server_targets:
        return [{"success": False, "error": "No targets configured"}]

    results = []
    for server, keys in server_targets.items():
        server_results = await forward_to_bark(server, keys, params, timeout)
        results.extend(server_results)
    return results


async def proxy_raw_request(
    bark_server: str,
    path: str,
    method: str = "GET",
    params: Optional[dict] = None,
    body: Optional[dict] = None,
    headers: Optional[dict] = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> dict:
    """Proxy a raw request to the Bark server (for direct device key passthrough)."""
    url = f"{bark_server.rstrip('/')}/{path.lstrip('/')}"

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            if method.upper() == "GET":
                resp = await client.get(url, params=params, headers=headers)
            else:
                resp = await client.post(url, json=body, headers=headers)

            try:
                data = resp.json()
            except Exception:
                data = resp.text

            return {"success": resp.status_code == 200, "status_code": resp.status_code, "response": data}
    except Exception as e:
        logger.exception("Proxy request failed: %s", e)
        return {"success": False, "error": str(e)}
