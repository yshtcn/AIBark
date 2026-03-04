import sys
import json
import asyncio
import logging
from pathlib import Path
from datetime import datetime

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt, QThread, Signal as QtSignal, QObject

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

LONG_POLL_TIMEOUT = 300
RETRY_DELAY = 10


def load_config() -> dict:
    config_paths = [
        Path.cwd() / "config" / "client.json",
        Path.cwd() / "client.json",
        Path.home() / ".aibark" / "client.json",
    ]
    for p in config_paths:
        if p.exists():
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
    return {}


class SyncWorker(QObject):
    finished = QtSignal(list)
    error = QtSignal(str)

    def __init__(self, sync_service: SyncService, full: bool = False):
        super().__init__()
        self._sync_service = sync_service
        self._full = full

    def run(self):
        loop = asyncio.new_event_loop()
        try:
            if self._full:
                msgs = loop.run_until_complete(self._sync_service.sync_full())
            else:
                msgs = loop.run_until_complete(self._sync_service.sync_incremental())
            self.finished.emit(msgs)
        except Exception as e:
            logger.exception("Sync error: %s", e)
            self.error.emit(str(e))
        finally:
            loop.close()


class LongPollWorker(QObject):
    """
    Background worker that maintains a long-poll connection to the server.
    Flow: long-poll (300s) → emit sync_needed → sync → reconnect.
    On error: wait 10s → retry.
    """
    sync_needed = QtSignal()

    def __init__(self, server_url: str, user_key: str):
        super().__init__()
        self.server_url = server_url.rstrip("/")
        self.user_key = user_key
        self._running = True
        self._loop = None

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

    async def _poll_loop(self):
        import httpx

        while self._running:
            try:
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
                        logger.info("Server notification received, triggering sync")
                    else:
                        logger.debug("Long poll timeout, periodic sync")
            except asyncio.CancelledError:
                break
            except Exception as e:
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

    window = MainWindow(cache)
    tray = SystemTray(app)

    _active_pairs: list[tuple[QThread, SyncWorker]] = []
    _sync_running = False

    def toggle_window():
        if window.isVisible():
            window.hide()
        else:
            window.show()
            window.activateWindow()

    def _run_sync_in_thread(full: bool = False):
        nonlocal _sync_running
        if _sync_running:
            logger.debug("Sync already in progress, skipping")
            return
        _sync_running = True
        window.set_sync_status("同步中...")

        thread = QThread()
        worker = SyncWorker(sync_service, full=full)
        worker.moveToThread(thread)

        pair = (thread, worker)
        _active_pairs.append(pair)

        def on_finished(msgs):
            nonlocal _sync_running
            _sync_running = False
            window.refresh_groups()
            now = datetime.now().strftime("%H:%M:%S")
            window.update_sync_time(now)
            if msgs:
                completed = [m for m in msgs if m.get("status", "completed") == "completed"]
                if completed:
                    tray.show_notification("AIBark", f"收到 {len(completed)} 条新消息")
            groups = cache.get_all_groups()
            total_unread = sum(g.get("unread_count", 0) for g in groups)
            tray.set_unread_count(total_unread)
            thread.quit()

        def on_error(err):
            nonlocal _sync_running
            _sync_running = False
            logger.error("Sync thread error: %s", err)
            window.set_sync_status(f"同步失败: {err[:40]}")
            tray.show_notification("AIBark 同步失败", str(err)[:80])
            thread.quit()

        def on_thread_finished():
            if pair in _active_pairs:
                _active_pairs.remove(pair)
            thread.deleteLater()

        worker.finished.connect(on_finished, Qt.ConnectionType.QueuedConnection)
        worker.error.connect(on_error, Qt.ConnectionType.QueuedConnection)
        thread.started.connect(worker.run)
        thread.finished.connect(on_thread_finished)

        thread.start()

    def do_sync():
        _run_sync_in_thread(full=False)

    def do_full_sync():
        _run_sync_in_thread(full=True)

    # ── Long-poll background thread ──
    poll_thread = QThread()
    poll_worker = LongPollWorker(server_url, user_key)
    poll_worker.moveToThread(poll_thread)
    poll_worker.sync_needed.connect(do_sync, Qt.ConnectionType.QueuedConnection)
    poll_thread.started.connect(poll_worker.run)
    _long_poll_ref = (poll_thread, poll_worker)

    def quit_app():
        poll_worker.stop()
        poll_thread.quit()
        poll_thread.wait(3000)
        tray.tray.hide()
        app.quit()

    tray.signals.toggle_window.connect(toggle_window)
    tray.signals.sync_requested.connect(do_sync)
    tray.signals.full_sync_requested.connect(do_full_sync)
    tray.signals.quit_requested.connect(quit_app)
    window.sync_requested.connect(do_sync)
    window.full_sync_requested.connect(do_full_sync)

    window.refresh_groups()
    do_sync()
    poll_thread.start()

    sys.exit(app.exec())


def main():
    if len(sys.argv) > 1 and sys.argv[1] in ("list", "groups", "sync", "--help", "-h"):
        cli_main()
    else:
        run_gui()


if __name__ == "__main__":
    main()
