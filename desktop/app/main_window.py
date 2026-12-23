"""Main frosted-glass desktop window wiring navigation, services, and all 8 pages."""

from __future__ import annotations

import logging
from typing import Any

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QRadialGradient
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from desktop.app import APP_NAME, APP_VERSION
from desktop.app.navigation import NAV_ITEMS, NavigationSidebar, make_logo_pixmap
from desktop.app.pages.about import AboutPage
from desktop.app.pages.dashboard import DashboardPage
from desktop.app.pages.detection_results import DetectionResultsPage
from desktop.app.pages.history import HistoryPage
from desktop.app.pages.model_insights import ModelInsightsPage
from desktop.app.pages.scan_logs import ScanLogsPage
from desktop.app.pages.settings import SettingsPage
from desktop.app.pages.simulation_lab import SimulationLabPage
from desktop.app.services.detection_service import DetectionService
from desktop.app.services.explanation_service import ExplanationService
from desktop.app.services.history_service import HistoryService
from desktop.app.services.settings_service import SettingsService
from desktop.app.services.simulation_service import SimulationService
from desktop.app.theme import (
    ThemePalette,
    apply_windows_dark_titlebar,
    build_stylesheet,
    get_palette,
)
from desktop.app.widgets.glass_card import StatusBadge, ToastBanner

logger = logging.getLogger(__name__)


