"""
Admin dashboard HTML UI.
Served at /admin/dashboard, calls /admin/* JSON APIs.
"""
from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter()

DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AIBark - 管理后台</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;background:#f0f2f5;color:#333}
a{color:#1a73e8;text-decoration:none}

.login-wrap{display:flex;align-items:center;justify-content:center;min-height:100vh}
.login-box{background:#fff;padding:2.5rem;border-radius:16px;box-shadow:0 4px 20px rgba(0,0,0,.08);width:380px;text-align:center}
.login-box h1{color:#1a73e8;margin-bottom:.3rem}
.login-box p{color:#888;font-size:.85rem;margin-bottom:1.5rem}
.login-box input{width:100%;padding:10px 14px;border:1px solid #ddd;border-radius:8px;font-size:.95rem;font-family:monospace;margin-bottom:1rem}
.login-box input:focus{outline:none;border-color:#1a73e8;box-shadow:0 0 0 2px rgba(26,115,232,.15)}
.login-box .btn-login{width:100%;padding:10px;background:#1a73e8;color:#fff;border:none;border-radius:8px;font-size:1rem;cursor:pointer;font-weight:500}
.login-box .btn-login:hover{background:#1557b0}
.login-box .err{color:#dc3545;font-size:.85rem;margin-top:.5rem;display:none}

.app{display:none}
.topbar{background:#1a73e8;color:#fff;padding:0 1.5rem;display:flex;align-items:center;height:52px;position:sticky;top:0;z-index:100;box-shadow:0 2px 8px rgba(0,0,0,.12)}
.topbar h1{font-size:1.1rem;flex:1}
.topbar .btn-logout{background:rgba(255,255,255,.15);color:#fff;border:none;padding:6px 16px;border-radius:6px;cursor:pointer;font-size:.85rem}
.topbar .btn-logout:hover{background:rgba(255,255,255,.25)}

.main-layout{display:flex;min-height:calc(100vh - 52px)}
.sidebar{width:200px;background:#fff;border-right:1px solid #e8e8e8;padding:.75rem 0;flex-shrink:0}
.sidebar .nav-item{display:block;padding:10px 1.5rem;color:#555;cursor:pointer;font-size:.9rem;border-left:3px solid transparent;transition:all .15s}
.sidebar .nav-item:hover{background:#f5f7ff;color:#1a73e8}
.sidebar .nav-item.active{background:#e8f0fe;color:#1a73e8;border-left-color:#1a73e8;font-weight:500}
.content{flex:1;padding:1.5rem 2rem;overflow-x:auto}

.panel{display:none}
.panel.active{display:block}
.panel h2{font-size:1.2rem;color:#333;margin-bottom:1rem;padding-bottom:.5rem;border-bottom:2px solid #e8e8e8}
.card{background:#fff;border-radius:10px;padding:1.25rem 1.5rem;box-shadow:0 1px 4px rgba(0,0,0,.06);margin-bottom:1rem}
.card h3{font-size:.95rem;color:#1a73e8;margin-bottom:.75rem}

table{width:100%;border-collapse:collapse;font-size:.88rem}
th{background:#f8f9fa;padding:8px 12px;text-align:left;font-weight:500;color:#666;border-bottom:2px solid #e8e8e8}
td{padding:8px 12px;border-bottom:1px solid #f0f0f0;vertical-align:top}
tr:hover td{background:#fafbff}

.btn-sm{padding:4px 12px;border:1px solid #ddd;border-radius:4px;background:#fff;cursor:pointer;font-size:.8rem}
.btn-sm:hover{background:#f5f5f5}
.btn-sm.danger{color:#dc3545;border-color:#dc3545}
.btn-sm.danger:hover{background:#dc3545;color:#fff}
.btn-primary{padding:8px 20px;background:#1a73e8;color:#fff;border:none;border-radius:6px;cursor:pointer;font-size:.9rem}
.btn-primary:hover{background:#1557b0}
.btn-secondary{padding:8px 20px;background:#6c757d;color:#fff;border:none;border-radius:6px;cursor:pointer;font-size:.9rem}
.btn-secondary:hover{background:#565e64}
.btn-warning{padding:8px 20px;background:#ffc107;color:#333;border:none;border-radius:6px;cursor:pointer;font-size:.9rem}
.btn-warning:hover{background:#e0a800}
.toolbar{margin-bottom:1rem;display:flex;gap:8px;flex-wrap:wrap;align-items:center}

.form-row{margin-bottom:.75rem}
.form-row label{display:block;font-weight:500;margin-bottom:3px;font-size:.85rem}
.form-row input,.form-row textarea,.form-row select{width:100%;padding:7px 10px;border:1px solid #ddd;border-radius:6px;font-size:.88rem;font-family:inherit}
.form-row textarea{font-family:monospace;min-height:80px;resize:vertical}
.form-row input:focus,.form-row textarea:focus,.form-row select:focus{outline:none;border-color:#1a73e8}
.form-row .hint{color:#999;font-size:.78rem;margin-top:2px}

.modal-bg{display:none;position:fixed;inset:0;background:rgba(0,0,0,.35);z-index:200;align-items:center;justify-content:center}
.modal-bg.show{display:flex}
.modal{background:#fff;border-radius:12px;padding:1.5rem 2rem;min-width:420px;max-width:640px;max-height:85vh;overflow-y:auto;box-shadow:0 8px 30px rgba(0,0,0,.15)}
.modal h3{margin-bottom:1rem;color:#1a73e8}
.modal-actions{display:flex;gap:8px;justify-content:flex-end;margin-top:1.25rem}

.fullpage-editor{display:none;position:fixed;inset:0;z-index:250;background:#f0f2f5}
.fullpage-editor.show{display:flex;flex-direction:column}
.fullpage-editor .fp-topbar{background:#343a40;color:#fff;padding:8px 1.5rem;display:flex;align-items:center;gap:12px}
.fullpage-editor .fp-topbar h3{font-size:1rem;flex:1;margin:0}
.fullpage-editor .fp-topbar button{padding:6px 16px;border:none;border-radius:4px;cursor:pointer;font-size:.85rem}
.fullpage-editor .fp-save{background:#28a745;color:#fff}
.fullpage-editor .fp-save:hover{background:#218838}
.fullpage-editor .fp-close{background:#6c757d;color:#fff}
.fullpage-editor .fp-close:hover{background:#565e64}
.fullpage-editor textarea{flex:1;width:100%;border:none;padding:1rem 1.5rem;font-family:'Cascadia Code','Fira Code',Consolas,monospace;font-size:.9rem;line-height:1.5;resize:none;background:#1e1e1e;color:#d4d4d4;outline:none;tab-size:2}

.tag{display:inline-block;background:#e8f0fe;color:#1a73e8;padding:2px 8px;border-radius:10px;font-size:.78rem;margin:1px 2px}
.key-display{font-family:monospace;background:#f8f9fa;padding:2px 6px;border-radius:4px;font-size:.82rem}

.toast{position:fixed;bottom:24px;right:24px;background:#28a745;color:#fff;padding:10px 20px;border-radius:8px;font-size:.9rem;display:none;z-index:300;box-shadow:0 4px 12px rgba(0,0,0,.15)}
.toast.error{background:#dc3545}
.toast.show{display:block;animation:fadeInUp .3s}
@keyframes fadeInUp{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:translateY(0)}}

.msg-item{border-bottom:1px solid #f0f0f0;padding:10px 0;cursor:pointer}
.msg-item:last-child{border-bottom:none}
.msg-item:hover{background:#fafbff}
.msg-title{font-weight:500}
.msg-body{color:#666;font-size:.85rem}
.msg-meta{color:#999;font-size:.78rem;margin-top:4px}

.group-card{margin:.75rem 0;padding:12px 16px;background:#fff;border-radius:8px;border-left:3px solid #1a73e8;box-shadow:0 1px 3px rgba(0,0,0,.05)}
.group-card h4{color:#1a73e8;margin-bottom:6px;display:flex;align-items:center;gap:8px}
.group-card h4 .actions{margin-left:auto;display:flex;gap:4px}
.group-card .desc{color:#666;font-size:.85rem}
.group-card .meta{color:#888;font-size:.82rem;margin-top:6px}

.rl-step{display:flex;gap:.75rem;margin-bottom:1rem;position:relative}
.rl-step:not(:last-child)::after{content:"";position:absolute;left:13px;top:28px;bottom:-1rem;width:2px;background:#e8e8e8}
.rl-dot{width:28px;height:28px;border-radius:50%;background:#1a73e8;color:#fff;display:flex;align-items:center;justify-content:center;font-size:.78rem;font-weight:600;flex-shrink:0;z-index:1}
.rl-cnt{flex:1;padding-top:3px}
.rl-ttl{font-weight:600;font-size:.85rem;color:#333;margin-bottom:3px}
.rl-dtl{font-size:.8rem;color:#555;line-height:1.6}
.rl-dtl code{background:#f0f4ff;padding:1px 4px;border-radius:3px;font-family:monospace;color:#1a73e8;font-size:.78rem}
.rl-box{background:#f8f9fa;border-radius:5px;padding:6px 10px;margin-top:6px;font-size:.78rem}
.rl-box-lbl{font-size:.7rem;color:#888;font-weight:600;text-transform:uppercase;margin-bottom:3px}
.rl-fld{display:flex;gap:6px;margin-top:2px}
.rl-fld>span:first-child{color:#888;min-width:30px;flex-shrink:0}
.rl-fld>span:last-child{color:#333;word-break:break-word}
</style>
</head>
<body>

<div class="login-wrap" id="loginPage">
  <div class="login-box">
    <h1>AIBark</h1>
    <p>管理后台</p>
    <input type="password" id="keyInput" placeholder="输入管理员密钥 (admin_key)" autofocus>
    <div id="captchaBox" style="display:none;margin-bottom:1rem"></div>
    <button class="btn-login" onclick="doLogin()">登录</button>
    <div class="err" id="loginErr">密钥错误，请重试</div>
  </div>
</div>

<div class="app" id="appPage">
  <div class="topbar">
    <h1>AIBark 管理后台</h1>
    <button class="btn-logout" onclick="doLogout()">退出登录</button>
  </div>
  <div class="main-layout">
    <div class="sidebar">
      <div class="nav-item active" data-panel="overview">概览</div>
      <div class="nav-item" data-panel="users">用户管理</div>
      <div class="nav-item" data-panel="groups">用户组</div>
      <div class="nav-item" data-panel="prompts">AI 分组与提示词</div>
      <div class="nav-item" data-panel="models">AI 模型</div>
      <div class="nav-item" data-panel="queue">处理队列</div>
      <div class="nav-item" data-panel="messages">消息记录</div>
      <div class="nav-item" data-panel="compose">发送消息</div>
      <div class="nav-item" data-panel="settings">系统设置</div>
    </div>
    <div class="content">
      <div class="panel active" id="panel-overview">
        <h2>概览</h2>
        <div class="card"><h3>系统状态</h3>
          <table>
            <tr><td style="width:140px;font-weight:500">服务状态</td><td id="ov-status">-</td></tr>
            <tr><td style="font-weight:500">用户数</td><td id="ov-users">-</td></tr>
            <tr><td style="font-weight:500">AI 分组数</td><td id="ov-groups">-</td></tr>
            <tr><td style="font-weight:500">消息总数</td><td id="ov-messages">-</td></tr>
            <tr><td style="font-weight:500">队列待处理</td><td id="ov-queue-pending" style="color:#e67e22">-</td></tr>
            <tr><td style="font-weight:500">队列失败</td><td id="ov-queue-failed" style="color:#e74c3c">-</td></tr>
          </table>
        </div>
      </div>

      <div class="panel" id="panel-users">
        <h2>用户管理</h2>
        <div class="toolbar">
          <button class="btn-primary" onclick="showAddUser()">+ 添加用户</button>
          <button class="btn-warning" onclick="openFullEditor('users')">整页 JSON 编辑</button>
        </div>
        <div class="card">
          <table><thead><tr><th>ID</th><th>昵称</th><th>AIBark Key</th><th>设备数</th><th>Web 客户端</th><th>操作</th></tr></thead>
          <tbody id="usersTable"></tbody></table>
        </div>
      </div>

      <div class="panel" id="panel-groups">
        <h2>用户组（广播组）</h2>
        <div class="toolbar">
          <button class="btn-warning" onclick="openFullEditor('groups')">整页 JSON 编辑</button>
        </div>
        <div class="card">
          <table><thead><tr><th>组 Key</th><th>名称</th><th>成员用户</th></tr></thead>
          <tbody id="groupsTable"></tbody></table>
        </div>
      </div>

      <div class="panel" id="panel-prompts">
        <h2>AI 分组与提示词</h2>
        <p style="color:#888;font-size:.85rem;margin-bottom:1rem">每个分组有独立的 AI 模型、处理提示词和默认推送参数。路由器负责将消息分配到对应分组。</p>
        <div class="toolbar">
          <button class="btn-primary" onclick="showAddPromptGroup()">+ 添加分组</button>
          <button class="btn-warning" onclick="openFullEditor('prompts')">整页 JSON 编辑</button>
        </div>

        <div class="card">
          <h3>路由器配置</h3>
          <div class="form-row"><label>路由器系统提示词</label>
            <textarea id="routerPrompt" rows="3" placeholder="你是一个消息分类路由器..."></textarea>
            <div class="hint">告诉 AI 如何根据消息内容选择分组</div>
          </div>
          <div class="form-row"><label>路由器使用的模型组</label>
            <input type="text" id="routerModelGroup" placeholder="default_group">
          </div>
          <div class="form-row"><label>分组映射 (group_mapping)</label>
            <textarea id="routerGroupMapping" rows="4" placeholder='{"stock": "finance", "crypto": "finance"}'></textarea>
            <div class="hint">客户端使用的分组名 → 系统处理分组名。推送时 Bark 保留客户端原始分组名，AI 处理使用映射后的系统分组。JSON 格式。</div>
          </div>
          <div class="form-row">
            <div class="hint" style="background:#e8f0fe;padding:8px 12px;border-radius:6px;margin-top:4px">优先级：指定组 → 分组映射 → 关键词匹配 → AI 路由。路由 AI 会收到所有分组的名称和描述，以 JSON 格式返回路由决策。</div>
          </div>
          <div style="margin-top:.75rem"><button class="btn-primary" onclick="saveRouter()">保存路由器配置</button></div>
        </div>

        <div id="promptGroupsList"></div>
      </div>

      <div class="panel" id="panel-models">
        <h2>AI 模型配置</h2>
        <div class="toolbar">
          <button class="btn-primary" onclick="showAddModel()">+ 添加模型</button>
          <button class="btn-warning" onclick="openFullEditor('models')">整页 JSON 编辑</button>
        </div>
        <div class="card">
          <table><thead><tr><th>别名</th><th>模型名</th><th>类型</th><th>API 地址</th><th>操作</th></tr></thead>
          <tbody id="modelsTable"></tbody></table>
        </div>
        <div class="card" id="modelGroupsDisplay"></div>
      </div>

      <div class="panel" id="panel-queue">
        <h2>处理队列</h2>
        <div class="card"><h3>队列统计</h3>
          <table>
            <tr><td style="width:140px;font-weight:500">待处理</td><td id="q-pending" style="color:#e67e22;font-weight:600">-</td></tr>
            <tr><td style="font-weight:500">处理中</td><td id="q-processing" style="color:#3498db;font-weight:600">-</td></tr>
            <tr><td style="font-weight:500">已完成</td><td id="q-completed" style="color:#27ae60">-</td></tr>
            <tr><td style="font-weight:500">失败</td><td id="q-failed" style="color:#e74c3c;font-weight:600">-</td></tr>
            <tr><td style="font-weight:500">推送待发</td><td id="q-push-pending">-</td></tr>
            <tr><td style="font-weight:500">推送失败</td><td id="q-push-failed" style="color:#e74c3c">-</td></tr>
          </table>
        </div>
        <div class="toolbar">
          <select id="qStatusFilter" style="padding:6px 10px;border:1px solid #ddd;border-radius:6px">
            <option value="">全部状态</option>
            <option value="pending">待处理</option>
            <option value="processing">处理中</option>
            <option value="failed">失败</option>
            <option value="completed">已完成</option>
          </select>
          <button class="btn-sm" onclick="loadQueueMessages()">查询</button>
          <button class="btn-primary" onclick="retryAllFailed()" style="margin-left:8px">重试所有失败</button>
        </div>
        <div class="card" id="queueDisplay"><p style="color:#888">加载中...</p></div>
      </div>

      <div class="panel" id="panel-messages">
        <h2>消息记录</h2>
        <div class="toolbar">
          <label style="display:flex;align-items:center;gap:5px;cursor:pointer;font-size:.85rem;color:#555;user-select:none"><input type="checkbox" id="msgSelectAll" onchange="toggleSelectAll(this)" style="width:15px;height:15px"> 全选</label>
          <select id="msgUserFilter" style="padding:6px 10px;border:1px solid #ddd;border-radius:6px"><option value="">全部用户</option></select>
          <input type="number" id="msgLimit" value="50" min="1" max="500" style="width:80px;padding:6px 10px;border:1px solid #ddd;border-radius:6px">
          <button class="btn-sm" onclick="loadMessages()">查询</button>
          <button id="batchDeleteBtn" class="btn-sm danger" style="display:none" onclick="batchDeleteSelected()">删除已选（<span id="batchCount">0</span>）</button>
        </div>
        <div class="card" id="messagesDisplay"><p style="color:#888">点击查询加载消息</p></div>
      </div>

      <div class="panel" id="panel-compose">
        <h2>发送消息</h2>
        <div class="card">
          <h3>收件人</h3>
          <div class="form-row">
            <label>收件人类型</label>
            <select id="cmp-type" onchange="onComposeTypeChange()">
              <option value="user">用户</option>
              <option value="group">用户组</option>
              <option value="device">设备 Key（直接推送，不经过 AI）</option>
            </select>
          </div>
          <div class="form-row" id="cmp-select-row">
            <label id="cmp-select-label">选择用户</label>
            <select id="cmp-recipient-select"><option value="">-- 加载中 --</option></select>
          </div>
          <div class="form-row" id="cmp-device-row" style="display:none">
            <label>设备 Key</label>
            <input type="text" id="cmp-device-key" placeholder="Bark 设备 Key">
          </div>
        </div>
        <div class="card">
          <h3>消息内容</h3>
          <div class="form-row"><label>标题（可选）</label><input type="text" id="cmp-title" placeholder="留空则无标题"></div>
          <div class="form-row"><label>正文</label><textarea id="cmp-body" rows="5" placeholder="消息内容…"></textarea></div>
          <div class="form-row"><label>分组（可选）</label><input type="text" id="cmp-group" placeholder="留空则自动路由"></div>
          <div class="form-row">
            <label>AI 处理</label>
            <select id="cmp-ai">
              <option value="1">开启（AI 处理后推送）</option>
              <option value="0">关闭（原文直接推送）</option>
            </select>
          </div>
          <div style="margin-top:1rem;display:flex;gap:8px;align-items:center">
            <button class="btn-primary" onclick="doCompose()">发送</button>
            <span id="cmp-result" style="font-size:.85rem;color:#27ae60"></span>
          </div>
        </div>
      </div>

      <div class="panel" id="panel-settings">
        <h2>系统设置</h2>
        <div class="card"><h3>服务端配置</h3>
          <div class="form-row"><label>AIBark 服务端外网地址</label><input type="text" id="set-server-url"></div>
          <div class="form-row"><label>Bark 服务端地址</label><input type="text" id="set-bark-server"></div>
          <div style="margin-top:1rem"><button class="btn-primary" onclick="saveSettings()">保存设置</button></div>
        </div>
        <div class="card"><h3>Cloudflare Turnstile 验证码</h3>
          <p style="font-size:.85rem;color:#666;margin-bottom:.75rem">配置后，用户和管理员登录连续失败 2 次将触发人机验证。留空则不启用。</p>
          <div class="form-row"><label>Site Key（站点密钥）</label><input type="text" id="set-ts-site-key" placeholder="0x..."></div>
          <div class="form-row"><label>Secret Key（服务端密钥）</label><input type="password" id="set-ts-secret-key" placeholder="0x..."></div>
          <div style="margin-top:1rem"><button class="btn-primary" onclick="saveTurnstile()">保存验证码配置</button></div>
        </div>
        <div class="card"><h3>管理员密钥</h3>
          <p style="font-size:.85rem;color:#666;margin-bottom:.5rem">当前密钥：</p>
          <div class="key-display" id="set-admin-key" style="padding:8px 12px;font-size:1rem">-</div>
        </div>
      </div>
    </div>
  </div>
</div>

<div class="modal-bg" id="modalBg" onclick="if(event.target===this)closeModal()">
  <div class="modal" id="modalContent"></div>
</div>

<div class="fullpage-editor" id="fullEditor">
  <div class="fp-topbar">
    <h3 id="fpTitle">JSON 编辑</h3>
    <button class="fp-save" onclick="saveFullEditor()">保存</button>
    <button class="fp-close" onclick="closeFullEditor()">关闭</button>
  </div>
  <textarea id="fpTextarea" spellcheck="false"></textarea>
</div>

<div class="toast" id="toast"></div>

<script>
let TOKEN = localStorage.getItem('aibark_token') || '';
let _promptsData = {};
let _fpConfigName = '';
const API = '/admin';

async function api(path, opts = {}) {
  const h = { ...(opts.headers || {}) };
  if (TOKEN) h['Authorization'] = 'Bearer ' + TOKEN;
  const resp = await fetch(API + path, { ...opts, headers: h });
  if (resp.status === 401) { doLogout(); throw new Error('Unauthorized'); }
  return resp.json();
}
function toast(msg, isErr) {
  const el = document.getElementById('toast');
  el.textContent = msg; el.className = 'toast show' + (isErr ? ' error' : '');
  setTimeout(() => el.className = 'toast', 2500);
}
function esc(s) { const d = document.createElement('div'); d.textContent = s || ''; return d.innerHTML; }

let _adminCaptchaNeeded = false;
let _adminTurnstileSiteKey = '';
let _adminTurnstileWidgetId = null;

function _loadTurnstileScript(cb) {
  if (window.turnstile) { cb(); return; }
  const s = document.createElement('script');
  s.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';
  s.onload = cb;
  document.head.appendChild(s);
}

function _showAdminCaptcha(siteKey) {
  _adminCaptchaNeeded = true;
  _adminTurnstileSiteKey = siteKey;
  const box = document.getElementById('captchaBox');
  box.style.display = 'block';
  box.innerHTML = '';
  _loadTurnstileScript(() => {
    _adminTurnstileWidgetId = window.turnstile.render(box, {
      sitekey: siteKey, theme: 'auto', callback: function(t) { window._adminTurnstileToken = t; },
    });
  });
}

async function doLogin() {
  const key = document.getElementById('keyInput').value.trim();
  if (!key) return;
  const payload = { admin_key: key };
  if (_adminCaptchaNeeded && window._adminTurnstileToken) {
    payload.turnstile_token = window._adminTurnstileToken;
  }
  try {
    const r = await fetch(API + '/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
    const d = await r.json();
    if (d.token) { TOKEN = d.token; localStorage.setItem('aibark_token', TOKEN); showApp(); return; }
    if (d.captcha_required || d.message === 'captcha_required') {
      _showAdminCaptcha(d.turnstile_site_key);
      document.getElementById('loginErr').textContent = '请完成验证后重试';
    } else {
      document.getElementById('loginErr').textContent = '密钥错误，请重试';
    }
    document.getElementById('loginErr').style.display = 'block';
    if (_adminTurnstileWidgetId != null && window.turnstile) window.turnstile.reset(_adminTurnstileWidgetId);
    window._adminTurnstileToken = '';
  } catch(e) { document.getElementById('loginErr').style.display = 'block'; }
}
function doLogout() {
  if (TOKEN) fetch(API+'/logout',{method:'POST',headers:{'Authorization':'Bearer '+TOKEN}}).catch(()=>{});
  TOKEN=''; localStorage.removeItem('aibark_token');
  document.getElementById('appPage').style.display='none';
  document.getElementById('loginPage').style.display='flex';
}
document.getElementById('keyInput').addEventListener('keydown', e => { if (e.key==='Enter') doLogin(); });

document.querySelectorAll('.nav-item').forEach(item => {
  item.addEventListener('click', () => {
    document.querySelectorAll('.nav-item').forEach(n => n.classList.remove('active'));
    document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
    item.classList.add('active');
    document.getElementById('panel-'+item.dataset.panel).classList.add('active');
    ({overview:loadOverview,users:loadUsers,groups:loadGroups,prompts:loadPrompts,models:loadModels,queue:loadQueue,messages:loadMessages,compose:loadCompose,settings:loadSettings})[item.dataset.panel]?.();
  });
});

async function showApp() {
  document.getElementById('loginPage').style.display='none';
  document.getElementById('appPage').style.display='block';
  try { await loadOverview(); } catch(e) { doLogout(); }
}

/* ---- Full-page JSON editor ---- */
async function openFullEditor(configName) {
  _fpConfigName = configName;
  const r = await api('/'+configName);
  document.getElementById('fpTitle').textContent = configName + '.json';
  document.getElementById('fpTextarea').value = JSON.stringify(r.data, null, 2);
  document.getElementById('fullEditor').classList.add('show');
}
async function saveFullEditor() {
  const text = document.getElementById('fpTextarea').value;
  let parsed;
  try { parsed = JSON.parse(text); } catch(e) { toast('JSON 格式错误: '+e.message, true); return; }
  const r = await fetch(API+'/'+_fpConfigName, { method:'POST', headers:{'Authorization':'Bearer '+TOKEN,'Content-Type':'application/json'}, body:JSON.stringify(parsed) });
  const d = await r.json();
  if (d.code === 200) { toast('已保存'); closeFullEditor(); } else toast(d.message||'保存失败', true);
}
function closeFullEditor() { document.getElementById('fullEditor').classList.remove('show'); }

function openModal(html) { document.getElementById('modalContent').innerHTML = html; document.getElementById('modalBg').classList.add('show'); }
function closeModal() { document.getElementById('modalBg').classList.remove('show'); }

/* ---- Overview ---- */
async function loadOverview() {
  const [u, p, m, q] = await Promise.all([api('/users'), api('/prompts'), api('/messages?limit=1'), api('/queue/stats')]);
  document.getElementById('ov-status').textContent = '运行中';
  document.getElementById('ov-users').textContent = Object.keys(u.data||{}).length;
  const groups = (p.data||{}).groups||{};
  document.getElementById('ov-groups').textContent = Object.keys(groups).length;
  document.getElementById('ov-messages').textContent = (m.count!==undefined) ? m.count+'+' : '-';
  const qs = (q.data||{}).status||{};
  document.getElementById('ov-queue-pending').textContent = (qs.pending||0)+(qs.processing||0);
  document.getElementById('ov-queue-failed').textContent = qs.failed||0;
}

/* ---- Users ---- */
async function loadUsers() {
  const r = await api('/users');
  const data = r.data || {};
  const tb = document.getElementById('usersTable');
  const mf = document.getElementById('msgUserFilter');
  mf.innerHTML = '<option value="">全部用户</option>';
  if (!Object.keys(data).length) { tb.innerHTML = '<tr><td colspan="6" style="text-align:center;color:#888">暂无用户</td></tr>'; return; }
  let h = '';
  for (const [uid, u] of Object.entries(data)) {
    const webUrl = '/app/' + encodeURIComponent(u.aibark_key||'');
    h += `<tr><td><code>${esc(uid)}</code></td><td>${esc(u.nickname)}</td><td><span class="key-display">${esc(u.aibark_key)}</span></td><td>${(u.bark_url||[]).length}</td><td><a href="${webUrl}" target="_blank" class="btn-sm" style="text-decoration:none">打开</a></td><td><button class="btn-sm" onclick="showEditUser('${esc(uid)}')">编辑</button> <button class="btn-sm danger" onclick="deleteUser('${esc(uid)}')">删除</button></td></tr>`;
    mf.innerHTML += `<option value="${esc(u.aibark_key)}">${esc(u.nickname)}</option>`;
  }
  tb.innerHTML = h;
}
function showAddUser() {
  openModal(`<h3>添加用户</h3>
    <div class="form-row"><label>用户 ID（英文，唯一）</label><input type="text" id="nu-id" placeholder="例如：dad"></div>
    <div class="form-row"><label>昵称</label><input type="text" id="nu-nick" placeholder="例如：爸爸的手机"></div>
    <div class="form-row"><label>Bark 推送地址（每行一个）</label><textarea id="nu-urls" rows="3" placeholder="https://api.day.app/device_key"></textarea></div>
    <div class="modal-actions"><button class="btn-secondary" onclick="closeModal()">取消</button><button class="btn-primary" onclick="doAddUser()">添加</button></div>`);
}
async function doAddUser() {
  const uid = document.getElementById('nu-id').value.trim();
  const nick = document.getElementById('nu-nick').value.trim();
  const urls = document.getElementById('nu-urls').value.trim().split('\n').filter(s=>s.trim());
  if (!uid||!nick||!urls.length) { toast('请填写完整',true); return; }
  const key = 'AU_'+Math.random().toString(36).substring(2,14);
  const full = await api('/users');
  const data = full.data||{};
  if (data[uid]) { toast('ID 已存在',true); return; }
  data[uid] = {aibark_key:key,sk:'',bark_url:urls,nickname:nick,tag:[],default_Router:'',default_MessageHandler:'',oauth2:{}};
  await fetch(API+'/users',{method:'POST',headers:{'Authorization':'Bearer '+TOKEN,'Content-Type':'application/json'},body:JSON.stringify(data)});
  closeModal(); toast('已添加，Key: '+key); loadUsers();
}
async function showEditUser(uid) {
  const full = await api('/users');
  const u = (full.data||{})[uid];
  if (!u) return;
  openModal(`<h3>编辑用户: ${esc(uid)}</h3>
    <div class="form-row"><label>昵称</label><input type="text" id="eu-nick" value="${esc(u.nickname)}"></div>
    <div class="form-row"><label>AIBark Key</label><input type="text" id="eu-key" value="${esc(u.aibark_key)}" readonly style="background:#f5f5f5"></div>
    <div class="form-row"><label>Bark 推送地址（每行一个）</label><textarea id="eu-urls" rows="4">${esc((u.bark_url||[]).join('\n'))}</textarea></div>
    <div class="form-row"><label>默认路由模型组</label><input type="text" id="eu-router" value="${esc(u.default_Router||'')}" placeholder="留空使用全局默认"></div>
    <div class="form-row"><label>默认处理模型组</label><input type="text" id="eu-handler" value="${esc(u.default_MessageHandler||'')}" placeholder="留空使用全局默认"></div>
    <div class="modal-actions"><button class="btn-secondary" onclick="closeModal()">取消</button><button class="btn-primary" onclick="doEditUser('${esc(uid)}')">保存</button></div>`);
}
async function doEditUser(uid) {
  const full = await api('/users');
  const data = full.data||{};
  data[uid].nickname = document.getElementById('eu-nick').value.trim();
  data[uid].bark_url = document.getElementById('eu-urls').value.trim().split('\n').filter(s=>s.trim());
  data[uid].default_Router = document.getElementById('eu-router').value.trim();
  data[uid].default_MessageHandler = document.getElementById('eu-handler').value.trim();
  await fetch(API+'/users',{method:'POST',headers:{'Authorization':'Bearer '+TOKEN,'Content-Type':'application/json'},body:JSON.stringify(data)});
  closeModal(); toast('已保存'); loadUsers();
}
async function deleteUser(uid) {
  if (!confirm('确定删除 '+uid+'？')) return;
  const full = await api('/users');
  const data = {...full.data}; delete data[uid];
  await fetch(API+'/users',{method:'POST',headers:{'Authorization':'Bearer '+TOKEN,'Content-Type':'application/json'},body:JSON.stringify(data)});
  toast('已删除'); loadUsers();
}

/* ---- Groups ---- */
async function loadGroups() {
  const r = await api('/groups');
  const data = r.data||{};
  const tb = document.getElementById('groupsTable');
  if (!Object.keys(data).length) { tb.innerHTML='<tr><td colspan="3" style="text-align:center;color:#888">暂无用户组</td></tr>'; return; }
  let h='';
  for (const [gid,g] of Object.entries(data)) {
    h+=`<tr><td><span class="key-display">${esc(g.aibark_group_key||'')}</span></td><td>${esc(gid)}</td><td>${esc((g.user_ids||[]).join(', '))||'-'}</td></tr>`;
  }
  tb.innerHTML=h;
}

/* ---- Prompts (AI groups) ---- */
async function loadPrompts() {
  const r = await api('/prompts');
  _promptsData = r.data || {};
  const router = _promptsData.router || {};
  document.getElementById('routerPrompt').value = router.system_prompt || '';
  document.getElementById('routerModelGroup').value = router.model_group || '';
  document.getElementById('routerGroupMapping').value = JSON.stringify(router.group_mapping||{}, null, 2);

  const groups = _promptsData.groups || {};
  const el = document.getElementById('promptGroupsList');
  if (!Object.keys(groups).length) { el.innerHTML='<div class="card"><p style="color:#888">暂无 AI 分组</p></div>'; return; }

  let h = '';
  for (const [gn, gc] of Object.entries(groups)) {
    const kws = (gc.keywords||[]).map(k=>'<span class="tag">'+esc(k)+'</span>').join(' ');
    const dp = gc.default_params ? Object.entries(gc.default_params).map(([k,v])=>`${esc(k)}=${esc(String(v))}`).join(', ') : '-';
    h += `<div class="group-card">
      <h4><span>${esc(gn)}</span><span class="actions"><button class="btn-sm" onclick="showEditGroup('${esc(gn)}')">编辑</button><button class="btn-sm danger" onclick="deleteGroup('${esc(gn)}')">删除</button></span></h4>
      <div class="desc">${esc(gc.description||'')}</div>
      <div class="meta">模型组: <strong>${esc(gc.handler_model_group||'默认')}</strong> | 关键词: ${kws||'-'} | 默认参数: ${dp} | 历史上下文: <strong>${gc.use_history?'开启':'关闭'}</strong></div>
      <div class="meta" style="margin-top:4px">处理提示词: <em>${esc((gc.handler_prompt||'').substring(0,80))}${(gc.handler_prompt||'').length>80?'...':''}</em></div>
    </div>`;
  }
  el.innerHTML = h;
}
async function saveRouter() {
  let groupMapping = {};
  try { groupMapping = JSON.parse(document.getElementById('routerGroupMapping').value||'{}'); } catch(e) { toast('分组映射 JSON 格式错误', true); return; }
  _promptsData.router = {
    system_prompt: document.getElementById('routerPrompt').value.trim(),
    model_group: document.getElementById('routerModelGroup').value.trim(),
    group_mapping: groupMapping,
  };
  await fetch(API+'/prompts',{method:'POST',headers:{'Authorization':'Bearer '+TOKEN,'Content-Type':'application/json'},body:JSON.stringify(_promptsData)});
  toast('路由器配置已保存'); loadPrompts();
}
function showAddPromptGroup() {
  openModal(`<h3>添加 AI 分组</h3>
    <div class="form-row"><label>分组名称（英文）</label><input type="text" id="pg-name" placeholder="例如：finance"></div>
    <div class="form-row"><label>描述</label><input type="text" id="pg-desc" placeholder="这个分组处理什么类型的消息"></div>
    <div class="form-row"><label>关键词（逗号分隔）</label><input type="text" id="pg-kw" placeholder="stock,finance,股票"></div>
    <div class="form-row"><label>使用的模型组</label><input type="text" id="pg-model" placeholder="default_group"><div class="hint">填 <code>direct</code> 则跳过 Handler AI，原文直发</div></div>
    <div class="form-row"><label>开启历史上下文</label><label style="display:flex;align-items:center;gap:6px;font-weight:normal"><input type="checkbox" id="pg-history"> 将同分组近期消息作为历史对话传给 AI</label></div>
    <div class="form-row"><label>AI 处理提示词</label><textarea id="pg-prompt" rows="5" placeholder="你是一个消息处理器…描述你的角色和规则即可，无需写 JSON 格式说明"></textarea></div>
    <div class="form-row"><label>默认推送参数</label><textarea id="pg-params" rows="2" placeholder='{"level": "active", "sound": "glass"}'></textarea><div class="hint">JSON 格式。当消息和 AI 都未指定时使用的 Bark 参数</div></div>
    <div class="modal-actions"><button class="btn-secondary" onclick="closeModal()">取消</button><button class="btn-primary" onclick="doAddGroup()">添加</button></div>`);
}
async function doAddGroup() {
  const name = document.getElementById('pg-name').value.trim();
  if (!name) { toast('请填写分组名称',true); return; }
  let dp = {};
  try { dp = JSON.parse(document.getElementById('pg-params').value||'{}'); } catch(e) { toast('默认参数 JSON 格式错误',true); return; }
  if (!_promptsData.groups) _promptsData.groups = {};
  _promptsData.groups[name] = {
    description: document.getElementById('pg-desc').value.trim(),
    keywords: document.getElementById('pg-kw').value.split(',').map(s=>s.trim()).filter(Boolean),
    handler_model_group: document.getElementById('pg-model').value.trim(),
    use_history: document.getElementById('pg-history').checked,
    handler_prompt: document.getElementById('pg-prompt').value.trim(),
    default_params: dp,
  };
  await fetch(API+'/prompts',{method:'POST',headers:{'Authorization':'Bearer '+TOKEN,'Content-Type':'application/json'},body:JSON.stringify(_promptsData)});
  closeModal(); toast('分组已添加'); loadPrompts();
}
function showEditGroup(gn) {
  const gc = (_promptsData.groups||{})[gn];
  if (!gc) return;
  openModal(`<h3>编辑分组: ${esc(gn)}</h3>
    <div class="form-row"><label>描述</label><input type="text" id="eg-desc" value="${esc(gc.description||'')}"></div>
    <div class="form-row"><label>关键词（逗号分隔）</label><input type="text" id="eg-kw" value="${esc((gc.keywords||[]).join(', '))}"></div>
    <div class="form-row"><label>使用的模型组</label><input type="text" id="eg-model" value="${esc(gc.handler_model_group||'')}"><div class="hint">填 <code>direct</code> 则跳过 Handler AI，原文直发</div></div>
    <div class="form-row"><label>开启历史上下文</label><label style="display:flex;align-items:center;gap:6px;font-weight:normal"><input type="checkbox" id="eg-history" ${gc.use_history?'checked':''}> 将同分组近期消息作为历史对话传给 AI</label></div>
    <div class="form-row"><label>AI 处理提示词</label><textarea id="eg-prompt" rows="6">${esc(gc.handler_prompt||'')}</textarea></div>
    <div class="form-row"><label>默认推送参数</label><textarea id="eg-params" rows="2">${esc(JSON.stringify(gc.default_params||{},null,2))}</textarea><div class="hint">JSON 格式。level / sound / call / badge / icon / isArchive 等</div></div>
    <div class="modal-actions"><button class="btn-secondary" onclick="closeModal()">取消</button><button class="btn-primary" onclick="doEditGroup('${esc(gn)}')">保存</button></div>`);
}
async function doEditGroup(gn) {
  let dp = {};
  try { dp = JSON.parse(document.getElementById('eg-params').value||'{}'); } catch(e) { toast('默认参数 JSON 格式错误',true); return; }
  _promptsData.groups[gn] = {
    description: document.getElementById('eg-desc').value.trim(),
    keywords: document.getElementById('eg-kw').value.split(',').map(s=>s.trim()).filter(Boolean),
    handler_model_group: document.getElementById('eg-model').value.trim(),
    use_history: document.getElementById('eg-history').checked,
    handler_prompt: document.getElementById('eg-prompt').value.trim(),
    default_params: dp,
  };
  await fetch(API+'/prompts',{method:'POST',headers:{'Authorization':'Bearer '+TOKEN,'Content-Type':'application/json'},body:JSON.stringify(_promptsData)});
  closeModal(); toast('分组已保存'); loadPrompts();
}
async function deleteGroup(gn) {
  if (!confirm('确定删除分组 '+gn+'？')) return;
  delete _promptsData.groups[gn];
  await fetch(API+'/prompts',{method:'POST',headers:{'Authorization':'Bearer '+TOKEN,'Content-Type':'application/json'},body:JSON.stringify(_promptsData)});
  toast('已删除'); loadPrompts();
}

/* ---- Models ---- */
async function loadModels() {
  const r = await api('/models');
  const data = r.data||{};
  const models = data.models||{};
  const tb = document.getElementById('modelsTable');
  let h='';
  for (const [n,m] of Object.entries(models)) {
    const timeoutLabel = m.timeout != null ? `${m.timeout}s` : '60s(默认)';
    h+=`<tr><td>${esc(n)}</td><td>${esc(m.model)}</td><td>${esc(m.API_type)}</td><td style="font-size:.78rem;color:#888;max-width:160px;overflow:hidden;text-overflow:ellipsis">${esc(m.url||'-')}</td><td style="color:#888;font-size:.8rem">${timeoutLabel}</td><td><button class="btn-sm" onclick="showEditModel('${esc(n)}')">编辑</button> <button class="btn-sm danger" onclick="deleteModel('${esc(n)}')">删除</button></td></tr>`;
  }
  tb.innerHTML = h||'<tr><td colspan="5" style="color:#888;text-align:center">暂无模型</td></tr>';

  const groups = data.model_Group||{};
  const gEl = document.getElementById('modelGroupsDisplay');
  let gH='<h3>模型组</h3>';
  for (const [gn,g] of Object.entries(groups)) {
    const tags = (g.models||[]).map(m => {
      const isGroup = m in groups;
      const bg = isGroup ? 'background:#e8f0fe;border:1px dashed #1a73e8' : '';
      const prefix = isGroup ? '⤵ ' : '';
      return `<span class="tag" style="${bg}">${prefix}${esc(m)}</span>`;
    }).join(' ');
    gH+=`<div style="margin:.5rem 0"><strong>${esc(gn)}</strong> (${esc(g.type)})：${tags}</div>`;
  }
  if (data.default_Router) gH+=`<div style="margin-top:.75rem;color:#888;font-size:.85rem">默认路由组：<strong>${esc(data.default_Router)}</strong> | 默认处理组：<strong>${esc(data.default_MessageHandler)}</strong></div>`;
  gEl.innerHTML = gH;
}
function showAddModel() {
  openModal(`<h3>添加模型</h3>
    <div class="form-row"><label>别名</label><input type="text" id="nm-alias" placeholder="例如：gpt4o-mini"></div>
    <div class="form-row"><label>模型名称</label><input type="text" id="nm-model" placeholder="gpt-4o-mini"></div>
    <div class="form-row"><label>API 类型</label><input type="text" id="nm-type" value="OpenAI"></div>
    <div class="form-row"><label>API 地址</label><input type="text" id="nm-url" placeholder="https://api.openai.com/v1/chat/completions"></div>
    <div class="form-row"><label>API Key</label><input type="password" id="nm-key" placeholder="sk-..."></div>
    <div class="form-row"><label>超时时间（秒）</label><input type="number" id="nm-timeout" value="60" min="5" max="600" style="width:100px"><div class="hint">云端 API 建议 30s，本地 Ollama 等慢速模型建议 120s+</div></div>
    <div class="modal-actions"><button class="btn-secondary" onclick="closeModal()">取消</button><button class="btn-primary" onclick="doAddModel()">添加</button></div>`);
}
async function doAddModel() {
  const alias = document.getElementById('nm-alias').value.trim();
  if (!alias) { toast('请填写别名',true); return; }
  const full = await api('/models');
  const data = full.data||{};
  if (!data.models) data.models={};
  const nmTimeout = parseInt(document.getElementById('nm-timeout').value)||60;
  data.models[alias] = { model:document.getElementById('nm-model').value.trim(), API_type:document.getElementById('nm-type').value.trim(), url:document.getElementById('nm-url').value.trim(), API_key:document.getElementById('nm-key').value.trim(), timeout:nmTimeout, choices:{response_format:'text'} };
  await fetch(API+'/models',{method:'POST',headers:{'Authorization':'Bearer '+TOKEN,'Content-Type':'application/json'},body:JSON.stringify(data)});
  closeModal(); toast('已添加'); loadModels();
}
function showEditModel(alias) {
  api('/models').then(r => {
    const m = (r.data||{}).models?.[alias];
    if (!m) return;
    openModal(`<h3>编辑模型: ${esc(alias)}</h3>
      <div class="form-row"><label>模型名称</label><input type="text" id="em-model" value="${esc(m.model)}"></div>
      <div class="form-row"><label>API 类型</label><input type="text" id="em-type" value="${esc(m.API_type)}"></div>
      <div class="form-row"><label>API 地址</label><input type="text" id="em-url" value="${esc(m.url||'')}"></div>
      <div class="form-row"><label>API Key</label><input type="password" id="em-key" value="${esc(m.API_key||'')}"></div>
      <div class="form-row"><label>超时时间（秒）</label><input type="number" id="em-timeout" value="${m.timeout||60}" min="5" max="600" style="width:100px"><div class="hint">云端 API 建议 30s，本地 Ollama 等建议 120s+</div></div>
      <div class="modal-actions"><button class="btn-secondary" onclick="closeModal()">取消</button><button class="btn-primary" onclick="doEditModel('${esc(alias)}')">保存</button></div>`);
  });
}
async function doEditModel(alias) {
  const full = await api('/models');
  const data = full.data||{};
  const emTimeout = parseInt(document.getElementById('em-timeout').value)||60;
  data.models[alias].model = document.getElementById('em-model').value.trim();
  data.models[alias].API_type = document.getElementById('em-type').value.trim();
  data.models[alias].url = document.getElementById('em-url').value.trim();
  data.models[alias].API_key = document.getElementById('em-key').value.trim();
  data.models[alias].timeout = emTimeout;
  await fetch(API+'/models',{method:'POST',headers:{'Authorization':'Bearer '+TOKEN,'Content-Type':'application/json'},body:JSON.stringify(data)});
  closeModal(); toast('已保存'); loadModels();
}
async function deleteModel(alias) {
  if (!confirm('确定删除 '+alias+'？')) return;
  const full = await api('/models');
  const data = full.data||{};
  delete data.models[alias];
  await fetch(API+'/models',{method:'POST',headers:{'Authorization':'Bearer '+TOKEN,'Content-Type':'application/json'},body:JSON.stringify(data)});
  toast('已删除'); loadModels();
}

/* ---- Status helpers ---- */
function _statusTag(status, pushStatus) {
  const colors = {pending:'background:#fff3cd;color:#856404',processing:'background:#cce5ff;color:#004085',completed:'background:#d4edda;color:#155724',failed:'background:#f8d7da;color:#721c24'};
  const labels = {pending:'待处理',processing:'处理中',completed:'已完成',failed:'失败'};
  let h = '';
  if (status && status !== 'completed') h += `<span class="tag" style="${colors[status]||''}">${labels[status]||esc(status)}</span>`;
  if (pushStatus === 'failed') h += `<span class="tag" style="${colors.failed}">推送失败</span>`;
  return h;
}

/* ---- Queue ---- */
async function loadQueue() {
  await Promise.all([loadQueueStats(), loadQueueMessages()]);
}
async function loadQueueStats() {
  const r = await api('/queue/stats');
  const s = (r.data||{}).status||{};
  const ps = (r.data||{}).push_status||{};
  document.getElementById('q-pending').textContent = s.pending||0;
  document.getElementById('q-processing').textContent = s.processing||0;
  document.getElementById('q-completed').textContent = s.completed||0;
  document.getElementById('q-failed').textContent = s.failed||0;
  document.getElementById('q-push-pending').textContent = ps.pending||0;
  document.getElementById('q-push-failed').textContent = ps.failed||0;
}
async function loadQueueMessages() {
  const status = document.getElementById('qStatusFilter').value;
  let url = '/queue/messages?limit=50';
  if (status) url += '&status='+status;
  const r = await api(url);
  const msgs = r.data||[];
  const el = document.getElementById('queueDisplay');
  if (!msgs.length) { el.innerHTML='<p style="color:#888">暂无相关消息</p>'; return; }
  let h='';
  for (const m of msgs) {
    const statusTag = _statusTag(m.status, m.push_status);
    const ts = m.created_at ? new Date(m.created_at*1000).toLocaleString('zh-CN') : '';
    const retryInfo = m.retry_count>0 ? `<span class="tag" style="background:#e8e8e8;color:#666">重试${m.retry_count}次</span>` : '';
    const errInfo = m.error_message ? `<div style="color:#e74c3c;font-size:.8rem;margin-top:3px">${esc(m.error_message.substring(0,200))}</div>` : '';
    let btns = '';
    if (m.status==='failed'||m.status==='pending') {
      btns += `<button class="btn-sm" onclick="event.stopPropagation();retryOne('${esc(m.id)}')" title="重新排队处理">重试</button> `;
      btns += `<button class="btn-sm" onclick="event.stopPropagation();skipOne('${esc(m.id)}')" title="跳过AI，原文推送">跳过</button> `;
      btns += `<button class="btn-sm" onclick="event.stopPropagation();showEditQueue('${esc(m.id)}')" title="编辑内容后重发">编辑</button> `;
    }
    btns += `<button class="btn-sm danger" onclick="event.stopPropagation();deleteOne('${esc(m.id)}')" title="删除此消息">删除</button>`;
    h+=`<div class="msg-item" onclick="showMsgDetail('${esc(m.id)}')">
      <div style="display:flex;align-items:center;gap:6px">${statusTag}${retryInfo}<span class="tag">${esc(m.group_name||'-')}</span><span class="msg-title" style="flex:1">${esc(m.original_title||m.title||'(无标题)')}</span><span style="color:#999;font-size:.78rem">${ts}</span></div>
      <div class="msg-body" style="margin-top:4px">${esc((m.original_body||m.body||'').substring(0,120))}</div>${errInfo}
      <div style="margin-top:6px;display:flex;gap:4px;justify-content:flex-end">${btns}</div></div>`;
  }
  el.innerHTML=h;
}
async function retryOne(msgId) {
  await fetch(API+'/queue/retry/'+msgId,{method:'POST',headers:{'Authorization':'Bearer '+TOKEN}});
  toast('已加入重试队列'); loadQueue();
}
async function skipOne(msgId) {
  if (!confirm('跳过 AI 处理，直接推送原始内容？')) return;
  const r = await fetch(API+'/queue/skip/'+msgId,{method:'POST',headers:{'Authorization':'Bearer '+TOKEN}});
  const d = await r.json();
  toast(d.message||'已推送'); loadQueue();
}
async function deleteOne(msgId) {
  if (!confirm('确定删除此消息？此操作不可恢复。')) return;
  await fetch(API+'/queue/'+msgId,{method:'DELETE',headers:{'Authorization':'Bearer '+TOKEN}});
  toast('已删除'); loadQueue();
}
function showEditQueue(msgId) {
  fetch('/message/'+msgId,{headers:{'Accept':'application/json'}}).then(r=>r.json()).then(data=>{
    if (data.code!==200) { toast('消息不存在',true); return; }
    const m = data.data;
    openModal(`<h3>编辑消息</h3>
      <div class="form-row"><label>标题</label><input type="text" id="eq-title" value="${esc(m.original_title||m.title||'')}"></div>
      <div class="form-row"><label>内容</label><textarea id="eq-body" rows="5">${esc(m.original_body||m.body||'')}</textarea></div>
      <div class="form-row"><label>分组名</label><input type="text" id="eq-group" value="${esc(m.group_name||'')}" placeholder="留空自动路由"></div>
      <div class="modal-actions">
        <button class="btn-secondary" onclick="closeModal()">取消</button>
        <button class="btn-warning" onclick="doEditQueue('${esc(msgId)}','skip')">修改后直接推送</button>
        <button class="btn-primary" onclick="doEditQueue('${esc(msgId)}','requeue')">修改后重新排队</button>
      </div>`);
  }).catch(()=>toast('加载失败',true));
}
async function doEditQueue(msgId, action) {
  const body = {
    title: document.getElementById('eq-title').value.trim(),
    body: document.getElementById('eq-body').value.trim(),
    group_name: document.getElementById('eq-group').value.trim() || undefined,
    action: action,
  };
  const r = await fetch(API+'/queue/edit/'+msgId,{method:'POST',headers:{'Authorization':'Bearer '+TOKEN,'Content-Type':'application/json'},body:JSON.stringify(body)});
  const d = await r.json();
  closeModal(); toast(d.message||'已完成'); loadQueue();
}
async function retryAllFailed() {
  if (!confirm('确定重试所有失败消息？')) return;
  const r = await fetch(API+'/queue/retry-all',{method:'POST',headers:{'Authorization':'Bearer '+TOKEN}});
  const d = await r.json();
  toast(d.message||'已重试'); loadQueue();
}

/* ---- Relay steps renderer ---- */
const _RL_SOURCE = {specified:'直接指定',mapped:'分组映射',keyword:'关键词匹配',ai:'AI 路由',ai_fallback:'AI 路由（降级）',skip_ai:'跳过 AI',pending_ai:'等待 AI'};
function _renderFallbackErrors(errors) {
  if (!errors||!errors.length) return '';
  let rows = '';
  for (const e of errors) {
    const grp = e.group ? `<span style="color:#6c757d;font-size:.75rem">[${esc(e.group)}]</span> ` : '';
    const isGrp = e.is_group ? ' <span style="background:#e2e3e5;color:#383d41;padding:0 4px;border-radius:3px;font-size:.7rem">组</span>' : '';
    rows += `<div style="display:flex;align-items:baseline;gap:6px;padding:3px 0;border-bottom:1px solid #f0f0f0"><span style="color:#495057;font-size:.8rem;min-width:120px">${grp}<code>${esc(e.model)}</code>${isGrp}</span><span style="color:#dc3545;font-size:.78rem">${esc(e.error)}</span></div>`;
  }
  return `<details style="margin-top:6px"><summary style="font-size:.78rem;color:#dc3545;cursor:pointer;list-style:none;user-select:none">⚠ Fallback 过程中 ${errors.length} 次失败</summary><div class="rl-box" style="margin-top:4px;background:#fff5f5;border-color:#f5c6cb"><div class="rl-box-lbl" style="color:#721c24">失败记录</div>${rows}</div></details>`;
}
function _renderDebugSection(dbg) {
  if (!dbg) return '';
  if (dbg.note && Object.keys(dbg).length===1) return `<div class="rl-box" style="margin-top:6px"><div class="rl-box-lbl">说明</div><div class="rl-fld"><span style="white-space:pre-wrap">${esc(dbg.note)}</span></div></div>`;
  let p = '';
  const codeStyle = 'background:#1e1e1e;color:#d4d4d4;border-radius:5px;padding:8px;font-size:.75rem;font-family:Consolas,monospace;white-space:pre-wrap;word-break:break-all;max-height:240px;overflow-y:auto;margin-top:4px;display:block';
  if (dbg.request) {
    let rr='';
    const fbErrors = dbg.request.fallback_errors;
    for (const [k,v] of Object.entries(dbg.request)) {
      if (k==='fallback_errors') continue;
      if (v!==null&&v!==undefined&&v!=='') rr+=`<div class="rl-fld"><span>${esc(k)}</span><span>${esc(String(v))}</span></div>`;
    }
    if (rr) p+=`<div class="rl-box" style="margin-top:6px"><div class="rl-box-lbl">AI API 请求参数</div>${rr}</div>`;
    if (fbErrors) p += _renderFallbackErrors(fbErrors);
  } else if (dbg.api_url) {
    p += `<div style="margin-top:4px;font-size:.78rem;color:#555">API: <code style="background:#f0f4ff;padding:1px 4px;border-radius:3px;font-family:monospace;color:#1a73e8;font-size:.75rem">${esc(dbg.api_url)}</code></div>`;
  }
  if (dbg.system_prompt) p += `<details style="margin-top:4px"><summary style="font-size:.78rem;color:#1a73e8;cursor:pointer;list-style:none;user-select:none">▶ 系统提示词</summary><code style="${codeStyle}">${esc(dbg.system_prompt)}</code></details>`;
  if (dbg.user_message) p += `<details style="margin-top:4px"><summary style="font-size:.78rem;color:#1a73e8;cursor:pointer;list-style:none;user-select:none">▶ 发给 AI 的消息</summary><code style="${codeStyle}">${esc(dbg.user_message)}</code></details>`;
  if (dbg.thinking_content) p += `<details style="margin-top:4px"><summary style="font-size:.78rem;color:#9c27b0;cursor:pointer;list-style:none;user-select:none">💭 AI 思考过程</summary><code style="${codeStyle}">${esc(dbg.thinking_content)}</code></details>`;
  if (dbg.raw_response) p += `<details style="margin-top:4px"><summary style="font-size:.78rem;color:#1a73e8;cursor:pointer;list-style:none;user-select:none">▶ AI 原始回复</summary><code style="${codeStyle}">${esc(dbg.raw_response)}</code></details>`;
  if (dbg.error) p += `<div style="color:#dc3545;font-size:.8rem;margin-top:4px">错误: ${esc(dbg.error)}</div>`;
  return p ? `<div style="margin-top:6px">${p}</div>` : '';
}
function _renderRelaySteps(steps) {
  if (!steps||!steps.length) return '';
  let items = '';
  for (const s of steps) {
    const num = s.step||'';
    const src = _RL_SOURCE[s.source]||s.source||'';
    let detail = '', boxHtml = '';
    if (s.step===1) {
      detail = `路由来源: <strong>${src}</strong>`;
      if (s.input?.specified_group) detail += ` &nbsp;|&nbsp; 发送方指定: <code>${esc(s.input.specified_group)}</code>`;
      detail += `<br>处理分组: <strong>${esc(s.handler_group||'-')}</strong>`;
      if (s.bark_group && s.bark_group!==s.handler_group) detail += ` &nbsp;|&nbsp; Bark 分组: <code>${esc(s.bark_group)}</code>`;
      if (s.model) detail += `<br>使用模型: <code>${esc(s.model)}</code>`;
      if (s.input) {
        const t = s.input.title||'', b = (s.input.body||'').substring(0,150);
        boxHtml = `<div class="rl-box"><div class="rl-box-lbl">输入</div>${t?'<div class="rl-fld"><span>标题</span><span>'+esc(t)+'</span></div>':''}${b?'<div class="rl-fld"><span>内容</span><span>'+esc(b)+(s.input.body&&s.input.body.length>150?'...':'')+'</span></div>':''}</div>`;
      }
      boxHtml += _renderDebugSection(s.debug);
    } else if (s.step===2) {
      detail = `分组: <strong>${esc(s.group||'-')}</strong>`;
      if (s.source==='direct') {
        detail += ' &nbsp;<span style="color:#856404;background:#fff3cd;padding:1px 5px;border-radius:3px;font-size:.75rem">direct 直发</span>';
      } else if (s.model) {
        detail += ` &nbsp;|&nbsp; 使用模型: <code>${esc(s.model)}</code>`;
      }
      if (!s.ai_processed && s.source!=='direct') detail += ' &nbsp;<span style="color:#856404;background:#fff3cd;padding:1px 5px;border-radius:3px;font-size:.75rem">无提示词，原文输出</span>';
      if (s.output) {
        const t = s.output.title||'', b = (s.output.body||'').substring(0,150);
        boxHtml = `<div class="rl-box"><div class="rl-box-lbl">AI 输出</div>${t?'<div class="rl-fld"><span>标题</span><span>'+esc(t)+'</span></div>':''}${b?'<div class="rl-fld"><span>内容</span><span>'+esc(b)+(s.output.body&&s.output.body.length>150?'...':'')+'</span></div>':''}</div>`;
      }
      boxHtml += _renderDebugSection(s.debug);
    } else if (s.step===3) {
      const urls = (s.push_urls||[]).map(u=>'<code>'+esc(u)+'</code>').join(', ');
      detail = `推送地址: ${urls}`;
      detail += `<br>设备数量: <strong>${s.device_count||0}</strong>`;
      if (s.payload) {
        let rows = '';
        for (const [k,v] of Object.entries(s.payload)) {
          if (v!==null&&v!==undefined&&v!=='') {
            const sv = String(v);
            rows += `<div class="rl-fld"><span>${esc(k)}</span><span>${esc(sv.length>200?sv.substring(0,200)+'...':sv)}</span></div>`;
          }
        }
        if (rows) boxHtml = `<div class="rl-box"><div class="rl-box-lbl">推送载荷</div>${rows}</div>`;
      }
    } else {
      detail = src;
      boxHtml = _renderDebugSection(s.debug);
    }
    items += `<div class="rl-step"><div class="rl-dot">${num}</div><div class="rl-cnt"><div class="rl-ttl">Step ${num}：${esc(s.name||'')}</div><div class="rl-dtl">${detail}</div>${boxHtml}</div></div>`;
  }
  return `<details class="rl-details" style="margin-top:1rem;border-top:1px solid #eee;padding-top:.75rem"><summary style="cursor:pointer;font-size:.85rem;font-weight:500;color:#1a73e8;list-style:none;user-select:none">▶ 查看 AI 传递过程（${steps.length} 步）</summary><div style="margin-top:.75rem">${items}</div></details>`;
}

/* ---- Messages ---- */
let _userKeyMap = {};
async function _buildUserKeyMap() {
  try {
    const [ur, gr] = await Promise.all([api('/users'), api('/groups')]);
    const users = ur.data||{};
    const groups = gr.data||{};
    _userKeyMap = {};
    for (const [uid, u] of Object.entries(users)) {
      if (u.aibark_key) _userKeyMap[u.aibark_key] = { display: u.nickname ? `${u.nickname} (${uid})` : uid, type: 'user' };
    }
    for (const [gname, g] of Object.entries(groups)) {
      if (g.aibark_group_key) _userKeyMap[g.aibark_group_key] = { display: gname, type: 'group' };
    }
  } catch(e) {}
}
function _recipientTag(userKey) {
  if (!userKey) return '';
  const info = _userKeyMap[userKey];
  const label = info ? info.display : userKey;
  const icon = info?.type === 'group' ? '👥 ' : '👤 ';
  const bg = info?.type === 'group' ? '#fff3cd' : '#e8f4fd';
  const color = info?.type === 'group' ? '#856404' : '#0c5460';
  return `<span class="tag" style="background:${bg};color:${color}" title="${esc(userKey)}">${icon}${esc(label)}</span>`;
}
async function loadMessages() {
  await _buildUserKeyMap();
  const uk = document.getElementById('msgUserFilter').value;
  const lim = document.getElementById('msgLimit').value||50;
  let url = '/messages?limit='+lim;
  if (uk) url += '&user_key='+encodeURIComponent(uk);
  const r = await api(url);
  const msgs = r.data||[];
  const el = document.getElementById('messagesDisplay');
  // Reset batch selection state
  const saEl = document.getElementById('msgSelectAll');
  if (saEl) { saEl.checked = false; saEl.indeterminate = false; }
  document.getElementById('batchDeleteBtn').style.display = 'none';
  document.getElementById('batchCount').textContent = '0';
  if (!msgs.length) { el.innerHTML='<p style="color:#888">暂无消息</p>'; return; }
  let h='';
  for (const m of msgs) {
    const aiTag = m.ai_processed ? '<span class="tag" style="background:#d4edda;color:#155724">AI</span>' : '<span class="tag" style="background:#f8d7da;color:#721c24">原文</span>';
    const statusTag = _statusTag(m.status, m.push_status);
    const unreadTag = !m.is_read ? '<span class="tag" style="background:#ff4444;color:#fff;font-size:.72rem">未读</span>' : '';
    const ts = m.created_at ? new Date(m.created_at*1000).toLocaleString('zh-CN') : '';
    const modelTags = m.model_used ? m.model_used.split(', ').map(p=>`<span class="tag" style="background:#f0f0f0;color:#555;font-family:monospace;font-size:.72rem">${esc(p.trim())}</span>`).join('') : '';
    const recipientTag = _recipientTag(m.user_key);
    const mid = esc(m.id);
    h+=`<div class="msg-item" data-id="${mid}" onclick="showMsgDetail('${mid}')">
      <div style="display:flex;align-items:flex-start;gap:8px">
        <div onclick="event.stopPropagation()" style="padding-top:3px;flex-shrink:0"><input type="checkbox" class="msg-check" value="${mid}" onchange="onMsgCheckChange()" style="width:15px;height:15px;cursor:pointer"></div>
        <div style="flex:1;min-width:0">
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">${unreadTag}${aiTag}${statusTag}${recipientTag}<span class="tag">${esc(m.group_name||'-')}</span>${modelTags}<span class="msg-title" style="flex:1">${esc(m.title||m.original_title||'(无标题)')}</span><span style="color:#999;font-size:.78rem">${ts}</span></div>
          <div class="msg-body" style="margin-top:4px">${esc((m.body||m.original_body||'').substring(0,120))}${(m.body||m.original_body||'').length>120?'...':''}</div>
          <div style="margin-top:6px;display:flex;gap:4px;justify-content:flex-end" onclick="event.stopPropagation()">
            <button class="btn-sm" onclick="resendMsg('${mid}')" title="重新处理并推送">重发</button>
            <button class="btn-sm" onclick="showEditMsg('${mid}')" title="编辑后重新处理">编辑</button>
            <button class="btn-sm" onclick="recallMsg('${mid}')" title="从 Bark 通知中心召回">召回</button>
            <button class="btn-sm danger" onclick="deleteMsgRecord('${mid}')" title="删除记录">删除</button>
          </div>
        </div>
      </div></div>`;
  }
  el.innerHTML=h;
}
async function resendMsg(msgId) {
  if (!confirm('重新将此消息加入 AI 处理队列并推送？')) return;
  const r = await fetch(API+'/queue/retry/'+msgId,{method:'POST',headers:{'Authorization':'Bearer '+TOKEN}});
  const d = await r.json();
  toast(d.message||'已加入重发队列'); loadMessages();
}
async function recallMsg(msgId) {
  if (!confirm('确定从 Bark 通知中心召回此条推送？')) return;
  const r = await fetch(API+'/queue/recall/'+msgId,{method:'POST',headers:{'Authorization':'Bearer '+TOKEN}});
  const d = await r.json();
  toast(d.message||(d.code===200?'已召回':'召回失败'), d.code!==200);
  if (d.code===200) loadMessages();
}
async function deleteMsgRecord(msgId) {
  if (!confirm('确定删除此消息记录？此操作不可恢复。')) return;
  await fetch(API+'/queue/'+msgId,{method:'DELETE',headers:{'Authorization':'Bearer '+TOKEN}});
  toast('已删除'); loadMessages();
}
function toggleSelectAll(cb) {
  document.querySelectorAll('.msg-check').forEach(c => { c.checked = cb.checked; });
  _updateBatchBar();
}
function onMsgCheckChange() {
  const all = document.querySelectorAll('.msg-check');
  const checked = document.querySelectorAll('.msg-check:checked');
  const sa = document.getElementById('msgSelectAll');
  if (sa) {
    sa.checked = checked.length === all.length && all.length > 0;
    sa.indeterminate = checked.length > 0 && checked.length < all.length;
  }
  _updateBatchBar();
}
function _updateBatchBar() {
  const n = document.querySelectorAll('.msg-check:checked').length;
  document.getElementById('batchCount').textContent = n;
  document.getElementById('batchDeleteBtn').style.display = n > 0 ? '' : 'none';
}
async function batchDeleteSelected() {
  const ids = [...document.querySelectorAll('.msg-check:checked')].map(c => c.value);
  if (!ids.length) return;
  if (!confirm(`确定删除选中的 ${ids.length} 条消息记录？此操作不可恢复。`)) return;
  const r = await fetch(API+'/queue/batch', {
    method: 'DELETE',
    headers: {'Authorization': 'Bearer '+TOKEN, 'Content-Type': 'application/json'},
    body: JSON.stringify({ids}),
  });
  const d = await r.json();
  toast(d.message || `已删除 ${ids.length} 条`);
  loadMessages();
}
function showEditMsg(msgId) {
  fetch('/message/'+msgId,{headers:{'Accept':'application/json'}}).then(r=>r.json()).then(data=>{
    if (data.code!==200) { toast('消息不存在',true); return; }
    const m = data.data;
    const hasBarkId = !!(m.bark_message_id);
    openModal(`<h3>编辑消息</h3>
      <div class="form-row"><label>标题</label><input type="text" id="em2-title" value="${esc(m.original_title||m.title||'')}"></div>
      <div class="form-row"><label>内容</label><textarea id="em2-body" rows="5">${esc(m.original_body||m.body||'')}</textarea></div>
      <div class="form-row"><label>分组名</label><input type="text" id="em2-group" value="${esc(m.group_name||'')}" placeholder="留空自动路由"></div>
      ${hasBarkId ? '<div class="form-row"><label></label><label><input type="checkbox" id="em2-update-to-bark"> 更新到 Bark（使用已保存的 Bark ID）</label></div>' : ''}
      <div class="modal-actions">
        <button class="btn-secondary" onclick="closeModal()">取消</button>
        <button class="btn-warning" onclick="doEditMsg('${esc(msgId)}','skip')">修改后直接推送</button>
        <button class="btn-primary" onclick="doEditMsg('${esc(msgId)}','requeue')">修改后重新排队</button>
      </div>`);
  }).catch(()=>toast('加载失败',true));
}
async function doEditMsg(msgId, action) {
  const eb = document.getElementById('em2-update-to-bark');
  const body = {
    title: document.getElementById('em2-title').value.trim(),
    body: document.getElementById('em2-body').value.trim(),
    group_name: document.getElementById('em2-group').value.trim() || undefined,
    action: action,
    update_to_bark: !!(eb && eb.checked),
  };
  const r = await fetch(API+'/queue/edit/'+msgId,{method:'POST',headers:{'Authorization':'Bearer '+TOKEN,'Content-Type':'application/json'},body:JSON.stringify(body)});
  const d = await r.json();
  closeModal(); toast(d.message||'已完成'); loadMessages();
}
function showMsgDetail(msgId) {
  const _msgId = msgId;
  fetch('/message/'+_msgId,{headers:{'Accept':'application/json'}}).then(r=>r.json()).then(data=>{
    if (data.code!==200) { toast('消息不存在',true); return; }
    const m = data.data;
    const ts = m.created_at ? new Date(m.created_at*1000).toLocaleString('zh-CN') : '';
    let paramsHtml = '';
    if (m.bark_params) {
      try {
        const bp = typeof m.bark_params==='string' ? JSON.parse(m.bark_params) : m.bark_params;
        const entries = Object.entries(bp).filter(([k,v])=>v!==null&&v!=='');
        if (entries.length) {
          paramsHtml='<div style="margin-top:1rem"><h4 style="font-size:.9rem;color:#666;margin-bottom:.5rem">Bark 推送参数</h4><table style="font-size:.82rem">';
          for (const [k,v] of entries) paramsHtml+=`<tr><td style="padding:2px 8px;color:#888">${esc(k)}</td><td style="padding:2px 8px">${esc(String(v))}</td></tr>`;
          paramsHtml+='</table></div>';
        }
      } catch(e){}
    }
    let origHtml='';
    if (m.ai_processed&&(m.original_title||m.original_body)) {
      origHtml=`<div style="margin-top:1rem;padding-top:.75rem;border-top:1px solid #eee"><h4 style="font-size:.9rem;color:#888;margin-bottom:.5rem">原始消息</h4>${m.original_title?'<p><strong>'+esc(m.original_title)+'</strong></p>':''}<p style="color:#666">${esc(m.original_body||'')}</p></div>`;
    }
    const modelTagsDetail = m.model_used ? m.model_used.split(', ').map(p=>`<span class="tag" style="background:#f0f0f0;color:#555;font-family:monospace;font-size:.78rem">${esc(p.trim())}</span>`).join('') : '';
    const readTag = m.is_read ? '<span class="tag" style="background:#d4edda;color:#155724;font-size:.75rem">已读</span>' : '<span class="tag" style="background:#ff4444;color:#fff;font-size:.75rem">未读</span>';
    const recipientDetail = _recipientTag(m.user_key);
    // Build relay steps timeline
    let relayHtml = '';
    try {
      const ctx = typeof m.processing_context==='string' ? JSON.parse(m.processing_context) : (m.processing_context||{});
      const steps = ctx.relay_steps||[];
      if (steps.length) relayHtml = _renderRelaySteps(steps);
    } catch(e) {}
    openModal(`<div style="display:flex;gap:6px;margin-bottom:.75rem;flex-wrap:wrap;align-items:center">
        ${recipientDetail}<span class="tag">${esc(m.group_name||'-')}</span>
        <span class="tag" style="background:${m.ai_processed?'#d4edda':'#f8d7da'};color:${m.ai_processed?'#155724':'#721c24'}">${m.ai_processed?'AI 处理':'原文透传'}</span>
        ${modelTagsDetail}${readTag}<span style="color:#999;font-size:.82rem;margin-left:auto">${ts}</span></div>
      <h3 style="margin-bottom:.5rem">${esc(m.title||'(无标题)')}</h3>
      ${m.subtitle?'<p style="color:#666;margin-bottom:.5rem">'+esc(m.subtitle)+'</p>':''}
      <div style="line-height:1.6;white-space:pre-wrap">${esc(m.body||'')}</div>${paramsHtml}${origHtml}${relayHtml}
      <div class="modal-actions">
        <button class="btn-secondary" onclick="closeModal()">关闭</button>
        <button class="btn-warning" onclick="closeModal();showEditMsg('${esc(_msgId)}')">编辑</button>
        <button class="btn-primary" onclick="closeModal();resendMsg('${esc(_msgId)}')">重发</button>
      </div>`);
  }).catch(e=>toast('加载失败',true));
}

/* ---- Compose ---- */
let _composeUsersCache = {}, _composeGroupsCache = {};
async function loadCompose() {
  const [ur, gr] = await Promise.all([api('/users'), api('/groups')]);
  _composeUsersCache = ur.data||{};
  _composeGroupsCache = gr.data||{};
  onComposeTypeChange();
}
function onComposeTypeChange() {
  const type = document.getElementById('cmp-type').value;
  const selectRow = document.getElementById('cmp-select-row');
  const deviceRow = document.getElementById('cmp-device-row');
  const sel = document.getElementById('cmp-recipient-select');
  const lbl = document.getElementById('cmp-select-label');
  if (type === 'device') { selectRow.style.display='none'; deviceRow.style.display=''; return; }
  selectRow.style.display=''; deviceRow.style.display='none';
  if (type === 'user') {
    lbl.textContent = '选择用户';
    let h = '<option value="">-- 请选择 --</option>';
    for (const [uid, u] of Object.entries(_composeUsersCache)) {
      const label = u.nickname ? `${u.nickname} (${uid})` : uid;
      h += `<option value="${esc(u.aibark_key||'')}">${esc(label)}</option>`;
    }
    sel.innerHTML = h;
  } else {
    lbl.textContent = '选择用户组';
    let h = '<option value="">-- 请选择 --</option>';
    for (const [gname, g] of Object.entries(_composeGroupsCache)) {
      h += `<option value="${esc(g.aibark_group_key||g.aibark_key||'')}">${esc(gname)}</option>`;
    }
    sel.innerHTML = h;
  }
}
async function doCompose() {
  const type = document.getElementById('cmp-type').value;
  let recipientKey = '';
  if (type === 'device') {
    recipientKey = document.getElementById('cmp-device-key').value.trim();
  } else {
    recipientKey = document.getElementById('cmp-recipient-select').value;
  }
  if (!recipientKey) { toast('请选择收件人', true); return; }
  const title = document.getElementById('cmp-title').value.trim();
  const body = document.getElementById('cmp-body').value.trim();
  if (!body && !title) { toast('消息内容不能为空', true); return; }
  const group = document.getElementById('cmp-group').value.trim();
  const useAi = document.getElementById('cmp-ai').value === '1';
  const resultEl = document.getElementById('cmp-result');
  resultEl.textContent = '发送中…';
  resultEl.style.color = '#888';
  try {
    const r = await fetch(API+'/send', {
      method: 'POST',
      headers: {'Authorization': 'Bearer '+TOKEN, 'Content-Type': 'application/json'},
      body: JSON.stringify({recipient_key: recipientKey, title, body, group: group||undefined, ai: useAi}),
    });
    const d = await r.json();
    if (d.code === 200) {
      resultEl.textContent = `✓ 已发送 (ID: ${d.data?.id||''})`;
      resultEl.style.color = '#27ae60';
      document.getElementById('cmp-body').value = '';
      document.getElementById('cmp-title').value = '';
    } else {
      resultEl.textContent = `✗ ${d.message||'发送失败'}`;
      resultEl.style.color = '#dc3545';
    }
  } catch(e) {
    resultEl.textContent = '✗ 网络错误';
    resultEl.style.color = '#dc3545';
  }
}

/* ---- Settings ---- */
async function loadSettings() {
  try {
    const r=await api('/settings'); const d=r.data||{};
    document.getElementById('set-server-url').value=d.server_url||'';
    document.getElementById('set-bark-server').value=d.bark_server||'';
    document.getElementById('set-admin-key').textContent=d.admin_key||'-';
    document.getElementById('set-ts-site-key').value=d.turnstile_site_key||'';
    document.getElementById('set-ts-secret-key').value=d.turnstile_secret_key==='***'?'***':'';
    document.getElementById('set-ts-secret-key').placeholder=d.turnstile_secret_key==='***'?'已配置（留空不修改）':'0x...';
  } catch(e){ toast('加载失败',true); }
}
async function saveSettings() {
  const su=document.getElementById('set-server-url').value.trim(), bs=document.getElementById('set-bark-server').value.trim();
  if (!su||!bs) { toast('请填写完整',true); return; }
  const r=await fetch(API+'/settings',{method:'POST',headers:{'Authorization':'Bearer '+TOKEN,'Content-Type':'application/json'},body:JSON.stringify({server_url:su,bark_server:bs})});
  const d=await r.json();
  if (d.code===200) toast('已保存'); else toast(d.message||'失败',true);
}
async function saveTurnstile() {
  const sk=document.getElementById('set-ts-site-key').value.trim();
  const sec=document.getElementById('set-ts-secret-key').value.trim();
  const payload={turnstile_site_key:sk};
  if (sec && sec!=='***') payload.turnstile_secret_key=sec;
  const r=await fetch(API+'/settings',{method:'POST',headers:{'Authorization':'Bearer '+TOKEN,'Content-Type':'application/json'},body:JSON.stringify(payload)});
  const d=await r.json();
  if (d.code===200) toast('验证码配置已保存'); else toast(d.message||'保存失败',true);
}

(async function(){ if(TOKEN){ try{await api('/users');showApp();}catch(e){doLogout();} } })();
</script>
</body>
</html>"""


@router.get("/admin/dashboard")
async def admin_dashboard():
    return HTMLResponse(DASHBOARD_HTML)
