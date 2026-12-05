"""Pydantic v2 request and response schemas for REST API v1."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field


class IngestBatchRequest(BaseModel):
    source_dir: str | None = None
    data_version: str | None = None
    dish_routes: dict[str, str] | None = None


class TrainTriggerRequest(BaseModel):
    source_dir: str | None = None
    train_end_date: dt.date
    cal_end_date: dt.date
    model_version: str | None = None
    backend: str = "auto"


class CalibrateRefreshRequest(BaseModel):
    source_dir: str | None = None
    cal_end_date: dt.date
    model_version: str | None = None
    window_days: int = Field(default=30, ge=7, le=120)


class OrderCalculateRequest(BaseModel):
    source_dir: str | None = None
    branch_id: str = "tukhachevskogo-31"
    order_date: dt.date
    delivery_date: dt.date
    workshop_ids: list[str] | None = None
    dish_routes: dict[str, str] | None = None
    mode: Literal["single_milp", "three_variants"] = "three_variants"
    dry_run: bool = False
    force_recalculate: bool = False
    include_shap: bool = True
    model_version: str | None = None


class ScenariosGenerateRequest(BaseModel):
    source_dir: str | None = None
    branch_id: str = "tukhachevskogo-31"
    delivery_date: dt.date
    workshop_ids: list[str] | None = None
    dish_routes: dict[str, str] | None = None
    include_availability_known: bool = True
    model_version: str | None = None


class ForecastPredictRequest(BaseModel):
    source_dir: str | None = None
    branch_id: str = "tukhachevskogo-31"
    delivery_date: dt.date
    workshop_ids: list[str] | None = None
    dish_routes: dict[str, str] | None = None
    model_version: str | None = None


class FeedbackOverrideRequest(BaseModel):
    branch_id: str = "tukhachevskogo-31"
    delivery_date: dt.date
    sku_id: str
    order_version: int = Field(ge=1)
    system_qty: int = Field(ge=0)
    manual_qty: int = Field(ge=0)
    reason: str = Field(min_length=1)
