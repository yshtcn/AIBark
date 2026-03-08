"""
Landing page at /.

Provides:
- User key input to access /app/{key}
- Discreet link to admin dashboard
- Key validation API with Turnstile CAPTCHA after 2 failures
"""
import logging
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from core.key_resolver import resolve_key, KeyType
from core.config_manager import get_users, get_groups

logger = logging.getLogger(__name__)
router = APIRouter()

_config_dir = None


def init_config_dir(config_dir: Optional[str] = None):
    global _config_dir
    _config_dir = config_dir


@router.post("/validate-key")
async def validate_key(request: Request):
    """Validate a user key and return redirect URL. Enforces Turnstile after failures."""
    from core.turnstile import (
        needs_captcha, record_failure, clear_failures,
        verify_turnstile_token, is_turnstile_enabled, get_turnstile_site_key,
    )

    client_ip = request.client.host if request.client else "unknown"

    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"code": 400, "message": "Invalid request"}, status_code=400)

    if needs_captcha(client_ip, _config_dir):
        turnstile_token = body.get("turnstile_token", "")
        if not turnstile_token:
            return JSONResponse({
                "code": 429, "message": "captcha_required",
                "turnstile_site_key": get_turnstile_site_key(_config_dir),
            }, status_code=429)
        if not await verify_turnstile_token(turnstile_token, client_ip, _config_dir):
            return JSONResponse({"code": 403, "message": "验证码校验失败"}, status_code=403)

    user_key = (body.get("user_key") or "").strip()
    if not user_key:
        return JSONResponse({"code": 400, "message": "请输入密钥"}, status_code=400)

    resolved = resolve_key(user_key, _config_dir)
    if resolved["key_type"] == KeyType.DEVICE:
        record_failure(client_ip)
        resp: dict = {"code": 401, "message": "密钥无效，请检查后重试"}
        if needs_captcha(client_ip, _config_dir) and is_turnstile_enabled(_config_dir):
            resp["captcha_required"] = True
            resp["turnstile_site_key"] = get_turnstile_site_key(_config_dir)
        return JSONResponse(resp, status_code=401)

    if resolved["key_type"] == KeyType.USER:
        user_data = resolved.get("user_data", {})
        if not user_data:
            record_failure(client_ip)
            resp = {"code": 401, "message": "密钥无效，请检查后重试"}
            if needs_captcha(client_ip, _config_dir) and is_turnstile_enabled(_config_dir):
                resp["captcha_required"] = True
                resp["turnstile_site_key"] = get_turnstile_site_key(_config_dir)
            return JSONResponse(resp, status_code=401)

    clear_failures(client_ip)
    return JSONResponse({
        "code": 200,
        "redirect": f"/app/{user_key}",
    })


@router.get("/")
async def landing_page():
    return HTMLResponse(LANDING_HTML)


