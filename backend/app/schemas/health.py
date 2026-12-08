from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    model_loaded: bool
    time: datetime


class ModelInfoResponse(BaseModel):
    model_version: str
    algorithm: str
    trained_at: str | None = None
    dataset_name: str | None = None
    dataset_source: str | None = None
    classes: list[str]
    input_fields: list[str] | None = None
    input_format: str | None = None
    decision_threshold: float | None = None
    is_calibrated_probability: bool = False
    dataset_summary: dict[str, Any] | None = None
    evaluation_split: dict[str, Any] | None = None
    training_config: dict[str, Any] | None = None
    metrics: dict[str, Any] | None = None
    limitations: list[str] | None = None
    notes: str | None = None
