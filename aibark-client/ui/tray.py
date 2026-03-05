import logging
from typing import Optional, Callable

from PySide6.QtWidgets import QSystemTrayIcon, QMenu, QApplication
from PySide6.QtGui import QIcon, QAction
from PySide6.QtCore import Signal, QObject

logger = logging.getLogger(__name__)


class TraySignals(QObject):
    toggle_window = Signal()
    sync_requested = Signal()
    full_sync_requested = Signal()
    quit_requested = Signal()
    notification_clicked = Signal()


class SystemTray:
    def __init__(self, app: QApplication, icon_path: Optional[str] = None):
        self.app = app
        self.signals = TraySignals()

        self.tray = QSystemTrayIcon()
        if icon_path:
            self.tray.setIcon(QIcon(icon_path))
        else:
            self.tray.setIcon(app.style().standardIcon(
                app.style().StandardPixmap.SP_MessageBoxInformation
            ))

        self.tray.setToolTip("AIBark")
        self.tray.activated.connect(self._on_activated)
        self.tray.messageClicked.connect(self.signals.notification_clicked.emit)

        self._build_menu()
        self.tray.show()

    def _build_menu(self):
        menu = QMenu()

        show_action = QAction("显示/隐藏", menu)
        show_action.triggered.connect(self.signals.toggle_window.emit)
        menu.addAction(show_action)

        menu.addSeparator()

        sync_action = QAction("立即同步", menu)
        sync_action.triggered.connect(self.signals.sync_requested.emit)
        menu.addAction(sync_action)

        full_sync_action = QAction("全量刷新", menu)
        full_sync_action.triggered.connect(self.signals.full_sync_requested.emit)
        menu.addAction(full_sync_action)

        menu.addSeparator()

        quit_action = QAction("退出", menu)
        quit_action.triggered.connect(self.signals.quit_requested.emit)
        menu.addAction(quit_action)

        self.tray.setContextMenu(menu)

    def _on_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.signals.toggle_window.emit()

    def show_notification(self, title: str, message: str, duration: int = 5000):
        self.tray.showMessage(title, message, QSystemTrayIcon.MessageIcon.Information, duration)

    def set_unread_count(self, count: int):
        if count > 0:
            self.tray.setToolTip(f"AIBark ({count} 条未读)")
        else:
            self.tray.setToolTip("AIBark")
