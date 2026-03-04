import sys
import json
import asyncio
import logging
from pathlib import Path
from datetime import datetime

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer, QThread, Signal as QtSignal, QObject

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

SYNC_INTERVAL_MS = 5 * 60 * 1000  # 5 minutes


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

        worker.finished.connect(on_finished)
        worker.error.connect(on_error)
        thread.started.connect(worker.run)
        thread.finished.connect(on_thread_finished)

        thread.start()

    def do_sync():
        _run_sync_in_thread(full=False)

    def do_full_sync():
        _run_sync_in_thread(full=True)

    def quit_app():
        tray.tray.hide()
        app.quit()

    tray.signals.toggle_window.connect(toggle_window)
    tray.signals.sync_requested.connect(do_sync)
    tray.signals.full_sync_requested.connect(do_full_sync)
    tray.signals.quit_requested.connect(quit_app)
    window.sync_requested.connect(do_sync)
    window.full_sync_requested.connect(do_full_sync)

    sync_timer = QTimer()
    sync_timer.timeout.connect(do_sync)
    sync_timer.start(SYNC_INTERVAL_MS)

    window.refresh_groups()
    do_sync()

    sys.exit(app.exec())


def main():
    if len(sys.argv) > 1 and sys.argv[1] in ("list", "groups", "sync", "--help", "-h"):
        cli_main()
    else:
        run_gui()


if __name__ == "__main__":
    main()
