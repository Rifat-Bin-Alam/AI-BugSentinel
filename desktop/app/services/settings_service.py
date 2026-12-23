"""Local JSON settings persistence with safe secret handling."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from desktop.app.paths import get_app_data_dir, get_repo_root

logger = logging.getLogger(__name__)


@dataclass
class AppSettings:
    """User-configurable desktop application preferences."""

    theme_variant: str = "midnight_slate"
    accent: str = "cyan"
    glass_opacity: float = 0.78
    default_operating_point: str = "balanced_f1"
    model_path: str = ""
    default_export_dir: str = ""
    auto_save_history: bool = True
    max_lines_per_file: int = 0
    show_synthetic_in_dashboard: bool = False
    table_compact_rows: bool = False
    ai_provider: str = "none"
    ai_endpoint: str = ""
    ai_model: str = ""
    ai_api_key: str = ""

    def __repr__(self) -> str:  # pragma: no cover - defensive masking
        safe_key = "***" if self.ai_api_key else ""
        return (
            f"AppSettings(theme_variant={self.theme_variant!r}, accent={self.accent!r}, "
            f"default_operating_point={self.default_operating_point!r}, "
            f"ai_provider={self.ai_provider!r}, ai_api_key={safe_key!r})"
        )

    def to_safe_dict(self) -> dict[str, Any]:
        """Serialize settings with API key masked (safe for logs/diagnostics)."""
        data = asdict(self)
        data["ai_api_key"] = "***" if self.ai_api_key else ""
        return data


class SettingsService:
    """Loads and saves application settings locally in JSON."""

    def __init__(self, settings_path: Path | None = None) -> None:
        self.settings_path = settings_path or (get_app_data_dir() / "settings.json")
        self._settings = self._load()

    @property
    def settings(self) -> AppSettings:
        return self._settings

    def _default_export_dir(self) -> str:
        return str((get_repo_root() / "outputs" / "desktop_exports").resolve())

    def _load(self) -> AppSettings:
        defaults = AppSettings(default_export_dir=self._default_export_dir())
        if not self.settings_path.exists():
            return defaults
        try:
            raw = json.loads(self.settings_path.read_text(encoding="utf-8"))
            valid_fields = set(AppSettings.__dataclass_fields__.keys())
            filtered = {k: v for k, v in raw.items() if k in valid_fields}
            merged = AppSettings(**filtered)
            if not merged.default_export_dir:
                merged.default_export_dir = self._default_export_dir()
            return merged
        except Exception as exc:  # noqa: BLE001
            logger.warning("Could not read settings from %s (%s); using defaults.", self.settings_path, exc)
            return defaults

    def save(self, new_settings: AppSettings | None = None) -> AppSettings:
        if new_settings is not None:
            self._settings = new_settings
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        payload = asdict(self._settings)
        self.settings_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        logger.info("Settings saved to %s (%s)", self.settings_path, self._settings.to_safe_dict())
        return self._settings

    def reset(self) -> AppSettings:
        self._settings = AppSettings(default_export_dir=self._default_export_dir())
        return self.save(self._settings)
