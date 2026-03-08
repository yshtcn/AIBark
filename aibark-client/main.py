"""
AIBark Client — lightweight WebView shell with system tray.

Opens the server-side web client in a native window, minimizes to system tray,
and shows desktop notifications when new messages arrive via long-polling.
"""
import os
import sys
import json
import threading
import time
import logging
from pathlib import Path
from typing import Optional

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

LONG_POLL_TIMEOUT = 120
RETRY_DELAY = 10


def _load_version() -> str:
    search_dirs = [Path(__file__).resolve().parent]
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            search_dirs.insert(0, Path(meipass))
        search_dirs.append(Path(sys.executable).parent)
    else:
        search_dirs.append(Path(__file__).resolve().parent.parent)
    for base in search_dirs:
        p = base / "version.json"
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                return data.get("version") or data.get("client") or "unknown"
            except Exception:
                pass
    return "unknown"


CLIENT_VERSION = _load_version()


def _app_dir() -> Path:
    """Return the directory containing the exe (frozen) or the script file (dev)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent


def load_config() -> dict:
    for p in (
        _app_dir() / "config" / "client.json",
        _app_dir() / "client.json",
    ):
        if p.exists():
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
    return {}


def save_config(config: dict):
    config_dir = _app_dir() / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    path = config_dir / "client.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)
    logger.info("Config saved to %s", path)


# ── Setup dialog (HTML-based via pywebview) ──────────────────────────────

SETUP_HTML = """<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:"Segoe UI",sans-serif;background:#f5f5f5;display:flex;
  align-items:center;justify-content:center;min-height:100vh}
.card{background:#fff;border-radius:12px;padding:2rem;width:380px;
  box-shadow:0 4px 20px rgba(0,0,0,.08)}
