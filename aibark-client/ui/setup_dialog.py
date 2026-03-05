"""
First-run setup dialog for the AIBark client.
Guides the user to fill in server_url and user_key, then saves to client.json.
"""
import json
import logging
import sys
from pathlib import Path
from typing import Optional

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QMessageBox, QGroupBox, QFormLayout,
)
from PySide6.QtCore import Qt

logger = logging.getLogger(__name__)


class SetupDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("AIBark - 首次配置")
        self.setFixedWidth(480)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowContextHelpButtonHint)

        self.result_config: Optional[dict] = None
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        header = QLabel("<h2>AIBark 客户端配置</h2>"
                        "<p style='color:#666;'>首次使用，请填写服务端信息。</p>")
        header.setWordWrap(True)
        layout.addWidget(header)

        group = QGroupBox("服务端连接")
        form = QFormLayout(group)

        self.server_input = QLineEdit()
        self.server_input.setPlaceholderText("https://aibark.example.com")
        form.addRow("服务端地址：", self.server_input)

        self.key_input = QLineEdit()
        self.key_input.setPlaceholderText("AU_xxxxxxxxxxxx")
        form.addRow("用户 Key：", self.key_input)

        hint = QLabel("<small style='color:#888;'>用户 Key 由服务端管理员分配，以 AU_ 开头。"
                      "<br>如果你刚完成服务端设置，Key 显示在设置完成页面上。</small>")
        hint.setWordWrap(True)
        form.addRow("", hint)

        layout.addWidget(group)

        btn_row = QHBoxLayout()
        btn_row.addStretch()

        cancel_btn = QPushButton("退出")
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)

        save_btn = QPushButton("保存并启动")
        save_btn.setDefault(True)
        save_btn.setStyleSheet("QPushButton { background: #1a73e8; color: white; padding: 6px 24px; "
                                "border-radius: 4px; font-weight: bold; }"
                                "QPushButton:hover { background: #1557b0; }")
        save_btn.clicked.connect(self._on_save)
        btn_row.addWidget(save_btn)

        layout.addLayout(btn_row)

    def _on_save(self):
        server_url = self.server_input.text().strip()
        user_key = self.key_input.text().strip()

        if not server_url:
            QMessageBox.warning(self, "提示", "请填写服务端地址")
            self.server_input.setFocus()
            return

        if not user_key or not user_key.startswith("AU_"):
            QMessageBox.warning(self, "提示", "用户 Key 必须以 AU_ 开头")
            self.key_input.setFocus()
            return

        config = {
            "server_url": server_url.rstrip("/"),
            "user_key": user_key,
            "cache_dir": None,
        }

        config_dir = _app_dir() / "config"
        config_dir.mkdir(parents=True, exist_ok=True)
        config_path = config_dir / "client.json"

        for p in (config_path,):
            try:
                with open(p, "w", encoding="utf-8") as f:
                    json.dump(config, f, ensure_ascii=False, indent=2)
                logger.info("Config saved to: %s", p)
            except Exception as e:
                logger.warning("Failed to save config to %s: %s", p, e)

        self.result_config = config
        self.accept()

    def get_config(self) -> Optional[dict]:
        return self.result_config


def _app_dir() -> Path:
    """Return the directory containing the exe (frozen) or cwd (dev)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path.cwd()


def needs_setup() -> bool:
    """Check if local client.json exists with valid config.
    Only checks app-dir paths — deleting the local config triggers re-setup
    even if ~/.aibark/client.json still exists."""
    local_paths = [
        _app_dir() / "config" / "client.json",
        _app_dir() / "client.json",
    ]
    for p in local_paths:
        if p.exists():
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if data.get("server_url") and data.get("user_key", "").startswith("AU_"):
                    return False
            except Exception:
                continue
    return True


def run_setup() -> Optional[dict]:
    """Show setup dialog and return config, or None if cancelled."""
    dialog = SetupDialog()
    if dialog.exec() == QDialog.DialogCode.Accepted:
        return dialog.get_config()
    return None
