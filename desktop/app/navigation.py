"""Collapsible navigation sidebar with custom crisp vector icons and logo."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


@dataclass(frozen=True)
class NavItem:
    key: str
    label: str
    icon_kind: str


NAV_ITEMS: list[NavItem] = [
    NavItem("dashboard", "Dashboard", "grid"),
    NavItem("scan", "Scan Logs", "upload"),
    NavItem("results", "Detection Results", "table"),
    NavItem("simulation", "Simulation Lab", "flask"),
    NavItem("insights", "Model Insights", "chart"),
    NavItem("history", "Detection History", "clock"),
    NavItem("settings", "Settings", "sliders"),
    NavItem("about", "About BugSentinel", "info"),
]


def make_logo_pixmap(size: int = 34, accent: str = "#22D3EE") -> QPixmap:
    """Render the custom BugSentinel shield + pulse vector emblem."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, QColor(accent))
    grad.setColorAt(1.0, QColor("#7C3AED"))

    pad = size * 0.12
    shield = QPolygonF(
        [
            QPointF(size * 0.5, pad),
            QPointF(size - pad, size * 0.25),
            QPointF(size - pad, size * 0.55),
            QPointF(size * 0.5, size - pad),
            QPointF(pad, size * 0.55),
            QPointF(pad, size * 0.25),
        ]
    )
    painter.setBrush(grad)
    painter.setPen(QPen(QColor(255, 255, 255, 70), 1.2))
    painter.drawPolygon(shield)

    # Pulse line across shield
    pen = QPen(QColor("#0B1120"), max(1.8, size * 0.065))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    pulse = QPolygonF(
        [
            QPointF(size * 0.25, size * 0.52),
            QPointF(size * 0.39, size * 0.52),
            QPointF(size * 0.46, size * 0.34),
            QPointF(size * 0.55, size * 0.66),
            QPointF(size * 0.62, size * 0.52),
            QPointF(size * 0.75, size * 0.52),
        ]
    )
    painter.drawPolyline(pulse)
    painter.end()
    return pm


def _make_nav_icon(kind: str, color: str = "#CBD5E1") -> QIcon:
    size = 18
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color), 1.6)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    if kind == "grid":
        for x, y in ((2.5, 2.5), (10, 2.5), (2.5, 10), (10, 10)):
            p.drawRoundedRect(QRectF(x, y, 5.5, 5.5), 1.4, 1.4)
    elif kind == "upload":
        p.drawLine(QPointF(9, 12.5), QPointF(9, 3))
        p.drawPolyline(QPolygonF([QPointF(5.5, 6.5), QPointF(9, 3), QPointF(12.5, 6.5)]))
        p.drawPolyline(QPolygonF([QPointF(3, 12), QPointF(3, 15), QPointF(15, 15), QPointF(15, 12)]))
    elif kind == "table":
        p.drawRoundedRect(QRectF(2.5, 3, 13, 12), 1.8, 1.8)
        p.drawLine(QPointF(2.5, 7), QPointF(15.5, 7))
        p.drawLine(QPointF(7, 7), QPointF(7, 15))
    elif kind == "flask":
        p.drawPolyline(
            QPolygonF(
                [
                    QPointF(7, 2.5),
                    QPointF(7, 7),
                    QPointF(3, 14.5),
                    QPointF(15, 14.5),
                    QPointF(11, 7),
                    QPointF(11, 2.5),
                ]
            )
        )
        p.drawLine(QPointF(6, 2.5), QPointF(12, 2.5))
    elif kind == "chart":
        p.drawLine(QPointF(3, 14.5), QPointF(15.5, 14.5))
        p.drawLine(QPointF(5.5, 14.5), QPointF(5.5, 9.5))
        p.drawLine(QPointF(9.5, 14.5), QPointF(9.5, 5.5))
        p.drawLine(QPointF(13.5, 14.5), QPointF(13.5, 3.5))
    elif kind == "clock":
        p.drawEllipse(QRectF(2.5, 2.5, 13, 13))
        p.drawPolyline(QPolygonF([QPointF(9, 5.5), QPointF(9, 9.2), QPointF(11.8, 10.8)]))
    elif kind == "sliders":
        for y, cx in ((4.5, 6.5), (9, 11.5), (13.5, 7.5)):
            p.drawLine(QPointF(2.5, y), QPointF(15.5, y))
            p.setBrush(QColor(color))
            p.drawEllipse(QPointF(cx, y), 1.8, 1.8)
            p.setBrush(Qt.BrushStyle.NoBrush)
    else:  # info
        p.drawEllipse(QRectF(2.5, 2.5, 13, 13))
        p.drawLine(QPointF(9, 8.2), QPointF(9, 12.5))
        p.drawPoint(QPointF(9, 5.7))

    p.end()
    return QIcon(pm)