LANDING_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AIBark</title>
<style>
:root{--primary:#1a73e8;--primary-dark:#1557b0}
*{box-sizing:border-box;margin:0;padding:0}
body{
  font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;
  background:linear-gradient(135deg,#667eea 0%,#764ba2 100%);
  min-height:100vh;display:flex;flex-direction:column;
  align-items:center;justify-content:center;color:#333;
}

.hero{
  text-align:center;padding:3rem 2rem 2rem;
}
.hero h1{
  font-size:2.8rem;color:#fff;font-weight:700;
  letter-spacing:-.02em;margin-bottom:.5rem;
}
.hero p{color:rgba(255,255,255,.8);font-size:1rem;margin-bottom:2.5rem}

.login-card{
  background:#fff;border-radius:16px;padding:2rem 2.5rem;
  box-shadow:0 20px 60px rgba(0,0,0,.2);width:420px;max-width:90vw;
  text-align:center;
}
.login-card h2{font-size:1.2rem;color:#333;margin-bottom:.3rem}
.login-card .sub{color:#888;font-size:.85rem;margin-bottom:1.5rem}
.login-card input{
  width:100%;padding:12px 16px;border:1.5px solid #ddd;border-radius:10px;
  font-size:1rem;font-family:monospace;margin-bottom:1rem;
  transition:border-color .2s;
}
.login-card input:focus{outline:none;border-color:var(--primary);box-shadow:0 0 0 3px rgba(26,115,232,.12)}
.login-card .btn-go{
  width:100%;padding:12px;background:var(--primary);color:#fff;
  border:none;border-radius:10px;font-size:1rem;cursor:pointer;
  font-weight:600;transition:background .2s;
}
.login-card .btn-go:hover{background:var(--primary-dark)}
.login-card .btn-go:disabled{background:#aaa;cursor:not-allowed}
.login-card .err{
  color:#dc3545;font-size:.85rem;margin-top:.75rem;display:none;
  background:#fff5f5;padding:8px 12px;border-radius:8px;
}
#captchaBox{margin-bottom:1rem}

.footer{
  margin-top:3rem;text-align:center;padding-bottom:2rem;
}
.footer a{
  color:rgba(255,255,255,.45);font-size:.78rem;
  text-decoration:none;transition:color .2s;
}
.footer a:hover{color:rgba(255,255,255,.75)}

@media(prefers-color-scheme:dark){
  .login-card{background:#1e1e2e;color:#e0e0e0}
  .login-card h2{color:#e0e0e0}
  .login-card .sub{color:#888}
  .login-card input{background:#2a2a3e;color:#e0e0e0;border-color:#3a3a5a}
  .login-card input:focus{border-color:var(--primary)}
  .login-card .err{background:#3a1a1a;color:#ff6b6b}
}
</style>
</head>
<body>

<div class="hero">
  <h1>AIBark</h1>
  <p>AI 驱动的智能通知中枢</p>
</div>

<div class="login-card">
  <h2>访问消息</h2>
  <p class="sub">输入您的用户密钥以查看推送消息</p>
  <input type="text" id="keyInput" placeholder="输入您的 AIBark 用户密钥 (AU_...)" autocomplete="off" spellcheck="false" autofocus>
  <div id="captchaBox"></div>
  <button class="btn-go" id="btnGo" onclick="doGo()">进入</button>
  <div class="err" id="errMsg"></div>
</div>

<div class="footer">
  <a href="/admin/dashboard">管理</a>
</div>

<script>
'use strict';

let _captchaNeeded = false;
let _turnstileSiteKey = '';
let _turnstileWidgetId = null;

function _loadTurnstile(cb) {
  if (window.turnstile) { cb(); return; }
  const s = document.createElement('script');
  s.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';
  s.onload = cb;
  document.head.appendChild(s);
}

function _showCaptcha(siteKey) {
  _captchaNeeded = true;
  _turnstileSiteKey = siteKey;
  const box = document.getElementById('captchaBox');
  box.innerHTML = '';
  _loadTurnstile(() => {
    _turnstileWidgetId = window.turnstile.render(box, {
      sitekey: siteKey, theme: 'auto',
      callback: function(t) { window._tsToken = t; },
    });
  });
}

function _showErr(msg) {
  const el = document.getElementById('errMsg');
  el.textContent = msg;
  el.style.display = 'block';
}
function _hideErr() {
  document.getElementById('errMsg').style.display = 'none';
}

async function doGo() {
  _hideErr();
  const key = document.getElementById('keyInput').value.trim();
  if (!key) { _showErr('请输入密钥'); return; }

  const btn = document.getElementById('btnGo');
  btn.disabled = true;
  btn.textContent = '验证中...';

  const payload = { user_key: key };
  if (_captchaNeeded && window._tsToken) {
    payload.turnstile_token = window._tsToken;
  }

  try {
    const r = await fetch('/validate-key', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const d = await r.json();

    if (d.redirect) {
      window.location.href = d.redirect;
      return;
    }

    if (d.captcha_required || d.message === 'captcha_required') {
      _showCaptcha(d.turnstile_site_key);
      _showErr('请完成人机验证后重试');
    } else {
      _showErr(d.message || '密钥无效');
    }

    if (_turnstileWidgetId != null && window.turnstile) {
      window.turnstile.reset(_turnstileWidgetId);
      window._tsToken = '';
    }
  } catch (e) {
    _showErr('网络错误，请重试');
  } finally {
    btn.disabled = false;
    btn.textContent = '进入';
  }
}

document.getElementById('keyInput').addEventListener('keydown', e => {
  if (e.key === 'Enter') doGo();
});
</script>
</body>
</html>"""
