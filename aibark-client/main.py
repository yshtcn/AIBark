import sys
import json
import asyncio
import logging
from pathlib import Path
from datetime import datetime

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer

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
        Path.cwd() / "client.json",
        Path.home() / ".aibark" / "client.json",
    ]
    for p in config_paths:
        if p.exists():
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
    return {}


def run_gui():
    config = load_config()
    server_url = config.get("server_url", "")
    user_key = config.get("user_key", "")
    cache_dir = config.get("cache_dir", None)

    if not server_url or not user_key:
        logger.error("client.json must specify server_url and user_key")
        sys.exit(1)

    cache = LocalCache(cache_dir)
    sync_service = SyncService(server_url, user_key, cache)

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    window = MainWindow(cache)
    tray = SystemTray(app)

    def toggle_window():
        if window.isVisible():
            window.hide()
        else:
            window.show()
            window.activateWindow()

    def do_sync():
        loop = asyncio.new_event_loop()

        def _run():
            msgs = loop.run_until_complete(sync_service.sync_incremental())
            return msgs

        try:
            msgs = _run()
            window.refresh_groups()
            now = datetime.now().strftime("%H:%M:%S")
            window.update_sync_time(now)

            if msgs:
                tray.show_notification(
                    "AIBark",
                    f"收到 {len(msgs)} 条新消息",
                )

            groups = cache.get_all_groups()
            total_unread = sum(g.get("unread_count", 0) for g in groups)
            tray.set_unread_count(total_unread)
        except Exception as e:
            logger.exception("Sync error: %s", e)
        finally:
            loop.close()

    def do_full_sync():
        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(sync_service.sync_full())
            window.refresh_groups()
            now = datetime.now().strftime("%H:%M:%S")
            window.update_sync_time(now)
        except Exception as e:
            logger.exception("Full sync error: %s", e)
        finally:
            loop.close()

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