class _GlassBackdrop(QWidget):
    """Paints a refined deep-navy gradient with subtle ambient cyan/violet glow."""

    def __init__(self, palette: ThemePalette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = palette

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def paintEvent(self, event: Any) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = self.rect()

        base = QLinearGradient(0, 0, rect.width(), rect.height())
        base.setColorAt(0.0, QColor(self._palette.bg_top))
        base.setColorAt(1.0, QColor(self._palette.bg_bottom))
        painter.fillRect(rect, base)

        glow_a = QRadialGradient(QPointF(rect.width() * 0.18, rect.height() * 0.12), rect.width() * 0.45)
        c1 = QColor(self._palette.glow_a)
        c1.setAlpha(95)
        glow_a.setColorAt(0.0, c1)
        glow_a.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(rect, glow_a)

        glow_b = QRadialGradient(QPointF(rect.width() * 0.85, rect.height() * 0.82), rect.width() * 0.42)
        c2 = QColor(self._palette.glow_b)
        c2.setAlpha(85)
        glow_b.setColorAt(0.0, c2)
        glow_b.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(rect, glow_b)
        painter.end()


class MainWindow(QMainWindow):
    """Top-level BugSentinel AI desktop window."""

    def __init__(
        self,
        settings_service: SettingsService | None = None,
        history_service: HistoryService | None = None,
        detection_service: DetectionService | None = None,
        auto_load_model: bool = True,
    ) -> None:
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} — v{APP_VERSION}")
        self.resize(1380, 860)
        self.setMinimumSize(1080, 680)

        self.settings_service = settings_service or SettingsService()
        self.history_service = history_service or HistoryService()
        configured_model = self.settings_service.settings.model_path or None
        self.detection_service = detection_service or DetectionService(model_path=configured_model)
        self.explanation_service = ExplanationService()
        self.simulation_service = SimulationService()

        if auto_load_model and not self.detection_service.is_loaded():
            try:
                self.detection_service.load_model()
            except Exception as exc:  # noqa: BLE001
                logger.warning("Startup model load failed: %s", exc)

        cfg = self.settings_service.settings
        self._palette = get_palette(cfg.theme_variant, cfg.accent, cfg.glass_opacity)

        # Central frosted canvas
        self._backdrop = _GlassBackdrop(self._palette)
        self.setCentralWidget(self._backdrop)
        outer = QHBoxLayout(self._backdrop)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Sidebar
        self.sidebar = NavigationSidebar()
        self.sidebar.page_changed.connect(self.navigate_to)
        outer.addWidget(self.sidebar)

        # Right column: top bar + stacked pages
        right_col = QVBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(0)

        topbar = QFrame()
        topbar.setObjectName("TopBar")
        topbar.setFixedHeight(54)
        tb_layout = QHBoxLayout(topbar)
        tb_layout.setContentsMargins(20, 0, 18, 0)
        tb_layout.setSpacing(10)

        self._top_title = QLabel("Dashboard")
        self._top_title.setStyleSheet("font-size: 14px; font-weight: 600; color: #F1F5F9;")
        tb_layout.addWidget(self._top_title, 1)

        self._top_model_badge = StatusBadge("Model: —", "info")
        self._top_hw_badge = StatusBadge("CPU Ready", "low")
        self._btn_quick_scan = QPushButton("Quick Scan")
        self._btn_quick_scan.setObjectName("PrimaryButton")
        self._btn_quick_scan.clicked.connect(lambda: self.navigate_to("scan"))

        tb_layout.addWidget(self._top_model_badge)
        tb_layout.addWidget(self._top_hw_badge)
        tb_layout.addWidget(self._btn_quick_scan)
        right_col.addWidget(topbar)

        # Pages stack
        self.stack = QStackedWidget()
        self.dashboard_page = DashboardPage(self.detection_service, self.history_service)
        self.scan_page = ScanLogsPage(self.detection_service, self.settings_service)
        self.results_page = DetectionResultsPage(
            self.detection_service, self.explanation_service, self.settings_service
        )
        self.simulation_page = SimulationLabPage(
            self.detection_service, self.simulation_service, self.settings_service
        )
        self.insights_page = ModelInsightsPage(self.detection_service)
        self.history_page = HistoryPage(
            self.history_service, self.detection_service, self.settings_service
        )
        self.settings_page = SettingsPage(
            self.settings_service, self.detection_service, self.history_service
        )
        self.about_page = AboutPage(self.detection_service)

        self._pages: dict[str, QWidget] = {
            "dashboard": self.dashboard_page,
            "scan": self.scan_page,
            "results": self.results_page,
            "simulation": self.simulation_page,
            "insights": self.insights_page,
            "history": self.history_page,
            "settings": self.settings_page,
            "about": self.about_page,
        }
        self._page_titles = {item.key: item.label for item in NAV_ITEMS}
        for key in (item.key for item in NAV_ITEMS):
            self.stack.addWidget(self._pages[key])
        right_col.addWidget(self.stack, 1)
        outer.addLayout(right_col, 1)

        # Toast notification banner
        self.toast = ToastBanner(self._backdrop)

        # Status bar
        status = QStatusBar()
        self.setStatusBar(status)
        status.showMessage(f"{APP_NAME} v{APP_VERSION}  ·  Local ML Engine Ready")

        # Signal wiring
        self.dashboard_page.navigate_requested.connect(self.navigate_to)
        self.dashboard_page.open_scan_requested.connect(self._open_saved_scan)
        self.scan_page.scan_completed.connect(self._on_scan_completed)
        self.scan_page.scan_status_changed.connect(self.dashboard_page.set_scan_status)
        self.scan_page.notify.connect(self.show_toast)
        self.scan_page.open_results_requested.connect(lambda: self.navigate_to("results"))
        self.results_page.notify.connect(self.show_toast)
        self.simulation_page.simulation_completed.connect(self._on_simulation_completed)
        self.simulation_page.notify.connect(self.show_toast)
        self.history_page.open_scan_requested.connect(self._open_saved_scan)
        self.history_page.history_changed.connect(self._refresh_views)
        self.history_page.notify.connect(self.show_toast)
        self.settings_page.theme_changed.connect(self.apply_theme)
        self.settings_page.model_reload_requested.connect(self._reload_model)
        self.settings_page.history_cleared.connect(self._refresh_views)
        self.settings_page.notify.connect(self.show_toast)

        self.apply_theme()
        self._refresh_header_badges()
        self._refresh_views()
        self.navigate_to("dashboard")

    def showEvent(self, event: Any) -> None:  # noqa: N802
        super().showEvent(event)
        try:
            apply_windows_dark_titlebar(int(self.winId()))
        except Exception:  # noqa: BLE001
            pass

    def resizeEvent(self, event: Any) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.toast.isVisible():
            self._position_toast()

    def _position_toast(self) -> None:
        self.toast.adjustSize()
        x = self._backdrop.width() - self.toast.width() - 24
        y = self._backdrop.height() - self.toast.height() - 24
        self.toast.move(max(12, x), max(12, y))

    def show_toast(self, message: str, kind: str = "info") -> None:
        self.toast.show_message(message, kind=kind)
        self._position_toast()
        self.statusBar().showMessage(message, 4500)

    def apply_theme(self) -> None:
        cfg = self.settings_service.settings
        self._palette = get_palette(cfg.theme_variant, cfg.accent, cfg.glass_opacity)
        self.setStyleSheet(build_stylesheet(self._palette))
        self._backdrop.set_palette(self._palette)
        self.sidebar.set_accent(self._palette.accent)
        self.setWindowIcon(make_logo_pixmap(32, accent=self._palette.accent))

    def _refresh_header_badges(self) -> None:
        meta = self.detection_service.get_metadata()
        if self.detection_service.is_loaded():
            self._top_model_badge.set_badge(f"{meta['run_name']}", "ready")
        else:
            self._top_model_badge.set_badge("Model Not Loaded", "error")
        hw = self.detection_service.get_hardware_profile()
        cores = hw.get("cpu_physical_cores") or "?"
        threads = hw.get("cpu_logical_threads") or "?"
        self._top_hw_badge.set_badge(f"CPU {cores}C/{threads}T", "low")

    def _refresh_views(self) -> None:
        self.dashboard_page.refresh(
            include_synthetic=self.settings_service.settings.show_synthetic_in_dashboard
        )
        self.insights_page.refresh()
        self.history_page.refresh()
        self.settings_page.refresh_storage_info()

    def navigate_to(self, key: str) -> None:
        if key not in self._pages:
            return
        self.stack.setCurrentWidget(self._pages[key])
        self.sidebar.set_active(key)
        self._top_title.setText(self._page_titles.get(key, key.title()))
        if key == "dashboard":
            self.dashboard_page.refresh(
                include_synthetic=self.settings_service.settings.show_synthetic_in_dashboard
            )
        elif key == "insights":
            self.insights_page.refresh()
        elif key == "history":
            self.history_page.refresh()
        elif key == "settings":
            self.settings_page.refresh_storage_info()

    def _on_scan_completed(self, bundle: dict[str, Any], save_to_history: bool) -> None:
        if save_to_history:
            self.history_service.record_scan(
                source_name=str(bundle.get("source_name", "Log Scan")),
                file_paths=list(bundle.get("file_paths", [])),
                duration_sec=float(bundle.get("duration_sec", 0.0)),
                result_bundle=bundle,
                status=str(bundle.get("status", "Completed")),
                is_synthetic=False,
            )
        self.results_page.load_bundle(bundle)
        self._refresh_views()

    def _on_simulation_completed(self, result: dict[str, Any]) -> None:
        self.history_service.record_scan(
            source_name=str(result.get("source_name", "SYNTHETIC Simulation")),
            file_paths=[],
            duration_sec=float(result.get("duration_sec", 0.0)),
            result_bundle=result,
            status="Completed",
            is_synthetic=True,
        )
        self._refresh_views()

    def _open_saved_scan(self, scan_id: int) -> None:
        rec = self.history_service.get_scan(scan_id)
        if not rec:
            self.show_toast(f"Scan #{scan_id} not found.", "warning")
            return
        self.results_page.load_bundle(rec["result_bundle"])
        self.navigate_to("results")

    def _reload_model(self, model_path: str) -> None:
        try:
            self.detection_service.load_model(model_path)
            self._refresh_header_badges()
            self.scan_page.refresh_operating_points()
            self.simulation_page.refresh_operating_points()
            self._refresh_views()
            self.show_toast(
                f"Loaded model: {self.detection_service.get_metadata()['run_name']}", "success"
            )
        except Exception as exc:  # noqa: BLE001
            self._refresh_header_badges()
            self.show_toast(f"Failed to load model: {exc}", "error")
