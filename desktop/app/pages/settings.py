"""Settings page for appearance, model selection, scan defaults, optional AI API, and storage."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from desktop.app import APP_VERSION
from desktop.app.services.detection_service import DetectionService
from desktop.app.services.history_service import HistoryService
from desktop.app.services.settings_service import AppSettings, SettingsService
from desktop.app.widgets.glass_card import GlassCard


class SettingsPage(QWidget):
    """Configures live theme, active model bundle, scan/export defaults, and optional AI key."""

    theme_changed = Signal()
    model_reload_requested = Signal(str)
    history_cleared = Signal()
    notify = Signal(str, str)

    def __init__(
        self,
        settings_service: SettingsService,
        detection_service: DetectionService,
        history_service: HistoryService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings_service
        self._detection = detection_service
        self._history = history_service

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        root = QVBoxLayout(content)
        root.setContentsMargins(20, 16, 20, 20)
        root.setSpacing(14)
        scroll.setWidget(content)
        outer.addWidget(scroll)

        title = QLabel("Settings")
        title.setObjectName("PageTitle")
        sub = QLabel(
            f"Configure appearance, ML model selection, local storage, and optional AI triage. (v{APP_VERSION})"
        )
        sub.setObjectName("MutedText")
        root.addWidget(title)
        root.addWidget(sub)

        # Appearance card
        app_card = GlassCard(padding=(16, 14, 16, 14))
        at = QLabel("Appearance & Glassmorphism")
        at.setObjectName("SectionTitle")
        app_card.body_layout.addWidget(at)
        a_form = QFormLayout()
        a_form.setSpacing(10)

        self._theme_combo = QComboBox()
        self._theme_combo.addItem("Midnight Slate (Navy)", "midnight_slate")
        self._theme_combo.addItem("Deep Obsidian (Charcoal)", "deep_obsidian")
        self._accent_combo = QComboBox()
        self._accent_combo.addItem("Cyan", "cyan")
        self._accent_combo.addItem("Violet", "violet")
        self._accent_combo.addItem("Electric Blue", "blue")

        self._opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self._opacity_slider.setRange(60, 94)
        self._opacity_val = QLabel("78%")
        self._opacity_slider.valueChanged.connect(lambda v: self._opacity_val.setText(f"{v}%"))
        op_row = QHBoxLayout()
        op_row.addWidget(self._opacity_slider, 1)
        op_row.addWidget(self._opacity_val)

        a_form.addRow("Theme Palette:", self._theme_combo)
        a_form.addRow("Accent Color:", self._accent_combo)
        a_form.addRow("Panel Opacity:", op_row)
        app_card.body_layout.addLayout(a_form)
        root.addWidget(app_card)

        # Model & Scan card
        ml_card = GlassCard(padding=(16, 14, 16, 14))
        mt = QLabel("ML Model & Scan Behavior")
        mt.setObjectName("SectionTitle")
        ml_card.body_layout.addWidget(mt)
        m_form = QFormLayout()
        m_form.setSpacing(10)

        self._model_combo = QComboBox()
        btn_browse_model = QPushButton("Browse .joblib...")
        btn_browse_model.clicked.connect(self._browse_model)
        m_row = QHBoxLayout()
        m_row.addWidget(self._model_combo, 1)
        m_row.addWidget(btn_browse_model)

        self._op_combo = QComboBox()
        self._op_combo.addItems(["balanced_f1", "high_recall", "high_precision"])
        self._max_lines = QSpinBox()
        self._max_lines.setRange(0, 5_000_000)
        self._max_lines.setSingleStep(5000)
        self._chk_history = QCheckBox("Automatically save completed scans to local SQLite history")

        self._export_edit = QLineEdit()
        btn_browse_exp = QPushButton("Choose Folder...")
        btn_browse_exp.clicked.connect(self._browse_export_dir)
        e_row = QHBoxLayout()
        e_row.addWidget(self._export_edit, 1)
        e_row.addWidget(btn_browse_exp)

        m_form.addRow("Active Model Bundle:", m_row)
        m_form.addRow("Default Operating Point:", self._op_combo)
        m_form.addRow("Max Lines / File (0=all):", self._max_lines)
        m_form.addRow("Export Folder:", e_row)
        m_form.addRow("", self._chk_history)
        ml_card.body_layout.addLayout(m_form)
        root.addWidget(ml_card)

        # Optional AI API card
        ai_card = GlassCard(padding=(16, 14, 16, 14))
        ait = QLabel("Optional External AI Triage API")
        ait.setObjectName("SectionTitle")
        aid = QLabel(
            "BugSentinel AI works 100% offline without any API key. Configure an OpenAI-compatible "
            "endpoint only if you want optional cloud-assisted summaries (keys are masked and never logged)."
        )
        aid.setWordWrap(True)
        aid.setObjectName("MutedText")
        ai_card.body_layout.addWidget(ait)
        ai_card.body_layout.addWidget(aid)
        ai_form = QFormLayout()
        ai_form.setSpacing(10)

        self._ai_provider = QComboBox()
        self._ai_provider.addItem("Disabled (Offline Only)", "none")
        self._ai_provider.addItem("OpenAI-Compatible Chat Completions", "openai_compatible")
        self._ai_endpoint = QLineEdit()
        self._ai_endpoint.setPlaceholderText("https://api.openai.com/v1/chat/completions")
        self._ai_model = QLineEdit()
        self._ai_model.setPlaceholderText("gpt-4o-mini")
        self._ai_key = QLineEdit()
        self._ai_key.setEchoMode(QLineEdit.EchoMode.Password)
        self._ai_key.setPlaceholderText("Optional API key (stored locally, never logged)")

        ai_form.addRow("Provider:", self._ai_provider)
        ai_form.addRow("Endpoint URL:", self._ai_endpoint)
        ai_form.addRow("Model Name:", self._ai_model)
        ai_form.addRow("API Key:", self._ai_key)
        ai_card.body_layout.addLayout(ai_form)
        root.addWidget(ai_card)

        # Storage card
        st_card = GlassCard(padding=(16, 14, 16, 14))
        stt = QLabel("Local Storage")
        stt.setObjectName("SectionTitle")
        self._storage_lbl = QLabel("")
        self._storage_lbl.setObjectName("MutedText")
        btn_clear_db = QPushButton("Clear Local Scan History")
        btn_clear_db.setObjectName("DangerButton")
        btn_clear_db.clicked.connect(self._clear_history)
        st_row = QHBoxLayout()
        st_row.addWidget(self._storage_lbl, 1)
        st_row.addWidget(btn_clear_db)
        st_card.body_layout.addWidget(stt)
        st_card.body_layout.addLayout(st_row)
        root.addWidget(st_card)

        # Actions row
        actions = QHBoxLayout()
        actions.addStretch(1)
        btn_reset = QPushButton("Reset Defaults")
        btn_reset.clicked.connect(self._reset)
        btn_save = QPushButton("Save & Apply Settings")
        btn_save.setObjectName("PrimaryButton")
        btn_save.clicked.connect(self._save)
        actions.addWidget(btn_reset)
        actions.addWidget(btn_save)
        root.addLayout(actions)

        self.load_from_service()

    def load_from_service(self) -> None:
        s = self._settings.settings
        idx = self._theme_combo.findData(s.theme_variant)
        self._theme_combo.setCurrentIndex(max(0, idx))
        idx = self._accent_combo.findData(s.accent)
        self._accent_combo.setCurrentIndex(max(0, idx))
        self._opacity_slider.setValue(int(round(s.glass_opacity * 100)))

        self._model_combo.clear()
        for item in self._detection.list_available_models():
            self._model_combo.addItem(item["label"], item["path"])
        target_model = s.model_path or str(self._detection.model_path.resolve())
        m_idx = self._model_combo.findData(target_model)
        if m_idx < 0 and target_model:
            self._model_combo.addItem(Path(target_model).name, target_model)
            m_idx = self._model_combo.count() - 1
        self._model_combo.setCurrentIndex(max(0, m_idx))

        o_idx = self._op_combo.findText(s.default_operating_point)
        self._op_combo.setCurrentIndex(max(0, o_idx))
        self._max_lines.setValue(int(s.max_lines_per_file))
        self._export_edit.setText(s.default_export_dir)
        self._chk_history.setChecked(bool(s.auto_save_history))

        p_idx = self._ai_provider.findData(s.ai_provider)
        self._ai_provider.setCurrentIndex(max(0, p_idx))
        self._ai_endpoint.setText(s.ai_endpoint)
        self._ai_model.setText(s.ai_model)
        self._ai_key.setText(s.ai_api_key)

        self.refresh_storage_info()

    def refresh_storage_info(self) -> None:
        kb = self._history.get_db_size_bytes() / 1024.0
        self._storage_lbl.setText(f"SQLite Database: {self._history.db_path} ({kb:.1f} KiB)")

    def _browse_model(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Trained BugSentinel Model", "", "Joblib Models (*.joblib)"
        )
        if path:
            rp = str(Path(path).resolve())
            self._model_combo.addItem(Path(rp).name, rp)
            self._model_combo.setCurrentIndex(self._model_combo.count() - 1)

    def _browse_export_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Default Export Directory")
        if folder:
            self._export_edit.setText(str(Path(folder).resolve()))

    def _save(self) -> None:
        prev_model = str(self._detection.model_path.resolve())
        chosen_model = str(self._model_combo.currentData() or prev_model)

        new_cfg = AppSettings(
            theme_variant=str(self._theme_combo.currentData()),
            accent=str(self._accent_combo.currentData()),
            glass_opacity=round(self._opacity_slider.value() / 100.0, 2),
            default_operating_point=self._op_combo.currentText(),
            model_path=chosen_model,
            default_export_dir=self._export_edit.text().strip(),
            auto_save_history=self._chk_history.isChecked(),
            max_lines_per_file=int(self._max_lines.value()),
            ai_provider=str(self._ai_provider.currentData()),
            ai_endpoint=self._ai_endpoint.text().strip(),
            ai_model=self._ai_model.text().strip(),
            ai_api_key=self._ai_key.text().strip(),
        )
        self._settings.save(new_cfg)
        self.theme_changed.emit()

        if chosen_model and Path(chosen_model).resolve() != Path(prev_model).resolve():
            self.model_reload_requested.emit(chosen_model)
        else:
            self.notify.emit("Settings saved and applied.", "success")

    def _reset(self) -> None:
        self._settings.reset()
        self.load_from_service()
        self.theme_changed.emit()
        self.notify.emit("Settings reset to defaults.", "info")

    def _clear_history(self) -> None:
        reply = QMessageBox.question(
            self,
            "Clear History",
            "Delete all stored scan records from local SQLite history?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._history.clear_history()
            self.refresh_storage_info()
            self.history_cleared.emit()
            self.notify.emit("Local history cleared.", "info")
