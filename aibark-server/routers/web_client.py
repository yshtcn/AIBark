"""
Web client routes.

Serves a lightweight SPA at /app/{user_key} that acts as a web-based
notification client with:
- Message list grouped by category
- Real-time updates via long-polling
- Browser push notifications via Web Push API + Service Worker
- PWA-ready (manifest + service worker)
"""
import json
import logging
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from core.key_resolver import resolve_key, KeyType

logger = logging.getLogger(__name__)
router = APIRouter()

_db = None
_hub = None
_config_dir = None


def init_deps(db, hub, config_dir=None):
    global _db, _hub, _config_dir
    _db = db
    _hub = hub
    _config_dir = config_dir


# ── Web Push subscription API ──────────────────────────────────────────────

@router.get("/app/{user_key}/vapid-public-key")
async def vapid_public_key(user_key: str):
    """Return the VAPID public key for PushManager.subscribe()."""
    resolved = resolve_key(user_key, _config_dir)
    if resolved["key_type"] == KeyType.DEVICE:
        return JSONResponse({"code": 400, "message": "AU_ or AG_ key required"}, 400)
    try:
        from core.webpush_manager import get_vapid_public_key_b64
        key = get_vapid_public_key_b64(_config_dir)
        return JSONResponse({"code": 200, "vapidPublicKey": key})
    except ImportError:
        return JSONResponse({"code": 500, "message": "cryptography not installed"}, 500)
    except Exception as e:
        logger.exception("Failed to get VAPID key")
        return JSONResponse({"code": 500, "message": str(e)}, 500)


@router.post("/app/{user_key}/push-subscribe")
async def push_subscribe(user_key: str, request: Request):
    """Register a browser push subscription."""
    resolved = resolve_key(user_key, _config_dir)
    if resolved["key_type"] == KeyType.DEVICE:
        return JSONResponse({"code": 400, "message": "AU_ or AG_ key required"}, 400)
    try:
        body = await request.json()
        subscription = body.get("subscription")
        if not subscription or not subscription.get("endpoint"):
            return JSONResponse({"code": 400, "message": "invalid subscription"}, 400)

        from core.webpush_manager import save_subscription
        save_subscription(user_key, subscription, _config_dir)
        return JSONResponse({"code": 200, "message": "subscribed"})
    except Exception as e:
        logger.exception("Push subscribe failed")
        return JSONResponse({"code": 500, "message": str(e)}, 500)


@router.post("/app/{user_key}/push-unsubscribe")
async def push_unsubscribe(user_key: str, request: Request):
    """Unregister a browser push subscription."""
    try:
        body = await request.json()
        endpoint = body.get("endpoint", "")
        if not endpoint:
            return JSONResponse({"code": 400, "message": "missing endpoint"}, 400)

        from core.webpush_manager import remove_subscription
        remove_subscription(user_key, endpoint, _config_dir)
        return JSONResponse({"code": 200, "message": "unsubscribed"})
    except Exception as e:
        return JSONResponse({"code": 500, "message": str(e)}, 500)


# ── Service Worker ─────────────────────────────────────────────────────────

SERVICE_WORKER_JS = r"""
'use strict';

const CACHE_NAME = 'aibark-v1';

self.addEventListener('install', e => { self.skipWaiting(); });
self.addEventListener('activate', e => { e.waitUntil(self.clients.claim()); });

self.addEventListener('push', event => {
  if (!event.data) return;
  let payload;
  try { payload = event.data.json(); } catch(e) { payload = { title: 'AIBark', body: event.data.text() }; }

  const title = payload.title || 'AIBark';
  const options = {
    body: payload.body || '',
    icon: payload.icon || '/app/icon-192.png',
    badge: payload.badge || '/app/icon-192.png',
    tag: payload.tag || payload.msg_id || 'aibark-msg',
    data: { url: payload.url || '', msg_id: payload.msg_id || '' },
    renotify: true,
    requireInteraction: false,
  };
  if (payload.group) options.tag = 'aibark-' + payload.group;

  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener('notificationclick', event => {
  event.notification.close();
  const data = event.notification.data || {};
  const url = data.url || '/';

  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(clients => {
      for (const client of clients) {
        if (client.url.includes('/app/') && 'focus' in client) {
          client.postMessage({ type: 'notification-click', msg_id: data.msg_id });
          return client.focus();
        }
      }
      return self.clients.openWindow(url);
    })
  );
});

self.addEventListener('message', event => {
  if (event.data && event.data.type === 'skip-waiting') self.skipWaiting();
});
"""


@router.get("/app/sw.js")
async def service_worker():
    return HTMLResponse(
        content=SERVICE_WORKER_JS,
        media_type="application/javascript",
        headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"},
    )


