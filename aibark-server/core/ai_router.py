"""
Step 1: Route message to a group.

Priority:
1. Message specifies group → use it (if exists in system, use directly;
   if not, check group_mapping; either way Bark push keeps original group)
2. Keyword match → fast path, no AI call
3. AI routing → call AI to decide
"""
import logging
from typing import Optional

from core.ai_client import call_ai_model
from core.config_manager import get_prompts, get_models_config

logger = logging.getLogger(__name__)


def _get_groups(config_dir: Optional[str] = None) -> dict:
    prompts = get_prompts(config_dir)
    return prompts.get("groups", {})


def _get_router_config(config_dir: Optional[str] = None) -> dict:
    prompts = get_prompts(config_dir)
    return prompts.get("router", {})


def route_message(
    message_title: str,
    message_body: str,
    specified_group: Optional[str],
    config_dir: Optional[str] = None,
) -> dict:
    """
    Synchronous routing logic (keyword match + specified group).
    Returns: {
        "handler_group": str,   # group to use for AI handler (always a valid system group)
        "bark_group": str,      # group to set in Bark push params
        "source": str,          # "specified" | "keyword" | "pending_ai"
    }
    """
    groups = _get_groups(config_dir)
    router_config = _get_router_config(config_dir)
    mapping = router_config.get("group_mapping", {})

    if specified_group:
        if specified_group in groups:
            return {
                "handler_group": specified_group,
                "bark_group": specified_group,
                "source": "specified",
            }

        mapped = mapping.get(specified_group)
        if mapped and mapped in groups:
            logger.info("Group '%s' mapped to '%s'", specified_group, mapped)
            return {
                "handler_group": mapped,
                "bark_group": specified_group,
                "source": "specified",
            }

        default = _default_group(groups)
        logger.info("Group '%s' not in system, mapped to default '%s'", specified_group, default)
        return {
            "handler_group": default,
            "bark_group": specified_group,
            "source": "specified",
        }

    kw_match = _match_by_keywords(message_title, message_body, groups)
    if kw_match:
        return {
            "handler_group": kw_match,
            "bark_group": kw_match,
            "source": "keyword",
        }

    return {
        "handler_group": None,
        "bark_group": None,
        "source": "pending_ai",
    }


async def route_message_ai(
    message_title: str,
    message_body: str,
    user_data: Optional[dict] = None,
    config_dir: Optional[str] = None,
) -> dict:
    """
    AI routing call. Only used when route_message returns source='pending_ai'.
    Returns: {"handler_group": str, "bark_group": str, "source": "ai"}
    """
    groups = _get_groups(config_dir)
    router_config = _get_router_config(config_dir)

    if not groups:
        return {"handler_group": "general", "bark_group": "general", "source": "ai_fallback"}

    group_descriptions = []
    for gname, gconfig in groups.items():
        desc = gconfig.get("description", "")
        group_descriptions.append(f'- "{gname}": {desc}')

    base_prompt = router_config.get("system_prompt", "")
    if not base_prompt:
        base_prompt = "你是一个消息分类路由器。根据消息内容，从可选分组中选择最合适的一个。只返回分组名称。"

    system_prompt = base_prompt + "\n\n可选分组：\n" + "\n".join(group_descriptions)

    user_message = ""
    if message_title:
        user_message += f"标题: {message_title}\n"
    user_message += f"内容: {message_body}" if message_body else "(空消息)"

    router_model_group = router_config.get("model_group")
    if not router_model_group and user_data:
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
        group_name = result.strip().strip("'\"").strip()

        if group_name in groups:
            logger.info("AI routed message to group: %s", group_name)
            return {"handler_group": group_name, "bark_group": group_name, "source": "ai"}

        logger.warning("AI returned unknown group '%s', using default", group_name)
    except Exception as e:
        logger.exception("AI routing failed: %s", e)

    default = _default_group(groups)
    return {"handler_group": default, "bark_group": default, "source": "ai_fallback"}


def _match_by_keywords(title: str, body: str, groups: dict) -> Optional[str]:
    text = f"{title} {body}".lower()
    for gname, gconfig in groups.items():
        for kw in gconfig.get("keywords", []):
            if kw.lower() in text:
                logger.info("Keyword matched group '%s' by '%s'", gname, kw)
                return gname
    return None


def _default_group(groups: dict) -> str:
    if "general" in groups:
        return "general"
    if groups:
        return next(iter(groups))
    return "general"
