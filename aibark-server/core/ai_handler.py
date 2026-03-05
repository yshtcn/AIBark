"""
Step 2: Process message using the group's dedicated AI model and prompt.

- Uses the group's handler_model_group and handler_prompt
- Receives route_context from Step 1 (Router AI JSON) for richer context
- AI returns JSON with title and body (and optionally other Bark params)
- Original message params (level, sound, etc.) are NOT overridden by AI
- Group default_params fill in anything not set by message or AI
"""
import json
import logging
from typing import Any, Optional

from core.ai_client import call_ai_model
from core.config_manager import get_prompts, get_models_config

logger = logging.getLogger(__name__)


async def handle_message(
    handler_group: str,
    raw_title: str,
    raw_subtitle: str,
    raw_body: str,
    original_params: dict[str, Any],
    user_data: Optional[dict] = None,
    history: Optional[list[dict]] = None,
    route_context: Optional[dict] = None,
    config_dir: Optional[str] = None,
) -> dict[str, Any]:
    """
    Process message content using the group's AI model and prompt.

    Args:
        handler_group: The group to use for AI processing
        raw_title, raw_subtitle, raw_body: Original message content
        original_params: Params from the sender (level, sound, etc.) — these take priority
        user_data: User config data
        history: Recent message history for context
        route_context: JSON output from the Router AI (Step 1), passed as context to Handler AI

    Returns:
        Dict with final Bark push params plus "ai_processed" and "model_used".
        Priority order:
        1. original_params (sender-specified) — never overridden
        2. AI-generated params (title, body, and optionally others)
        3. Group default_params — fill remaining gaps
    """
    prompts_config = get_prompts(config_dir)
    groups = prompts_config.get("groups", {})
    group_config = groups.get(handler_group, {})

    handler_prompt = group_config.get("handler_prompt", "")
    handler_model_group = group_config.get("handler_model_group")
    default_params = group_config.get("default_params", {})

    if not handler_model_group and user_data:
        handler_model_group = user_data.get("default_MessageHandler")
    if not handler_model_group:
        models_config = get_models_config(config_dir)
        handler_model_group = models_config.get("default_MessageHandler")

    if not handler_prompt:
        logger.warning("No handler_prompt for group '%s', returning raw content", handler_group)
        return _build_result(raw_title, raw_subtitle, raw_body, {}, original_params, default_params, False, "")

    user_message = _build_user_message(raw_title, raw_subtitle, raw_body, route_context)

    ai_history = []
    if history:
        for h in history[-10:]:
            ai_history.append({
                "role": "user",
                "content": f"[历史消息] 标题: {h.get('title', '')} 内容: {h.get('body', '')}",
            })

    try:
        content, model_nickname = await call_ai_model(
            system_prompt=handler_prompt,
            user_message=user_message,
            model_group=handler_model_group,
            config_dir=config_dir,
            history=ai_history,
            json_mode=True,
        )

        ai_result = _parse_ai_response(content)

        if not ai_result:
            logger.warning("AI returned invalid response for group '%s'", handler_group)
            return _build_result(raw_title, raw_subtitle, raw_body, {}, original_params, default_params, False, model_nickname)

        logger.info(
            "AI processed message for group '%s': title=%s (model: %s)",
            handler_group, ai_result.get("title", "")[:30], model_nickname,
        )

        return _build_result(raw_title, raw_subtitle, raw_body, ai_result, original_params, default_params, True, model_nickname)

    except Exception as e:
        logger.exception("AI handler failed for group '%s': %s", handler_group, e)
        return _build_result(raw_title, raw_subtitle, raw_body, {}, original_params, default_params, False, "")


def _build_user_message(
    title: str,
    subtitle: str,
    body: str,
    route_context: Optional[dict] = None,
) -> str:
    parts = []
    if route_context:
        # Pass routing decision as context so the handler AI understands intent
        ctx_parts = []
        if route_context.get("handler_group"):
            ctx_parts.append(f"分组: {route_context['handler_group']}")
        if route_context.get("bark_group") and route_context.get("bark_group") != route_context.get("handler_group"):
            ctx_parts.append(f"原始分组名: {route_context['bark_group']}")
        if route_context.get("source"):
            ctx_parts.append(f"路由来源: {route_context['source']}")
        if ctx_parts:
            parts.append("[路由信息] " + " | ".join(ctx_parts))
    if title:
        parts.append(f"标题: {title}")
    if subtitle:
        parts.append(f"副标题: {subtitle}")
    if body:
        parts.append(f"内容: {body}")
    return "\n".join(parts) if parts else "(空消息)"


def _parse_ai_response(response: str) -> dict:
    text = response.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        lines = [l for l in lines if not l.strip().startswith("```")]
        text = "\n".join(lines)
    try:
        result = json.loads(text)
        if isinstance(result, dict):
            return result
    except json.JSONDecodeError:
        pass
    logger.warning("AI returned non-JSON: %s", text[:200])
    return {}


BARK_OPTIONAL_KEYS = {"level", "sound", "call", "badge", "icon", "image", "isArchive", "volume"}


def _build_result(
    raw_title: str,
    raw_subtitle: str,
    raw_body: str,
    ai_result: dict,
    original_params: dict,
    default_params: dict,
    ai_processed: bool,
    model_used: str,
) -> dict[str, Any]:
    """
    Merge results with priority: original_params > ai_result > default_params > raw content.
    """
    result: dict[str, Any] = {
        "ai_processed": ai_processed,
        "model_used": model_used,
    }

    result["title"] = ai_result.get("title", raw_title) or raw_title
    result["body"] = ai_result.get("body", raw_body) or raw_body
    if raw_subtitle or ai_result.get("subtitle"):
        result["subtitle"] = ai_result.get("subtitle", raw_subtitle) or raw_subtitle

    for key in BARK_OPTIONAL_KEYS:
        if key in original_params and original_params[key] is not None and str(original_params[key]) != "":
            result[key] = original_params[key]
        elif key in ai_result and ai_result[key] is not None and str(ai_result[key]) != "":
            result[key] = ai_result[key]
        elif key in default_params and default_params[key] is not None and str(default_params[key]) != "":
            result[key] = default_params[key]

    return result
