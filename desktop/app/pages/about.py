"""About BugSentinel AI page with developer identity and repository links."""

from __future__ import annotations

import platform

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from desktop.app import (
    APP_DESCRIPTION,
    APP_NAME,
    APP_TAGLINE,
    APP_VERSION,
    DEVELOPER_NAME,
    GITHUB_URL,
    PORTFOLIO_URL,
)
from desktop.app.navigation import make_logo_pixmap
from desktop.app.services.detection_service import DetectionService
from desktop.app.widgets.glass_card import GlassCard, StatusBadge


class AboutPage(QWidget):
    """Developer identity, licensing, links, and runtime environment summary."""

    def __init__(self, detection_service: DetectionService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._detection = detection_service

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 24, 20, 20)
        root.setSpacing(16)
        root.setAlignment(Qt.AlignmentFlag.AlignTop)

        # Hero card
        hero = GlassCard(padding=(28, 28, 28, 28), shadow=True)
        top = QHBoxLayout()
        top.setSpacing(18)

        logo = QLabel()
        logo.setPixmap(make_logo_pixmap(64))
        logo.setFixedSize(64, 64)
        top.addWidget(logo)

        title_box = QVBoxLayout()
        title_box.setSpacing(4)
        name_row = QHBoxLayout()
        app_lbl = QLabel(APP_NAME)
        app_lbl.setStyleSheet("font-size: 26px; font-weight: 800; color: #F8FAFC;")
        name_row.addWidget(app_lbl)
        name_row.addWidget(StatusBadge(f"v{APP_VERSION}", "info"))
        name_row.addStretch(1)
        tag = QLabel(APP_TAGLINE)
        tag.setStyleSheet("font-size: 13px; color: #22D3EE; font-weight: 500;")
        title_box.addLayout(name_row)
        title_box.addWidget(tag)
        top.addLayout(title_box, 1)
        hero.body_layout.addLayout(top)

        desc = QLabel(APP_DESCRIPTION)
        desc.setWordWrap(True)
        desc.setStyleSheet("font-size: 14px; color: #E2E8F0; line-height: 1.5; margin-top: 6px;")
        hero.body_layout.addWidget(desc)
        root.addWidget(hero)

        # Developer card
        dev_card = GlassCard(padding=(22, 18, 22, 18))
        dt = QLabel("Developer")
        dt.setObjectName("SectionTitle")
        dev_name = QLabel(DEVELOPER_NAME)
        dev_name.setStyleSheet("font-size: 18px; font-weight: 700; color: #F1F5F9;")

        links_row = QHBoxLayout()
        links_row.setSpacing(12)
        btn_portfolio = QPushButton("Open Portfolio")
        btn_portfolio.setObjectName("PrimaryButton")
        btn_portfolio.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(PORTFOLIO_URL)))
        btn_github = QPushButton("View GitHub Repository")
        btn_github.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(GITHUB_URL)))
        links_row.addWidget(btn_portfolio)
        links_row.addWidget(btn_github)
        links_row.addStretch(1)

        urls_lbl = QLabel(
            f"Portfolio: <a style='color:#22D3EE' href='{PORTFOLIO_URL}'>{PORTFOLIO_URL}</a><br>"
            f"GitHub: <a style='color:#22D3EE' href='{GITHUB_URL}'>{GITHUB_URL}</a>"
        )
        urls_lbl.setOpenExternalLinks(True)
        urls_lbl.setObjectName("MutedText")

        dev_card.body_layout.addWidget(dt)
        dev_card.body_layout.addWidget(dev_name)
        dev_card.body_layout.addWidget(urls_lbl)
        dev_card.body_layout.addLayout(links_row)
        root.addWidget(dev_card)

        # Runtime & license card
        env_card = GlassCard(subtle=True, padding=(20, 16, 20, 16))
        et = QLabel("Runtime & License")
        et.setObjectName("SectionTitle")
        hw = self._detection.get_hardware_profile()
        meta = self._detection.get_metadata()
        gpu_name = (hw.get("gpu") or {}).get("name", "None detected")
        info = QLabel(
            f"<b>License:</b> MIT License<br>"
            f"<b>Python:</b> {platform.python_version()}  ·  <b>OS:</b> {platform.system()} {platform.release()}<br>"
            f"<b>Active Model:</b> {meta.get('run_name')} ({meta.get('model_version')})<br>"
            f"<b>Hardware:</b> {hw.get('cpu_physical_cores')}C/{hw.get('cpu_logical_threads')}T CPU  ·  "
            f"{hw.get('ram_total_gb')} GiB RAM  ·  GPU: {gpu_name}<br>"
            f"<b>Privacy:</b> All log parsing, ML inference, and SQLite scan history execute locally."
        )
        info.setWordWrap(True)
        info.setObjectName("MutedText")
        env_card.body_layout.addWidget(et)
        env_card.body_layout.addWidget(info)
        root.addWidget(env_card)
        root.addStretch(1)
