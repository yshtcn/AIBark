import json
import random
import logging
from typing import Optional

import httpx

from core.config_manager import get_models_config

logger = logging.getLogger(__name__)


def _select_model(model_group: Optional[str], config_dir: Optional[str] = None) -> dict:
    """Select a model from a model group based on its routing strategy."""
    models_config = get_models_config(config_dir)
    all_models = models_config.get("models", {})
    model_groups = models_config.get("model_Group", {})

    if not model_group or model_group not in model_groups:
        if all_models:
            first_name = next(iter(all_models))
            return {**all_models[first_name], "nickname": first_name}
        raise ValueError("No models configured")

    group = model_groups[model_group]
    strategy = group.get("type", "random")
    model_names = group.get("models", [])

    if not model_names:
        raise ValueError(f"Model group '{model_group}' has no models")

    if strategy == "random":
        chosen = random.choice(model_names)
    else:
        chosen = model_names[0]

    if chosen not in all_models:
        raise ValueError(f"Model '{chosen}' not found in models config")

    return {**all_models[chosen], "nickname": chosen}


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
    Supports fallback strategy: if first model fails, try next in group.

    Returns:
        (content, model_nickname): the response text and the nickname of the model used.
    """
    models_config = get_models_config(config_dir)
    model_groups = models_config.get("model_Group", {})
    all_models = models_config.get("models", {})

    if model_group and model_group in model_groups:
        group = model_groups[model_group]
        strategy = group.get("type", "random")
        model_names = group.get("models", [])

        if strategy == "fallback":
            return await _call_with_fallback(
                model_names, all_models, system_prompt, user_message, history, json_mode
            )
        else:
            shuffled = list(model_names)
            random.shuffle(shuffled)
            return await _call_with_fallback(
                shuffled, all_models, system_prompt, user_message, history, json_mode
            )

    model_info = _select_model(model_group, config_dir)
    return await _call_single_model(model_info, system_prompt, user_message, history, json_mode)


async def _call_with_fallback(
    model_names: list[str],
    all_models: dict,
    system_prompt: str,
    user_message: str,
    history: Optional[list[dict]],
    json_mode: bool,
) -> tuple[str, str]:
    last_error = None
    for name in model_names:
        model_info = all_models.get(name)
        if not model_info:
            continue
        try:
            return await _call_single_model(
                {**model_info, "nickname": name},
                system_prompt, user_message, history, json_mode,
            )
        except Exception as e:
            logger.warning("Model '%s' failed: %s, trying next", name, e)
            last_error = e

    raise RuntimeError(f"All models failed. Last error: {last_error}")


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

    logger.info("Calling model '%s' (%s)", nickname, model_name)

    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.post(url, json=payload, headers=headers)
        resp.raise_for_status()
        data = resp.json()

    content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
    return content, nickname
