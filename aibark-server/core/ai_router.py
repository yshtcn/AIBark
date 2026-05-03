"""
Step 1: Route message to a group.

Priority:
1. Message specifies group → if it exists in system, use directly
2. group_mapping → map client group name to system group name (Bark also uses mapped name)
3. Keyword match → fast path, no AI call
4. AI routing → call AI to decide (returns JSON with handler_group + bark_group)
"""
import json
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
    Synchronous routing logic (specified group → mapping → keyword match).
    Returns: {
        "handler_group": str,
        "bark_group": str,
        "source": str,          # "specified" | "mapped" | "keyword" | "pending_ai"
        "model_used": str,
        "_debug": dict,         # prompt/response trace (empty for non-AI paths)
    }
    """
    groups = _get_groups(config_dir)
    router_config = _get_router_config(config_dir)

    if specified_group:
        if specified_group in groups:
            return {
                "handler_group": specified_group,
                "bark_group": specified_group,
                "source": "specified",
                "model_used": "",
                "_debug": {"note": f"直接使用指定分组: {specified_group}"},
            }

        # Check group_mapping: client may use different names than system groups
        mapping = router_config.get("group_mapping", {})
        mapped = mapping.get(specified_group)
        if mapped and mapped in groups:
            logger.info(
                "Group '%s' mapped to system group '%s' via group_mapping",
                specified_group, mapped,
            )
            return {
                "handler_group": mapped,
                "bark_group": mapped,   # use mapped name for both handler and Bark
                "source": "mapped",
                "model_used": "",
                "_debug": {"note": f"分组映射: {specified_group} → {mapped}"},
            }

        logger.info("Group '%s' not in system or mapping, will use AI routing", specified_group)
        return {
            "handler_group": None,
            "bark_group": specified_group,
            "source": "pending_ai",
            "model_used": "",
            "_debug": {},
        }

    kw_match = _match_by_keywords(message_title, message_body, groups)
    if kw_match:
        return {
            "handler_group": kw_match,
            "bark_group": kw_match,
            "source": "keyword",
            "model_used": "",
            "_debug": {"note": f"关键词匹配到分组: {kw_match}"},
        }

    return {
        "handler_group": None,
        "bark_group": None,
        "source": "pending_ai",
        "model_used": "",
        "_debug": {},
    }


async def route_message_ai(
    message_title: str,
    message_body: str,
    user_data: Optional[dict] = None,
    config_dir: Optional[str] = None,
    specified_group_hint: Optional[str] = None,
) -> dict:
    """
    AI routing call (json_mode). Returns structured JSON with routing decision.
    Also returns _debug with full prompt/response trace.
    """
    groups = _get_groups(config_dir)
    router_config = _get_router_config(config_dir)

    if not groups:
        return {
            "handler_group": "general",
            "bark_group": specified_group_hint or "general",
            "source": "ai_fallback",
            "model_used": "",
            "_debug": {"note": "无可用分组，回退到 general"},
        }

    group_descriptions = []
    for gname, gconfig in groups.items():
        desc = gconfig.get("description", "")
        group_descriptions.append(f'- "{gname}": {desc}')

    base_prompt = router_config.get("system_prompt", "")
    if not base_prompt:
        base_prompt = (
            "你是一个消息分类路由器。根据消息内容和可选分组的描述，选择最合适的分组。"
            "以 JSON 格式返回，必须包含字段：handler_group（系统处理分组名，必须是可选分组之一），"
            "bark_group（推送显示的分组名，若发送方指定了分组则保留其原名，否则与 handler_group 相同）。"
            "不要输出任何其他内容。"
        )

    system_prompt = base_prompt + "\n\n可用分组（名称：描述）：\n" + "\n".join(group_descriptions)

    user_message = ""
    if specified_group_hint:
        user_message += f"发送方指定的组名: {specified_group_hint}\n"
    if message_title:
        user_message += f"标题: {message_title}\n"
    user_message += f"内容: {message_body}" if message_body else "内容: (空)"

    router_model_group = router_config.get("model_group")
    if not router_model_group and user_data:
        router_model_group = user_data.get("default_Router")
    if not router_model_group:
        models_config = get_models_config(config_dir)
        router_model_group = models_config.get("default_Router")

    # ── Validate model group exists before making any AI call ──
    if router_model_group:
        models_config_check = get_models_config(config_dir)
        model_groups_check = models_config_check.get("model_Group", {})
        if router_model_group not in model_groups_check:
            available = list(model_groups_check.keys())
            logger.error(
                "Router model group '%s' not found in model_Group config (available: %s). "
                "Falling back to default group immediately — no AI routing.",
                router_model_group, available,
            )
            default = _default_group(groups)
            return {
                "handler_group": default,
                "bark_group": specified_group_hint or default,
                "source": "ai_fallback",
                "model_used": "",
                "_debug": {
                    "error": (
                        f"router_model_group '{router_model_group}' 在 model_Group 配置中不存在，"
                        f"可用组: {available}。已跳过路由 AI，直接使用默认分组 '{default}'。"
                    )
                },
            }

    bark_group_hint = specified_group_hint

    try:
        content, model_nickname, request_meta = await call_ai_model(
            system_prompt=system_prompt,
            user_message=user_message,
            model_group=router_model_group,
            config_dir=config_dir,
            json_mode=True,
        )

        debug_info = {
            "request": request_meta,
            "system_prompt": system_prompt,
            "user_message": user_message,
            "raw_response": content,
        }
        if request_meta.get("thinking_content"):
            debug_info["thinking_content"] = request_meta["thinking_content"]

        route_data = _parse_route_response(content)
        handler_group = route_data.get("handler_group", "").strip().strip("'\"")
        ai_bark_group = route_data.get("bark_group", "").strip().strip("'\"")

        if handler_group in groups:
            logger.info(
                "AI routed message to group: %s (hint: %s, model: %s)",
                handler_group, specified_group_hint, model_nickname,
            )
            return {
                "handler_group": handler_group,
                "bark_group": bark_group_hint or ai_bark_group or handler_group,
                "source": "ai",
                "model_used": model_nickname,
                "_debug": debug_info,
            }

        logger.warning(
            "AI returned unknown handler_group '%s' (raw: %s), using default",
            handler_group, content[:200],
        )
        default = _default_group(groups)
        return {
            "handler_group": default,
            "bark_group": bark_group_hint or default,
            "source": "ai_fallback",
            "model_used": model_nickname,
            "_debug": debug_info,
        }

    except Exception as e:
        logger.exception("AI routing failed: %s", e)
        default = _default_group(groups)
        return {
            "handler_group": default,
            "bark_group": bark_group_hint or default,
            "source": "ai_fallback",
            "model_used": "",
            "_debug": {"error": str(e)},
        }


def _parse_route_response(content: str) -> dict:
    """Parse AI JSON response for routing. Falls back gracefully."""
    text = content.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        lines = [l for l in lines if not l.strip().startswith("```")]
        text = "\n".join(lines).strip()
    try:
        result = json.loads(text)
        if isinstance(result, dict):
            return result
    except json.JSONDecodeError:
        pass
    logger.warning("AI router returned non-JSON, treating as group name: %s", text[:100])
    return {"handler_group": text, "bark_group": text}


def _match_by_keywords(title: str, body: str, groups: dict) -> Optional[str]:
    """
    Match message against group keywords.

    Matching order:
    - Groups are iterated in the order they appear in prompts.json (insertion order, Python 3.7+).
    - Within each group, keywords are checked front-to-back.
    - First match wins — put higher-priority groups and keywords earlier in the config.
    """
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
