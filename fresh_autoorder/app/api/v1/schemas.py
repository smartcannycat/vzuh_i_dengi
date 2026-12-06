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


class EconomicsOverrideItem(BaseModel):
    price_kopecks: int | None = Field(default=None, gt=0)
    cost_kopecks: int | None = Field(default=None, gt=0)
    goodwill_penalty_kopecks: int | None = Field(default=None, ge=0)


class OrderCalculateRequest(BaseModel):
    source_dir: str | None = None
    branch_id: str = "tukhachevskogo-31"
    order_date: dt.date
    delivery_date: dt.date
    workshop_ids: list[str] | None = None
    dish_routes: dict[str, str] | None = None
    economics_override: dict[str, EconomicsOverrideItem] | None = None
    mode: Literal["single_milp", "three_variants"] = "three_variants"
    dry_run: bool = False
    force_recalculate: bool = False
    include_shap: bool = True
    model_version: str | None = None


class BatchRunRequest(BaseModel):
    source_dir: str | None = None
    branch_ids: list[str] = Field(
        default_factory=lambda: ["tukhachevskogo-31"], min_length=1, max_length=50
    )
    order_date: dt.date
    delivery_date: dt.date
    mode: Literal["single_milp", "three_variants"] = "three_variants"
    dry_run: bool = True
    include_shap: bool = False


class ScenariosGenerateRequest(BaseModel):
    source_dir: str | None = None
    branch_id: str = "tukhachevskogo-31"
    delivery_date: dt.date
    workshop_ids: list[str] | None = None
    dish_routes: dict[str, str] | None = None
    economics_override: dict[str, EconomicsOverrideItem] | None = None
    include_availability_known: bool | None = None
    backend_contract: Literal["v1_legacy", "v2_target"] | None = None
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
