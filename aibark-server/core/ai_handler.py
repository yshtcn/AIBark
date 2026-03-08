"""
Step 2: Process message using the group's dedicated AI model and prompt.

- handler_prompt: only describes the group's purpose and transformation rules
  (no hardcoded JSON format — system appends a dynamic Bark parameter schema)
- If handler_model_group == "direct" (case-insensitive): skip AI, push as-is
- Priority for final Bark params:
  1. original_params (sender-specified) — never overridden
  2. AI-generated params
  3. Group default_params — fill remaining gaps
"""
import json
import logging
from typing import Any, Optional

from core.ai_client import call_ai_model
from core.config_manager import get_prompts, get_models_config

logger = logging.getLogger(__name__)

# All Bark optional parameters with human-readable descriptions
BARK_PARAM_DOCS: dict[str, str] = {
    "subtitle":   "副标题",
    "level":      '推送优先级: "active"（默认）| "timeSensitive"（时效性强）| "passive"（静默）',
    "sound":      "推送铃声名称（如 glass、bell、alarm）",
    "badge":      "应用角标数字（整数）",
    "icon":       "自定义推送图标 URL",
    "image":      "消息附图 URL",
    "isArchive":  "是否归档到历史: 1=是",
    "volume":     "铃声音量: 0-10",
    "call":       "是否持续响铃直到打开: 1=是",
    "copy":       "长按自动复制的文本（留空则复制 body）",
    "autoCopy":   "是否自动复制到剪贴板: 1=是",
    "action":     "通知操作按钮 JSON（高级用法）",
    "ciphertext": "加密推送内容（高级用法）",
}


