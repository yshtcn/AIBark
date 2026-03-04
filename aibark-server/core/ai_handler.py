import json
import logging
from typing import Any, Optional

from core.ai_client import call_ai_model
from core.ai_router import route_to_group, match_by_keywords
from core.config_manager import get_prompts, get_models_config

logger = logging.getLogger(__name__)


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
    AI-process a message: route to group, generate title/body, determine Bark params.

    Returns a dict with:
        group, title, subtitle, body, level, sound, badge, icon, ...
    """
    prompts = get_prompts(config_dir)

    if not group:
        group = match_by_keywords(body, title, config_dir)
    if not group:
        group = await route_to_group(body, title, user_data, config_dir)

    group_config = prompts.get(group, {})
    if not group_config:
        logger.warning("No prompt config for group '%s', using raw content", group)
        return {
            "group": group,
            "title": title,
            "subtitle": subtitle,
            "body": body,
            "ai_processed": False,
        }

    handler_model_group = group_config.get("default_MessageHandler_Model")
    if not handler_model_group and user_data:
        handler_model_group = user_data.get("default_MessageHandler")
    if not handler_model_group:
        models_config = get_models_config(config_dir)
        handler_model_group = models_config.get("default_MessageHandler")

    original_content = f"标题: {title}\n" if title else ""
    if subtitle:
        original_content += f"副标题: {subtitle}\n"
    original_content += f"内容: {body}"

    ai_history = []
    if history:
        for h in history[-10:]:
            ai_history.append({
                "role": "user",
                "content": f"[历史消息] 标题: {h.get('title', '')} 内容: {h.get('body', '')}",
            })

    result: dict[str, Any] = {"group": group, "ai_processed": True}

    title_prompt = group_config.get("title_system_prompt", "")
    if title_prompt:
        try:
            result["title"] = await call_ai_model(
                system_prompt=title_prompt,
                user_message=original_content,
                model_group=handler_model_group,
                config_dir=config_dir,
                history=ai_history,
            )
        except Exception as e:
            logger.warning("AI title generation failed: %s", e)
            result["title"] = title

    text_prompt = group_config.get("text_system_prompt", "")
    if text_prompt:
        try:
            result["body"] = await call_ai_model(
                system_prompt=text_prompt,
                user_message=original_content,
                model_group=handler_model_group,
                config_dir=config_dir,
                history=ai_history,
            )
        except Exception as e:
            logger.warning("AI body generation failed: %s", e)
            result["body"] = body

    result.setdefault("title", title)
    result.setdefault("subtitle", subtitle)
    result.setdefault("body", body)

    params_prompt = group_config.get("params_system_prompt")
    if params_prompt:
        try:
            params_result = await call_ai_model(
                system_prompt=params_prompt,
                user_message=original_content,
                model_group=handler_model_group,
                config_dir=config_dir,
                json_mode=True,
            )
            extra_params = json.loads(params_result)
            for k in ("level", "sound", "badge", "call", "icon", "image"):
                if k in extra_params:
                    result[k] = extra_params[k]
        except Exception as e:
            logger.warning("AI params generation failed: %s", e)

    return result
