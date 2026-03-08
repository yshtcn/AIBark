"""
OpenAI-compatible AI client with per-model timeout and full-group fallback.

Model group strategies:
  - "fallback": try models in config order; on failure try next
  - "random": shuffle models, then try each until one succeeds
In both strategies EVERY model in the group is attempted before raising an error.
"""
import json
import random
import logging
from typing import Optional

import httpx

from core.config_manager import get_models_config

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 60.0  # seconds — overridden per model via "timeout" field


async def call_ai_model(
    system_prompt: str,
    user_message: str,
    model_group: Optional[str] = None,
    config_dir: Optional[str] = None,
    history: Optional[list[dict]] = None,
    json_mode: bool = False,
) -> tuple[str, str, dict]:
    """
    Call an AI model via OpenAI-compatible API.

    Tries every model in the group before giving up:
    - "fallback"  → ordered, first to last
    - "random"    → shuffled order (different each call)

    Returns:
        (content, model_nickname, request_meta)
        request_meta includes api_url, model, timeout, response_format etc.
    """
    models_config = get_models_config(config_dir)
    model_groups = models_config.get("model_Group", {})
    all_models = models_config.get("models", {})

    if model_group and model_group in model_groups:
        group = model_groups[model_group]
        strategy = group.get("type", "random")
        model_names = list(group.get("models", []))

        if not model_names:
            raise ValueError(f"Model group '{model_group}' has no models configured")

        if strategy == "random":
            random.shuffle(model_names)
        # For both strategies we now try every model in order
        return await _call_with_fallback(
            model_names, all_models, system_prompt, user_message, history, json_mode,
            group_name=model_group,
        )

    # model_group is set but not found — fail immediately with a clear message
    if model_group:
        available = list(model_groups.keys())
        raise ValueError(
            f"Model group '{model_group}' not found in model_Group config. "
            f"Available groups: {available}. "
            f"Check models.json and make sure the group name matches exactly (case-sensitive)."
        )

    # No group specified — use first available model
    if not all_models:
        raise ValueError("No models configured at all")
    first_name = next(iter(all_models))
    model_info = {**all_models[first_name], "nickname": first_name}
    logger.warning("No model_group specified, using first available model: '%s'", first_name)
    return await _call_single_model(model_info, system_prompt, user_message, history, json_mode)


def _select_model(model_group: Optional[str], config_dir: Optional[str] = None) -> dict:
    """Select a single model (fallback when no group is specified)."""
    models_config = get_models_config(config_dir)
    all_models = models_config.get("models", {})
    model_groups = models_config.get("model_Group", {})

    if not model_group or model_group not in model_groups:
        if all_models:
            first_name = next(iter(all_models))
            return {**all_models[first_name], "nickname": first_name}
        raise ValueError("No models configured")

    group = model_groups[model_group]
    model_names = group.get("models", [])
    if not model_names:
        raise ValueError(f"Model group '{model_group}' has no models")
    chosen = model_names[0]
    if chosen not in all_models:
        raise ValueError(f"Model '{chosen}' not found in models config")
    return {**all_models[chosen], "nickname": chosen}


async def _call_with_fallback(
    model_names: list[str],
    all_models: dict,
    system_prompt: str,
    user_message: str,
    history: Optional[list[dict]],
    json_mode: bool,
    group_name: str = "",
) -> tuple[str, str, dict]:
    """Try each model in order; log failures and continue to next."""
    errors: list[str] = []
    total = len(model_names)

    for idx, name in enumerate(model_names, start=1):
        model_info = all_models.get(name)
        if not model_info:
            logger.warning("[%s] Model '%s' not found in models config, skipping", group_name, name)
            errors.append(f"{name}: not configured")
            continue

        timeout = float(model_info.get("timeout", DEFAULT_TIMEOUT))
        logger.info(
            "[%s] Trying model %d/%d: '%s' (timeout=%.0fs)",
            group_name or "?", idx, total, name, timeout,
        )
        try:
            return await _call_single_model(
                {**model_info, "nickname": name},
                system_prompt, user_message, history, json_mode,
            )
        except httpx.ReadTimeout:
            msg = f"{name}: ReadTimeout (>{timeout:.0f}s)"
            logger.warning("[%s] %s — trying next model", group_name, msg)
            errors.append(msg)
        except httpx.ConnectTimeout:
            msg = f"{name}: ConnectTimeout"
            logger.warning("[%s] %s — trying next model", group_name, msg)
            errors.append(msg)
        except httpx.HTTPStatusError as e:
            msg = f"{name}: HTTP {e.response.status_code}"
            logger.warning("[%s] %s — trying next model", group_name, msg)
            errors.append(msg)
        except Exception as e:
            msg = f"{name}: {type(e).__name__}: {e}"
            logger.warning("[%s] %s — trying next model", group_name, msg)
            errors.append(msg)

    summary = "; ".join(errors)
    raise RuntimeError(
        f"All {total} model(s) in group '{group_name}' failed. Errors: [{summary}]"
    )


def _expand_dot_keys(flat: dict) -> dict:
    """Expand dot-notation keys to nested dicts.

    {"thinking.type": "disabled", "a": 1}
    → {"thinking": {"type": "disabled"}, "a": 1}

    Multiple dots work too:
    {"options.num_ctx": 4096} → {"options": {"num_ctx": 4096}}
    """
    result: dict = {}
    for key, value in flat.items():
        if "." not in key:
            result[key] = value
            continue
        parts = key.split(".")
        target = result
        for part in parts[:-1]:
            target = target.setdefault(part, {})
        target[parts[-1]] = value
    return result


async def _call_single_model(
    model_info: dict,
    system_prompt: str,
    user_message: str,
    history: Optional[list[dict]],
    json_mode: bool,
) -> tuple[str, str, dict]:
    url = model_info.get("url", "")
    api_key = model_info.get("API_key", "")
    model_name = model_info.get("model", "")
    nickname = model_info.get("nickname", model_name)
    choices = model_info.get("choices", {})
    timeout = float(model_info.get("timeout", DEFAULT_TIMEOUT))

    messages = [{"role": "system", "content": system_prompt}]
    if history:
        messages.extend(history)
    messages.append({"role": "user", "content": user_message})

    payload: dict = {"model": model_name, "messages": messages}

    extra_params: dict = {}
    if choices:
        extra_params = _expand_dot_keys(choices)
        rf = extra_params.get("response_format")
        if isinstance(rf, str):
            extra_params["response_format"] = {"type": rf}

    if json_mode:
        extra_params["response_format"] = {"type": "json_object"}

    payload.update(extra_params)

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }

    request_meta: dict = {
        "api_url": url,
        "model": model_name,
        "nickname": nickname,
        "timeout": f"{timeout:.0f}s",
        "message_count": len(messages),
    }
    for k, v in extra_params.items():
        request_meta[k] = json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)

    logger.info("POST %s (model=%s, timeout=%.0fs)", url, nickname, timeout)
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(url, json=payload, headers=headers)
        resp.raise_for_status()
        data = resp.json()

    content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
    usage = data.get("usage")
    if usage:
        request_meta["tokens_prompt"] = usage.get("prompt_tokens", "")
        request_meta["tokens_completion"] = usage.get("completion_tokens", "")
        request_meta["tokens_total"] = usage.get("total_tokens", "")

    logger.info("Model '%s' responded OK", nickname)
    return content, nickname, request_meta
