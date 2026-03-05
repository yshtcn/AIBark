import html as html_mod
import logging
import webbrowser
from datetime import datetime

from PySide6.QtWidgets import (
    QMainWindow, QTabWidget, QWidget, QVBoxLayout, QHBoxLayout,
    QListWidget, QListWidgetItem, QLabel, QPushButton, QStatusBar,
    QMenu, QFrame,
)
from PySide6.QtCore import Qt, Signal, QSize, QPoint
from PySide6.QtGui import QAction, QPalette, QColor

from core.cache import LocalCache

logger = logging.getLogger(__name__)

DARK_STYLESHEET = """
QMainWindow {
    background-color: #1e1e2e;
}
QTabWidget::pane {
    border: none;
    background-color: #1e1e2e;
}
QTabBar::tab {
    background: #2a2a3d;
    color: #a0a0b8;
    padding: 8px 18px;
    margin-right: 2px;
    border: none;
    border-bottom: 2px solid transparent;
    font-size: 13px;
}
QTabBar::tab:selected {
    background: #1e1e2e;
    color: #e0e0f0;
    border-bottom: 2px solid #7c6fe0;
}
QTabBar::tab:hover:!selected {
    background: #33334a;
    color: #c0c0d8;
}
QListWidget {
    background-color: #1e1e2e;
    border: none;
    outline: none;
}
QListWidget::item {
    border-bottom: 1px solid #2a2a3d;
    padding: 0px;
}
QListWidget::item:selected {
    background-color: #2d2d44;
}
QListWidget::item:hover {
    background-color: #262640;
}
QStatusBar {
    background-color: #16162a;
    color: #8888a8;
    border-top: 1px solid #2a2a3d;
    font-size: 12px;
    padding: 2px 8px;
}
QStatusBar QLabel {
    color: #8888a8;
    font-size: 12px;
}
QPushButton#syncBtn {
    background: #7c6fe0;
    color: #fff;
    border: none;
    border-radius: 4px;
    padding: 4px 14px;
    font-size: 12px;
    font-weight: bold;
}
QPushButton#syncBtn:hover {
    background: #9082f0;
}
QPushButton#syncBtn:pressed {
    background: #5e52c0;
}
QPushButton#muteBtn {
    background: transparent;
    color: #8888a8;
    border: 1px solid #3a3a55;
    border-radius: 4px;
    padding: 2px 8px;
    font-size: 14px;
}
QPushButton#muteBtn:hover {
    background: #2a2a3d;
    color: #d0d0e0;
}
QPushButton#muteBtn[muted="true"] {
    color: #e87070;
    border-color: #5a3040;
    background: #2a1a20;
}
QMenu {
    background-color: #2a2a3d;
    color: #d0d0e0;
    border: 1px solid #3a3a55;
    padding: 4px 0px;
}
QMenu::item {
    padding: 6px 24px;
}
QMenu::item:selected {
    background-color: #3a3a55;
}
QScrollBar:vertical {
    background: #1e1e2e;
    width: 8px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #3a3a55;
    min-height: 30px;
    border-radius: 4px;
}
QScrollBar::handle:vertical:hover {
    background: #4a4a65;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
"""


