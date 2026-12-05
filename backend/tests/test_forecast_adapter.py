"""Unit tests for the optional ML forecast adapter (no Django or network)."""

from __future__ import annotations

import json
import unittest
import urllib.error
from datetime import date
from io import BytesIO
from unittest.mock import patch

from backend.adapters.forecast import (
    ForecastAdapterError,
    fetch_branch_forecast,
    validate_forecast_payload,
)


class _FakeResponse:
    def __init__(self, status: int, body: dict) -> None:
        self.status = status
        self._buf = BytesIO(json.dumps(body).encode("utf-8"))

    def read(self) -> bytes:
        return self._buf.read()

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


class ForecastAdapterTests(unittest.TestCase):
    def test_valid_payload_filters_unknown_skus_and_negative_demand(self) -> None:
        payload = {
            "branch_id": "tukhachevskogo-31",
            "delivery_date": "2026-12-01",
            "data_version": "vzuh-synth-base",
            "forecast_version": "qgrid-lgbm-v2",
            "items": [
                {
                    "sku_id": "SKU_001",
                    "expected_demand_units": 6.5,
                    "availability_known": True,
                },
                {
                    "sku_id": "SKU_002",
                    "expected_demand_units": -2.0,
                    "availability_known": True,
                },
                {
                    "sku_id": "UNKNOWN_SKU",
                    "expected_demand_units": 10.0,
                    "availability_known": True,
                },
            ],
            "warnings": ["COLD_START:1"],
        }
        forecast = validate_forecast_payload(
            payload,
            expected_branch_id="tukhachevskogo-31",
            expected_delivery_date=date(2026, 12, 1),
            known_skus={"SKU_001", "SKU_002"},
        )
        self.assertEqual(forecast.expected_demand_by_sku, {"SKU_001": 6.5})
        self.assertEqual(forecast.availability_known_by_sku, {"SKU_001": True})
        self.assertIn("rejected_sku_demand:SKU_002", forecast.warnings)
        self.assertIn("COLD_START:1", forecast.warnings)

    def test_rejects_mismatched_branch_date_or_data_version(self) -> None:
        base = {
            "branch_id": "other-branch",
            "delivery_date": "2026-12-01",
            "data_version": "v1",
            "forecast_version": "m1",
            "items": [],
        }
        with self.assertRaises(ForecastAdapterError) as ctx:
            validate_forecast_payload(
                base,
                expected_branch_id="tukhachevskogo-31",
                expected_delivery_date=date(2026, 12, 1),
                known_skus={"SKU_001"},
            )
        self.assertEqual(ctx.exception.code, "branch_mismatch")

        with self.assertRaises(ForecastAdapterError) as ctx:
            validate_forecast_payload(
                {
                    **base,
                    "branch_id": "tukhachevskogo-31",
                    "delivery_date": "2026-12-02",
                },
                expected_branch_id="tukhachevskogo-31",
                expected_delivery_date=date(2026, 12, 1),
                known_skus={"SKU_001"},
            )
        self.assertEqual(ctx.exception.code, "delivery_date_mismatch")

        with self.assertRaises(ForecastAdapterError) as ctx:
            validate_forecast_payload(
                {**base, "branch_id": "tukhachevskogo-31"},
                expected_branch_id="tukhachevskogo-31",
                expected_delivery_date=date(2026, 12, 1),
                known_skus={"SKU_001"},
                expected_data_version="v2",
            )
        self.assertEqual(ctx.exception.code, "data_version_mismatch")

    def test_fetch_returns_none_when_unconfigured_or_unavailable(self) -> None:
        forecast, issue = fetch_branch_forecast(
            branch_id="tukhachevskogo-31",
            delivery_date=date(2026, 12, 1),
            known_skus={"SKU_001"},
            base_url="",
        )
        self.assertIsNone(forecast)
        self.assertIsNone(issue)

        with patch(
            "urllib.request.urlopen",
            side_effect=urllib.error.URLError("connection refused"),
        ):
            forecast, issue = fetch_branch_forecast(
                branch_id="tukhachevskogo-31",
                delivery_date=date(2026, 12, 1),
                known_skus={"SKU_001"},
                base_url="http://ml-autoorder:8001",
            )
        self.assertIsNone(forecast)
        self.assertEqual(issue, "external_forecast_unavailable")

    def test_fetch_sends_bearer_token_and_validates_response(self) -> None:
        captured: dict[str, object] = {}

        def fake_urlopen(req: urllib.request.Request, timeout: float = 5.0):
            captured["url"] = req.full_url
            captured["auth"] = req.get_header("Authorization")
            return _FakeResponse(
                200,
                {
                    "branch_id": "tukhachevskogo-31",
                    "delivery_date": "2026-12-01",
                    "data_version": "vzuh-synth-base",
                    "forecast_version": "qgrid-lgbm-v2",
                    "items": [
                        {
                            "sku_id": "SKU_001",
                            "expected_demand_units": 4.0,
                            "availability_known": True,
                        }
                    ],
                    "warnings": [],
                },
            )

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            forecast, issue = fetch_branch_forecast(
                branch_id="tukhachevskogo-31",
                delivery_date=date(2026, 12, 1),
                known_skus={"SKU_001"},
                base_url="http://ml-autoorder:8001",
                api_token="secret-token",
            )
        self.assertIsNone(issue)
        self.assertIsNotNone(forecast)
        assert forecast is not None
        self.assertEqual(
            captured["url"], "http://ml-autoorder:8001/api/v1/forecast/predict"
        )
        self.assertEqual(captured["auth"], "Bearer secret-token")
        self.assertEqual(forecast.expected_demand_by_sku, {"SKU_001": 4.0})
