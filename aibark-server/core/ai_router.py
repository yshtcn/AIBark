import json
import logging
from typing import Optional

from core.ai_client import call_ai_model
from core.config_manager import get_prompts, get_models_config

logger = logging.getLogger(__name__)


async def route_to_group(
    message_body: str,
    message_title: str = "",
    user_data: Optional[dict] = None,
    config_dir: Optional[str] = None,
) -> str:
    """
    Use AI to determine the appropriate group for the message.
    Returns the group name.
    """
    prompts = get_prompts(config_dir)
    if not prompts:
        logger.warning("No prompts configured, using default group 'general'")
        return "general"

    group_descriptions = []
    for group_name, group_config in prompts.items():
        router_prompt = group_config.get("router_prompt", "")
        keywords = group_config.get("keywords", [])
        group_descriptions.append(
            f"- Group '{group_name}': {router_prompt} (keywords: {', '.join(keywords)})"
        )

    system_prompt = (
        "你是一个消息分组路由器。根据消息内容，从以下分组中选择最合适的一个。\n"
        "只返回分组名称（纯文本），不要返回其他内容。\n\n"
        "可选分组：\n" + "\n".join(group_descriptions)
    )

    user_message = f"标题: {message_title}\n内容: {message_body}" if message_title else f"内容: {message_body}"

    router_model_group = None
    if user_data:
        router_model_group = user_data.get("default_Router")
    if not router_model_group:
        models_config = get_models_config(config_dir)
        router_model_group = models_config.get("default_Router")

    try:
        result = await call_ai_model(
            system_prompt=system_prompt,
            user_message=user_message,
            model_group=router_model_group,
            config_dir=config_dir,
        )
        group_name = result.strip().strip("'\"")

        if group_name in prompts:
            logger.info("AI routed message to group: %s", group_name)
            return group_name
        else:
            logger.warning(
                "AI returned unknown group '%s', falling back to first group", group_name
            )
            return next(iter(prompts))
    except Exception as e:
        logger.exception("AI routing failed: %s", e)
        return next(iter(prompts)) if prompts else "general"


def match_by_keywords(
    message_body: str,
    message_title: str = "",
    config_dir: Optional[str] = None,
) -> Optional[str]:
    """Try to match a group by keyword matching (fast path, no AI call)."""
    prompts = get_prompts(config_dir)
    text = f"{message_title} {message_body}".lower()

    for group_name, group_config in prompts.items():
        keywords = group_config.get("keywords", [])
        for kw in keywords:
            if kw.lower() in text:
                logger.info("Keyword matched group '%s' by keyword '%s'", group_name, kw)
                return group_name

    return None
