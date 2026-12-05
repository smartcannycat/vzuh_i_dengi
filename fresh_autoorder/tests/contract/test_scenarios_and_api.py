"""Contract tests: 20 scenarios, backend/orders bridge, dry_run, idempotency."""

from __future__ import annotations

import asyncio
import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

from app.application.calibrate_service import CalibrationService
from app.application.ingest_service import IngestService
from app.application.order_service import ForecastOrderService
from app.application.train_service import TrainingService
from app.core.errors import IdempotencyConflictError
from app.dq.gates import DataQualityGateEngine
from app.infrastructure.adapters.vzuh_synth import VzuhSynthAdapter
from app.infrastructure.config_loader import load_branch_profile
from app.infrastructure.db.repositories import InMemoryStateRepository
from app.infrastructure.storage import LocalArtifactStore
from app.ml.explain import ForecastExplainer
from app.ml.features import LeakageSafeFeatureStore
from app.ml.profile_wh import OrderStatProfileEstimator
from app.ml.quantile_gbdt import DEFAULT_QUANTILES_10
from app.ml.scenarios import HourlyScenarioBuilder
from app.ml.target import TargetBuilder
from app.optimizer.variants import ThreeVariantPlanner
from tests.unit.test_target_and_profile_wh import _build_synthetic_panel

SERVICE_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = SERVICE_ROOT.parent
if (REPO_ROOT / "backend").exists() and str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
    from backend.orders import evaluate_orders  # noqa: E402
else:
    evaluate_orders = None


