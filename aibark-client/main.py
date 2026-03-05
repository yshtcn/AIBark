import sys
import json
import asyncio
import logging
from pathlib import Path
from datetime import datetime
from typing import Optional

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt, QThread, Signal as QtSignal, Slot, QObject

from core.cache import LocalCache
from core.sync import SyncService
from core.cli import main as cli_main
from ui.tray import SystemTray
from ui.main_window import MainWindow

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def _load_version() -> str:
    for base in (Path(__file__).parent.parent, Path(__file__).parent):
        p = base / "version.json"
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8")).get("client", "unknown")
            except Exception:
                pass
    return "unknown"


CLIENT_VERSION = _load_version()
logger.info("AIBark Client v%s starting", CLIENT_VERSION)

LONG_POLL_TIMEOUT = 300
RETRY_DELAY = 10


def _app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path.cwd()


def load_config() -> dict:
    config_paths = [
        _app_dir() / "config" / "client.json",
        _app_dir() / "client.json",
        Path.home() / ".aibark" / "client.json",
    ]
    for p in config_paths:
        if p.exists():
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
    return {}


# ── Background workers (QObject-based, run in QThread) ──


class SyncWorker(QObject):
    """Runs incremental or full sync in a background thread."""
    sync_done = QtSignal(list)
    sync_error = QtSignal(str)

    def __init__(self, sync_service: SyncService, full: bool = False):
        super().__init__()
        self._sync_service = sync_service
        self._full = full

    @Slot()
    def run(self):
        loop = asyncio.new_event_loop()
        try:
            if self._full:
                msgs = loop.run_until_complete(self._sync_service.sync_full())
            else:
                msgs = loop.run_until_complete(self._sync_service.sync_incremental())
            self.sync_done.emit(msgs)
        except Exception as e:
            logger.exception("Sync error: %s", e)
            self.sync_error.emit(str(e))
        finally:
            loop.close()


class FireAndForgetWorker(QObject):
    """Runs an async coroutine in background, no result needed."""
    done = QtSignal()

    def __init__(self, coro_fn):
        super().__init__()
        self._coro_fn = coro_fn

    @Slot()
    def run(self):
        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(self._coro_fn())
        except Exception as e:
            logger.warning("Background task error: %s", e)
        finally:
            loop.close()
            self.done.emit()


class LongPollWorker(QObject):
    sync_needed = QtSignal()
    connection_status = QtSignal(bool)

    def __init__(self, server_url: str, user_key: str):
        super().__init__()
        self.server_url = server_url.rstrip("/")
        self.user_key = user_key
        self._running = True
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    @Slot()
    def run(self):
        self._loop = asyncio.new_event_loop()
        try:
            self._loop.run_until_complete(self._poll_loop())
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.exception("Long poll fatal: %s", e)
        finally:
            self._loop.close()
            self._loop = None
            self.connection_status.emit(False)

    async def _poll_loop(self):
        import httpx

        while self._running:
            try:
                self.connection_status.emit(True)
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(LONG_POLL_TIMEOUT + 30, connect=15.0)
                ) as client:
                    resp = await client.get(
                        f"{self.server_url}/sync/wait",
                        params={
                            "user_key": self.user_key,
                            "timeout": LONG_POLL_TIMEOUT,
                        },
                    )
                    data = resp.json()
                    notified = data.get("data", {}).get("notified", False)
                    if notified:
                        logger.info("Server notification received")
                    else:
                        logger.debug("Long poll timeout, periodic sync")
            except asyncio.CancelledError:
                break
            except Exception as e:
                self.connection_status.emit(False)
                if self._running:
                    logger.warning("Long poll error: %s, retry in %ds", e, RETRY_DELAY)
                    await asyncio.sleep(RETRY_DELAY)

            if self._running:
                self.sync_needed.emit()

    def stop(self):
        self._running = False
        if self._loop and self._loop.is_running():
            for task in asyncio.all_tasks(self._loop):
                self._loop.call_soon_threadsafe(task.cancel)


# ── Controller: all slots run in the main thread ──


