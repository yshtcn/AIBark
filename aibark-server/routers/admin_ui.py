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

/* Login */
.login-wrap{display:flex;align-items:center;justify-content:center;min-height:100vh}
.login-box{background:#fff;padding:2.5rem;border-radius:16px;box-shadow:0 4px 20px rgba(0,0,0,.08);width:380px;text-align:center}
.login-box h1{color:#1a73e8;margin-bottom:.3rem}
.login-box p{color:#888;font-size:.85rem;margin-bottom:1.5rem}
.login-box input{width:100%;padding:10px 14px;border:1px solid #ddd;border-radius:8px;font-size:.95rem;
  font-family:monospace;margin-bottom:1rem}
.login-box input:focus{outline:none;border-color:#1a73e8;box-shadow:0 0 0 2px rgba(26,115,232,.15)}
.login-box .btn{width:100%;padding:10px;background:#1a73e8;color:#fff;border:none;border-radius:8px;
  font-size:1rem;cursor:pointer;font-weight:500}
.login-box .btn:hover{background:#1557b0}
.login-box .err{color:#dc3545;font-size:.85rem;margin-top:.5rem;display:none}

/* Layout */
.app{display:none}
.topbar{background:#1a73e8;color:#fff;padding:0 1.5rem;display:flex;align-items:center;height:52px;
  position:sticky;top:0;z-index:100;box-shadow:0 2px 8px rgba(0,0,0,.12)}
.topbar h1{font-size:1.1rem;flex:1}
.topbar .btn-logout{background:rgba(255,255,255,.15);color:#fff;border:none;padding:6px 16px;
  border-radius:6px;cursor:pointer;font-size:.85rem}
.topbar .btn-logout:hover{background:rgba(255,255,255,.25)}

.main-layout{display:flex;min-height:calc(100vh - 52px)}
.sidebar{width:200px;background:#fff;border-right:1px solid #e8e8e8;padding:.75rem 0}
.sidebar .nav-item{display:block;padding:10px 1.5rem;color:#555;cursor:pointer;font-size:.9rem;
  border-left:3px solid transparent;transition:all .15s}
.sidebar .nav-item:hover{background:#f5f7ff;color:#1a73e8}
.sidebar .nav-item.active{background:#e8f0fe;color:#1a73e8;border-left-color:#1a73e8;font-weight:500}
.content{flex:1;padding:1.5rem 2rem;max-width:960px}

/* Panels */
.panel{display:none}
.panel.active{display:block}
.panel h2{font-size:1.2rem;color:#333;margin-bottom:1rem;padding-bottom:.5rem;border-bottom:2px solid #e8e8e8}
.card{background:#fff;border-radius:10px;padding:1.25rem 1.5rem;box-shadow:0 1px 4px rgba(0,0,0,.06);margin-bottom:1rem}
.card h3{font-size:.95rem;color:#1a73e8;margin-bottom:.75rem}

/* Table */
table{width:100%;border-collapse:collapse;font-size:.88rem}
th{background:#f8f9fa;padding:8px 12px;text-align:left;font-weight:500;color:#666;border-bottom:2px solid #e8e8e8}
td{padding:8px 12px;border-bottom:1px solid #f0f0f0;vertical-align:top}
tr:hover td{background:#fafbff}

/* Buttons */
.btn-sm{padding:4px 12px;border:1px solid #ddd;border-radius:4px;background:#fff;cursor:pointer;font-size:.8rem}
.btn-sm:hover{background:#f5f5f5}
.btn-sm.danger{color:#dc3545;border-color:#dc3545}
.btn-sm.danger:hover{background:#dc3545;color:#fff}
.btn-primary{padding:8px 20px;background:#1a73e8;color:#fff;border:none;border-radius:6px;cursor:pointer;font-size:.9rem}
.btn-primary:hover{background:#1557b0}
.btn-secondary{padding:8px 20px;background:#6c757d;color:#fff;border:none;border-radius:6px;cursor:pointer;font-size:.9rem}
.btn-secondary:hover{background:#565e64}

/* Forms */
.form-row{margin-bottom:.75rem}
.form-row label{display:block;font-weight:500;margin-bottom:3px;font-size:.85rem}
.form-row input,.form-row textarea,.form-row select{width:100%;padding:7px 10px;border:1px solid #ddd;
  border-radius:6px;font-size:.88rem;font-family:inherit}
.form-row textarea{font-family:monospace;min-height:100px;resize:vertical}
.form-row input:focus,.form-row textarea:focus{outline:none;border-color:#1a73e8}
.form-row .hint{color:#999;font-size:.78rem;margin-top:2px}

/* Modal */
.modal-bg{display:none;position:fixed;inset:0;background:rgba(0,0,0,.35);z-index:200;
  align-items:center;justify-content:center}
.modal-bg.show{display:flex}
.modal{background:#fff;border-radius:12px;padding:1.5rem 2rem;min-width:420px;max-width:600px;
  max-height:80vh;overflow-y:auto;box-shadow:0 8px 30px rgba(0,0,0,.15)}
.modal h3{margin-bottom:1rem;color:#1a73e8}
.modal-actions{display:flex;gap:8px;justify-content:flex-end;margin-top:1.25rem}

/* JSON editor */
.json-editor{width:100%;min-height:300px;font-family:monospace;font-size:.85rem;line-height:1.4;
  padding:12px;border:1px solid #ddd;border-radius:8px;resize:vertical}
.json-editor:focus{outline:none;border-color:#1a73e8}

.tag{display:inline-block;background:#e8f0fe;color:#1a73e8;padding:2px 8px;border-radius:10px;font-size:.78rem;margin:1px 2px}
.key-display{font-family:monospace;background:#f8f9fa;padding:2px 6px;border-radius:4px;font-size:.82rem}

/* Status */
.toast{position:fixed;bottom:24px;right:24px;background:#28a745;color:#fff;padding:10px 20px;
  border-radius:8px;font-size:.9rem;display:none;z-index:300;box-shadow:0 4px 12px rgba(0,0,0,.15)}
.toast.error{background:#dc3545}
.toast.show{display:block;animation:fadeInUp .3s}
@keyframes fadeInUp{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:translateY(0)}}

/* Messages */
.msg-item{border-bottom:1px solid #f0f0f0;padding:10px 0}
.msg-item:last-child{border-bottom:none}
.msg-title{font-weight:500;margin-bottom:3px}
.msg-body{color:#666;font-size:.85rem}
.msg-meta{color:#999;font-size:.78rem;margin-top:4px}
</style>
</head>
<body>

<!-- LOGIN -->
<div class="login-wrap" id="loginPage">
  <div class="login-box">
    <h1>AIBark</h1>
    <p>管理后台</p>
    <input type="password" id="keyInput" placeholder="输入管理员密钥 (admin_key)" autofocus>
    <button class="btn" onclick="doLogin()">登录</button>
    <div class="err" id="loginErr">密钥错误，请重试</div>
  </div>
</div>

<!-- APP -->
<div class="app" id="appPage">
  <div class="topbar">
    <h1>AIBark 管理后台</h1>
    <button class="btn-logout" onclick="doLogout()">退出登录</button>
  </div>
  <div class="main-layout">
    <div class="sidebar">
      <div class="nav-item active" data-panel="overview">概览</div>
      <div class="nav-item" data-panel="users">用户管理</div>
      <div class="nav-item" data-panel="groups">消息组</div>
      <div class="nav-item" data-panel="prompts">提示词</div>
      <div class="nav-item" data-panel="models">AI 模型</div>
      <div class="nav-item" data-panel="messages">消息记录</div>
      <div class="nav-item" data-panel="settings">系统设置</div>
    </div>
    <div class="content">

      <!-- Overview -->
      <div class="panel active" id="panel-overview">
        <h2>概览</h2>
        <div class="card">
          <h3>系统状态</h3>
          <table>
            <tr><td style="width:140px;font-weight:500">服务状态</td><td id="ov-status">-</td></tr>
            <tr><td style="font-weight:500">用户数</td><td id="ov-users">-</td></tr>
            <tr><td style="font-weight:500">消息组</td><td id="ov-groups">-</td></tr>
            <tr><td style="font-weight:500">消息总数</td><td id="ov-messages">-</td></tr>
          </table>
        </div>
      </div>

      <!-- Users -->
      <div class="panel" id="panel-users">
        <h2>用户管理</h2>
        <div style="margin-bottom:1rem">
          <button class="btn-primary" onclick="showAddUser()">+ 添加用户</button>
          <button class="btn-secondary" onclick="editUsersJson()" style="margin-left:8px">编辑 JSON</button>
        </div>
        <div class="card">
          <table>
            <thead><tr><th>ID</th><th>昵称</th><th>AIBark Key</th><th>设备数</th><th>标签</th><th>操作</th></tr></thead>
            <tbody id="usersTable"></tbody>
          </table>
        </div>
      </div>

      <!-- Groups -->
      <div class="panel" id="panel-groups">
        <h2>消息组</h2>
        <div style="margin-bottom:1rem">
          <button class="btn-secondary" onclick="editGroupsJson()">编辑 JSON</button>
        </div>
        <div class="card">
          <table>
            <thead><tr><th>组 Key</th><th>名称</th><th>成员用户</th></tr></thead>
            <tbody id="groupsTable"></tbody>
          </table>
        </div>
      </div>

      <!-- Prompts -->
      <div class="panel" id="panel-prompts">
        <h2>提示词配置</h2>
        <div style="margin-bottom:1rem">
          <button class="btn-secondary" onclick="editPromptsJson()">编辑 JSON</button>
        </div>
        <div class="card" id="promptsDisplay"></div>
      </div>

      <!-- Models -->
      <div class="panel" id="panel-models">
        <h2>AI 模型配置</h2>
        <div style="margin-bottom:1rem">
          <button class="btn-secondary" onclick="editModelsJson()">编辑 JSON</button>
        </div>
        <div class="card">
          <table>
            <thead><tr><th>别名</th><th>模型</th><th>类型</th><th>API 地址</th></tr></thead>
            <tbody id="modelsTable"></tbody>
          </table>
        </div>
        <div class="card" id="modelGroupsDisplay"></div>
      </div>

      <!-- Messages -->
      <div class="panel" id="panel-messages">
        <h2>消息记录</h2>
        <div style="margin-bottom:1rem;display:flex;gap:8px;align-items:center">
          <select id="msgUserFilter" style="padding:6px 10px;border:1px solid #ddd;border-radius:6px">
            <option value="">全部用户</option>
          </select>
          <input type="number" id="msgLimit" value="50" min="1" max="500" style="width:80px;padding:6px 10px;border:1px solid #ddd;border-radius:6px">
          <button class="btn-sm" onclick="loadMessages()">查询</button>
        </div>
        <div class="card" id="messagesDisplay">
          <p style="color:#888">点击查询加载消息</p>
        </div>
      </div>

      <!-- Settings -->
      <div class="panel" id="panel-settings">
        <h2>系统设置</h2>
        <div class="card">
          <h3>服务端配置</h3>
          <div class="form-row">
            <label>AIBark 服务端外网地址</label>
            <input type="text" id="set-server-url">
          </div>
          <div class="form-row">
            <label>Bark 服务端地址</label>
            <input type="text" id="set-bark-server">
          </div>
          <div style="margin-top:1rem">
            <button class="btn-primary" onclick="saveSettings()">保存设置</button>
          </div>
        </div>
        <div class="card">
          <h3>管理员密钥</h3>
          <p style="font-size:.85rem;color:#666;margin-bottom:.5rem">当前密钥：</p>
          <div class="key-display" id="set-admin-key" style="padding:8px 12px;font-size:1rem">-</div>
          <p style="font-size:.8rem;color:#999;margin-top:.5rem">如需更换密钥，请直接编辑 config/admin.json</p>
        </div>
      </div>

    </div>
  </div>
</div>

<!-- Modal -->
<div class="modal-bg" id="modalBg" onclick="if(event.target===this)closeModal()">
  <div class="modal" id="modalContent"></div>
</div>

<!-- Toast -->
<div class="toast" id="toast"></div>

<script>
let TOKEN = localStorage.getItem('aibark_token') || '';
let _usersData = {};

const API = '/admin';

/* ---- Helpers ---- */
async function api(path, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  if (TOKEN) headers['Authorization'] = 'Bearer ' + TOKEN;
  const resp = await fetch(API + path, { ...opts, headers });
  if (resp.status === 401) { doLogout(); throw new Error('Unauthorized'); }
  return resp.json();
}

function toast(msg, isError) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.className = 'toast show' + (isError ? ' error' : '');
  setTimeout(() => el.className = 'toast', 2500);
}

function escHtml(s) {
  const d = document.createElement('div');
  d.textContent = s || '';
  return d.innerHTML;
}

/* ---- Auth ---- */
async function doLogin() {
  const key = document.getElementById('keyInput').value.trim();
  if (!key) return;
  try {
    const r = await fetch(API + '/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ admin_key: key }),
    });
    const data = await r.json();
    if (data.token) {
      TOKEN = data.token;
      localStorage.setItem('aibark_token', TOKEN);
      showApp();
    } else {
      document.getElementById('loginErr').style.display = 'block';
    }
  } catch(e) {
    document.getElementById('loginErr').style.display = 'block';
  }
}

function doLogout() {
  if (TOKEN) fetch(API + '/logout', { method: 'POST', headers: { 'Authorization': 'Bearer ' + TOKEN } }).catch(() => {});
  TOKEN = '';
  localStorage.removeItem('aibark_token');
  document.getElementById('appPage').style.display = 'none';
  document.getElementById('loginPage').style.display = 'flex';
  document.getElementById('keyInput').value = '';
}

document.getElementById('keyInput').addEventListener('keydown', e => {
  if (e.key === 'Enter') doLogin();
});

/* ---- Navigation ---- */
document.querySelectorAll('.nav-item').forEach(item => {
  item.addEventListener('click', () => {
    document.querySelectorAll('.nav-item').forEach(n => n.classList.remove('active'));
    document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
    item.classList.add('active');
    document.getElementById('panel-' + item.dataset.panel).classList.add('active');
    const loaders = { overview: loadOverview, users: loadUsers, groups: loadGroups,
                      prompts: loadPrompts, models: loadModels, messages: loadMessages,
                      settings: loadSettings };
    const fn = loaders[item.dataset.panel];
    if (fn) fn();
  });
});

/* ---- App Entry ---- */
async function showApp() {
  document.getElementById('loginPage').style.display = 'none';
  document.getElementById('appPage').style.display = 'block';
  try {
    await loadOverview();
  } catch(e) {
    doLogout();
  }
}

/* ---- Overview ---- */
async function loadOverview() {
  const [users, groups, msgs] = await Promise.all([
    api('/users'), api('/groups'), api('/messages?limit=1')
  ]);
  document.getElementById('ov-status').textContent = '运行中';
  document.getElementById('ov-users').textContent = Object.keys(users.data || {}).length;
  document.getElementById('ov-groups').textContent = Object.keys(groups.data || {}).length;
  document.getElementById('ov-messages').textContent = (msgs.count !== undefined) ? msgs.count + '+' : '-';
}

/* ---- Users ---- */
async function loadUsers() {
  const r = await api('/users');
  _usersData = r.data || {};
  const tb = document.getElementById('usersTable');
  const msgFilter = document.getElementById('msgUserFilter');
  msgFilter.innerHTML = '<option value="">全部用户</option>';
  if (!Object.keys(_usersData).length) {
    tb.innerHTML = '<tr><td colspan="6" style="text-align:center;color:#888">暂无用户</td></tr>';
    return;
  }
  let html = '';
  for (const [uid, u] of Object.entries(_usersData)) {
    const tags = (u.tag || []).map(t => `<span class="tag">${escHtml(t)}</span>`).join('');
    html += `<tr>
      <td><code>${escHtml(uid)}</code></td>
      <td>${escHtml(u.nickname)}</td>
      <td><span class="key-display">${escHtml(u.aibark_key)}</span></td>
      <td>${(u.bark_url || []).length}</td>
      <td>${tags || '-'}</td>
      <td><button class="btn-sm danger" onclick="deleteUser('${escHtml(uid)}')">删除</button></td>
    </tr>`;
    msgFilter.innerHTML += `<option value="${escHtml(u.aibark_key)}">${escHtml(u.nickname)}</option>`;
  }
  tb.innerHTML = html;
}

function showAddUser() {
  openModal(`
    <h3>添加用户</h3>
    <div class="form-row"><label>用户 ID（英文，唯一）</label><input type="text" id="nu-id" placeholder="例如：dad"></div>
    <div class="form-row"><label>昵称</label><input type="text" id="nu-nick" placeholder="例如：爸爸的手机"></div>
    <div class="form-row"><label>Bark 推送地址（每行一个）</label><textarea id="nu-urls" placeholder="https://api.day.app/device_key_1"></textarea></div>
    <div class="modal-actions">
      <button class="btn-secondary" onclick="closeModal()">取消</button>
      <button class="btn-primary" onclick="doAddUser()">添加</button>
    </div>
  `);
}

async function doAddUser() {
  const uid = document.getElementById('nu-id').value.trim();
  const nick = document.getElementById('nu-nick').value.trim();
  const urls = document.getElementById('nu-urls').value.trim().split('\n').filter(s => s.trim());
  if (!uid || !nick || !urls.length) { toast('请填写完整信息', true); return; }

  const key = 'AU_' + Math.random().toString(36).substring(2, 14);
  const full = await api('/users');
  const data = full.data || {};

  if (data[uid]) { toast('用户 ID 已存在', true); return; }

  const resp = await fetch(API + '/users', {
    method: 'POST',
    headers: { 'Authorization': 'Bearer ' + TOKEN, 'Content-Type': 'application/json' },
    body: JSON.stringify({
      ...data,
      [uid]: { aibark_key: key, sk: '', bark_url: urls, nickname: nick, tag: [],
               default_Router: '', default_MessageHandler: '', oauth2: {} }
    }),
  });
  const r = await resp.json();
  if (r.code === 200) { closeModal(); toast('用户已添加，Key: ' + key); loadUsers(); }
  else toast(r.message || '添加失败', true);
}

async function deleteUser(uid) {
  if (!confirm('确定删除用户 ' + uid + '？')) return;
  const full = await api('/users');
  const data = { ...full.data };
  delete data[uid];
  await fetch(API + '/users', {
    method: 'POST',
    headers: { 'Authorization': 'Bearer ' + TOKEN, 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
  toast('已删除');
  loadUsers();
}

async function editUsersJson() {
  const full = await api('/users');
  openJsonEditor('用户配置 (JSON)', 'users', full.data);
}

/* ---- Groups ---- */
async function loadGroups() {
  const r = await api('/groups');
  const data = r.data || {};
  const tb = document.getElementById('groupsTable');
  if (!Object.keys(data).length) {
    tb.innerHTML = '<tr><td colspan="3" style="text-align:center;color:#888">暂无组</td></tr>';
    return;
  }
  let html = '';
  for (const [gid, g] of Object.entries(data)) {
    const members = (g.user_ids || []).join(', ');
    html += `<tr><td><span class="key-display">${escHtml(g.aibark_group_key || '')}</span></td>
      <td>${escHtml(gid)}</td><td>${escHtml(members) || '-'}</td></tr>`;
  }
  tb.innerHTML = html;
}

async function editGroupsJson() {
  const full = await api('/groups');
  openJsonEditor('消息组配置 (JSON)', 'groups', full.data);
}

/* ---- Prompts ---- */
async function loadPrompts() {
  const r = await api('/prompts');
  const data = r.data || {};
  const el = document.getElementById('promptsDisplay');
  if (!Object.keys(data).length) {
    el.innerHTML = '<p style="color:#888">暂无提示词配置</p>';
    return;
  }
  let html = '';
  if (data.system_prompt) {
    html += '<h3>系统提示词</h3>';
    html += `<div style="background:#f8f9fa;padding:12px;border-radius:8px;font-size:.85rem;white-space:pre-wrap;max-height:200px;overflow-y:auto;margin-bottom:1rem">${escHtml(data.system_prompt)}</div>`;
  }
  const groups = data.groups || {};
  if (Object.keys(groups).length) {
    html += '<h3>消息分组</h3>';
    for (const [gn, gc] of Object.entries(groups)) {
      html += `<div style="margin:.75rem 0;padding:10px;background:#fafbff;border-radius:8px;border-left:3px solid #1a73e8">
        <strong>${escHtml(gn)}</strong>
        <div style="color:#666;font-size:.85rem;margin-top:4px">${escHtml(gc.description || '')}</div>
        ${gc.keywords && gc.keywords.length ? '<div style="margin-top:4px">' + gc.keywords.map(k => '<span class="tag">' + escHtml(k) + '</span>').join(' ') + '</div>' : ''}
        ${gc.instructions ? '<div style="color:#888;font-size:.82rem;margin-top:4px;font-style:italic">' + escHtml(gc.instructions) + '</div>' : ''}
      </div>`;
    }
  }
  el.innerHTML = html;
}

async function editPromptsJson() {
  const full = await api('/prompts');
  openJsonEditor('提示词配置 (JSON)', 'prompts', full.data);
}

/* ---- Models ---- */
async function loadModels() {
  const r = await api('/models');
  const data = r.data || {};
  const models = data.models || {};
  const tb = document.getElementById('modelsTable');
  let html = '';
  for (const [name, m] of Object.entries(models)) {
    html += `<tr><td>${escHtml(name)}</td><td>${escHtml(m.model)}</td><td>${escHtml(m.API_type)}</td><td style="font-size:.78rem;color:#888">${escHtml(m.url || '-')}</td></tr>`;
  }
  tb.innerHTML = html || '<tr><td colspan="4" style="color:#888;text-align:center">暂无模型</td></tr>';

  const groups = data.model_Group || {};
  const gEl = document.getElementById('modelGroupsDisplay');
  let gHtml = '<h3>模型组</h3>';
  for (const [gn, g] of Object.entries(groups)) {
    gHtml += `<div style="margin:.5rem 0"><strong>${escHtml(gn)}</strong> (${escHtml(g.type)})：${(g.models||[]).map(m=>'<span class="tag">'+escHtml(m)+'</span>').join(' ')}</div>`;
  }
  if (data.default_Router) gHtml += `<div style="margin-top:.75rem;color:#888;font-size:.85rem">默认路由组：<strong>${escHtml(data.default_Router)}</strong> | 默认处理组：<strong>${escHtml(data.default_MessageHandler)}</strong></div>`;
  gEl.innerHTML = gHtml;
}

async function editModelsJson() {
  const r = await api('/models');
  openJsonEditor('AI 模型配置 (JSON)', 'models', r.data);
}

/* ---- Messages ---- */
async function loadMessages() {
  const userKey = document.getElementById('msgUserFilter').value;
  const limit = document.getElementById('msgLimit').value || 50;
  let url = '/messages?limit=' + limit;
  if (userKey) url += '&user_key=' + encodeURIComponent(userKey);
  const r = await api(url);
  const msgs = r.data || [];
  const el = document.getElementById('messagesDisplay');
  if (!msgs.length) { el.innerHTML = '<p style="color:#888">暂无消息</p>'; return; }
  let html = '';
  for (const m of msgs) {
    const aiTag = m.ai_processed ? '<span class="tag" style="background:#d4edda;color:#155724">AI</span>' : '<span class="tag" style="background:#f8d7da;color:#721c24">原文</span>';
    const ts = m.created_at ? new Date(m.created_at * 1000).toLocaleString('zh-CN') : '';
    html += `<div class="msg-item" style="cursor:pointer" onclick="showMsgDetail('${escHtml(m.id)}')">
      <div style="display:flex;align-items:center;gap:6px">
        ${aiTag}<span class="tag">${escHtml(m.group_name || '-')}</span>
        <span class="msg-title" style="flex:1">${escHtml(m.title || '(无标题)')}</span>
        <span style="color:#999;font-size:.78rem">${ts}</span>
      </div>
      <div class="msg-body" style="margin-top:4px">${escHtml((m.body || '').substring(0, 120))}${(m.body||'').length > 120 ? '...' : ''}</div>
      <div class="msg-meta">用户: ${escHtml(m.user_key || '-')}</div>
    </div>`;
  }
  el.innerHTML = html;
}

function showMsgDetail(msgId) {
  fetch('/message/' + msgId, { headers: { 'Accept': 'application/json' } })
    .then(r => r.json())
    .then(data => {
      if (data.code !== 200) { toast('消息不存在', true); return; }
      const m = data.data;
      const ts = m.created_at ? new Date(m.created_at * 1000).toLocaleString('zh-CN') : '';
      const aiTag = m.ai_processed ? 'AI 处理' : '原文透传';
      let paramsHtml = '';
      if (m.bark_params) {
        try {
          const bp = typeof m.bark_params === 'string' ? JSON.parse(m.bark_params) : m.bark_params;
          const entries = Object.entries(bp).filter(([k,v]) => v !== null && v !== '');
          if (entries.length) {
            paramsHtml = '<div style="margin-top:1rem"><h4 style="font-size:.9rem;color:#666;margin-bottom:.5rem">Bark 推送参数</h4><table style="font-size:.82rem">';
            for (const [k, v] of entries) paramsHtml += `<tr><td style="padding:2px 8px;color:#888">${escHtml(k)}</td><td style="padding:2px 8px">${escHtml(String(v))}</td></tr>`;
            paramsHtml += '</table></div>';
          }
        } catch(e) {}
      }
      let origHtml = '';
      if (m.ai_processed && (m.original_title || m.original_body)) {
        origHtml = `<div style="margin-top:1rem;padding-top:.75rem;border-top:1px solid #eee">
          <h4 style="font-size:.9rem;color:#888;margin-bottom:.5rem">原始消息</h4>
          ${m.original_title ? '<p><strong>' + escHtml(m.original_title) + '</strong></p>' : ''}
          <p style="color:#666">${escHtml(m.original_body || '')}</p>
        </div>`;
      }
      openModal(`
        <div style="display:flex;gap:6px;margin-bottom:.75rem">
          <span class="tag">${escHtml(m.group_name || '-')}</span>
          <span class="tag" style="background:${m.ai_processed ? '#d4edda' : '#f8d7da'};color:${m.ai_processed ? '#155724' : '#721c24'}">${aiTag}</span>
          <span style="color:#999;font-size:.82rem;margin-left:auto">${ts}</span>
        </div>
        <h3 style="margin-bottom:.5rem">${escHtml(m.title || '(无标题)')}</h3>
        ${m.subtitle ? '<p style="color:#666;margin-bottom:.5rem">' + escHtml(m.subtitle) + '</p>' : ''}
        <div style="line-height:1.6;white-space:pre-wrap">${escHtml(m.body || '')}</div>
        ${paramsHtml}
        ${origHtml}
        <div class="modal-actions"><button class="btn-secondary" onclick="closeModal()">关闭</button></div>
      `);
    })
    .catch(e => toast('加载失败: ' + e.message, true));
}

/* ---- Settings ---- */
async function loadSettings() {
  try {
    const r = await api('/settings');
    const d = r.data || {};
    document.getElementById('set-server-url').value = d.server_url || '';
    document.getElementById('set-bark-server').value = d.bark_server || '';
    document.getElementById('set-admin-key').textContent = d.admin_key || '-';
  } catch(e) { toast('加载设置失败', true); }
}

async function saveSettings() {
  const serverUrl = document.getElementById('set-server-url').value.trim();
  const barkServer = document.getElementById('set-bark-server').value.trim();
  if (!serverUrl || !barkServer) { toast('请填写完整', true); return; }
  const resp = await fetch(API + '/settings', {
    method: 'POST',
    headers: { 'Authorization': 'Bearer ' + TOKEN, 'Content-Type': 'application/json' },
    body: JSON.stringify({ server_url: serverUrl, bark_server: barkServer }),
  });
  const r = await resp.json();
  if (r.code === 200) toast('设置已保存');
  else toast(r.message || '保存失败', true);
}

/* ---- JSON Editor Modal ---- */
function openJsonEditor(title, configName, data) {
  openModal(`
    <h3>${escHtml(title)}</h3>
    <p style="color:#888;font-size:.82rem;margin-bottom:.75rem">直接编辑 JSON 配置，保存后立即生效</p>
    <textarea class="json-editor" id="jsonEditorArea">${escHtml(JSON.stringify(data, null, 2))}</textarea>
    <div class="modal-actions">
      <button class="btn-secondary" onclick="closeModal()">取消</button>
      <button class="btn-primary" onclick="saveJsonEditor('${configName}')">保存</button>
    </div>
  `);
}

async function saveJsonEditor(configName) {
  const text = document.getElementById('jsonEditorArea').value;
  let parsed;
  try { parsed = JSON.parse(text); } catch(e) { toast('JSON 格式错误: ' + e.message, true); return; }
  const resp = await fetch(API + '/' + configName, {
    method: 'POST',
    headers: { 'Authorization': 'Bearer ' + TOKEN, 'Content-Type': 'application/json' },
    body: JSON.stringify(parsed),
  });
  const r = await resp.json();
  if (r.code === 200) { closeModal(); toast('已保存'); } else toast(r.message || '保存失败', true);
}

/* ---- Modal ---- */
function openModal(html) {
  document.getElementById('modalContent').innerHTML = html;
  document.getElementById('modalBg').classList.add('show');
}
function closeModal() {
  document.getElementById('modalBg').classList.remove('show');
}

/* ---- Init ---- */
(async function init() {
  if (TOKEN) {
    try { await api('/users'); showApp(); } catch(e) { doLogout(); }
  }
})();
</script>
</body>
</html>"""


@router.get("/admin/dashboard")
async def admin_dashboard():
    return HTMLResponse(DASHBOARD_HTML)
