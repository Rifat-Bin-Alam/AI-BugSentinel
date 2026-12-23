"""GlassCard, MetricCard, StatusBadge, and ToastBanner reusable widgets."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)


class GlassCard(QFrame):
    """Translucent rounded card with subtle border and optional soft shadow."""

    def __init__(
        self,
        parent: QWidget | None = None,
        subtle: bool = False,
        shadow: bool = False,
        padding: tuple[int, int, int, int] = (16, 14, 16, 14),
    ) -> None:
        super().__init__(parent)
        self.setObjectName("GlassCardSubtle" if subtle else "GlassCard")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(*padding)
        self._layout.setSpacing(10)

        if shadow:
            eff = QGraphicsDropShadowEffect(self)
            eff.setBlurRadius(24)
            eff.setOffset(0, 6)
            eff.setColor(QColor(0, 0, 0, 90))
            self.setGraphicsEffect(eff)

    @property
    def body_layout(self) -> QVBoxLayout:
        return self._layout


class MetricCard(GlassCard):
    """Compact KPI metric card with colored indicator bar, title, value, and subtitle."""

    def __init__(
        self,
        label: str,
        value: str = "0",
        subtext: str = "",
        accent_color: str = "#22D3EE",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent=parent, padding=(14, 12, 14, 12))
        self.setMinimumHeight(86)
        self.body_layout.setSpacing(4)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        dot = QFrame()
        dot.setFixedSize(8, 8)
        dot.setStyleSheet(f"background-color: {accent_color}; border-radius: 4px; border: none;")
        self._label = QLabel(label.upper())
        self._label.setObjectName("MetricLabel")
        top_row.addWidget(dot)
        top_row.addWidget(self._label, 1)
        self.body_layout.addLayout(top_row)

        self._value = QLabel(value)
        self._value.setObjectName("MetricValue")
        self.body_layout.addWidget(self._value)

        self._subtext = QLabel(subtext)
        self._subtext.setObjectName("TinyMuted")
        self._subtext.setVisible(bool(subtext))
        self.body_layout.addWidget(self._subtext)

    def set_value(self, value: str, subtext: str | None = None) -> None:
        self._value.setText(value)
        if subtext is not None:
            self._subtext.setText(subtext)
            self._subtext.setVisible(bool(subtext))


class StatusBadge(QLabel):
    """Color-coded rounded status pill."""

    _COLOR_MAP = {
        "normal": ("#34D399", "rgba(52, 211, 153, 0.14)", "rgba(52, 211, 153, 0.35)"),
        "ready": ("#34D399", "rgba(52, 211, 153, 0.14)", "rgba(52, 211, 153, 0.35)"),
        "completed": ("#34D399", "rgba(52, 211, 153, 0.14)", "rgba(52, 211, 153, 0.35)"),
        "low": ("#38BDF8", "rgba(56, 189, 248, 0.14)", "rgba(56, 189, 248, 0.35)"),
        "suspicious": ("#FBBF24", "rgba(251, 191, 36, 0.14)", "rgba(251, 191, 36, 0.38)"),
        "medium": ("#FBBF24", "rgba(251, 191, 36, 0.14)", "rgba(251, 191, 36, 0.38)"),
        "synthetic": ("#A78BFA", "rgba(167, 139, 250, 0.16)", "rgba(167, 139, 250, 0.42)"),
        "anomaly": ("#FB7185", "rgba(251, 113, 133, 0.16)", "rgba(251, 113, 133, 0.42)"),
        "critical": ("#FDA4AF", "rgba(244, 63, 94, 0.22)", "rgba(244, 63, 94, 0.50)"),
        "high": ("#FDBA74", "rgba(251, 146, 60, 0.16)", "rgba(251, 146, 60, 0.42)"),
        "error": ("#FDA4AF", "rgba(244, 63, 94, 0.22)", "rgba(244, 63, 94, 0.50)"),
        "info": ("#22D3EE", "rgba(34, 211, 238, 0.14)", "rgba(34, 211, 238, 0.35)"),
    }

    def __init__(self, text: str, kind: str = "info", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_badge(text, kind)

    def set_badge(self, text: str, kind: str = "info") -> None:
        self.setText(text)
        fg, bg, bd = self._COLOR_MAP.get(kind.lower(), self._COLOR_MAP["info"])
        self.setStyleSheet(
            f"color: {fg}; background-color: {bg}; border: 1px solid {bd}; "
            "border-radius: 9px; padding: 2px 9px; font-size: 11px; font-weight: 600;"
        )


class ToastBanner(QFrame):
    """Non-blocking toast notification overlay."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setVisible(False)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(14, 10, 14, 10)
        self._label = QLabel("")
        self._label.setWordWrap(True)
        self._layout.addWidget(self._label)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

        eff = QGraphicsDropShadowEffect(self)
        eff.setBlurRadius(22)
        eff.setOffset(0, 4)
        eff.setColor(QColor(0, 0, 0, 120))
        self.setGraphicsEffect(eff)

    def show_message(self, message: str, kind: str = "info", duration_ms: int = 3800) -> None:
        colors = {
            "info": ("#E0F2FE", "rgba(12, 74, 110, 0.92)", "#38BDF8"),
            "success": ("#DCFCE7", "rgba(20, 83, 45, 0.92)", "#34D399"),
            "warning": ("#FEF3C7", "rgba(120, 53, 15, 0.92)", "#FBBF24"),
            "error": ("#FFE4E6", "rgba(136, 19, 55, 0.92)", "#FB7185"),
        }
        fg, bg, bd = colors.get(kind, colors["info"])
        self.setStyleSheet(
            f"background-color: {bg}; border: 1px solid {bd}; border-radius: 10px;"
        )
        self._label.setStyleSheet(f"color: {fg}; font-weight: 500; border: none; background: transparent;")
        self._label.setText(message)
        self.adjustSize()
        self.setVisible(True)
        self.raise_()
        self._timer.start(duration_ms)