class ScenariosAndServiceContractTests(unittest.TestCase):
    def test_20_hourly_scenarios_dec31_cold_start_and_backend_orders_compat(
        self,
    ) -> None:
        ds = _build_synthetic_panel(10)
        est = OrderStatProfileEstimator(min_subcat_samples=3, min_workshop_samples=3)
        est.fit(ds, train_end_date=dt.date(2025, 1, 18))

        # Scenario 1: full target contract (availability_known + Dec 31 no markdown).
        builder = HourlyScenarioBuilder()
        q_mat = np.array([[4, 5, 6, 7, 8, 9, 10, 11, 12, 14]], dtype=np.float64)
        dec31_payload = builder.build_evaluate_request(
            branch=ds.branch,
            delivery_date=dt.date(2025, 12, 31),
            data_version="synth-base-v1",
            skus=list(ds.skus.values()),
            input_quantiles=DEFAULT_QUANTILES_10,
            calibrated_unit_quantiles=q_mat,
            profile_estimator=est,
            options_quantities={
                "lean": {"SKU_051": 7},
                "balance": {"SKU_051": 9},
                "stock": {"SKU_051": 11},
            },
            is_no_markdown_day=True,
            include_availability_known=True,
        )
        self.assertEqual(len(dec31_payload["scenarios"]), 20)
        self.assertEqual(len(dec31_payload["options"]), 3)
        self.assertFalse(dec31_payload["dishes"][0]["discountable"])
        self.assertTrue(dec31_payload["dishes"][0]["availability_known"])

        if evaluate_orders is not None:
            compat_payload = builder.build_evaluate_request(
                branch=ds.branch,
                delivery_date=dt.date(2025, 12, 31),
                data_version="synth-base-v1",
                skus=list(ds.skus.values()),
                input_quantiles=DEFAULT_QUANTILES_10,
                calibrated_unit_quantiles=q_mat,
                profile_estimator=est,
                options_quantities={
                    "lean": {"SKU_051": 7},
                    "balance": {"SKU_051": 9},
                    "stock": {"SKU_051": 11},
                },
                is_no_markdown_day=True,
                include_availability_known=False,
            )
            eval_res = evaluate_orders(compat_payload)
            self.assertEqual(eval_res["branch_id"], "tukhachevskogo-31")
            self.assertIn(
                eval_res["recommended_id"], {"lean", "balance", "stock", None}
            )

    def test_end_to_end_application_services_dry_run_idempotency_and_feedback(
        self,
    ) -> None:
        ds = _build_synthetic_panel(50)
        branch = load_branch_profile(
            SERVICE_ROOT / "configs" / "branch_tukhachevskogo.yaml"
        )
        _ = branch

        async def _run() -> None:
            with tempfile.TemporaryDirectory() as tmp:
                repo = InMemoryStateRepository()
                store = LocalArtifactStore(Path(tmp))
                t_builder = TargetBuilder()
                f_store = LeakageSafeFeatureStore()
                dq = DataQualityGateEngine()
                _ = IngestService(
                    loader=VzuhSynthAdapter(), dq_engine=dq, state_repo=repo
                )
                dq_report = dq.validate(ds)

                train_svc = TrainingService(
                    target_builder=t_builder,
                    feature_store=f_store,
                    artifact_store=store,
                    state_repo=repo,
                )
                bundle = await train_svc.train_and_register(
                    ds,
                    dq_report,
                    train_end_date=dt.date(2025, 2, 10),
                    cal_end_date=dt.date(2025, 2, 24),
                    backend="numpy_gbdt",
                )

                cal_svc = CalibrationService(
                    target_builder=t_builder,
                    feature_store=f_store,
                    artifact_store=store,
                )
                await cal_svc.refresh_calibration(
                    ds, dq_report, bundle, cal_end_date=dt.date(2025, 2, 24)
                )

                order_svc = ForecastOrderService(
                    target_builder=t_builder,
                    feature_store=f_store,
                    planner=ThreeVariantPlanner(),
                    scenario_builder=HourlyScenarioBuilder(),
                    explainer=ForecastExplainer(),
                    artifact_store=store,
                    state_repo=repo,
                )

                target_day = dt.date(2025, 2, 26)
                req_dry = {
                    "branch_id": "tukhachevskogo-31",
                    "order_date": "2025-02-25",
                    "delivery_date": target_day.isoformat(),
                    "mode": "three_variants",
                    "dry_run": True,
                }
                res_dry = await order_svc.calculate_orders(ds, req_dry)
                self.assertNotIn("recommended_variant", res_dry)
                self.assertEqual(len(repo.runs_by_id), 0)

                req_save = {**req_dry, "dry_run": False}
                res_1 = await order_svc.calculate_orders(
                    ds, req_save, idempotency_key="idem-001"
                )
                res_2 = await order_svc.calculate_orders(
                    ds, req_save, idempotency_key="idem-001"
                )
                self.assertEqual(res_1["run_id"], res_2["run_id"])
                self.assertEqual(len(repo.runs_by_id), 1)

                with self.assertRaises(IdempotencyConflictError):
                    await order_svc.calculate_orders(
                        ds,
                        {**req_save, "mode": "single_milp"},
                        idempotency_key="idem-001",
                    )

                scen = await order_svc.generate_scenarios_20(
                    ds,
                    {
                        "delivery_date": target_day.isoformat(),
                        "include_availability_known": True,
                    },
                )
                self.assertEqual(len(scen["scenarios"]), 20)

                fc = await order_svc.predict_forecast(
                    ds, {"delivery_date": target_day.isoformat()}
                )
                self.assertEqual(fc["branch_id"], "tukhachevskogo-31")

                fb = await order_svc.record_override_feedback(
                    {
                        "branch_id": "tukhachevskogo-31",
                        "delivery_date": target_day.isoformat(),
                        "sku_id": "SKU_051",
                        "order_version": 2,
                        "system_qty": 9,
                        "manual_qty": 11,
                        "reason": "Локальная акция",
                    }
                )
                self.assertEqual(fb["status"], "RECORDED")
                metrics = await order_svc.get_monitoring_metrics()
                self.assertEqual(metrics["override_events"], 1)

        asyncio.run(_run())

    def test_container_autoload_champion_and_fastapi_routes_registered(self) -> None:
        import importlib.util
        import time

        from app.core.settings import ServiceSettings
        from app.main import build_container, create_app

        ds = _build_synthetic_panel(40)
        dq = DataQualityGateEngine().validate(ds)

        async def _prep(tmp_dir: Path) -> str:
            repo = InMemoryStateRepository()
            store = LocalArtifactStore(tmp_dir)
            train_svc = TrainingService(
                target_builder=TargetBuilder(),
                feature_store=LeakageSafeFeatureStore(),
                artifact_store=store,
                state_repo=repo,
            )
            bundle = await train_svc.train_and_register(
                ds,
                dq,
                train_end_date=dt.date(2025, 2, 10),
                cal_end_date=dt.date(2025, 2, 18),
                backend="numpy_gbdt",
            )
            return bundle.model_version

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ver = asyncio.run(_prep(tmp_path))
            time.sleep(0.01)
            settings = ServiceSettings(
                config_dir=SERVICE_ROOT / "configs",
                data_dir=SERVICE_ROOT.parent / "data",
                artifacts_dir=tmp_path,
                fva_dir=tmp_path,
                branch_config_name="branch_tukhachevskogo.yaml",
                postgres_host="localhost",
                postgres_port=5432,
                postgres_db="test",
                postgres_user="test",
                postgres_password="",
            )
            container = build_container(settings)
            self.assertEqual(container.state_repo.champion_version, ver)
            self.assertEqual(container.artifact_store.latest_model_version(), ver)

            if importlib.util.find_spec("fastapi") is not None:
                app = create_app(settings)
                paths = set(app.openapi()["paths"].keys())
                for expected in (
                    "/",
                    "/health/live",
                    "/health/ready",
                    "/api/v1/demo/summary",
                    "/api/v1/orders/calculate",
                    "/api/v1/orders/batch-run",
                    "/api/v1/scenarios/generate",
                    "/metrics",
                ):
                    self.assertIn(expected, paths)

                if importlib.util.find_spec("httpx") is not None:
                    from fastapi.testclient import TestClient

                    client = TestClient(app)
                    health = client.get("/health/ready")
                    self.assertEqual(health.status_code, 200)
                    self.assertIn("X-Request-ID", health.headers)
                    metrics_resp = client.get("/metrics")
                    self.assertEqual(metrics_resp.status_code, 200)
                    self.assertIn("fresh_autoorder_requests_total", metrics_resp.text)

                    bad_path = client.post(
                        "/api/v1/orders/calculate",
                        json={
                            "source_dir": "../backend",
                            "branch_id": "tukhachevskogo-31",
                            "order_date": "2025-02-19",
                            "delivery_date": "2025-02-20",
                            "dry_run": True,
                        },
                    )
                    self.assertEqual(bad_path.status_code, 400)
                    self.assertEqual(
                        bad_path.json()["error_code"], "INVALID_CONFIGURATION"
                    )
                else:
                    from app.api.v1.router import _resolve_source_dir
                    from app.core.errors import InvalidConfigurationError

                    with self.assertRaises(InvalidConfigurationError):
                        _resolve_source_dir(container, "../backend")

    def test_77_sku_evaluate_orders_t_plus_1_closed_day_and_overrides(self) -> None:
        from dataclasses import replace

        base_dir = REPO_ROOT / "data" / "synthetic" / "base"
        if not base_dir.exists():
            self.skipTest("data/synthetic/base not generated")

        branch = load_branch_profile(
            SERVICE_ROOT / "configs" / "branch_tukhachevskogo.yaml"
        )
        ds = VzuhSynthAdapter().load(base_dir, branch, data_version="synth-base-v1")

        # Add closed day and test future T+1 date outside daily fact horizon.
        cal_with_closed = dict(ds.calendar)
        cal_with_closed[dt.date(2026, 1, 1)] = replace(
            cal_with_closed[dt.date(2026, 1, 1)],
            op_override="store_closed",
        )
        ds = replace(ds, calendar=cal_with_closed)
        dq = DataQualityGateEngine().validate(ds)

        async def _run() -> None:
            with tempfile.TemporaryDirectory() as tmp:
                tmp_path = Path(tmp)
                repo = InMemoryStateRepository()
                store = LocalArtifactStore(tmp_path)
                t_builder = TargetBuilder()
                f_store = LeakageSafeFeatureStore()
                train_svc = TrainingService(
                    target_builder=t_builder,
                    feature_store=f_store,
                    artifact_store=store,
                    state_repo=repo,
                )
                cal_svc = CalibrationService(
                    target_builder=t_builder,
                    feature_store=f_store,
                    artifact_store=store,
                    state_repo=repo,
                )
                order_svc = ForecastOrderService(
                    target_builder=t_builder,
                    feature_store=f_store,
                    artifact_store=store,
                    state_repo=repo,
                    explainer=ForecastExplainer(),
                    scenario_builder=HourlyScenarioBuilder(),
                    planner=ThreeVariantPlanner(),
                    default_backend_contract="v1_legacy",
                )
                bundle = await train_svc.train_and_register(
                    ds,
                    dq,
                    train_end_date=dt.date(2025, 11, 30),
                    cal_end_date=dt.date(2025, 12, 29),
                    backend="numpy_gbdt",
                )
                await cal_svc.refresh_calibration(
                    ds, dq, bundle, cal_end_date=dt.date(2025, 12, 29)
                )

                # 1. Closed day returns 0 units across all 3 variants + STORE_CLOSED.
                closed_res = await order_svc.calculate_orders(
                    ds,
                    {
                        "branch_id": "tukhachevskogo-31",
                        "order_date": "2025-12-31",
                        "delivery_date": "2026-01-01",
                        "dry_run": True,
                    },
                    dq_report=dq,
                )
                self.assertIn("STORE_CLOSED", closed_res["warnings"])
                for var in closed_res["variants"].values():
                    self.assertEqual(var["total_units"], 0)

                # 2. Future T+1 date beyond dataset horizon works + odd-price legacy.
                t1_res = await order_svc.calculate_orders(
                    ds,
                    {
                        "branch_id": "tukhachevskogo-31",
                        "order_date": "2026-12-31",
                        "delivery_date": "2027-01-01",
                        "dry_run": False,
                        "economics_override": {
                            "SKU_051": {
                                "price_kopecks": 51429,
                                "cost_kopecks": 18000,
                            }
                        },
                    },
                    idempotency_key="future-t1",
                    dq_report=dq,
                )
                self.assertGreater(
                    t1_res["variants"]["balance"]["total_units"], 0
                )
                with self.assertRaises(IdempotencyConflictError):
                    await order_svc.calculate_orders(
                        ds,
                        {
                            "branch_id": "tukhachevskogo-31",
                            "order_date": "2026-12-31",
                            "delivery_date": "2027-01-01",
                            "dry_run": False,
                            "force_recalculate": True,
                        },
                        idempotency_key="future-t1",
                        dq_report=dq,
                    )

                scen_legacy = await order_svc.generate_scenarios_20(
                    ds,
                    {
                        "delivery_date": "2026-12-01",
                        "backend_contract": "v1_legacy",
                    },
                    dq_report=dq,
                )
                self.assertEqual(len(scen_legacy["dishes"]), 77)
                if evaluate_orders is not None:
                    ev = evaluate_orders(scen_legacy)
                    self.assertEqual(len(ev["options"]), 3)
                # Ensure 21:00 evening demand is non-zero.
                self.assertEqual(scen_legacy["interval_starts"][-1], "21:00")
                md_sum = sum(
                    vals[-1]
                    for s in scen_legacy["scenarios"]
                    for vals in s["demand"].values()
                )
                self.assertGreater(md_sum, 0)

                scen_v2 = await order_svc.generate_scenarios_20(
                    ds,
                    {
                        "delivery_date": "2026-12-01",
                        "backend_contract": "v2_target",
                        "include_availability_known": True,
                    },
                    dq_report=dq,
                )
                self.assertTrue(scen_v2["dishes"][0]["availability_known"])

        asyncio.run(_run())
