"""PyInstaller-safe path helpers for the BugSentinel AI desktop application."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def is_frozen() -> bool:
    """Return True when running from a PyInstaller-frozen executable."""
    return bool(getattr(sys, "frozen", False))


def get_desktop_root() -> Path:
    """Return the root of the desktop package directory."""
    if is_frozen() and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "desktop"
    return Path(__file__).resolve().parents[1]


def get_repo_root() -> Path:
    """Return the repository root (or bundle root when frozen)."""
    if is_frozen() and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parents[2]


def get_assets_dir() -> Path:
    """Return the directory holding bundled desktop assets and reference benchmarks."""
    return get_desktop_root() / "assets"


def get_app_data_dir() -> Path:
    """Return the writable local directory for settings, history SQLite DB, and logs."""
    if is_frozen():
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        target = base / "BugSentinelAI"
    else:
        target = get_repo_root() / "desktop_data"
    target.mkdir(parents=True, exist_ok=True)
    return target


def get_default_model_path() -> Path:
    """Return the default promoted production model path."""
    repo = get_repo_root()
    candidates = [
        repo / "models" / "production_engine.joblib",
        repo / "models" / "best_engine.joblib",
        repo / "models" / "isolation_forest_v2_engine.joblib",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


def get_default_templates_path() -> Path | None:
    """Return the bundled LogHub HDFS templates CSV if available."""
    repo = get_repo_root()
    for candidate in (
        repo / "data" / "raw" / "hdfs_v1" / "HDFS.log_templates.csv",
        repo / "data" / "sample" / "hdfs_templates.csv",
    ):
        if candidate.exists():
            return candidate
    return None
