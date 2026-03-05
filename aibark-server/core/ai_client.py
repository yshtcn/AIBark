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
) -> tuple[str, str]:
    """
    Call an AI model via OpenAI-compatible API.

    Tries every model in the group before giving up:
    - "fallback"  → ordered, first to last
    - "random"    → shuffled order (different each call)

    Returns:
        (content, model_nickname)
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

    # model_group is set but not found in model_Group config
    if model_group:
        logger.warning(
            "Model group '%s' not found in model_Group config (available: %s). "
            "Will try all configured models as fallback.",
            model_group, list(model_groups.keys()),
        )
        all_model_names = list(all_models.keys())
        if all_model_names:
            return await _call_with_fallback(
                all_model_names, all_models, system_prompt, user_message, history, json_mode,
                group_name=f"(fallback:{model_group})",
            )

    # No group specified and no models found — last resort: first available model
    if not all_models:
        raise ValueError("No models configured")
    first_name = next(iter(all_models))
    model_info = {**all_models[first_name], "nickname": first_name}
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
) -> tuple[str, str]:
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


async def _call_single_model(
    model_info: dict,
    system_prompt: str,
    user_message: str,
    history: Optional[list[dict]],
    json_mode: bool,
) -> tuple[str, str]:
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

    if json_mode or choices.get("response_format") == "json_object":
        payload["response_format"] = {"type": "json_object"}

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }

    logger.debug("Sending request to '%s' with timeout=%.0fs", nickname, timeout)
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(url, json=payload, headers=headers)
        resp.raise_for_status()
        data = resp.json()

    content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
    logger.info("Model '%s' responded OK", nickname)
    return content, nickname
