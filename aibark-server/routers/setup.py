"""
First-run setup wizard.
When setup is not completed, all non-setup requests redirect to /setup.
"""
import json
import logging
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from core.config_manager import (
    get_admin, get_users, get_models_config, get_prompts,
    save_config, reload_config,
)

logger = logging.getLogger(__name__)
router = APIRouter()

_setup_completed = False


def check_setup_status() -> bool:
    """Check if initial setup has been completed."""
    global _setup_completed
    admin = get_admin()
    _setup_completed = admin.get("setup_completed", False)
    return _setup_completed


def is_setup_completed() -> bool:
    return _setup_completed


def mark_setup_completed():
    global _setup_completed
    admin = get_admin()
    admin["setup_completed"] = True
    save_config("admin", admin)
    reload_config("admin")
    _setup_completed = True


SETUP_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AIBark - 初始设置</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
         background: #f0f2f5; color: #333; }
  .container { max-width: 680px; margin: 2rem auto; padding: 0 1rem; }
  .header { text-align: center; padding: 2rem 0 1rem; }
  .header h1 { font-size: 2rem; color: #1a73e8; }
  .header p { color: #666; margin-top: 0.5rem; }
  .card { background: #fff; border-radius: 12px; padding: 1.5rem 2rem;
          box-shadow: 0 2px 8px rgba(0,0,0,0.08); margin-bottom: 1.5rem; }
  .card h2 { font-size: 1.1rem; color: #1a73e8; margin-bottom: 0.5rem;
             padding-bottom: 0.5rem; border-bottom: 1px solid #eee; }
  .card p.desc { color: #888; font-size: 0.85rem; margin-bottom: 1rem; }
  .form-group { margin-bottom: 1rem; }
  .form-group label { display: block; font-weight: 500; margin-bottom: 4px; font-size: 0.9rem; }
  .form-group .hint { color: #999; font-size: 0.8rem; margin-bottom: 4px; }
  .form-group input, .form-group textarea {
    width: 100%; padding: 8px 12px; border: 1px solid #ddd; border-radius: 6px;
    font-size: 0.9rem; font-family: monospace; }
  .form-group input:focus, .form-group textarea:focus {
    outline: none; border-color: #1a73e8; box-shadow: 0 0 0 2px rgba(26,115,232,0.15); }
  textarea { resize: vertical; min-height: 80px; }
  .step-num { display: inline-block; width: 24px; height: 24px; background: #1a73e8;
              color: #fff; border-radius: 50%; text-align: center; line-height: 24px;
              font-size: 0.8rem; margin-right: 6px; }
  .btn { display: inline-block; padding: 10px 32px; background: #1a73e8; color: #fff;
         border: none; border-radius: 8px; font-size: 1rem; cursor: pointer;
         font-weight: 500; }
  .btn:hover { background: #1557b0; }
  .btn:disabled { background: #ccc; cursor: not-allowed; }
  .btn-row { text-align: center; padding: 1rem 0 2rem; }
  .admin-key { background: #fff3cd; padding: 12px 16px; border-radius: 8px;
               font-family: monospace; font-size: 1.1rem; text-align: center;
               margin: 0.5rem 0; border: 1px solid #ffc107; word-break: break-all; }
  .success { display: none; text-align: center; padding: 2rem; }
  .success h2 { color: #28a745; margin-bottom: 1rem; }
  .error-msg { color: #dc3545; font-size: 0.85rem; margin-top: 4px; display: none; }
  .bark-url-group { display: flex; gap: 8px; margin-bottom: 4px; }
  .bark-url-group input { flex: 1; }
  .bark-url-group button { padding: 6px 12px; border: 1px solid #ddd; border-radius: 6px;
                           background: #f8f8f8; cursor: pointer; font-size: 0.8rem; }
</style>
</head>
<body>
<div class="container">
  <div class="header">
    <h1>AIBark</h1>
    <p>AI 驱动的 Bark 消息推送中间层 - 初始设置向导</p>
  </div>

  <form id="setupForm">
    <div class="card">
      <h2><span class="step-num">0</span>管理员密钥</h2>
      <p class="desc">系统已自动生成管理员密钥，请妥善保管。这是你登录管理后台的凭据。</p>
      <div class="admin-key" id="adminKeyDisplay">加载中...</div>
    </div>

    <div class="card">
      <h2><span class="step-num">1</span>基础设置</h2>
      <p class="desc">配置 AIBark 服务端和 Bark 服务端的地址。</p>
      <div class="form-group">
        <label>AIBark 服务端外网地址</label>
        <div class="hint">用于生成消息查阅链接（点击推送通知时跳转的 URL）</div>
        <input type="text" name="server_url" placeholder="https://aibark.example.com" required>
      </div>
      <div class="form-group">
        <label>Bark 服务端地址</label>
        <div class="hint">真实的 Bark 服务端，AIBark 会将消息转发到这里</div>
        <input type="text" name="bark_server" value="https://api.day.app" required>
      </div>
    </div>

    <div class="card">
      <h2><span class="step-num">2</span>AI 模型配置</h2>
      <p class="desc">至少配置一个 OpenAI 兼容的 AI 模型，用于消息路由和内容处理。</p>
      <div class="form-group">
        <label>模型名称</label>
        <input type="text" name="model_name" value="gpt-4o-mini" required>
      </div>
      <div class="form-group">
        <label>API 地址</label>
        <input type="text" name="model_url" value="https://api.openai.com/v1/chat/completions" required>
      </div>
      <div class="form-group">
        <label>API Key</label>
        <input type="password" name="model_api_key" placeholder="sk-..." required>
      </div>
    </div>

    <div class="card">
      <h2><span class="step-num">3</span>添加第一个用户</h2>
      <p class="desc">配置一个推送用户。用户的 AIBark Key 会自动生成。</p>
      <div class="form-group">
        <label>用户昵称</label>
        <input type="text" name="user_nickname" placeholder="例如：我的手机" required>
      </div>
      <div class="form-group">
        <label>Bark 推送地址</label>
        <div class="hint">从 Bark App 中复制的推送 URL，可添加多个</div>
        <div id="barkUrlList">
          <div class="bark-url-group">
            <input type="text" name="bark_url_0" placeholder="https://api.day.app/your_device_key" required>
            <button type="button" onclick="addBarkUrl()">+</button>
          </div>
        </div>
      </div>
    </div>

    <div class="btn-row">
      <button type="submit" class="btn" id="submitBtn">完成设置</button>
    </div>
  </form>

  <div class="success" id="successPanel">
    <div class="card">
      <h2>设置完成！</h2>
      <p>AIBark 服务端已配置就绪。</p>
      <p style="margin-top:1rem;">你的用户 Key：</p>
      <div class="admin-key" id="userKeyDisplay"></div>
      <p style="margin-top:1rem; color:#666; font-size:0.9rem;">
        用这个 Key 替换原版 Bark URL 中的 device_key 即可使用 AIBark 推送。<br>
        客户端也使用这个 Key 进行消息同步。
      </p>
      <p style="margin-top:1.5rem;">
        <a href="/admin/dashboard" class="btn" style="text-decoration:none;">进入管理后台</a>
      </p>
    </div>
  </div>
</div>

<script>
let barkUrlCount = 1;

function addBarkUrl() {
  const list = document.getElementById('barkUrlList');
  const div = document.createElement('div');
  div.className = 'bark-url-group';
  div.innerHTML = `<input type="text" name="bark_url_${barkUrlCount}" placeholder="https://api.day.app/device_key"><button type="button" onclick="this.parentElement.remove()">-</button>`;
  list.appendChild(div);
  barkUrlCount++;
}

fetch('/setup/status').then(r => r.json()).then(data => {
  document.getElementById('adminKeyDisplay').textContent = data.admin_key || '(未生成)';
});

document.getElementById('setupForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const btn = document.getElementById('submitBtn');
  btn.disabled = true;
  btn.textContent = '保存中...';

  const form = new FormData(e.target);
  const barkUrls = [];
  for (let i = 0; i < barkUrlCount; i++) {
    const v = form.get('bark_url_' + i);
    if (v && v.trim()) barkUrls.push(v.trim());
  }

  const payload = {
    server_url: form.get('server_url'),
    bark_server: form.get('bark_server'),
    model_name: form.get('model_name'),
    model_url: form.get('model_url'),
    model_api_key: form.get('model_api_key'),
    user_nickname: form.get('user_nickname'),
    bark_urls: barkUrls,
  };

  try {
    const resp = await fetch('/setup/save', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const result = await resp.json();
    if (result.code === 200) {
      document.getElementById('setupForm').style.display = 'none';
      document.getElementById('userKeyDisplay').textContent = result.user_key;
      document.getElementById('successPanel').style.display = 'block';
    } else {
      alert('保存失败: ' + (result.message || '未知错误'));
      btn.disabled = false;
      btn.textContent = '完成设置';
    }
  } catch (err) {
    alert('请求失败: ' + err.message);
    btn.disabled = false;
    btn.textContent = '完成设置';
  }
});
</script>
</body>
</html>"""


@router.get("/setup")
async def setup_page():
    if _setup_completed:
        return RedirectResponse("/healthz")
    return HTMLResponse(SETUP_HTML)


@router.get("/setup/status")
async def setup_status():
    admin = get_admin()
    return JSONResponse({
        "setup_completed": _setup_completed,
        "admin_key": admin.get("admin_key", ""),
    })


@router.post("/setup/save")
async def setup_save(request: Request):
    if _setup_completed:
        return JSONResponse({"code": 403, "message": "Setup already completed"}, status_code=403)

    try:
        data = await request.json()
    except Exception:
        return JSONResponse({"code": 400, "message": "Invalid JSON"}, status_code=400)

    server_url = data.get("server_url", "").strip()
    bark_server = data.get("bark_server", "").strip()
    model_name_val = data.get("model_name", "").strip()
    model_url = data.get("model_url", "").strip()
    model_api_key = data.get("model_api_key", "").strip()
    user_nickname = data.get("user_nickname", "").strip()
    bark_urls = data.get("bark_urls", [])

    if not all([server_url, bark_server, model_name_val, model_url, model_api_key, user_nickname, bark_urls]):
        return JSONResponse({"code": 400, "message": "All fields are required"}, status_code=400)

    import uuid

    admin = get_admin()
    admin["server_url"] = server_url
    admin["bark_server"] = bark_server
    admin["setup_completed"] = True
    save_config("admin", admin)

    model_nickname = "default"
    models_config = {
        "models": {
            model_nickname: {
                "model": model_name_val,
                "API_type": "OpenAI",
                "url": model_url,
                "API_key": model_api_key,
                "choices": {"response_format": "text"},
            }
        },
        "model_Group": {
            "default_group": {
                "type": "fallback",
                "models": [model_nickname],
            }
        },
        "default_Router": "default_group",
        "default_MessageHandler": "default_group",
    }
    save_config("models", models_config)

    user_id = user_nickname.lower().replace(" ", "_")
    user_key = f"AU_{uuid.uuid4().hex[:12]}"
    users_config = {
        user_id: {
            "aibark_key": user_key,
            "sk": "",
            "bark_url": bark_urls,
            "nickname": user_nickname,
            "tag": [],
            "default_Router": "",
            "default_MessageHandler": "",
            "oauth2": {},
        }
    }
    save_config("users", users_config)

    reload_config("admin")
    reload_config("models")
    reload_config("users")

    mark_setup_completed()

    logger.info("Setup completed! User key: %s", user_key)

    return JSONResponse({"code": 200, "message": "Setup completed", "user_key": user_key})