class SyncController(QObject):

    def __init__(self, sync_service: SyncService, cache: LocalCache,
                 window: MainWindow, tray: SystemTray):
        super().__init__()
        self._sync_service = sync_service
        self._cache = cache
        self._window = window
        self._tray = tray
        self._sync_running = False
        self._bg_threads: list[QThread] = []

    # ── Sync ──

    @Slot()
    def do_sync(self):
        self._start_sync(full=False)

    @Slot()
    def do_full_sync(self):
        self._start_sync(full=True)

    def _start_sync(self, full: bool):
        if self._sync_running:
            logger.debug("Sync already in progress, skipping")
            return
        self._sync_running = True
        self._window.set_sync_status("同步中...")
        self._run_in_background(
            SyncWorker(self._sync_service, full=full),
            on_done=self._on_sync_done,
        )

    def _on_sync_done(self, worker: QObject):
        self._sync_running = False
        if isinstance(worker, SyncWorker):
            pass
        self._window.refresh_groups()
        now = datetime.now().strftime("%H:%M:%S")
        self._window.update_sync_time(now)
        self._update_tray_badge()

    def _on_sync_finished_with_msgs(self, msgs: list):
        """Called via signal when sync completes with message data."""
        if msgs and not self._window.is_muted():
            completed = [m for m in msgs if m.get("status", "completed") == "completed"]
            if completed:
                groups = sorted({m.get("group_name", "") for m in completed if m.get("group_name")})
                count = len(completed)
                if groups:
                    summary = f"收到 {count} 条新消息（{'、'.join(groups[:3])}{'...' if len(groups) > 3 else ''}）"
                else:
                    summary = f"收到 {count} 条新消息"

                window_hidden_to_tray = not self._window.isVisible()
                if window_hidden_to_tray:
                    self._tray.show_notification("AIBark", summary)
                else:
                    QApplication.alert(self._window, 0)

    @Slot(str)
    def _on_sync_error(self, err):
        self._sync_running = False
        logger.error("Sync error: %s", err)
        self._window.set_sync_status(f"同步失败: {err[:40]}")

    @Slot(bool)
    def set_connection_status(self, connected: bool):
        self._window.set_connection_status(connected)

    # ── Read marking (local-first, then background notify server) ──

    @Slot(str)
    def mark_read(self, msg_id: str):
        """Mark one message read: local immediate, then notify server."""
        if not msg_id:
            return
        self._cache.mark_read(msg_id)
        self._window.refresh_groups()
        self._update_tray_badge()
        self._notify_server_read(msg_id=msg_id)

    @Slot()
    def mark_all_read(self):
        """Mark all messages read: local immediate, then notify server."""
        self._cache.mark_all_read()
        self._window.refresh_groups()
        self._update_tray_badge()
        self._notify_server_read(all_read=True)

    def _notify_server_read(self, msg_id: Optional[str] = None, all_read: bool = False):
        """Fire-and-forget background HTTP to tell server about read state."""
        async def _do():
            await self._sync_service.notify_read(msg_id=msg_id, all_read=all_read)
        worker = FireAndForgetWorker(_do)
        self._run_in_background(worker)

    # ── Helpers ──

    def _update_tray_badge(self):
        all_groups = self._cache.get_all_groups()
        total_unread = sum(g.get("unread_count", 0) for g in all_groups)
        self._tray.set_unread_count(total_unread)

    def _run_in_background(self, worker: QObject, on_done=None):
        """Start worker in a new QThread. Thread self-cleans on finish."""
        thread = QThread()
        worker.moveToThread(thread)
        self._bg_threads.append(thread)

        if isinstance(worker, SyncWorker):
            worker.sync_done.connect(self._on_sync_finished_with_msgs)
            worker.sync_done.connect(lambda _: thread.quit())
            worker.sync_error.connect(self._on_sync_error)
            worker.sync_error.connect(lambda _: thread.quit())
        elif isinstance(worker, FireAndForgetWorker):
            worker.done.connect(thread.quit)

        def _cleanup():
            if on_done:
                on_done(worker)
            if thread in self._bg_threads:
                self._bg_threads.remove(thread)
            thread.deleteLater()

        thread.started.connect(worker.run)
        thread.finished.connect(_cleanup)
        thread.start()


# ── GUI entry point ──


def run_gui():
    from ui.setup_dialog import needs_setup, run_setup

    config = load_config()

    if needs_setup() or not config.get("server_url") or not config.get("user_key"):
        pre_app = QApplication.instance()
        if pre_app is None:
            pre_app = QApplication(sys.argv)
        setup_config = run_setup()
        if setup_config is None:
            logger.info("Setup cancelled, exiting")
            sys.exit(0)
        config = setup_config

    server_url = config.get("server_url", "")
    user_key = config.get("user_key", "")
    cache_dir = config.get("cache_dir", None)

    cache = LocalCache(cache_dir)
    sync_service = SyncService(server_url, user_key, cache)

    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    window = MainWindow(cache, server_url=server_url)
    tray = SystemTray(app)

    controller = SyncController(sync_service, cache, window, tray)

    def toggle_window():
        if window.isVisible():
            window.hide()
        else:
            window.show()
            window.activateWindow()

    def show_window():
        window.show()
        window.raise_()
        window.activateWindow()

    # ── Long-poll background thread ──
    poll_thread = QThread()
    poll_worker = LongPollWorker(server_url, user_key)
    poll_worker.moveToThread(poll_thread)
    poll_worker.sync_needed.connect(controller.do_sync)
    poll_worker.connection_status.connect(controller.set_connection_status)
    poll_thread.started.connect(poll_worker.run)

    def quit_app():
        poll_worker.stop()
        poll_thread.quit()
        poll_thread.wait(3000)
        tray.tray.hide()
        app.quit()

    tray.signals.toggle_window.connect(toggle_window)
    tray.signals.notification_clicked.connect(show_window)
    tray.signals.sync_requested.connect(controller.do_sync)
    tray.signals.full_sync_requested.connect(controller.do_full_sync)
    tray.signals.quit_requested.connect(quit_app)
    window.sync_requested.connect(controller.do_sync)
    window.full_sync_requested.connect(controller.do_full_sync)
    window.mark_read_requested.connect(controller.mark_read)
    window.mark_all_read_requested.connect(controller.mark_all_read)

    window.refresh_groups()
    controller.do_sync()
    poll_thread.start()

    sys.exit(app.exec())


def main():
    if len(sys.argv) > 1 and sys.argv[1] in ("list", "groups", "sync", "--help", "-h"):
        cli_main()
    else:
        run_gui()


if __name__ == "__main__":
    main()
