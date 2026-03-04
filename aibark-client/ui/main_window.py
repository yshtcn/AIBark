import html as html_mod
import logging
import webbrowser
from datetime import datetime
from typing import Optional

from PySide6.QtWidgets import (
    QMainWindow, QTabWidget, QWidget, QVBoxLayout, QHBoxLayout,
    QListWidget, QListWidgetItem, QLabel, QPushButton, QStatusBar,
    QMenu,
)
from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtGui import QAction

from core.cache import LocalCache

logger = logging.getLogger(__name__)


class MessageItem(QWidget):
    """Custom widget for a single message in the list."""

    def __init__(self, msg: dict, parent=None):
        super().__init__(parent)
        self.msg = msg
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)

        header = QHBoxLayout()

        status = self.msg.get("status", "completed")
        if status in ("pending", "processing"):
            status_labels = {"pending": "待处理", "processing": "处理中"}
            status_colors = {"pending": "#e67e22", "processing": "#3498db"}
            badge = QLabel(f"[{status_labels.get(status, status)}]")
            badge.setStyleSheet(f"color: {status_colors.get(status, '#888')}; font-size: 11px; font-weight: bold;")
            header.addWidget(badge)

        display_title = self.msg.get("title") or self.msg.get("original_title") or "(无标题)"
        title_text = html_mod.escape(display_title)
        self.title_label = QLabel(f"<b>{title_text}</b>")
        self.title_label.setWordWrap(True)
        header.addWidget(self.title_label, 1)

        ts = self.msg.get("created_at", 0)
        time_str = datetime.fromtimestamp(ts).strftime("%m-%d %H:%M") if ts else ""
        self.time_label = QLabel(time_str)
        self.time_label.setStyleSheet("color: #888; font-size: 12px;")
        header.addWidget(self.time_label)

        layout.addLayout(header)

        body_text = self.msg.get("body") or self.msg.get("original_body") or ""
        preview = body_text[:120] + "..." if len(body_text) > 120 else body_text
        self.body_label = QLabel(preview)
        self.body_label.setWordWrap(True)
        self.body_label.setStyleSheet("color: #555; font-size: 13px;")
        layout.addWidget(self.body_label)

        if status in ("pending", "processing"):
            self.setStyleSheet("background-color: #fff8e6;")
        elif not self.msg.get("is_read"):
            self.setStyleSheet("background-color: #f0f7ff;")


class MainWindow(QMainWindow):
    sync_requested = Signal()
    full_sync_requested = Signal()

    def __init__(self, cache: LocalCache, parent=None):
        super().__init__(parent)
        self.cache = cache
        self.setWindowTitle("AIBark")
        self.setMinimumSize(480, 640)
        self.resize(520, 720)

        self._init_ui()

    def _init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)

        self.tabs = QTabWidget()
        self.tabs.setTabPosition(QTabWidget.TabPosition.North)
        self.tabs.setMovable(True)
        self.tabs.tabBar().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tabs.tabBar().customContextMenuRequested.connect(self._on_tab_context_menu)
        layout.addWidget(self.tabs)

        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)

        sync_btn = QPushButton("立即同步")
        sync_btn.setFixedWidth(80)
        sync_btn.clicked.connect(self.sync_requested.emit)
        self.status_bar.addPermanentWidget(sync_btn)

        self.pending_label = QLabel("")
        self.pending_label.setStyleSheet("color: #e67e22; font-weight: bold;")
        self.status_bar.addWidget(self.pending_label)

        self.last_sync_label = QLabel("尚未同步")
        self.status_bar.addWidget(self.last_sync_label)

    def refresh_groups(self):
        """Rebuild tabs from local cache."""
        current_group = None
        if self.tabs.currentIndex() >= 0:
            current_group = self.tabs.tabText(self.tabs.currentIndex()).split(" (")[0]

        self.tabs.clear()
        groups = self.cache.get_all_groups()

        restore_idx = 0
        for i, g in enumerate(groups):
            name = g["group_name"]
            unread = g.get("unread_count", 0)
            tab_title = f"{name} ({unread})" if unread > 0 else name

            msg_list = self._create_message_list(name)
            self.tabs.addTab(msg_list, tab_title)

            if name == current_group:
                restore_idx = i

        if self.tabs.count() > 0:
            self.tabs.setCurrentIndex(restore_idx)

    def _create_message_list(self, group_name: str) -> QListWidget:
        list_widget = QListWidget()
        list_widget.setProperty("group_name", group_name)

        messages = self.cache.get_messages_by_group(group_name, limit=200)
        for msg in messages:
            item = QListWidgetItem()
            widget = MessageItem(msg)
            item.setSizeHint(widget.sizeHint())
            list_widget.addItem(item)
            list_widget.setItemWidget(item, widget)

        list_widget.itemDoubleClicked.connect(
            lambda item: self._on_message_clicked(item, list_widget)
        )

        return list_widget

    def _on_message_clicked(self, item: QListWidgetItem, list_widget: QListWidget):
        widget = list_widget.itemWidget(item)
        if isinstance(widget, MessageItem):
            msg = widget.msg
            server_url = msg.get("server_url", "")
            if server_url:
                webbrowser.open(server_url)

            self.cache.mark_read(msg["id"])
            widget.setStyleSheet("")

    def _on_tab_context_menu(self, pos):
        idx = self.tabs.tabBar().tabAt(pos)
        if idx < 0:
            return

        group_name = self.tabs.tabText(idx).split(" (")[0]

        menu = QMenu()

        pin_action = QAction("置顶/取消置顶", menu)
        pin_action.triggered.connect(lambda: self._toggle_pin(group_name))
        menu.addAction(pin_action)

        read_action = QAction("全部已读", menu)
        read_action.triggered.connect(lambda: self._mark_group_read(group_name))
        menu.addAction(read_action)

        menu.exec(self.tabs.tabBar().mapToGlobal(pos))

    def _toggle_pin(self, group_name: str):
        groups = self.cache.get_all_groups()
        current_pinned = False
        for g in groups:
            if g["group_name"] == group_name:
                current_pinned = bool(g.get("pinned"))
                break
        self.cache.toggle_pin(group_name, not current_pinned)
        self.refresh_groups()

    def _mark_group_read(self, group_name: str):
        self.cache.mark_group_read(group_name)
        self.refresh_groups()

    def set_sync_status(self, text: str):
        self.last_sync_label.setText(text)

    def update_sync_time(self, time_str: str):
        self.last_sync_label.setText(f"最后同步: {time_str}")
        pending = self.cache.get_pending_count()
        if pending > 0:
            self.pending_label.setText(f"{pending} 条待处理")
        else:
            self.pending_label.setText("")

    def closeEvent(self, event):
        event.ignore()
        self.hide()