# ── PWA Manifest ───────────────────────────────────────────────────────────

@router.get("/app/manifest.json")
async def pwa_manifest():
    manifest = {
        "name": "AIBark",
        "short_name": "AIBark",
        "start_url": "/app/",
        "display": "standalone",
        "background_color": "#f0f2f5",
        "theme_color": "#1a73e8",
        "icons": [
            {"src": "/app/icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "/app/icon-512.png", "sizes": "512x512", "type": "image/png"},
        ],
    }
    return JSONResponse(manifest, headers={"Cache-Control": "public, max-age=3600"})


# ── Simple SVG icons as PNG placeholders ───────────────────────────────────

_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 192 192" width="{size}" height="{size}">
<rect width="{size}" height="{size}" rx="32" fill="#1a73e8"/>
<text x="50%" y="54%" dominant-baseline="middle" text-anchor="middle"
  font-family="Arial,sans-serif" font-weight="bold" font-size="{fs}" fill="white">AB</text>
</svg>"""


@router.get("/app/icon-192.png")
async def icon_192():
    svg = _ICON_SVG.format(size=192, fs=80)
    return HTMLResponse(content=svg, media_type="image/svg+xml",
                        headers={"Cache-Control": "public, max-age=86400"})


@router.get("/app/icon-512.png")
async def icon_512():
    svg = _ICON_SVG.format(size=512, fs=200)
    return HTMLResponse(content=svg, media_type="image/svg+xml",
                        headers={"Cache-Control": "public, max-age=86400"})


# ── Version info ──────────────────────────────────────────────────────────

def _load_version() -> str:
    for base in (Path(__file__).resolve().parent.parent, Path(__file__).resolve().parent):
        vp = base / "version.json"
        if vp.exists():
            try:
                return json.loads(vp.read_text(encoding="utf-8")).get("server", "unknown")
            except Exception:
                pass
    return "unknown"


_APP_VERSION = _load_version()


# ── Main SPA Page ──────────────────────────────────────────────────────────

@router.get("/app/{user_key}")
async def web_client_app(user_key: str):
    """Serve the web client SPA. The user_key is embedded in the page."""
    resolved = resolve_key(user_key, _config_dir)
    if resolved["key_type"] == KeyType.DEVICE:
        return HTMLResponse(
            "<h1>Invalid key</h1><p>Please use your AIBark user key (AU_...) to access this page.</p>",
            status_code=400,
        )

    html = APP_HTML.replace("__USER_KEY__", user_key).replace("__VERSION__", _APP_VERSION)
    return HTMLResponse(html)


# ── SPA HTML ───────────────────────────────────────────────────────────────

APP_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<meta name="theme-color" content="#1a73e8">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<link rel="manifest" href="/app/manifest.json">
<title>AIBark</title>
<style>
:root{
  --primary:#1a73e8;--primary-dark:#1557b0;--bg:#f0f2f5;--card:#fff;
  --text:#333;--text-secondary:#666;--text-muted:#999;--border:#e8e8e8;
  --tag-bg:#e8f0fe;--tag-color:#1a73e8;--success:#27ae60;--danger:#e74c3c;
  --warning:#f39c12;--shadow:0 1px 4px rgba(0,0,0,.06);
  --radius:12px;--safe-bottom:env(safe-area-inset-bottom,0px);
}
@media(prefers-color-scheme:dark){
  :root{
    --bg:#1a1a2e;--card:#16213e;--text:#e0e0e0;--text-secondary:#aaa;
    --text-muted:#777;--border:#2a2a4a;--tag-bg:#1a3a5c;--shadow:0 1px 4px rgba(0,0,0,.3);
  }
}
*{box-sizing:border-box;margin:0;padding:0}
body{
  font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;
  background:var(--bg);color:var(--text);min-height:100vh;
  -webkit-tap-highlight-color:transparent;overscroll-behavior:none;
}
a{color:var(--primary);text-decoration:none}

/* ─ Header ─ */
.header{
  background:var(--primary);color:#fff;padding:12px 16px;
  position:sticky;top:0;z-index:100;
  display:flex;align-items:center;gap:12px;
  box-shadow:0 2px 8px rgba(0,0,0,.15);
}
.header h1{font-size:1.1rem;flex:1;font-weight:600}
.header .btn-icon{
  background:rgba(255,255,255,.15);border:none;color:#fff;
  width:36px;height:36px;border-radius:50%;cursor:pointer;
  display:flex;align-items:center;justify-content:center;font-size:1.1rem;
}
.header .btn-icon:hover{background:rgba(255,255,255,.25)}
.header .btn-icon.active{background:rgba(255,255,255,.35)}

/* ─ Group tabs ─ */
.group-tabs{
  display:flex;overflow-x:auto;gap:0;background:var(--card);
  border-bottom:1px solid var(--border);position:sticky;top:52px;z-index:90;
  -webkit-overflow-scrolling:touch;scrollbar-width:none;
}
.group-tabs::-webkit-scrollbar{display:none}
.group-tab{
  padding:10px 16px;font-size:.85rem;color:var(--text-muted);
  cursor:pointer;white-space:nowrap;border-bottom:2px solid transparent;
  transition:all .15s;flex-shrink:0;user-select:none;position:relative;
}
.group-tab:hover{color:var(--text-secondary)}
.group-tab.active{color:var(--primary);border-bottom-color:var(--primary);font-weight:500}
.group-tab .badge{
  position:absolute;top:4px;right:4px;background:var(--danger);color:#fff;
  font-size:.65rem;min-width:16px;height:16px;border-radius:8px;
  display:flex;align-items:center;justify-content:center;padding:0 4px;
}

/* ─ Message list ─ */
.msg-list{padding:8px 12px;padding-bottom:calc(60px + var(--safe-bottom))}
.msg-card{
  background:var(--card);border-radius:var(--radius);padding:12px 16px;
  margin-bottom:8px;box-shadow:var(--shadow);cursor:pointer;
  transition:transform .1s;position:relative;
}
.msg-card:active{transform:scale(.98)}
.msg-card.unread{border-left:3px solid var(--primary)}
.msg-card .msg-header{display:flex;align-items:center;gap:6px;margin-bottom:4px}
.msg-card .msg-title{font-weight:600;font-size:.92rem;flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.msg-card .msg-time{font-size:.75rem;color:var(--text-muted);flex-shrink:0}
.msg-card .msg-body{font-size:.85rem;color:var(--text-secondary);line-height:1.5;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.msg-card .msg-tags{display:flex;gap:4px;flex-wrap:wrap;margin-top:6px}
.tag{
  display:inline-block;background:var(--tag-bg);color:var(--tag-color);
  padding:2px 8px;border-radius:4px;font-size:.72rem;
}
.tag.ai{background:#d4edda;color:#155724}
.tag.raw{background:#f8d7da;color:#721c24}
.tag.processing{background:#fff3cd;color:#856404}

/* ─ Empty state ─ */
.empty-state{text-align:center;padding:4rem 2rem;color:var(--text-muted)}
.empty-state .icon{font-size:3rem;margin-bottom:1rem;opacity:.5}
.empty-state p{font-size:.9rem}

/* ─ Message detail modal ─ */
.modal-overlay{
  display:none;position:fixed;inset:0;background:rgba(0,0,0,.4);z-index:200;
  align-items:flex-end;justify-content:center;
}
.modal-overlay.show{display:flex}
.modal-sheet{
  background:var(--card);width:100%;max-width:600px;max-height:85vh;
  border-radius:16px 16px 0 0;overflow-y:auto;
  animation:slideUp .25s ease-out;padding-bottom:var(--safe-bottom);
}
@keyframes slideUp{from{transform:translateY(100%)}to{transform:translateY(0)}}
.modal-sheet .handle{
  width:40px;height:4px;background:var(--border);border-radius:2px;
  margin:8px auto 0;
}
.modal-sheet .modal-header{
  padding:16px 20px 12px;display:flex;align-items:flex-start;gap:12px;
  border-bottom:1px solid var(--border);
}
.modal-sheet .modal-header h2{flex:1;font-size:1.1rem;line-height:1.4}
.modal-sheet .modal-header .close-btn{
  background:none;border:none;font-size:1.5rem;color:var(--text-muted);
  cursor:pointer;padding:0;line-height:1;
}
.modal-sheet .modal-body{padding:16px 20px;line-height:1.7;font-size:.9rem;white-space:pre-wrap}
.modal-sheet .modal-meta{
  padding:12px 20px;display:flex;flex-wrap:wrap;gap:6px;
  border-top:1px solid var(--border);font-size:.8rem;
}
.modal-sheet .original{
  padding:12px 20px;border-top:1px solid var(--border);
  color:var(--text-muted);font-size:.82rem;
}
.modal-sheet .original h4{margin-bottom:4px;font-size:.85rem;color:var(--text-secondary)}

/* ─ Settings panel ─ */
.settings-panel{
  display:none;position:fixed;inset:0;background:var(--bg);z-index:150;
  overflow-y:auto;
}
.settings-panel.show{display:block}
.settings-panel .s-header{
  background:var(--primary);color:#fff;padding:12px 16px;
  display:flex;align-items:center;gap:12px;
  position:sticky;top:0;z-index:1;
}
.settings-panel .s-header h2{flex:1;font-size:1.05rem}
.settings-panel .s-header .close-btn{
  background:rgba(255,255,255,.15);border:none;color:#fff;
  width:36px;height:36px;border-radius:50%;cursor:pointer;font-size:1.1rem;
  display:flex;align-items:center;justify-content:center;
}
.settings-content{padding:16px;max-width:480px;margin:0 auto}
.settings-content .s-group{
  background:var(--card);border-radius:var(--radius);padding:16px;
  margin-bottom:12px;box-shadow:var(--shadow);
}
.settings-content .s-group h3{font-size:.9rem;color:var(--primary);margin-bottom:12px}
.settings-content .s-row{
  display:flex;align-items:center;justify-content:space-between;
  padding:8px 0;border-bottom:1px solid var(--border);
}
.settings-content .s-row:last-child{border-bottom:none}
.settings-content .s-row label{font-size:.88rem}
.settings-content .s-row .s-val{font-size:.82rem;color:var(--text-muted);max-width:200px;overflow:hidden;text-overflow:ellipsis}
.toggle{
  width:46px;height:26px;background:#ccc;border-radius:13px;
  cursor:pointer;position:relative;transition:background .2s;border:none;
}
.toggle.on{background:var(--primary)}
.toggle::after{
  content:'';position:absolute;top:3px;left:3px;width:20px;height:20px;
  background:#fff;border-radius:50%;transition:transform .2s;
}
.toggle.on::after{transform:translateX(20px)}

/* ─ Loading ─ */
.loading{text-align:center;padding:2rem;color:var(--text-muted)}
.loading .spinner{
  width:24px;height:24px;border:3px solid var(--border);
  border-top-color:var(--primary);border-radius:50%;
  animation:spin .8s linear infinite;display:inline-block;margin-bottom:8px;
}
@keyframes spin{to{transform:rotate(360deg)}}

/* ─ Toast ─ */
.toast{
  position:fixed;bottom:calc(20px + var(--safe-bottom));left:50%;transform:translateX(-50%);
  background:#333;color:#fff;padding:10px 20px;border-radius:20px;
  font-size:.85rem;z-index:300;display:none;white-space:nowrap;
  box-shadow:0 4px 12px rgba(0,0,0,.2);
}
.toast.show{display:block;animation:fadeIn .2s}
@keyframes fadeIn{from{opacity:0;transform:translateX(-50%) translateY(10px)}to{opacity:1;transform:translateX(-50%) translateY(0)}}

/* ─ Pull to refresh indicator ─ */
.pull-indicator{
  text-align:center;padding:8px;color:var(--text-muted);font-size:.8rem;
  display:none;
}

/* ─ Pinned groups ─ */
.group-tab.pinned{background:var(--tag-bg)}
.group-tab .pin-icon{font-size:.65rem;margin-left:3px;opacity:.6;vertical-align:middle}
.group-tab.dragging{opacity:.4}
.group-tab.drag-over{border-bottom:3px solid var(--primary)!important}
.group-tab-sep{width:1px;background:var(--border);margin:6px 2px;flex-shrink:0}

/* ─ Context menu ─ */
.ctx-menu{
  position:fixed;background:var(--card);border:1px solid var(--border);
  border-radius:8px;box-shadow:0 4px 16px rgba(0,0,0,.15);z-index:250;
  min-width:120px;overflow:hidden;display:none;
}
.ctx-menu.show{display:block}
.ctx-menu .ctx-item{
  padding:10px 16px;font-size:.85rem;cursor:pointer;
  color:var(--text);white-space:nowrap;
}
.ctx-menu .ctx-item:hover{background:var(--tag-bg)}

/* ─ Header text button ─ */
.header .btn-text{
  background:rgba(255,255,255,.15);border:none;color:#fff;
  padding:5px 10px;border-radius:14px;cursor:pointer;font-size:.78rem;
  white-space:nowrap;
}
.header .btn-text:hover{background:rgba(255,255,255,.25)}

/* ─ Settings hint ─ */
.s-hint{font-size:.75rem;color:var(--warning);margin-top:6px;display:block;padding:0 0 4px}

/* ─ Desktop enhancements ─ */
@media(min-width:768px){
  .msg-list{max-width:640px;margin:0 auto;padding:16px}
  .msg-card{border-radius:var(--radius)}
  .modal-overlay{align-items:center}
  .modal-sheet{border-radius:16px;max-height:80vh}
}
</style>
</head>
<body>

<div class="header">
  <h1>AIBark</h1>
  <button class="btn-text" onclick="markAllRead()" title="全部标为已读">全部已读</button>
  <button class="btn-icon" id="btnRefresh" onclick="doRefresh()" title="刷新">&#x21bb;</button>
  <button class="btn-icon" id="btnSettings" onclick="toggleSettings()" title="设置">&#x2699;</button>
</div>

<div class="group-tabs" id="groupTabs">
  <div class="group-tab active" data-group="__all__">全部</div>
</div>

<div class="pull-indicator" id="pullIndicator">下拉刷新</div>

<div class="msg-list" id="msgList">
  <div class="loading"><div class="spinner"></div><div>加载中...</div></div>
</div>

<div class="modal-overlay" id="msgModal" onclick="if(event.target===this)closeDetail()">
  <div class="modal-sheet" id="msgSheet">
    <div class="handle"></div>
    <div class="modal-header">
      <h2 id="detailTitle"></h2>
      <button class="close-btn" onclick="closeDetail()">&times;</button>
    </div>
    <div class="modal-meta" id="detailMeta"></div>
    <div class="modal-body" id="detailBody"></div>
    <div class="original" id="detailOriginal" style="display:none">
      <h4>原始消息</h4>
      <div id="detailOriginalContent"></div>
    </div>
  </div>
</div>

<div class="settings-panel" id="settingsPanel">
  <div class="s-header">
    <button class="close-btn" onclick="toggleSettings()">&larr;</button>
    <h2>设置</h2>
  </div>
  <div class="settings-content">
    <div class="s-group" id="pushSettingsGroup">
      <h3>推送通知</h3>
      <div class="s-row" id="pushRow">
        <label>浏览器推送</label>
        <button class="toggle" id="pushToggle" onclick="togglePush()"></button>
      </div>
      <div class="s-row">
        <label>推送状态</label>
        <span class="s-val" id="pushStatus">检查中...</span>
      </div>
      <span class="s-hint" id="pushHint"></span>
    </div>
    <div class="s-group">
      <h3>连接</h3>
      <div class="s-row">
        <label>长轮询</label>
        <span class="s-val" id="pollStatus">未连接</span>
      </div>
      <div class="s-row">
        <label>用户 Key</label>
        <span class="s-val" id="userKeyDisplay">-</span>
      </div>
    </div>
    <div class="s-group">
      <h3>关于</h3>
      <div class="s-row">
        <label>AIBark Web</label>
        <span class="s-val">v__VERSION__</span>
      </div>
    </div>
  </div>
</div>

<div class="ctx-menu" id="ctxMenu">
  <div class="ctx-item" id="ctxPin" onclick="ctxAction('pin')">&#x1f4cc; 置顶分组</div>
  <div class="ctx-item" id="ctxUnpin" onclick="ctxAction('unpin')">取消置顶</div>
</div>

<div class="toast" id="toast"></div>

<script>
'use strict';

const USER_KEY = '__USER_KEY__';
const SYNC_API = '/sync';
const APP_API = '/app/' + USER_KEY;

let _messages = [];
let _groups = [];
let _activeGroup = '__all__';
let _lastSync = 0;
let _pollController = null;
let _pollActive = false;
let _swRegistration = null;
let _pushSubscription = null;
let _pinnedGroups = JSON.parse(localStorage.getItem('aibark_pinned_groups') || '[]');
const _isDesktopClient = new URLSearchParams(location.search).get('source') === 'desktop';
let _ctxTarget = null;
let _dragGroup = null;

/* ─── Utils ─── */
function esc(s) { const d = document.createElement('div'); d.textContent = s||''; return d.innerHTML; }
function toast(msg) {
  const el = document.getElementById('toast');
  el.textContent = msg; el.className = 'toast show';
  setTimeout(() => el.className = 'toast', 2500);
}
function relTime(ts) {
  const diff = (Date.now()/1000) - ts;
  if (diff < 60) return '刚刚';
  if (diff < 3600) return Math.floor(diff/60) + '分钟前';
  if (diff < 86400) return Math.floor(diff/3600) + '小时前';
  if (diff < 604800) return Math.floor(diff/86400) + '天前';
  return new Date(ts*1000).toLocaleDateString('zh-CN');
}
function fullTime(ts) {
  return new Date(ts*1000).toLocaleString('zh-CN', {year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit'});
}

/* ─── Data fetching ─── */
async function fetchMessages(since) {
  let url = SYNC_API + '/messages?user_key=' + encodeURIComponent(USER_KEY) + '&limit=200&include_pending=true';
  if (since) url += '&since=' + since;
  const r = await fetch(url);
  if (!r.ok) throw new Error('sync failed: ' + r.status);
  return r.json();
}

async function fetchGroups() {
  const url = SYNC_API + '/groups?user_key=' + encodeURIComponent(USER_KEY);
  const r = await fetch(url);
  if (!r.ok) return [];
  const d = await r.json();
  return (d.data || []).map(g => g.name).filter(Boolean);
}

async function markRead(msgId) {
  await fetch(SYNC_API + '/read?user_key=' + encodeURIComponent(USER_KEY), {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ msg_id: msgId }),
  });
}

/* ─── Sync ─── */
async function doSync(full) {
  try {
    const since = full ? undefined : (_lastSync || undefined);
    const result = await fetchMessages(since);
    const data = result.data || {};
    const newMsgs = data.messages || [];

    if (full || !_lastSync) {
      _messages = newMsgs;
    } else {
      const existing = new Map(_messages.map(m => [m.id, m]));
      for (const m of newMsgs) existing.set(m.id, m);
      _messages = [...existing.values()];
    }
    _messages.sort((a, b) => (b.created_at || 0) - (a.created_at || 0));
    _lastSync = Date.now() / 1000;

    const groups = await fetchGroups();
    if (groups.length) _groups = groups;

    renderGroups();
    renderMessages();
  } catch (e) {
    console.error('Sync error:', e);
    toast('同步失败');
  }
}

async function doRefresh() {
  document.getElementById('btnRefresh').classList.add('active');
  await doSync(true);
  document.getElementById('btnRefresh').classList.remove('active');
  toast('已刷新');
}

/* ─── Long polling ─── */
async function startPoll() {
  if (_pollActive) return;
  _pollActive = true;
  document.getElementById('pollStatus').textContent = '已连接';

  while (_pollActive) {
    try {
      _pollController = new AbortController();
      const r = await fetch(
        SYNC_API + '/wait?user_key=' + encodeURIComponent(USER_KEY) + '&timeout=120',
        { signal: _pollController.signal }
      );
      if (!r.ok) { await sleep(5000); continue; }
      const d = await r.json();
      if (d.data?.notified) {
        await doSync(false);
      }
    } catch (e) {
      if (e.name === 'AbortError') continue;
      console.warn('Poll error:', e);
      document.getElementById('pollStatus').textContent = '重连中...';
      await sleep(3000);
    }
  }
  document.getElementById('pollStatus').textContent = '已断开';
}

function stopPoll() {
  _pollActive = false;
  if (_pollController) _pollController.abort();
}

function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }

/* ─── Render ─── */
function renderGroups() {
  const container = document.getElementById('groupTabs');

  const unreadByGroup = {};
  let totalUnread = 0;
  for (const m of _messages) {
    if (!m.is_read) {
      const g = m.group_name || '';
      unreadByGroup[g] = (unreadByGroup[g] || 0) + 1;
      totalUnread++;
    }
  }

  let html = '';
  html += makeGroupTab('__all__', '全部', null, false, false);
  html += makeGroupTab('__unread__', '未读', totalUnread, false, false);

  const validPinned = _pinnedGroups.filter(g => _groups.includes(g));
  if (validPinned.length) html += '<div class="group-tab-sep"></div>';
  for (const g of validPinned) {
    html += makeGroupTab(g, g, unreadByGroup[g], true, true);
  }

  const regularGroups = _groups.filter(g => !_pinnedGroups.includes(g));
  if (regularGroups.length && validPinned.length) html += '<div class="group-tab-sep"></div>';
  for (const g of regularGroups) {
    html += makeGroupTab(g, g, unreadByGroup[g], false, true);
  }

  container.innerHTML = html;
}

function makeGroupTab(key, label, unread, pinned, hasContext) {
  const active = key === _activeGroup ? ' active' : '';
  const pinnedCls = pinned ? ' pinned' : '';
  const badge = (unread && unread > 0) ? `<span class="badge">${unread}</span>` : '';
  const pinIcon = pinned ? '<span class="pin-icon">\ud83d\udccc</span>' : '';
  const drag = pinned ? ` draggable="true" ondragstart="onDragStart(event,'${esc(key)}')" ondragover="onDragOver(event)" ondragleave="onDragLeave(event)" ondrop="onDrop(event,'${esc(key)}')" ondragend="onDragEnd(event)"` : '';
  const ctx = hasContext ? ` oncontextmenu="showCtxMenu(event,'${esc(key)}')"` : '';
  return `<div class="group-tab${active}${pinnedCls}" data-group="${esc(key)}" onclick="selectGroup('${esc(key)}')"${drag}${ctx}>${esc(label)}${pinIcon}${badge}</div>`;
}

function renderMessages() {
  const container = document.getElementById('msgList');
  let filtered = _messages;
  if (_activeGroup === '__unread__') {
    filtered = _messages.filter(m => !m.is_read);
  } else if (_activeGroup !== '__all__') {
    filtered = _messages.filter(m => m.group_name === _activeGroup);
  }

  if (!filtered.length) {
    container.innerHTML = '<div class="empty-state"><div class="icon">&#x1f4ed;</div><p>暂无消息</p></div>';
    return;
  }

  let html = '';
  for (const m of filtered) {
    const unread = !m.is_read ? ' unread' : '';
    const title = m.title || m.original_title || '(无标题)';
    const body = m.body || m.original_body || '';
    const time = relTime(m.created_at);
    const statusTag = m.status === 'pending' || m.status === 'processing'
      ? '<span class="tag processing">' + (m.status === 'pending' ? '待处理' : '处理中') + '</span>' : '';
    const aiTag = m.ai_processed ? '<span class="tag ai">AI</span>' : '';

    html += `<div class="msg-card${unread}" onclick="showDetail('${esc(m.id)}')">
      <div class="msg-header">
        <div class="msg-title">${esc(title)}</div>
        <span class="msg-time">${esc(time)}</span>
      </div>
      <div class="msg-body">${esc(body)}</div>
      <div class="msg-tags">${statusTag}${aiTag}</div>
    </div>`;
  }
  container.innerHTML = html;
}

function selectGroup(g) {
  _activeGroup = g;
  renderGroups();
  renderMessages();
}

/* ─── Message detail ─── */
function showDetail(msgId) {
  const m = _messages.find(x => x.id === msgId);
  if (!m) return;

  document.getElementById('detailTitle').textContent = m.title || m.original_title || '(无标题)';
  document.getElementById('detailBody').textContent = m.body || m.original_body || '';

  let meta = '';
  meta += `<span class="tag">${esc(m.group_name || '-')}</span>`;
  if (m.ai_processed) meta += '<span class="tag ai">AI 处理</span>';
  else meta += '<span class="tag raw">原文</span>';
  if (m.model_used) {
    for (const part of m.model_used.split(', ')) {
      meta += `<span class="tag" style="background:var(--border);color:var(--text-secondary);font-family:monospace">${esc(part.trim())}</span>`;
    }
  }
  meta += `<span style="color:var(--text-muted);font-size:.78rem">${fullTime(m.created_at)}</span>`;
  document.getElementById('detailMeta').innerHTML = meta;

  const origEl = document.getElementById('detailOriginal');
  if (m.ai_processed && (m.original_title || m.original_body)) {
    document.getElementById('detailOriginalContent').textContent =
      (m.original_title ? m.original_title + '\n' : '') + (m.original_body || '');
    origEl.style.display = '';
  } else {
    origEl.style.display = 'none';
  }

  document.getElementById('msgModal').classList.add('show');

  if (!m.is_read) {
    m.is_read = true;
    markRead(msgId);
    renderGroups();
    renderMessages();
  }
}

function closeDetail() {
  document.getElementById('msgModal').classList.remove('show');
}

/* ─── Mark all read ─── */
async function markAllRead() {
  try {
    await fetch(SYNC_API + '/read?user_key=' + encodeURIComponent(USER_KEY), {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ all: true }),
    });
    for (const m of _messages) m.is_read = true;
    renderGroups();
    renderMessages();
    toast('已全部标为已读');
  } catch (e) { toast('操作失败'); }
}

/* ─── Group pinning ─── */
function savePinnedGroups() {
  localStorage.setItem('aibark_pinned_groups', JSON.stringify(_pinnedGroups));
}
function pinGroup(name) {
  if (!_pinnedGroups.includes(name)) {
    _pinnedGroups.push(name);
    savePinnedGroups();
    renderGroups();
    toast('已置顶: ' + name);
  }
}
function unpinGroup(name) {
  _pinnedGroups = _pinnedGroups.filter(g => g !== name);
  savePinnedGroups();
  renderGroups();
  toast('已取消置顶: ' + name);
}

/* ─── Group context menu ─── */
function showCtxMenu(e, groupName) {
  e.preventDefault();
  e.stopPropagation();
  const menu = document.getElementById('ctxMenu');
  _ctxTarget = groupName;
  const isPinned = _pinnedGroups.includes(groupName);
  document.getElementById('ctxPin').style.display = isPinned ? 'none' : '';
  document.getElementById('ctxUnpin').style.display = isPinned ? '' : 'none';
  menu.style.left = Math.min(e.clientX, window.innerWidth - 140) + 'px';
  menu.style.top = Math.min(e.clientY, window.innerHeight - 80) + 'px';
  menu.classList.add('show');
}
function ctxAction(action) {
  document.getElementById('ctxMenu').classList.remove('show');
  if (!_ctxTarget) return;
  if (action === 'pin') pinGroup(_ctxTarget);
  else if (action === 'unpin') unpinGroup(_ctxTarget);
  _ctxTarget = null;
}
document.addEventListener('click', () => {
  document.getElementById('ctxMenu').classList.remove('show');
});

/* ─── Drag reorder pinned groups ─── */
function onDragStart(e, groupName) {
  _dragGroup = groupName;
  e.dataTransfer.effectAllowed = 'move';
  e.target.classList.add('dragging');
}
function onDragOver(e) {
  e.preventDefault();
  e.dataTransfer.dropEffect = 'move';
  const tab = e.target.closest('.group-tab');
  if (tab && tab.classList.contains('pinned')) tab.classList.add('drag-over');
}
function onDragLeave(e) {
  const tab = e.target.closest('.group-tab');
  if (tab) tab.classList.remove('drag-over');
}
function onDrop(e, targetGroup) {
  e.preventDefault();
  const tab = e.target.closest('.group-tab');
  if (tab) tab.classList.remove('drag-over');
  if (!_dragGroup || _dragGroup === targetGroup) return;
  const fromIdx = _pinnedGroups.indexOf(_dragGroup);
  const toIdx = _pinnedGroups.indexOf(targetGroup);
  if (fromIdx < 0 || toIdx < 0) return;
  _pinnedGroups.splice(fromIdx, 1);
  _pinnedGroups.splice(toIdx, 0, _dragGroup);
  savePinnedGroups();
  renderGroups();
  _dragGroup = null;
}
function onDragEnd(e) {
  e.target.classList.remove('dragging');
  _dragGroup = null;
}

/* ─── Settings ─── */
function toggleSettings() {
  document.getElementById('settingsPanel').classList.toggle('show');
}

/* ─── Push notifications ─── */
async function initPush() {
  const hint = document.getElementById('pushHint');
  const pushRow = document.getElementById('pushRow');

  if (_isDesktopClient) {
    pushRow.style.display = 'none';
    document.getElementById('pushStatus').textContent = '由桌面客户端管理';
    hint.textContent = '推送通知通过桌面客户端的系统托盘提醒，可在托盘右键菜单中开关。';
    return;
  }

  hint.textContent = '\u26a0 浏览器推送仅对当前设备/浏览器生效';

  if (!('serviceWorker' in navigator) || !('PushManager' in window)) {
    document.getElementById('pushStatus').textContent = '浏览器不支持';
    return;
  }
  try {
    _swRegistration = await navigator.serviceWorker.register('/app/sw.js', { scope: '/app/' });
    _pushSubscription = await _swRegistration.pushManager.getSubscription();
    updatePushUI();

    navigator.serviceWorker.addEventListener('message', e => {
      if (e.data?.type === 'notification-click' && e.data.msg_id) {
        showDetail(e.data.msg_id);
      }
    });
  } catch (e) {
    console.error('SW registration failed:', e);
    document.getElementById('pushStatus').textContent = '注册失败';
  }
}

function updatePushUI() {
  const toggle = document.getElementById('pushToggle');
  const status = document.getElementById('pushStatus');
  if (_pushSubscription) {
    toggle.classList.add('on');
    status.textContent = '已启用';
  } else {
    toggle.classList.remove('on');
    status.textContent = '未启用';
  }
}

async function togglePush() {
  if (_pushSubscription) {
    try {
      const endpoint = _pushSubscription.endpoint;
      await _pushSubscription.unsubscribe();
      _pushSubscription = null;
      await fetch(APP_API + '/push-unsubscribe', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ endpoint }),
      });
      toast('已关闭推送');
    } catch (e) { toast('关闭失败'); }
  } else {
    try {
      const keyResp = await fetch(APP_API + '/vapid-public-key');
      const keyData = await keyResp.json();
      if (!keyData.vapidPublicKey) { toast('服务器未配置推送'); return; }

      const applicationServerKey = urlBase64ToUint8Array(keyData.vapidPublicKey);
      _pushSubscription = await _swRegistration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey,
      });

      await fetch(APP_API + '/push-subscribe', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ subscription: _pushSubscription.toJSON() }),
      });
      toast('推送已启用');
    } catch (e) {
      console.error('Push subscribe error:', e);
      toast('启用失败: ' + (e.message || ''));
    }
  }
  updatePushUI();
}

function urlBase64ToUint8Array(base64String) {
  const padding = '='.repeat((4 - base64String.length % 4) % 4);
  const base64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/');
  const raw = atob(base64);
  const arr = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) arr[i] = raw.charCodeAt(i);
  return arr;
}

/* ─── Keyboard shortcuts ─── */
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') {
    if (document.getElementById('msgModal').classList.contains('show')) closeDetail();
    else if (document.getElementById('settingsPanel').classList.contains('show')) toggleSettings();
  }
});

/* ─── Visibility change handler ─── */
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) doSync(false);
});

/* ─── Init ─── */
document.getElementById('userKeyDisplay').textContent = USER_KEY;

(async function init() {
  await doSync(true);
  startPoll();
  initPush();
})();
</script>
</body>
</html>"""
