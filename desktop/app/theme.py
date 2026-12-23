"""Modern dark frosted-glass design system & Matplotlib theme for BugSentinel AI."""

from __future__ import annotations

import ctypes
import sys
from dataclasses import dataclass

import matplotlib

ACCENTS: dict[str, tuple[str, str, str]] = {
    "cyan": ("#22D3EE", "#0891B2", "rgba(34, 211, 238, 0.16)"),
    "violet": ("#A78BFA", "#7C3AED", "rgba(167, 139, 250, 0.16)"),
    "blue": ("#60A5FA", "#2563EB", "rgba(96, 165, 250, 0.16)"),
}

THEME_VARIANTS: dict[str, dict[str, str]] = {
    "midnight_slate": {
        "bg_top": "#070B14",
        "bg_bottom": "#0D1526",
        "glow_a": "#0E3A5C",
        "glow_b": "#231B4A",
        "sidebar_rgb": "11, 18, 33",
        "card_rgb": "16, 25, 43",
        "card_alt_rgb": "22, 33, 55",
        "border": "rgba(148, 163, 184, 0.16)",
        "border_strong": "rgba(148, 163, 184, 0.28)",
        "text_primary": "#F1F5F9",
        "text_secondary": "#94A3B8",
        "text_muted": "#64748B",
    },
    "deep_obsidian": {
        "bg_top": "#090A0F",
        "bg_bottom": "#11131B",
        "glow_a": "#162A3F",
        "glow_b": "#25193D",
        "sidebar_rgb": "12, 14, 21",
        "card_rgb": "20, 23, 33",
        "card_alt_rgb": "26, 30, 43",
        "border": "rgba(161, 161, 170, 0.16)",
        "border_strong": "rgba(161, 161, 170, 0.28)",
        "text_primary": "#F4F4F5",
        "text_secondary": "#A1A1AA",
        "text_muted": "#71717A",
    },
}

STATUS_COLORS = {
    "normal": "#34D399",
    "suspicious": "#FBBF24",
    "anomaly": "#FB7185",
    "critical": "#F43F5E",
    "high": "#FB923C",
    "medium": "#FBBF24",
    "low": "#38BDF8",
    "info": "#60A5FA",
}


@dataclass(frozen=True)
class ThemePalette:
    variant: str
    accent_name: str
    accent: str
    accent_dark: str
    accent_soft: str
    bg_top: str
    bg_bottom: str
    glow_a: str
    glow_b: str
    sidebar_bg: str
    card_bg: str
    card_alt_bg: str
    border: str
    border_strong: str
    text_primary: str
    text_secondary: str
    text_muted: str
    glass_opacity: float


def get_palette(
    variant: str = "midnight_slate",
    accent: str = "cyan",
    glass_opacity: float = 0.78,
) -> ThemePalette:
    v = THEME_VARIANTS.get(variant, THEME_VARIANTS["midnight_slate"])
    acc, acc_dark, acc_soft = ACCENTS.get(accent, ACCENTS["cyan"])
    op = max(0.55, min(float(glass_opacity), 0.96))
    sidebar_op = min(op + 0.08, 0.96)
    alt_op = min(op + 0.06, 0.96)
    return ThemePalette(
        variant=variant,
        accent_name=accent,
        accent=acc,
        accent_dark=acc_dark,
        accent_soft=acc_soft,
        bg_top=v["bg_top"],
        bg_bottom=v["bg_bottom"],
        glow_a=v["glow_a"],
        glow_b=v["glow_b"],
        sidebar_bg=f"rgba({v['sidebar_rgb']}, {sidebar_op:.2f})",
        card_bg=f"rgba({v['card_rgb']}, {op:.2f})",
        card_alt_bg=f"rgba({v['card_alt_rgb']}, {alt_op:.2f})",
        border=v["border"],
        border_strong=v["border_strong"],
        text_primary=v["text_primary"],
        text_secondary=v["text_secondary"],
        text_muted=v["text_muted"],
        glass_opacity=op,
    )


