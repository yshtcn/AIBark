import json
import logging
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from models.db import MessageDB

logger = logging.getLogger(__name__)
router = APIRouter()

_db: Optional[MessageDB] = None


def init_db(db: MessageDB):
    global _db
    _db = db


_SOURCE_LABELS = {
    "specified": "直接指定",
    "mapped": "分组映射",
    "keyword": "关键词匹配",
    "ai": "AI 路由",
    "ai_fallback": "AI 路由（降级）",
    "skip_ai": "跳过 AI",
    "pending_ai": "等待 AI",
}


def _esc(s: str) -> str:
    import html as _html
    return _html.escape(str(s))


def _debug_section(dbg: dict) -> str:
    """Render collapsible prompt/response debug block."""
    if not dbg:
        return ""
    note = dbg.get("note", "")
    if note and len(dbg) == 1:
        return f'<div class="rl-box"><div class="rl-box-label">说明</div><div class="rl-field"><span style="white-space:pre-wrap">{_esc(note)}</span></div></div>'

    parts = []
    req = dbg.get("request")
    if req and isinstance(req, dict):
        rows = "".join(
            f'<div class="rl-field"><span>{_esc(k)}</span><span>{_esc(str(v))}</span></div>'
            for k, v in req.items() if v is not None and str(v) != ""
        )
        if rows:
            parts.append(f'<div class="rl-box"><div class="rl-box-label">AI API 请求参数</div>{rows}</div>')
    if dbg.get("system_prompt"):
        sp = _esc(dbg["system_prompt"])
        parts.append(f'<details class="rl-sub"><summary>系统提示词</summary><pre class="rl-pre">{sp}</pre></details>')
    if dbg.get("user_message"):
        um = _esc(dbg["user_message"])
        parts.append(f'<details class="rl-sub"><summary>发给 AI 的消息</summary><pre class="rl-pre">{um}</pre></details>')
    if dbg.get("thinking_content"):
        tc = _esc(dbg["thinking_content"])
        parts.append(f'<details class="rl-sub"><summary>AI 思考过程</summary><pre class="rl-pre">{tc}</pre></details>')
    if dbg.get("raw_response"):
        rr = _esc(dbg["raw_response"])
        parts.append(f'<details class="rl-sub"><summary>AI 原始回复</summary><pre class="rl-pre">{rr}</pre></details>')
    if dbg.get("error"):
        parts.append(f'<div style="color:#dc3545;font-size:.8rem;margin-top:4px">错误: {_esc(dbg["error"])}</div>')

    if not parts:
        return ""
    return '<div class="rl-debug">' + "".join(parts) + "</div>"


def _render_relay_steps(steps: list) -> str:
    """Render relay steps as an HTML timeline with debug info."""
    if not steps:
        return ""

    items = ""
    for s in steps:
        step_num = s.get("step", "")
        name = s.get("name", "")
        source = s.get("source", "")
        model = s.get("model") or ""
        source_label = _SOURCE_LABELS.get(source, source)
        dbg = s.get("debug", {})

        if step_num == 1:
            handler_group = s.get("handler_group") or "-"
            bark_group = s.get("bark_group") or "-"
            inp = s.get("input", {})
            specified = inp.get("specified_group") or ""

            detail = f"路由来源: <strong>{source_label}</strong>"
            if specified:
                detail += f" &nbsp;|&nbsp; 发送方指定: <code>{_esc(specified)}</code>"
            detail += f"<br>处理分组: <strong>{_esc(handler_group)}</strong>"
            if bark_group != handler_group:
                detail += f" &nbsp;|&nbsp; Bark 分组: <code>{_esc(bark_group)}</code>"
            if model:
                detail += f"<br>使用模型: <code>{_esc(model)}</code>"
            box = _debug_section(dbg)

        elif step_num == 2:
            group = s.get("group") or "-"
            ai_done = s.get("ai_processed", True)
            step2_source = s.get("source", "")
            out = s.get("output", {})
            out_title = _esc(out.get("title") or "")
            out_body = _esc(out.get("body") or "")

            detail = f"分组: <strong>{_esc(group)}</strong>"
            if step2_source == "direct":
                detail += ' &nbsp;<span style="color:#856404;background:#fff3cd;padding:1px 6px;border-radius:3px;font-size:.8rem">direct 直发</span>'
            elif model:
                detail += f" &nbsp;|&nbsp; 使用模型: <code>{_esc(model)}</code>"
            if not ai_done and step2_source != "direct":
                detail += ' &nbsp;<span style="color:#856404;background:#fff3cd;padding:1px 6px;border-radius:3px;font-size:.8rem">无提示词，原文输出</span>'
            out_box = ""
            if out_title or out_body:
                out_box = f'<div class="rl-box"><div class="rl-box-label">AI 输出</div>{"<div class=rl-field><span>标题</span><span>" + out_title + "</span></div>" if out_title else ""}{"<div class=rl-field><span>内容</span><span>" + out_body[:300] + ("..." if len(out_body) > 300 else "") + "</span></div>" if out_body else ""}</div>'
            box = out_box + _debug_section(dbg)

        else:
            detail = source_label
            box = _debug_section(dbg)

        items += f"""<div class="rl-step">
          <div class="rl-dot">{step_num}</div>
          <div class="rl-content">
            <div class="rl-title">Step {step_num}：{name}</div>
            <div class="rl-detail">{detail}</div>
            {box}
          </div>
        </div>"""

    return f"""<details class="relay-details">
  <summary>查看 AI 传递过程（{len(steps)} 步）</summary>
  <div class="relay-timeline">{items}</div>
</details>"""


