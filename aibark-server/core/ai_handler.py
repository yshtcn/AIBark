"""
AI message handler: single AI call to determine all Bark push parameters.

Input: raw message text
Output: structured dict with group, title, body, level, sound, etc.
"""
import json
import logging
from typing import Any, Optional

from core.ai_client import call_ai_model
from core.config_manager import get_prompts, get_models_config

logger = logging.getLogger(__name__)

BARK_PARAM_KEYS = ("group", "title", "body", "level", "sound", "call", "badge", "icon", "isArchive")


def _build_system_prompt(prompts_config: dict) -> str:
    """Build the full system prompt from prompts.json config."""
    base_prompt = prompts_config.get("system_prompt", "")
    groups = prompts_config.get("groups", {})

    if not base_prompt:
        base_prompt = (
            "你是一个推送通知助手。请根据原始消息内容，返回一个 JSON 对象，"
            "包含 group、title、body 字段。group 从可选分组中选择。"
        )

    if groups:
        group_lines = []
        for gname, gconfig in groups.items():
            desc = gconfig.get("description", "")
            instructions = gconfig.get("instructions", "")
            line = f'- "{gname}": {desc}'
            if instructions:
                line += f"（{instructions}）"
            group_lines.append(line)

        base_prompt += "\n\n可选分组：\n" + "\n".join(group_lines)

    return base_prompt


def _build_user_message(
    title: str, subtitle: str, body: str, group: Optional[str]
) -> str:
    """Build the user message from raw push content."""
    parts = []
    if title:
        parts.append(f"标题: {title}")
    if subtitle:
        parts.append(f"副标题: {subtitle}")
    if body:
        parts.append(f"内容: {body}")
    if group:
        parts.append(f"指定分组: {group}")

    if not parts:
        return "(空消息)"

    return "\n".join(parts)


def _parse_ai_response(response: str, prompts_config: dict) -> dict[str, Any]:
    """Parse AI response JSON, with fallback for malformed output."""
    text = response.strip()

    if text.startswith("```"):
        lines = text.split("\n")
        lines = [l for l in lines if not l.strip().startswith("```")]
        text = "\n".join(lines)

    try:
        result = json.loads(text)
        if isinstance(result, dict):
            groups = prompts_config.get("groups", {})
            if result.get("group") and result["group"] not in groups and groups:
                result["group"] = next(iter(groups))
            return result
    except json.JSONDecodeError:
        pass

    logger.warning("AI returned non-JSON response: %s", text[:200])
    return {}


async def process_message(
    title: str,
    subtitle: str,
    body: str,
    group: Optional[str],
    user_data: Optional[dict] = None,
    history: Optional[list[dict]] = None,
    config_dir: Optional[str] = None,
) -> dict[str, Any]:
    """
    Single AI call to process message and determine all Bark push parameters.

    Returns dict with: group, title, body, level, sound, call, badge, icon, isArchive, ai_processed
    """
    prompts_config = get_prompts(config_dir)
    models_config = get_models_config(config_dir)

    system_prompt = _build_system_prompt(prompts_config)
    user_message = _build_user_message(title, subtitle, body, group)

    handler_model_group = None
    if user_data:
        handler_model_group = user_data.get("default_MessageHandler")
    if not handler_model_group:
        handler_model_group = models_config.get("default_MessageHandler")

    ai_history = []
    if history:
        for h in history[-10:]:
            ai_history.append({
                "role": "user",
                "content": f"[历史消息] 标题: {h.get('title', '')} 内容: {h.get('body', '')}",
            })

    try:
        response = await call_ai_model(
            system_prompt=system_prompt,
            user_message=user_message,
            model_group=handler_model_group,
            config_dir=config_dir,
            history=ai_history,
            json_mode=True,
        )

        ai_result = _parse_ai_response(response, prompts_config)

        if not ai_result or "title" not in ai_result:
            logger.warning("AI response missing required fields, using raw content")
            return _fallback_result(title, subtitle, body, group, prompts_config)

        result: dict[str, Any] = {"ai_processed": True}
        for k in BARK_PARAM_KEYS:
            if k in ai_result and ai_result[k] is not None and ai_result[k] != "":
                result[k] = ai_result[k]

        result.setdefault("group", group or _default_group(prompts_config))
        result.setdefault("title", title)
        result.setdefault("body", body)
        if subtitle:
            result.setdefault("subtitle", subtitle)

        logger.info(
            "AI processed message → group=%s, level=%s, sound=%s",
            result.get("group"), result.get("level", "-"), result.get("sound", "-"),
        )
        return result

    except Exception as e:
        logger.exception("AI processing failed: %s", e)
        return _fallback_result(title, subtitle, body, group, prompts_config)


def match_by_keywords(
    title: str, body: str, config_dir: Optional[str] = None
) -> Optional[str]:
    """Fast-path: match a group by keyword without AI call."""
    prompts_config = get_prompts(config_dir)
    groups = prompts_config.get("groups", {})
    text = f"{title} {body}".lower()

    for gname, gconfig in groups.items():
        for kw in gconfig.get("keywords", []):
            if kw.lower() in text:
                logger.info("Keyword matched group '%s' by '%s'", gname, kw)
                return gname
    return None


def _fallback_result(
    title: str, subtitle: str, body: str,
    group: Optional[str], prompts_config: dict
) -> dict[str, Any]:
    return {
        "group": group or _default_group(prompts_config),
        "title": title,
        "subtitle": subtitle,
        "body": body,
        "ai_processed": False,
    }


def _default_group(prompts_config: dict) -> str:
    groups = prompts_config.get("groups", {})
    if "general" in groups:
        return "general"
    if groups:
        return next(iter(groups))
    return "general"