h2{color:#1a73e8;margin-bottom:.5rem}
p{color:#888;font-size:.85rem;margin-bottom:1.5rem}
label{display:block;font-size:.85rem;color:#555;margin-bottom:.3rem;font-weight:500}
input{width:100%;padding:10px 12px;border:1.5px solid #ddd;border-radius:8px;
  font-size:.9rem;margin-bottom:1rem;font-family:monospace}
input:focus{outline:none;border-color:#1a73e8;box-shadow:0 0 0 2px rgba(26,115,232,.12)}
.btn{width:100%;padding:10px;background:#1a73e8;color:#fff;border:none;
  border-radius:8px;font-size:.95rem;cursor:pointer;font-weight:600}
.btn:hover{background:#1557b0}
.err{color:#e74c3c;font-size:.82rem;margin-top:.5rem;display:none}
</style></head><body>
<div class="card">
  <h2>AIBark</h2>
  <p>首次使用，请配置服务端连接</p>
  <label>服务端地址</label>
  <input id="url" placeholder="https://aibark.example.com" autofocus>
  <label>用户 Key</label>
  <input id="key" placeholder="AU_xxxxxxxxxxxx">
  <button class="btn" onclick="doSave()">保存并启动</button>
  <div class="err" id="err"></div>
</div>
<script>
function doSave(){
  const url=document.getElementById('url').value.trim();
  const key=document.getElementById('key').value.trim();
  const err=document.getElementById('err');
  if(!url){err.textContent='请填写服务端地址';err.style.display='block';return;}
  if(!key||!key.startsWith('AU_')){err.textContent='用户 Key 必须以 AU_ 开头';err.style.display='block';return;}
  err.style.display='none';
  pywebview.api.save_setup(url.replace(/\\/+$/,''), key);
}
document.addEventListener('keydown',e=>{if(e.key==='Enter')doSave();});
</script></body></html>"""


class SetupApi:
    def __init__(self):
        self.result = None
        self._window = None

    def set_window(self, window):
        self._window = window

    def save_setup(self, server_url: str, user_key: str):
        self.result = {"server_url": server_url, "user_key": user_key}
        if self._window:
            self._window.destroy()


def run_setup() -> Optional[dict]:
    import webview
    api = SetupApi()
    window = webview.create_window(
        "AIBark - 配置", html=SETUP_HTML, js_api=api,
        width=440, height=420, resizable=False,
    )
    api.set_window(window)
    webview.start()
    return api.result


# ── System tray ──────────────────────────────────────────────────────────

def _create_tray_icon():
    """Generate a simple tray icon image."""
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGBA", (64, 64), (26, 115, 232, 255))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 28)
    except Exception:
        font = ImageFont.load_default()
    bbox = draw.textbbox((0, 0), "AB", font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text(((64 - tw) / 2, (64 - th) / 2 - 2), "AB", fill="white", font=font)
    return img


def _win32_show_window(title="AIBark"):
    """Use Win32 API to reliably show and bring the window to foreground."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        user32 = ctypes.windll.user32
        hwnd = user32.FindWindowW(None, title)
        if not hwnd:
            return
        SW_RESTORE = 9
        user32.ShowWindow(hwnd, SW_RESTORE)
        user32.SetForegroundWindow(hwnd)
        user32.BringWindowToTop(hwnd)
        logger.debug("Win32 API: window shown (hwnd=%s)", hwnd)
    except Exception:
        logger.debug("Win32 show window failed", exc_info=True)


# ── Notification click callback server ───────────────────────────────────

def _start_notify_server(on_click):
    """Start a tiny localhost HTTP server to receive notification click callbacks."""
    from http.server import HTTPServer, BaseHTTPRequestHandler

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(
                b"<html><body style='font:14px sans-serif;color:#888;"
                b"text-align:center;padding:40px'>"
                b"AIBark<script>window.close()</script></body></html>"
            )
            threading.Timer(0.1, on_click).start()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    logger.info("Notification callback server on port %d", port)
    return port


class TrayManager:
    def __init__(self, on_activate, on_quit):
        self._on_activate = on_activate
        self._on_quit = on_quit
        self._notifications_enabled = True
        self._show_content = True
        self._tray = None
        self._unread = 0
        self._last_notify_at = 0.0
        self._notify_port = 0

    def start(self):
        import pystray
        icon_img = _create_tray_icon()
        self._tray = pystray.Icon(
            "AIBark", icon_img, "AIBark",
            menu=self._build_menu(),
        )
        self._tray.run()

    def _default_action(self):
        self._on_activate()

    def _build_menu(self):
        import pystray
        return pystray.Menu(
            pystray.MenuItem("显示/隐藏窗口", lambda: self._default_action(), default=True),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                lambda _: "关闭推送提醒" if self._notifications_enabled else "开启推送提醒",
                self._toggle_notifications,
            ),
            pystray.MenuItem(
                lambda _: "隐藏通知内容" if self._show_content else "显示通知内容",
                self._toggle_content,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("退出", lambda: self._on_quit()),
        )

    def _toggle_notifications(self):
        self._notifications_enabled = not self._notifications_enabled
        state = "已开启" if self._notifications_enabled else "已关闭"
        logger.info("Notifications %s", state)
        if self._tray:
            self._tray.update_menu()

    def _toggle_content(self):
        self._show_content = not self._show_content
        state = "显示" if self._show_content else "隐藏"
        logger.info("Notification content %s", state)
        if self._tray:
            self._tray.update_menu()

    @property
    def notifications_enabled(self) -> bool:
        return self._notifications_enabled

    def set_notify_port(self, port: int):
        self._notify_port = port

    def show_notification(self, title: str, message: str):
        if not self._notifications_enabled:
            return
        self._last_notify_at = time.time()
        display_title = title if self._show_content else "AIBark"
        display_msg = message if self._show_content else "新消息"

        # Use winotify for clickable toast notifications on Windows
        if self._notify_port and sys.platform == "win32":
            try:
                from winotify import Notification
                toast = Notification(
                    app_id="AIBark",
                    title=display_title,
                    msg=display_msg,
                    launch=f"http://127.0.0.1:{self._notify_port}/show",
                )
                toast.show()
                return
            except Exception:
                logger.debug("winotify failed, falling back to pystray", exc_info=True)

        if self._tray:
            self._tray.notify(display_msg, display_title)

    @property
    def has_recent_notification(self) -> bool:
        return time.time() - self._last_notify_at < 60

    def update_tooltip(self, unread: int):
        self._unread = unread
        if self._tray:
            self._tray.title = f"AIBark ({unread} 条未读)" if unread > 0 else "AIBark"

    def stop(self):
        if self._tray:
            self._tray.stop()


# ── Long-poll background worker ─────────────────────────────────────────

class NotificationPoller:
    """Background thread that long-polls the server for new messages."""

    def __init__(self, server_url: str, user_key: str, tray: TrayManager,
                 is_visible_fn=None, on_refresh=None):
        self.server_url = server_url.rstrip("/")
        self.user_key = user_key
        self.tray = tray
        self._is_visible = is_visible_fn or (lambda: False)
        self._on_refresh = on_refresh
        self._running = False
        self._thread: Optional[threading.Thread] = None

    def start(self):
        self._running = True
        self._thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False

    def _poll_loop(self):
        import httpx

        while self._running:
            try:
                with httpx.Client(
                    timeout=httpx.Timeout(LONG_POLL_TIMEOUT + 30, connect=15.0)
                ) as client:
                    resp = client.get(
                        f"{self.server_url}/sync/wait",
                        params={"user_key": self.user_key, "timeout": LONG_POLL_TIMEOUT},
                    )
                    data = resp.json()
                    notified = data.get("data", {}).get("notified", False)

                    if notified:
                        self._fetch_and_notify(client)

            except Exception as e:
                if self._running:
                    logger.warning("Poll error: %s, retry in %ds", e, RETRY_DELAY)
                    time.sleep(RETRY_DELAY)

    def _fetch_and_notify(self, client):
        """Fetch recent unread messages and notify based on window visibility."""
        try:
            resp = client.get(
                f"{self.server_url}/sync/messages",
                params={
                    "user_key": self.user_key,
                    "limit": 10,
                    "include_pending": "false",
                },
            )
            data = resp.json().get("data", {})
            messages = data.get("messages", [])
            unread = [m for m in messages if not m.get("is_read")]

            if unread:
                self.tray.update_tooltip(len(unread))

                if self._is_visible():
                    # Window visible (foreground/background): refresh page, no notification
                    if self._on_refresh:
                        self._on_refresh()
                else:
                    # Window hidden/minimized: show system notification
                    latest = unread[0]
                    title = latest.get("title") or latest.get("original_title") or "新消息"
                    body = latest.get("body") or latest.get("original_body") or ""
                    if len(unread) > 1:
                        body = (body[:100] + f"\n— 还有 {len(unread) - 1} 条未读消息").strip()
                    self.tray.show_notification(title, body[:200])
        except Exception as e:
            logger.warning("Notification fetch error: %s", e)


# ── GUI entry point ──────────────────────────────────────────────────────

def run_gui():
    import webview

    config = load_config()

    if not config.get("server_url") or not config.get("user_key"):
        config = run_setup()
        if not config:
            logger.info("Setup cancelled, exiting")
            sys.exit(0)
        save_config(config)

    server_url = config["server_url"].rstrip("/")
    user_key = config["user_key"]
    app_url = f"{server_url}/app/{user_key}?source=desktop"

    logger.info("AIBark Client v%s — opening %s", CLIENT_VERSION, app_url)

    window = webview.create_window(
        "AIBark", app_url,
        width=520, height=760,
        min_size=(360, 480),
    )

    _state = {"alive": True, "visible": True}

    def _refresh_page():
        """Trigger a page refresh in the WebView."""
        try:
            window.evaluate_js('if(typeof doRefresh==="function"){doRefresh();}else{location.reload();}')
        except Exception:
            logger.debug("Page refresh failed (window may be loading)", exc_info=True)

    def _show_and_refresh():
        """Show the window and refresh the page to show latest messages."""
        try:
            window.show()
            window.restore()
        except Exception:
            logger.debug("pywebview show/restore failed", exc_info=True)
        _win32_show_window("AIBark")
        _state["visible"] = True
        threading.Timer(0.5, _refresh_page).start()

    def toggle_window():
        if not _state["alive"]:
            return
        if _state["visible"] and not tray.has_recent_notification:
            try:
                window.hide()
                _state["visible"] = False
            except Exception:
                logger.warning("Failed to hide window", exc_info=True)
        else:
            _show_and_refresh()

    def quit_app():
        _state["alive"] = False
        poller.stop()
        try:
            window.destroy()
        except Exception:
            pass
        tray.stop()
        def _force_exit():
            time.sleep(2)
            os._exit(0)
        threading.Thread(target=_force_exit, daemon=True).start()

    tray = TrayManager(on_activate=toggle_window, on_quit=quit_app)
    notify_port = _start_notify_server(_show_and_refresh)
    tray.set_notify_port(notify_port)

    poller = NotificationPoller(
        server_url, user_key, tray,
        is_visible_fn=lambda: _state["visible"],
        on_refresh=_refresh_page,
    )

    def on_closing():
        """Minimize to tray instead of closing."""
        window.hide()
        _state["visible"] = False
        return False

    window.events.closing += on_closing

    def on_shown():
        _state["visible"] = True
        poller.start()

    window.events.shown += on_shown

    tray_thread = threading.Thread(target=tray.start, daemon=True)
    tray_thread.start()

    webview.start()

    poller.stop()
    tray.stop()


# ── CLI entry point ──────────────────────────────────────────────────────

def run_cli():
    """Minimal CLI: just opens the web client URL in browser."""
    import webbrowser
    config = load_config()
    if not config.get("server_url") or not config.get("user_key"):
        print("Error: client.json not configured. Run the GUI first or create config/client.json")
        print("  server_url: https://your-server.com")
        print("  user_key:   AU_your_key")
        sys.exit(1)
    url = f"{config['server_url'].rstrip('/')}/app/{config['user_key']}"
    print(f"Opening {url} ...")
    webbrowser.open(url)


def main():
    if len(sys.argv) > 1 and sys.argv[1] in ("--open", "open"):
        run_cli()
    elif len(sys.argv) > 1 and sys.argv[1] in ("--help", "-h"):
        print(f"AIBark Client v{CLIENT_VERSION}")
        print("Usage:")
        print("  aibark           Start GUI (WebView + system tray)")
        print("  aibark open      Open web client in browser")
        print("  aibark --help    Show this help")
    else:
        run_gui()


if __name__ == "__main__":
    main()