class NavigationSidebar(QFrame):
    """Animated collapsible left navigation sidebar."""

    page_changed = Signal(str)

    EXPANDED_WIDTH = 228
    COLLAPSED_WIDTH = 66

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self._collapsed = False
        self.setFixedWidth(self.EXPANDED_WIDTH)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 14, 10, 12)
        root.setSpacing(6)

        # Brand header
        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(4, 2, 4, 10)
        brand_row.setSpacing(10)

        self._logo = QLabel()
        self._logo.setPixmap(make_logo_pixmap(32))
        self._logo.setFixedSize(32, 32)
        brand_row.addWidget(self._logo)

        self._brand_text = QWidget()
        bt_layout = QVBoxLayout(self._brand_text)
        bt_layout.setContentsMargins(0, 0, 0, 0)
        bt_layout.setSpacing(0)
        self._brand_name = QLabel("BugSentinel AI")
        self._brand_name.setStyleSheet("font-size: 14px; font-weight: 700; color: #F8FAFC;")
        self._brand_sub = QLabel("Anomaly Intelligence")
        self._brand_sub.setStyleSheet("font-size: 10px; color: #64748B;")
        bt_layout.addWidget(self._brand_name)
        bt_layout.addWidget(self._brand_sub)
        brand_row.addWidget(self._brand_text, 1)
        root.addLayout(brand_row)

        # Navigation items
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: dict[str, QPushButton] = {}

        for item in NAV_ITEMS:
            btn = QPushButton(f"  {item.label}")
            btn.setObjectName("NavButton")
            btn.setCheckable(True)
            btn.setIcon(_make_nav_icon(item.icon_kind))
            btn.setIconSize(QSize(18, 18))
            btn.setToolTip(item.label)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked, k=item.key: self.page_changed.emit(k))
            self._group.addButton(btn)
            self._buttons[item.key] = btn
            root.addWidget(btn)

        root.addStretch(1)

        # Collapse toggle button
        self._toggle_btn = QPushButton("«  Collapse")
        self._toggle_btn.setObjectName("NavButton")
        self._toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._toggle_btn.clicked.connect(self.toggle_collapsed)
        root.addWidget(self._toggle_btn)

        self._anim = QPropertyAnimation(self, b"maximumWidth")
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim_min = QPropertyAnimation(self, b"minimumWidth")
        self._anim_min.setDuration(180)
        self._anim_min.setEasingCurve(QEasingCurve.Type.OutCubic)

        self.set_active("dashboard")

    def set_accent(self, accent: str) -> None:
        self._logo.setPixmap(make_logo_pixmap(32, accent=accent))

    def set_active(self, key: str) -> None:
        if key in self._buttons:
            self._buttons[key].setChecked(True)

    def toggle_collapsed(self) -> None:
        self._collapsed = not self._collapsed
        target = self.COLLAPSED_WIDTH if self._collapsed else self.EXPANDED_WIDTH
        self._brand_text.setVisible(not self._collapsed)
        for item in NAV_ITEMS:
            btn = self._buttons[item.key]
            btn.setText("" if self._collapsed else f"  {item.label}")
        self._toggle_btn.setText("»" if self._collapsed else "«  Collapse")

        self._anim.stop()
        self._anim_min.stop()
        self._anim.setStartValue(self.width())
        self._anim.setEndValue(target)
        self._anim_min.setStartValue(self.width())
        self._anim_min.setEndValue(target)
        self._anim.start()
        self._anim_min.start()