@router.get("/message/{msg_id}")
async def view_message(request: Request, msg_id: str):
    """Serve message detail page. Linked from push notifications."""
    if not _db:
        return JSONResponse({"code": 500, "message": "DB not initialized"}, status_code=500)

    msg = _db.get_message(msg_id)
    if not msg:
        return JSONResponse({"code": 404, "message": "Message not found"}, status_code=404)

    accept = request.headers.get("accept", "")
    if "application/json" in accept:
        return JSONResponse({"code": 200, "data": msg})

    # Mark as read when the HTML page is opened
    if not msg.get("is_read"):
        _db.mark_as_read(msg_id)

    import html as html_mod
    from datetime import datetime

    created = datetime.fromtimestamp(msg["created_at"]).strftime("%Y-%m-%d %H:%M:%S")
    status = msg.get("status", "completed")
    title = html_mod.escape(msg.get("title", "") or msg.get("original_title", ""))
    subtitle = html_mod.escape(msg.get("subtitle", ""))
    body = html_mod.escape(msg.get("body", "") or msg.get("original_body", "")).replace("\n", "<br>")
    group = html_mod.escape(msg.get("group_name", ""))
    original_title = html_mod.escape(msg.get("original_title", ""))
    original_body = html_mod.escape(msg.get("original_body", "")).replace("\n", "<br>")
    model_used = html_mod.escape(msg.get("model_used", "") or "")

    status_labels = {"pending": "待处理", "processing": "处理中", "completed": "", "failed": "处理失败"}
    status_colors = {
        "pending": "background:#fff3cd;color:#856404",
        "processing": "background:#cce5ff;color:#004085",
        "failed": "background:#f8d7da;color:#721c24",
    }
    ai_tag = "AI 处理" if msg.get("ai_processed") else "原文透传"
    status_tag = (
        f'<span class="tag" style="{status_colors.get(status, "")}">{status_labels.get(status, "")}</span>'
        if status != "completed" else ""
    )

    model_tags_html = ""
    if model_used:
        for part in model_used.split(", "):
            part = part.strip()
            if part:
                model_tags_html += f'<span class="tag tag-model">{html_mod.escape(part)}</span>'

    page = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title or 'AIBark Message'}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
         max-width: 680px; margin: 2rem auto; padding: 0 1rem; color: #333; background: #f9f9f9; }}
  .card {{ background: #fff; border-radius: 12px; padding: 1.5rem; box-shadow: 0 2px 8px rgba(0,0,0,0.08); margin-bottom: 1rem; }}
  .meta {{ color: #888; font-size: 0.85rem; margin-bottom: 1rem; display: flex; flex-wrap: wrap; gap: 4px; align-items: center; }}
  .tag {{ display: inline-block; background: #e8f0fe; color: #1a73e8; padding: 2px 8px;
          border-radius: 4px; font-size: 0.8rem; }}
  .tag-model {{ background: #f0f0f0; color: #555; font-family: monospace; }}
  h1 {{ font-size: 1.4rem; margin: 0 0 0.3rem; }}
  .subtitle {{ color: #666; font-size: 1rem; margin-bottom: 1rem; }}
  .body {{ line-height: 1.6; }}
  .original {{ margin-top: 1.5rem; padding-top: 1rem; border-top: 1px solid #eee; color: #888; font-size: 0.9rem; }}
  .original h3 {{ font-size: 0.95rem; color: #666; margin-bottom: 0.5rem; }}
  .pending-notice {{ background: #fff3cd; border: 1px solid #ffc107; border-radius: 8px; padding: 12px; margin-bottom: 1rem; color: #856404; font-size: 0.9rem; }}

  /* Relay timeline */
  .relay-details {{ background: #fff; border-radius: 12px; padding: 0; box-shadow: 0 2px 8px rgba(0,0,0,0.08); overflow: hidden; }}
  .relay-details summary {{
    padding: 1rem 1.5rem; cursor: pointer; font-size: 0.9rem; font-weight: 500;
    color: #1a73e8; list-style: none; display: flex; align-items: center; gap: 8px;
    user-select: none;
  }}
  .relay-details summary::before {{ content: "▶"; font-size: .7rem; transition: transform .2s; }}
  .relay-details[open] summary::before {{ transform: rotate(90deg); }}
  .relay-details summary::-webkit-details-marker {{ display: none; }}
  .relay-timeline {{ padding: 0 1.5rem 1.5rem; }}
  .rl-step {{ display: flex; gap: 1rem; margin-bottom: 1.25rem; position: relative; }}
  .rl-step:not(:last-child)::after {{
    content: ""; position: absolute; left: 15px; top: 32px;
    bottom: -1.25rem; width: 2px; background: #e8e8e8;
  }}
  .rl-dot {{
    width: 32px; height: 32px; border-radius: 50%; background: #1a73e8; color: #fff;
    display: flex; align-items: center; justify-content: center; font-size: .85rem;
    font-weight: 600; flex-shrink: 0; z-index: 1;
  }}
  .rl-content {{ flex: 1; padding-top: 4px; }}
  .rl-title {{ font-weight: 600; font-size: .9rem; color: #333; margin-bottom: 4px; }}
  .rl-detail {{ font-size: .82rem; color: #555; line-height: 1.6; }}
  .rl-detail code {{ background: #f0f4ff; padding: 1px 5px; border-radius: 3px; font-family: monospace; color: #1a73e8; }}
  .rl-box {{ background: #f8f9fa; border-radius: 6px; padding: 8px 12px; margin-top: 8px; font-size: .82rem; }}
  .rl-box-label {{ font-size: .75rem; color: #888; font-weight: 600; text-transform: uppercase; margin-bottom: 4px; }}
  .rl-field {{ display: flex; gap: 8px; margin-top: 3px; }}
  .rl-field > span:first-child {{ color: #888; min-width: 36px; flex-shrink: 0; }}
  .rl-field > span:last-child {{ color: #333; word-break: break-word; }}
  .rl-debug {{ margin-top: 8px; }}
  .rl-sub {{ margin-top: 4px; }}
  .rl-sub summary {{ font-size: .78rem; color: #1a73e8; cursor: pointer; user-select: none; padding: 2px 0; }}
  .rl-sub summary::-webkit-details-marker {{ display: none; }}
  .rl-sub summary::before {{ content: "▶ "; font-size: .65rem; }}
  .rl-sub[open] summary::before {{ content: "▼ "; }}
  .rl-pre {{ background: #1e1e1e; color: #d4d4d4; border-radius: 6px; padding: 10px 12px; font-size: .78rem;
             font-family: 'Cascadia Code', Consolas, monospace; line-height: 1.5;
             white-space: pre-wrap; word-break: break-all; margin-top: 4px; max-height: 300px; overflow-y: auto; }}
</style>
</head>
<body>
<div class="card">
  {"<div class='pending-notice'>此消息正在等待 AI 处理，内容可能会更新。</div>" if status in ("pending", "processing") else ""}
  <div class="meta">
    <span class="tag">{group or '-'}</span>
    {status_tag}
    <span class="tag">{ai_tag}</span>
    {model_tags_html}
    <span>{created}</span>
  </div>
  <h1>{title}</h1>
  {"<div class='subtitle'>" + subtitle + "</div>" if subtitle else ""}
  <div class="body">{body}</div>
  {"<div class='original'><h3>原始消息</h3><p><strong>" + original_title + "</strong></p><p>" + original_body + "</p></div>" if msg.get("ai_processed") else ""}
</div>
</body>
</html>"""

    return HTMLResponse(page)