def _build_handler_system_prompt(
    handler_prompt: str,
    original_params: dict,
    default_params: dict,
) -> str:
    """
    Append a dynamic Bark parameter schema section to the group's handler_prompt.

    The schema classifies every Bark parameter into:
      - Required output: title, body
      - Optional output: all other Bark params (AI may choose to set them)
      - Sender-specified: values already fixed by the message source → AI output ignored
      - Group defaults: values pre-set in group config → AI may override or leave unchanged
    """
    # Collect sender-specified and group-default param keys (Bark optional params only)
    sender_specified: dict[str, Any] = {
        k: original_params[k]
        for k in BARK_PARAM_DOCS
        if k in original_params and original_params[k] is not None and str(original_params[k]) != ""
    }

    lines: list[str] = [
        handler_prompt.rstrip(),
        "",
        "---",
        "【输出规范 — 系统自动附加，严格遵守】",
        "以 JSON 格式返回，不要输出任何其他内容。",
        "",
        "必须包含的字段：",
        '  "title"  : 标题（字符串）',
        '  "body"   : 正文（字符串）',
        "",
        "可选字段（根据消息内容判断是否需要设置）：",
    ]

    for k, desc in BARK_PARAM_DOCS.items():
        if k == "subtitle":
            continue  # handled below after required
        if k in sender_specified:
            continue  # skip — will show in "sender-specified" section
        if k in default_params and default_params[k] is not None and str(default_params[k]) != "":
            lines.append(f'  "{k}" : {desc}  [分组默认值: {default_params[k]}，如无特殊原因可不更改]')
        else:
            lines.append(f'  "{k}" : {desc}')

    # subtitle is optional too
    if "subtitle" not in sender_specified:
        lines.append('  "subtitle" : 副标题（可不设置）')

    if sender_specified:
        lines.append("")
        lines.append("以下字段已由消息源指定，即使你输出也会被忽略，无需处理：")
        for k, v in sender_specified.items():
            lines.append(f'  "{k}" : {v}  ({BARK_PARAM_DOCS.get(k, "")})')

    lines.append("")
    lines.append("变量替换（节省 token）：")
    lines.append("若需在输出中引用原始消息内容，可使用以下变量，系统将自动替换为完整原文：")
    lines.append("  {{original_title}} — 原始标题")
    lines.append("  {{original_body}} — 原始正文")
    lines.append("  {{original_subtitle}} — 原始副标题")
    lines.append('示例："body": "摘要内容\\n\\n原文：{{original_body}}"')
    lines.append("注意：仅在确实需要保留完整原文时使用变量，一般情况请直接改写和精简。")

    return "\n".join(lines)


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
    force_direct: bool = False,
) -> dict[str, Any]:
    """
    Process message content using the group's AI model and prompt.

    If handler_model_group is 'direct' (case-insensitive) or force_direct=True,
    skip AI and push as-is (still applies group default_params).

    Returns dict with final Bark push params plus 'ai_processed', 'model_used', '_debug'.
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

    is_direct = force_direct or (handler_model_group and handler_model_group.strip().lower() == "direct")

    # ── Direct passthrough: skip AI ──
    if is_direct:
        source_label = "MCP 直发" if force_direct else f"分组 '{handler_group}' 设置为 direct"
        logger.info("%s, skipping Handler AI", source_label)
        result = _build_result(raw_title, raw_subtitle, raw_body, {}, original_params, default_params, False, "direct")
        result["_debug"] = {"note": f"{source_label}，跳过 Handler AI，原文直发"}
        return result

    # ── Validate model group exists before making any AI call ──
    if handler_model_group:
        models_config = get_models_config(config_dir)
        model_groups = models_config.get("model_Group", {})
        if handler_model_group not in model_groups:
            available = list(model_groups.keys())
            logger.error(
                "Handler model group '%s' not found in model_Group config (available: %s). "
                "Falling back to direct push for group '%s'.",
                handler_model_group, available, handler_group,
            )
            result = _build_result(raw_title, raw_subtitle, raw_body, {}, original_params, default_params, False, "")
            result["_debug"] = {
                "error": (
                    f"handler_model_group '{handler_model_group}' 在 model_Group 配置中不存在，"
                    f"可用组: {available}。已跳过 AI，原文直发。"
                )
            }
            return result

    if not handler_prompt:
        logger.warning("No handler_prompt for group '%s', returning raw content", handler_group)
        result = _build_result(raw_title, raw_subtitle, raw_body, {}, original_params, default_params, False, "")
        result["_debug"] = {"note": f"分组 '{handler_group}' 无 handler_prompt，原文输出"}
        return result

    # Build augmented system prompt with dynamic Bark schema
    system_prompt = _build_handler_system_prompt(handler_prompt, original_params, default_params)
    user_message = _build_user_message(raw_title, raw_subtitle, raw_body)

    ai_history = []
    if history:
        # Build proper user→assistant pairs so the AI understands the transformation pattern.
        # user: original message, assistant: processed output (what AI should produce).
        for h in history[-10:]:
            orig_title = h.get("original_title") or h.get("title", "")
            orig_body = h.get("original_body") or h.get("body", "")
            proc_title = h.get("title", "")
            proc_body = h.get("body", "")

            user_content_parts = []
            if orig_title:
                user_content_parts.append(f"标题: {orig_title}")
            if orig_body:
                user_content_parts.append(f"内容: {orig_body}")
            user_content = "\n".join(user_content_parts) if user_content_parts else "(空消息)"

            ai_content = json.dumps(
                {"title": proc_title, "body": proc_body},
                ensure_ascii=False,
            )

            ai_history.append({"role": "user", "content": user_content})
            ai_history.append({"role": "assistant", "content": ai_content})

    try:
        content, model_nickname, request_meta = await call_ai_model(
            system_prompt=system_prompt,
            user_message=user_message,
            model_group=handler_model_group,
            config_dir=config_dir,
            history=ai_history,
            json_mode=True,
        )

        debug_info = {
            "request": request_meta,
            "system_prompt": system_prompt,
            "user_message": user_message,
            "raw_response": content,
        }

        ai_result = _parse_ai_response(content)

        if not ai_result:
            logger.warning("AI returned invalid response for group '%s'", handler_group)
            result = _build_result(raw_title, raw_subtitle, raw_body, {}, original_params, default_params, False, model_nickname)
            result["_debug"] = debug_info
            return result

        _replace_variables(ai_result, raw_title, raw_subtitle, raw_body)

        logger.info(
            "AI processed message for group '%s': title=%s (model: %s)",
            handler_group, ai_result.get("title", "")[:30], model_nickname,
        )

        result = _build_result(raw_title, raw_subtitle, raw_body, ai_result, original_params, default_params, True, model_nickname)
        result["_debug"] = debug_info
        return result

    except Exception as e:
        logger.exception("AI handler failed for group '%s': %s", handler_group, e)
        result = _build_result(raw_title, raw_subtitle, raw_body, {}, original_params, default_params, False, "")
        result["_debug"] = {"error": str(e)}
        return result


def _build_user_message(
    title: str,
    subtitle: str,
    body: str,
) -> str:
    """Build the user message for Handler AI (original content only, isolated from Router)."""
    parts = []
    if title:
        parts.append(f"标题: {title}")
    if subtitle:
        parts.append(f"副标题: {subtitle}")
    if body:
        parts.append(f"内容: {body}")
    return "\n".join(parts) if parts else "(空消息)"


def _replace_variables(result: dict, raw_title: str, raw_subtitle: str, raw_body: str):
    """Replace {{original_*}} placeholders in AI output with actual original content."""
    replacements = {
        "{{original_title}}": raw_title,
        "{{original_body}}": raw_body,
        "{{original_subtitle}}": raw_subtitle,
    }
    for key in ("title", "body", "subtitle"):
        if key in result and isinstance(result[key], str):
            for var, val in replacements.items():
                if var in result[key]:
                    result[key] = result[key].replace(var, val)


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


# Bark optional parameters that AI may set (title/body/subtitle handled separately)
BARK_OPTIONAL_KEYS = frozenset(BARK_PARAM_DOCS.keys()) - {"subtitle"}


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