def build_stylesheet(palette: ThemePalette) -> str:
    return f"""
QMainWindow, QWidget {{
    color: {palette.text_primary};
    font-family: "Segoe UI Variable Text", "Segoe UI", "Inter", system-ui, sans-serif;
    font-size: 13px;
    background: transparent;
}}

QLabel#PageTitle {{
    font-size: 20px;
    font-weight: 700;
    color: {palette.text_primary};
    letter-spacing: -0.2px;
}}

QLabel#SectionTitle {{
    font-size: 14px;
    font-weight: 600;
    color: {palette.text_primary};
}}

QLabel#MutedText {{
    font-size: 12px;
    color: {palette.text_secondary};
}}

QLabel#TinyMuted {{
    font-size: 11px;
    color: {palette.text_muted};
}}

QLabel#MetricValue {{
    font-size: 26px;
    font-weight: 700;
    color: {palette.text_primary};
}}

QLabel#MetricLabel {{
    font-size: 11px;
    font-weight: 600;
    color: {palette.text_secondary};
    text-transform: uppercase;
    letter-spacing: 0.6px;
}}

QFrame#GlassCard {{
    background-color: {palette.card_bg};
    border: 1px solid {palette.border};
    border-radius: 14px;
}}

QFrame#GlassCardSubtle {{
    background-color: {palette.card_alt_bg};
    border: 1px solid {palette.border};
    border-radius: 10px;
}}

QFrame#Sidebar {{
    background-color: {palette.sidebar_bg};
    border-right: 1px solid {palette.border};
}}

QFrame#TopBar {{
    background-color: {palette.sidebar_bg};
    border-bottom: 1px solid {palette.border};
}}

QFrame#DropZone {{
    background-color: {palette.card_alt_bg};
    border: 1.5px dashed {palette.border_strong};
    border-radius: 14px;
}}

QFrame#DropZone[dragActive="true"] {{
    background-color: {palette.accent_soft};
    border: 1.5px dashed {palette.accent};
}}

QPushButton {{
    background-color: {palette.card_alt_bg};
    color: {palette.text_primary};
    border: 1px solid {palette.border_strong};
    border-radius: 9px;
    padding: 7px 14px;
    font-weight: 500;
}}

QPushButton:hover {{
    border-color: {palette.accent};
    background-color: {palette.accent_soft};
}}

QPushButton:disabled {{
    color: {palette.text_muted};
    border-color: {palette.border};
    background-color: rgba(15, 23, 42, 0.35);
}}

QPushButton#PrimaryButton {{
    background-color: {palette.accent_dark};
    border: 1px solid {palette.accent};
    color: #FFFFFF;
    font-weight: 600;
    padding: 8px 16px;
}}

QPushButton#PrimaryButton:hover {{
    background-color: {palette.accent};
    color: #071019;
}}

QPushButton#DangerButton {{
    background-color: rgba(244, 63, 94, 0.18);
    border: 1px solid rgba(244, 63, 94, 0.45);
    color: #FDA4AF;
    font-weight: 500;
}}

QPushButton#DangerButton:hover {{
    background-color: rgba(244, 63, 94, 0.34);
    color: #FFFFFF;
}}

QPushButton#NavButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 10px;
    color: {palette.text_secondary};
    padding: 9px 12px;
    text-align: left;
    font-size: 13px;
    font-weight: 500;
}}

QPushButton#NavButton:hover {{
    background-color: rgba(148, 163, 184, 0.09);
    color: {palette.text_primary};
}}

QPushButton#NavButton:checked {{
    background-color: {palette.accent_soft};
    border: 1px solid {palette.accent};
    color: {palette.text_primary};
    font-weight: 600;
}}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTextEdit, QPlainTextEdit {{
    background-color: rgba(9, 14, 26, 0.72);
    border: 1px solid {palette.border_strong};
    border-radius: 8px;
    padding: 6px 10px;
    color: {palette.text_primary};
    selection-background-color: {palette.accent_dark};
}}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QTextEdit:focus, QPlainTextEdit:focus {{
    border: 1px solid {palette.accent};
}}

QComboBox::drop-down {{
    border: none;
    width: 24px;
}}

QComboBox QAbstractItemView {{
    background-color: #0F172A;
    border: 1px solid {palette.border_strong};
    selection-background-color: {palette.accent_dark};
    color: {palette.text_primary};
    padding: 4px;
}}

QTableView, QTableWidget {{
    background-color: rgba(9, 14, 26, 0.50);
    alternate-background-color: rgba(255, 255, 255, 0.025);
    border: 1px solid {palette.border};
    border-radius: 10px;
    gridline-color: rgba(148, 163, 184, 0.08);
    color: {palette.text_primary};
    selection-background-color: {palette.accent_soft};
    selection-color: {palette.text_primary};
}}

QHeaderView::section {{
    background-color: rgba(15, 23, 42, 0.90);
    color: {palette.text_secondary};
    font-size: 11px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.4px;
    padding: 8px 10px;
    border: none;
    border-bottom: 1px solid {palette.border_strong};
}}

QTabWidget::pane {{
    border: 1px solid {palette.border};
    border-radius: 10px;
    background-color: rgba(9, 14, 26, 0.42);
    top: -1px;
}}

QTabBar::tab {{
    background: transparent;
    color: {palette.text_secondary};
    padding: 8px 14px;
    border-bottom: 2px solid transparent;
    font-weight: 500;
}}

QTabBar::tab:selected {{
    color: {palette.accent};
    border-bottom: 2px solid {palette.accent};
}}

QProgressBar {{
    background-color: rgba(15, 23, 42, 0.78);
    border: 1px solid {palette.border};
    border-radius: 6px;
    height: 10px;
    text-align: center;
    font-size: 10px;
    color: {palette.text_primary};
}}

QProgressBar::chunk {{
    background-color: {palette.accent};
    border-radius: 5px;
}}

QScrollArea {{
    border: none;
    background: transparent;
}}

QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px;
}}

QScrollBar::handle:vertical {{
    background: rgba(148, 163, 184, 0.25);
    border-radius: 4px;
    min-height: 24px;
}}

QScrollBar::handle:vertical:hover {{
    background: rgba(148, 163, 184, 0.45);
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}

QScrollBar:horizontal {{
    background: transparent;
    height: 8px;
}}

QScrollBar::handle:horizontal {{
    background: rgba(148, 163, 184, 0.25);
    border-radius: 4px;
}}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}

QSplitter::handle {{
    background-color: {palette.border};
}}

QStatusBar {{
    background-color: {palette.sidebar_bg};
    border-top: 1px solid {palette.border};
    color: {palette.text_secondary};
    font-size: 11px;
}}

QCheckBox {{
    color: {palette.text_primary};
    spacing: 8px;
}}

QSlider::groove:horizontal {{
    height: 4px;
    background: rgba(148, 163, 184, 0.25);
    border-radius: 2px;
}}

QSlider::handle:horizontal {{
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 7px;
    background: {palette.accent};
}}

QToolTip {{
    background-color: #0F172A;
    color: #F1F5F9;
    border: 1px solid {palette.border_strong};
    padding: 4px 8px;
    border-radius: 6px;
}}
"""