class MessageCard(QFrame):
    """A styled message card widget."""

    def __init__(self, msg: dict, parent=None):
        super().__init__(parent)
        self.msg = msg
        self.setObjectName("messageCard")
        self._init_ui()

    def _init_ui(self):
        status = self.msg.get("status", "completed")
        is_unread = not self.msg.get("is_read")

        if status in ("pending", "processing"):
            bg = "#2a2518"
            border_color = "#5a4a20"
        elif is_unread:
            bg = "#1e2640"
            border_color = "#2e3a5a"
        else:
            bg = "transparent"
            border_color = "transparent"

        self.setStyleSheet(f"""
            #messageCard {{
                background-color: {bg};
                border-left: 3px solid {border_color};
                padding: 0px;
                margin: 0px;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(4)

        header = QHBoxLayout()
        header.setSpacing(8)

        if status in ("pending", "processing"):
            status_labels = {"pending": "待处理", "processing": "处理中"}
            status_colors = {"pending": "#e8a838", "processing": "#58a8e8"}
            badge = QLabel(status_labels.get(status, status))
            badge.setStyleSheet(f"""
                background-color: {status_colors.get(status, '#555')}30;
                color: {status_colors.get(status, '#888')};
                font-size: 10px;
                font-weight: bold;
                padding: 1px 6px;
                border-radius: 3px;
                border: 1px solid {status_colors.get(status, '#555')}50;
            """)
            badge.setFixedHeight(18)
            header.addWidget(badge)

        display_title = self.msg.get("title") or self.msg.get("original_title") or "(无标题)"
        title_text = html_mod.escape(display_title)
        title_color = "#e0e0f0" if is_unread else "#b0b0c8"
        self.title_label = QLabel(title_text)
        self.title_label.setWordWrap(True)
        self.title_label.setStyleSheet(f"""
            color: {title_color};
            font-size: 14px;
            font-weight: {'bold' if is_unread else 'normal'};
        """)
        header.addWidget(self.title_label, 1)

        ts = self.msg.get("created_at", 0)
        time_str = datetime.fromtimestamp(ts).strftime("%m-%d %H:%M") if ts else ""
        self.time_label = QLabel(time_str)
        self.time_label.setStyleSheet("color: #606080; font-size: 11px;")
        self.time_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(self.time_label)

        layout.addLayout(header)

        body_text = self.msg.get("body") or self.msg.get("original_body") or ""
        if body_text:
            preview = body_text[:150] + "..." if len(body_text) > 150 else body_text
            preview = preview.replace("\n", " ")
            self.body_label = QLabel(preview)
            self.body_label.setWordWrap(True)
            self.body_label.setStyleSheet("color: #7878a0; font-size: 12px; line-height: 1.4;")
            layout.addWidget(self.body_label)


class MainWindow(QMainWindow):
    sync_requested = Signal()
    full_sync_requested = Signal()
    mark_read_requested = Signal(str)
    mark_all_read_requested = Signal()

    def __init__(self, cache: LocalCache, server_url: str = "", parent=None):
        super().__init__(parent)
        self.cache = cache
        self.server_url = server_url.rstrip("/")
        self._muted = False
        self.setWindowTitle("AIBark")
        self.setMinimumSize(480, 640)
        self.resize(520, 720)
        self.setStyleSheet(DARK_STYLESHEET)
        self._init_ui()

    def is_muted(self) -> bool:
        return self._muted

    def _init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.tabs = QTabWidget()
        self.tabs.setTabPosition(QTabWidget.TabPosition.North)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tabs.tabBar().customContextMenuRequested.connect(self._on_tab_context_menu)
        layout.addWidget(self.tabs)

        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)

        self.status_dot = QLabel("●")
        self.status_dot.setFixedWidth(14)
        self.status_dot.setStyleSheet("color: #555; font-size: 10px;")
        self.status_dot.setToolTip("长连接状态：未连接")
        self.status_bar.addWidget(self.status_dot)

        self.pending_label = QLabel("")
        self.pending_label.setStyleSheet("color: #e8a838; font-weight: bold;")
        self.status_bar.addWidget(self.pending_label)

        self.last_sync_label = QLabel("尚未同步")
        self.status_bar.addWidget(self.last_sync_label)

        self.mute_btn = QPushButton("🔔")
        self.mute_btn.setObjectName("muteBtn")
        self.mute_btn.setFixedWidth(34)
        self.mute_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mute_btn.setToolTip("提醒已开启，点击静音")
        self.mute_btn.clicked.connect(self._toggle_mute)
        self.status_bar.addPermanentWidget(self.mute_btn)

        self.read_all_btn = QPushButton("全部已读")
        self.read_all_btn.setObjectName("syncBtn")
        self.read_all_btn.setFixedWidth(72)
        self.read_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.read_all_btn.clicked.connect(self.mark_all_read_requested.emit)
        self.status_bar.addPermanentWidget(self.read_all_btn)

        sync_btn = QPushButton("立即同步")
        sync_btn.setObjectName("syncBtn")
        sync_btn.setFixedWidth(80)
        sync_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        sync_btn.clicked.connect(self.sync_requested.emit)
        self.status_bar.addPermanentWidget(sync_btn)

    def refresh_groups(self):
        """Rebuild tabs from local cache; prepend virtual tabs 全部 and 未读."""
        current_group = None
        if self.tabs.currentIndex() >= 0:
            current_group = self.tabs.tabText(self.tabs.currentIndex()).split(" (")[0]

        self.tabs.clear()
        total_count, total_unread = self.cache.get_totals()
        virtual = [
            {"group_name": "全部", "msg_count": total_count, "unread_count": total_unread, "pinned": 1},
            {"group_name": "未读", "msg_count": total_unread, "unread_count": total_unread, "pinned": 1},
        ]
        groups = virtual + self.cache.get_all_groups()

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
        list_widget.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        list_widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        list_widget.customContextMenuRequested.connect(
            lambda pos: self._on_message_list_context_menu(pos, list_widget)
        )

        messages = self._get_messages_for_group(group_name)
        for msg in messages:
            item = QListWidgetItem()
            card = MessageCard(msg)
            item.setSizeHint(QSize(0, card.sizeHint().height() + 2))
            list_widget.addItem(item)
            list_widget.setItemWidget(item, card)

        list_widget.itemDoubleClicked.connect(
            lambda item: self._on_message_clicked(item, list_widget)
        )

        return list_widget

    def _get_messages_for_group(self, group_name: str, limit: int = 200):
        if group_name == "全部":
            return self.cache.get_messages_all(limit=limit)
        if group_name == "未读":
            return self.cache.get_messages_unread(limit=limit)
        return self.cache.get_messages_by_group(group_name, limit=limit)

    def _on_message_list_context_menu(self, pos: QPoint, list_widget: QListWidget):
        item = list_widget.itemAt(pos)
        if not item:
            return
        widget = list_widget.itemWidget(item)
        if not isinstance(widget, MessageCard):
            return
        msg_id = widget.msg.get("id", "")
        if not msg_id:
            return
        menu = QMenu(self)
        read_action = QAction("标记已读", menu)
        read_action.triggered.connect(lambda: self.mark_read_requested.emit(msg_id))
        menu.addAction(read_action)
        menu.exec(list_widget.mapToGlobal(pos))

    def _on_message_clicked(self, item: QListWidgetItem, list_widget: QListWidget):
        widget = list_widget.itemWidget(item)
        if isinstance(widget, MessageCard):
            msg = widget.msg
            msg_id = msg.get("id", "")
            if self.server_url and msg_id:
                webbrowser.open(f"{self.server_url}/message/{msg_id}")
            if msg_id:
                self.mark_read_requested.emit(msg_id)

    def _on_tab_context_menu(self, pos):
        idx = self.tabs.tabBar().tabAt(pos)
        if idx < 0:
            return

        group_name = self.tabs.tabText(idx).split(" (")[0]

        menu = QMenu(self)

        if group_name not in ("全部", "未读"):
            pin_action = QAction("置顶/取消置顶", menu)
            pin_action.triggered.connect(lambda: self._toggle_pin(group_name))
            menu.addAction(pin_action)

        read_action = QAction("全部已读", menu)
        if group_name in ("全部", "未读"):
            read_action.triggered.connect(self.mark_all_read_requested.emit)
        else:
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

    def set_connection_status(self, connected: bool):
        if connected:
            self.status_dot.setStyleSheet("color: #4caf50; font-size: 10px;")
            self.status_dot.setToolTip("长连接状态：已连接，实时接收推送")
        else:
            self.status_dot.setStyleSheet("color: #f44336; font-size: 10px;")
            self.status_dot.setToolTip("长连接状态：已断开，等待重连")

    def set_sync_status(self, text: str):
        self.last_sync_label.setText(text)

    def update_sync_time(self, time_str: str):
        self.last_sync_label.setText(f"最后同步: {time_str}")
        pending = self.cache.get_pending_count()
        if pending > 0:
            self.pending_label.setText(f"{pending} 条待处理")
        else:
            self.pending_label.setText("")

    def _toggle_mute(self):
        self._muted = not self._muted
        if self._muted:
            self.mute_btn.setText("🔕")
            self.mute_btn.setProperty("muted", "true")
            self.mute_btn.setToolTip("已静音，点击开启提醒")
        else:
            self.mute_btn.setText("🔔")
            self.mute_btn.setProperty("muted", "false")
            self.mute_btn.setToolTip("提醒已开启，点击静音")
        self.mute_btn.style().unpolish(self.mute_btn)
        self.mute_btn.style().polish(self.mute_btn)

    def closeEvent(self, event):
        event.ignore()
        self.hide()
