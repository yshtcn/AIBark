"""
OpenAI-compatible AI client with per-model timeout and full-group fallback.

Model group strategies:
  - "fallback": try models in config order; on failure try next.
                Supports nesting: entries can reference "random" groups.
  - "random":   shuffle models, then try each until one succeeds.
                Cannot nest other groups (only concrete model aliases).
In both strategies EVERY model in the group is attempted before raising an error.
"""
import json
import re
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
    - "fallback"  → ordered, first to last (entries may reference random groups)
    - "random"    → shuffled order (different each call, no nesting)

    Returns:
        (content, model_nickname, request_meta)
        request_meta includes api_url, model, timeout, response_format etc.
        If fallback occurred, request_meta["fallback_errors"] lists prior failures.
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

        allow_nesting = strategy == "fallback"
        return await _call_with_fallback(
            model_names, all_models,
            model_groups if allow_nesting else {},
            system_prompt, user_message, history, json_mode,
            group_name=model_group,
        )

    if model_group:
        available = list(model_groups.keys())
        raise ValueError(
            f"Model group '{model_group}' not found in model_Group config. "
            f"Available groups: {available}. "
            f"Check models.json and make sure the group name matches exactly (case-sensitive)."
        )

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


def _try_call_error_msg(exc: Exception) -> str:
    """Format a concise error message from a model call exception."""
    if isinstance(exc, httpx.ReadTimeout):
        return "ReadTimeout"
    if isinstance(exc, httpx.ConnectTimeout):
        return "ConnectTimeout"
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    return f"{type(exc).__name__}: {exc}"


async def _call_with_fallback(
    model_names: list[str],
    all_models: dict,
    model_groups: dict,
    system_prompt: str,
    user_message: str,
    history: Optional[list[dict]],
    json_mode: bool,
    group_name: str = "",
) -> tuple[str, str, dict]:
    """Try each model/group entry in order; log failures and continue to next.

    When model_groups is non-empty (fallback strategy), entries that match a
    group name are expanded: random-group models are shuffled and each is
    tried before moving to the next fallback entry.
    """
    fallback_errors: list[dict] = []
    total = len(model_names)

    for idx, name in enumerate(model_names, start=1):

        # ── Nested group reference ──
        if model_groups and name in model_groups:
            nested = model_groups[name]
            nested_type = nested.get("type", "random")

            if nested_type != "random":
                msg = f"嵌套组类型 '{nested_type}' 不支持（仅允许 random）"
                logger.warning("[%s] Nested group '%s': %s — skipping", group_name, name, msg)
                fallback_errors.append({"model": name, "is_group": True, "error": msg})
                continue

            sub_models = list(nested.get("models", []))
            if not sub_models:
                logger.warning("[%s] Nested group '%s' has no models — skipping", group_name, name)
                fallback_errors.append({"model": name, "is_group": True, "error": "组内无模型"})
                continue

            random.shuffle(sub_models)
            sub_total = len(sub_models)
            logger.info(
                "[%s] Trying entry %d/%d: nested random group '%s' (%d models)",
                group_name, idx, total, name, sub_total,
            )

            for si, sname in enumerate(sub_models, start=1):
                smodel = all_models.get(sname)
                if not smodel:
                    logger.warning("[%s/%s] Model '%s' not configured, skipping", group_name, name, sname)
                    fallback_errors.append({"model": sname, "group": name, "error": "模型未配置"})
                    continue

                timeout = float(smodel.get("timeout", DEFAULT_TIMEOUT))
                logger.info(
                    "[%s/%s] Trying model %d/%d: '%s' (timeout=%.0fs)",
                    group_name, name, si, sub_total, sname, timeout,
                )
                try:
                    content, nickname, meta = await _call_single_model(
                        {**smodel, "nickname": sname},
                        system_prompt, user_message, history, json_mode,
                    )
                    if fallback_errors:
                        meta["fallback_errors"] = fallback_errors
                    return content, nickname, meta
                except Exception as e:
                    msg = _try_call_error_msg(e)
                    logger.warning("[%s/%s] %s: %s — trying next", group_name, name, sname, msg)
                    fallback_errors.append({"model": sname, "group": name, "error": msg})

            logger.warning(
                "[%s] All %d models in nested group '%s' failed — trying next entry",
                group_name, sub_total, name,
            )
            continue

        # ── Regular model ──
        model_info = all_models.get(name)
        if not model_info:
            logger.warning("[%s] Model '%s' not found in models config, skipping", group_name, name)
            fallback_errors.append({"model": name, "error": "模型未配置"})
            continue

        timeout = float(model_info.get("timeout", DEFAULT_TIMEOUT))
        logger.info(
            "[%s] Trying model %d/%d: '%s' (timeout=%.0fs)",
            group_name or "?", idx, total, name, timeout,
        )
        try:
            content, nickname, meta = await _call_single_model(
                {**model_info, "nickname": name},
                system_prompt, user_message, history, json_mode,
            )
            if fallback_errors:
                meta["fallback_errors"] = fallback_errors
            return content, nickname, meta
        except Exception as e:
            msg = _try_call_error_msg(e)
            logger.warning("[%s] %s: %s — trying next", group_name, name, msg)
            fallback_errors.append({"model": name, "error": msg})

    summary = "; ".join(
        f"{e.get('group', '')}/{e['model']}: {e['error']}" if e.get("group")
        else f"{e['model']}: {e['error']}"
        for e in fallback_errors
    )
    raise RuntimeError(
        f"All {total} entries in group '{group_name}' failed. Errors: [{summary}]"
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


_THINK_TAG_RE = re.compile(r"<think>(.*?)</think>", re.DOTALL)


def _strip_thinking(content: str) -> tuple[str, str]:
    """Extract and remove <think>...</think> blocks from content.

    Returns (cleaned_content, thinking_text). If no tags found,
    thinking_text is empty and content is returned unchanged.
    """
    thoughts: list[str] = []
    def _collect(m: re.Match) -> str:
        thoughts.append(m.group(1).strip())
        return ""
    cleaned = _THINK_TAG_RE.sub(_collect, content).strip()
    return cleaned, "\n\n".join(thoughts)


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

    message_obj = data.get("choices", [{}])[0].get("message", {})
    content = message_obj.get("content", "")

    # ── Collect thinking / reasoning output ──
    thinking_parts: list[str] = []

    # 1) Dedicated reasoning_content field (DeepSeek, etc.)
    reasoning = message_obj.get("reasoning_content", "")
    if reasoning:
        thinking_parts.append(reasoning.strip())

    # 2) <think> tags embedded in content (QwQ, open-source models)
    content, inline_thinking = _strip_thinking(content)
    if inline_thinking:
        thinking_parts.append(inline_thinking)

    if thinking_parts:
        request_meta["thinking_content"] = "\n\n".join(thinking_parts)

    usage = data.get("usage")
    if usage:
        request_meta["tokens_prompt"] = usage.get("prompt_tokens", "")
        request_meta["tokens_completion"] = usage.get("completion_tokens", "")
        request_meta["tokens_total"] = usage.get("total_tokens", "")

    logger.info("Model '%s' responded OK", nickname)
    return content, nickname, request_meta