def configure_matplotlib_dark() -> None:
    """Apply clean dark-transparent defaults matching the desktop glass cards."""
    matplotlib.rcParams.update(
        {
            "figure.facecolor": (0, 0, 0, 0),
            "axes.facecolor": (0.04, 0.07, 0.14, 0.45),
            "axes.edgecolor": "#334155",
            "axes.labelcolor": "#CBD5E1",
            "axes.titlecolor": "#F1F5F9",
            "xtick.color": "#94A3B8",
            "ytick.color": "#94A3B8",
            "grid.color": "#334155",
            "grid.alpha": 0.35,
            "text.color": "#E2E8F0",
            "font.family": "Segoe UI",
            "font.size": 9,
            "legend.facecolor": (0.06, 0.09, 0.16, 0.85),
            "legend.edgecolor": "#334155",
        }
    )


def apply_windows_dark_titlebar(hwnd: int) -> None:
    """Enable native Windows 10/11 dark titlebar via DWM API (no-op on non-Windows)."""
    if sys.platform != "win32":
        return
    try:
        dwmapi = ctypes.windll.dwmapi  # type: ignore[attr-defined]
        value = ctypes.c_int(1)
        # DWMWA_USE_IMMERSIVE_DARK_MODE = 20 (Windows 11 / 20H1+)
        dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 20, ctypes.byref(value), ctypes.sizeof(value))
    except Exception:  # noqa: BLE001
        pass
