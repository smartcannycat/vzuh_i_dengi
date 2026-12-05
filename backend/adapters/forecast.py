"""Optional HTTP adapter for the standalone fresh-autoorder ML service."""

from __future__ import annotations

import json
import math
import os
import urllib.error
import urllib.request
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any


@dataclass(frozen=True)
class ExternalForecast:
    """Validated external demand forecast for one branch and delivery date."""

    branch_id: str
    delivery_date: str
    data_version: str
    forecast_version: str
    expected_demand_by_sku: dict[str, float]
    availability_known_by_sku: dict[str, bool]
    warnings: tuple[str, ...]


class ForecastAdapterError(ValueError):
    """Raised when the external forecast response fails contract validation."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def validate_forecast_payload(
    payload: Any,
    *,
    expected_branch_id: str,
    expected_delivery_date: date,
    known_skus: Collection[str],
    expected_data_version: str | None = None,
) -> ExternalForecast:
    """Verify branch, delivery date, data version, and per-SKU demand invariants."""
    if not isinstance(payload, dict):
        raise ForecastAdapterError("invalid_payload", "Forecast payload must be object")

    branch_id = payload.get("branch_id")
    if branch_id != expected_branch_id:
        raise ForecastAdapterError(
            "branch_mismatch",
            f"Expected branch_id={expected_branch_id!r}, got {branch_id!r}",
        )

    delivery_str = expected_delivery_date.isoformat()
    if payload.get("delivery_date") != delivery_str:
        raise ForecastAdapterError(
            "delivery_date_mismatch",
            f"Expected delivery_date={delivery_str!r}, "
            f"got {payload.get('delivery_date')!r}",
        )

    data_version = payload.get("data_version")
    if not isinstance(data_version, str) or not data_version.strip():
        raise ForecastAdapterError("missing_data_version", "Missing data_version")
    if expected_data_version is not None and data_version != expected_data_version:
        raise ForecastAdapterError(
            "data_version_mismatch",
            f"Expected data_version={expected_data_version!r}, got {data_version!r}",
        )

    forecast_version = payload.get("forecast_version")
    if not isinstance(forecast_version, str) or not forecast_version.strip():
        raise ForecastAdapterError(
            "missing_forecast_version", "Missing forecast_version"
        )

    raw_items = payload.get("items")
    if not isinstance(raw_items, list):
        raise ForecastAdapterError("invalid_items", "Forecast items must be a list")

    known_set = set(known_skus)
    expected_by_sku: dict[str, float] = {}
    avail_by_sku: dict[str, bool] = {}
    warnings: list[str] = [
        str(w) for w in payload.get("warnings", []) if isinstance(w, str)
    ]

    for row in raw_items:
        if not isinstance(row, dict):
            continue
        sku = row.get("sku_id")
        if not isinstance(sku, str) or sku not in known_set:
            continue
        raw_demand = row.get("expected_demand_units")
        if (
            isinstance(raw_demand, bool)
            or not isinstance(raw_demand, (int, float))
            or not math.isfinite(raw_demand)
            or raw_demand < 0
        ):
            warnings.append(f"rejected_sku_demand:{sku}")
            continue
        expected_by_sku[sku] = float(raw_demand)
        avail = row.get("availability_known")
        if isinstance(avail, bool):
            avail_by_sku[sku] = avail

    return ExternalForecast(
        branch_id=expected_branch_id,
        delivery_date=delivery_str,
        data_version=data_version.strip(),
        forecast_version=forecast_version.strip(),
        expected_demand_by_sku=expected_by_sku,
        availability_known_by_sku=avail_by_sku,
        warnings=tuple(warnings),
    )


def fetch_branch_forecast(
    *,
    branch_id: str,
    delivery_date: date,
    known_skus: Collection[str],
    dish_routes: Mapping[str, str] | None = None,
    base_url: str | None = None,
    api_token: str | None = None,
    timeout_sec: float = 5.0,
) -> tuple[ExternalForecast | None, str | None]:
    """Fetch and validate an optional ML forecast; never raises on service failure."""
    resolved_url = (
        base_url if base_url is not None else os.environ.get("ML_SERVICE_URL", "")
    ).strip()
    if not resolved_url:
        return None, None

    token = (
        api_token
        if api_token is not None
        else os.environ.get("ML_API_TOKEN", "").strip()
    )
    endpoint = resolved_url.rstrip("/") + "/api/v1/forecast/predict"
    body: dict[str, Any] = {
        "branch_id": branch_id,
        "delivery_date": delivery_date.isoformat(),
    }
    if dish_routes:
        body["dish_routes"] = dict(dish_routes)

    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    req = urllib.request.Request(
        endpoint,
        data=json.dumps(body).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            if resp.status != 200:
                return None, f"external_forecast_http_{resp.status}"
            raw = resp.read().decode("utf-8")
            payload = json.loads(raw)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None, "external_forecast_unavailable"

    try:
        forecast = validate_forecast_payload(
            payload,
            expected_branch_id=branch_id,
            expected_delivery_date=delivery_date,
            known_skus=known_skus,
        )
    except ForecastAdapterError as exc:
        return None, f"external_forecast_rejected:{exc.code}"
    return forecast, None
