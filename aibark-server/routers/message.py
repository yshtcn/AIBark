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

    # Build model tags (router:xxx, handler:yyy)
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
         max-width: 640px; margin: 2rem auto; padding: 0 1rem; color: #333; background: #f9f9f9; }}
  .card {{ background: #fff; border-radius: 12px; padding: 1.5rem; box-shadow: 0 2px 8px rgba(0,0,0,0.08); }}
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
