"""Pydantic v2 request and response schemas for the BugSentinel AI web API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

APP_VERSION = "1.0.0"


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    model_loaded: bool
    model_name: str
    model_version: str
    app_version: str = APP_VERSION
    error: str | None = None


class SimulationRequest(BaseModel):
    scenario_key: str = Field(..., min_length=1)
    num_blocks: int = Field(default=60, ge=10, le=300)
    anomaly_ratio: float = Field(default=0.35, ge=0.0, le=1.0)
    seed: int = Field(default=42, ge=0, le=999_999)
    operating_point: str = Field(default="balanced_f1")
    save_to_history: bool = Field(default=True)


class SampleScanRequest(BaseModel):
    operating_point: str = Field(default="balanced_f1")
    max_lines: int = Field(default=0, ge=0, le=5_000_000)
    save_to_history: bool = Field(default=True)
    async_mode: bool = Field(default=True)


class SettingsUpdateRequest(BaseModel):
    default_operating_point: Literal["high_recall", "balanced_f1", "high_precision"] | None = None
    default_page_size: Literal[25, 50, 100] | None = None
    default_max_lines: int | None = Field(default=None, ge=0, le=5_000_000)
    auto_save_history: bool | None = None
    show_synthetic_in_history: bool | None = None
    reduced_motion: bool | None = None
    external_ai_enabled: bool | None = None
    external_ai_provider: Literal["none", "openai_compatible", "ollama_local"] | None = None
    external_ai_endpoint: str | None = Field(default=None, max_length=256)
    external_ai_model: str | None = Field(default=None, max_length=128)
    external_ai_api_key: str | None = Field(default=None, max_length=256)
    clear_api_key: bool = False


class PaginatedResultsResponse(BaseModel):
    scan_id: int
    source_name: str
    is_synthetic: bool
    model_version: str
    operating_point: dict[str, Any]
    summary: dict[str, Any]
    total_filtered: int
    page: int
    page_size: int
    total_pages: int
    items: list[dict[str, Any]]
