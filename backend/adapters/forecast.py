"""Optional HTTP adapter for the standalone fresh-autoorder ML service."""

from __future__ import annotations

import json
import math
import os
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

MAX_RESPONSE_BYTES = 10 * 1024 * 1024  # 10 MiB hard cap
EXPECTED_SCENARIO_COUNT = 20
REQUIRED_OPTION_IDS = ("lean", "balance", "stock")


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


@dataclass(frozen=True)
class ExternalScenarioPlan:
    """Validated 20 hourly ML scenarios and 3 MILP options for one branch-day."""

    branch_id: str
    delivery_date: str
    data_version: str
    interval_starts: tuple[str, ...]
    demand_by_scenario: tuple[dict[str, list[int]], ...]
    options_by_id: dict[str, dict[str, int]]
    availability_known_by_sku: dict[str, bool]
    warnings: tuple[str, ...]


class ForecastAdapterError(ValueError):
    """Raised when the external forecast response fails contract validation."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(
            req.full_url, code, "Redirects are disabled", headers, fp
        )


def _validate_http_url(base_url: str) -> str:
    parsed = urllib.parse.urlparse(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ForecastAdapterError(
            "invalid_service_url",
            f"ML_SERVICE_URL must use http/https scheme, got {base_url!r}",
        )
    return base_url.rstrip("/")


def _post_json(
    *,
    base_url: str,
    path: str,
    body: dict[str, Any],
    api_token: str | None,
    timeout_sec: float,
) -> tuple[Any | None, str | None]:
    try:
        root = _validate_http_url(base_url)
    except ForecastAdapterError as exc:
        return None, f"external_forecast_rejected:{exc.code}"

    endpoint = root + path
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if api_token:
        headers["Authorization"] = f"Bearer {api_token}"

    req = urllib.request.Request(
        endpoint,
        data=json.dumps(body).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    opener = urllib.request.build_opener(_NoRedirectHandler)
    try:
        with opener.open(req, timeout=timeout_sec) as resp:
            if resp.status != 200:
                return None, f"external_forecast_http_{resp.status}"
            raw_bytes = resp.read(MAX_RESPONSE_BYTES + 1)
            if len(raw_bytes) > MAX_RESPONSE_BYTES:
                return None, "external_forecast_response_too_large"
            payload = json.loads(raw_bytes.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return None, f"external_forecast_http_{exc.code}"
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None, "external_forecast_unavailable"
    return payload, None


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


def validate_scenarios_payload(
    payload: Any,
    *,
    expected_branch_id: str,
    expected_delivery_date: date,
    known_skus: Collection[str],
) -> ExternalScenarioPlan:
    """Validate 20 hourly ML scenarios and 3 MILP options before merging in Django."""
    if not isinstance(payload, dict):
        raise ForecastAdapterError("invalid_payload", "Scenarios payload must be dict")

    if payload.get("branch_id") != expected_branch_id:
        raise ForecastAdapterError(
            "branch_mismatch",
            f"Expected branch_id={expected_branch_id!r}, "
            f"got {payload.get('branch_id')!r}",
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

    raw_starts = payload.get("interval_starts")
    if (
        not isinstance(raw_starts, list)
        or not raw_starts
        or not all(isinstance(s, str) and len(s) == 5 for s in raw_starts)
    ):
        raise ForecastAdapterError(
            "invalid_intervals", "interval_starts must be a non-empty list of HH:MM"
        )
    n_slots = len(raw_starts)

    raw_scenarios = payload.get("scenarios")
    if (
        not isinstance(raw_scenarios, list)
        or len(raw_scenarios) != EXPECTED_SCENARIO_COUNT
    ):
        raise ForecastAdapterError(
            "invalid_scenario_count",
            f"Expected {EXPECTED_SCENARIO_COUNT} scenarios",
        )

    known_set = set(known_skus)
    avail_by_sku: dict[str, bool] = {}
    raw_dishes = payload.get("dishes")
    if isinstance(raw_dishes, list):
        for dish in raw_dishes:
            if not isinstance(dish, dict):
                continue
            sku = dish.get("sku")
            avail = dish.get("availability_known")
            if isinstance(sku, str) and sku in known_set and isinstance(avail, bool):
                avail_by_sku[sku] = avail

    warnings: list[str] = []
    demand_by_scenario: list[dict[str, list[int]]] = []
    for scenario in raw_scenarios:
        if not isinstance(scenario, dict) or not isinstance(
            scenario.get("demand"), dict
        ):
            raise ForecastAdapterError(
                "invalid_scenario_row", "Each scenario must have a demand mapping"
            )
        clean_demand: dict[str, list[int]] = {}
        for sku, series in scenario["demand"].items():
            if sku not in known_set:
                continue
            if (
                not isinstance(series, list)
                or len(series) != n_slots
                or any(type(v) is not int or v < 0 for v in series)
            ):
                warnings.append(f"rejected_scenario_sku:{sku}")
                continue
            clean_demand[sku] = list(series)
        demand_by_scenario.append(clean_demand)

    options_by_id: dict[str, dict[str, int]] = {}
    raw_options = payload.get("options")
    if isinstance(raw_options, list):
        for opt in raw_options:
            if not isinstance(opt, dict):
                continue
            opt_id = opt.get("id")
            qtys = opt.get("quantities")
            if opt_id not in REQUIRED_OPTION_IDS or not isinstance(qtys, dict):
                continue
            clean_q: dict[str, int] = {}
            for sku, qty in qtys.items():
                if sku not in known_set:
                    continue
                if type(qty) is not int or qty < 0:
                    warnings.append(f"rejected_option_sku:{opt_id}:{sku}")
                    continue
                clean_q[sku] = qty
            options_by_id[opt_id] = clean_q

    return ExternalScenarioPlan(
        branch_id=expected_branch_id,
        delivery_date=delivery_str,
        data_version=data_version.strip(),
        interval_starts=tuple(raw_starts),
        demand_by_scenario=tuple(demand_by_scenario),
        options_by_id=options_by_id,
        availability_known_by_sku=avail_by_sku,
        warnings=tuple(dict.fromkeys(warnings)),
    )


def fetch_branch_forecast(
    *,
    branch_id: str,
    delivery_date: date,
    known_skus: Collection[str],
    dish_routes: Mapping[str, str] | None = None,
    base_url: str | None = None,
    api_token: str | None = None,
    timeout_sec: float = 15.0,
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
    body: dict[str, Any] = {
        "branch_id": branch_id,
        "delivery_date": delivery_date.isoformat(),
    }
    if dish_routes:
        body["dish_routes"] = dict(dish_routes)

    payload, err = _post_json(
        base_url=resolved_url,
        path="/api/v1/forecast/predict",
        body=body,
        api_token=token or None,
        timeout_sec=timeout_sec,
    )
    if err is not None:
        return None, err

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


def fetch_branch_scenarios(
    *,
    branch_id: str,
    delivery_date: date,
    known_skus: Collection[str],
    dish_routes: Mapping[str, str] | None = None,
    economics_override: Mapping[str, Mapping[str, int]] | None = None,
    base_url: str | None = None,
    api_token: str | None = None,
    timeout_sec: float = 15.0,
) -> tuple[ExternalScenarioPlan | None, str | None]:
    """Fetch 20 hourly ML scenarios and 3 MILP options with safe fallback."""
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
    body: dict[str, Any] = {
        "branch_id": branch_id,
        "delivery_date": delivery_date.isoformat(),
        "backend_contract": "v2_target",
    }
    if dish_routes:
        body["dish_routes"] = dict(dish_routes)
    if economics_override:
        body["economics_override"] = {
            sku: dict(vals) for sku, vals in economics_override.items()
        }

    payload, err = _post_json(
        base_url=resolved_url,
        path="/api/v1/scenarios/generate",
        body=body,
        api_token=token or None,
        timeout_sec=timeout_sec,
    )
    if err is not None:
        return None, err

    try:
        plan = validate_scenarios_payload(
            payload,
            expected_branch_id=branch_id,
            expected_delivery_date=delivery_date,
            known_skus=known_skus,
        )
    except ForecastAdapterError as exc:
        return None, f"external_scenarios_rejected:{exc.code}"
    return plan, None
