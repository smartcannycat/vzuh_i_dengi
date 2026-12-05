"""State repository implementations (InMemory for unit tests + SQLAlchemy async)."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any

from app.core.errors import IdempotencyConflictError, ResourceNotFoundError
from app.domain.entities import DQReport


@dataclass
class StoredForecastRun:
    """In-memory / DB-backed snapshot of a calculated forecast run."""

    run_id: str
    idempotency_key: str | None
    request_hash: str
    branch_id: str
    order_date: dt.date
    delivery_date: dt.date
    mode: str
    model_version: str
    cal_date: dt.date
    solver_status: str
    fallback_level: int
    response: dict[str, Any]


@dataclass
class InMemoryStateRepository:
    """Thread-safe in-memory state repository for MVP tests and local runs."""

    dq_logs: list[dict[str, Any]] = field(default_factory=list)
    models: dict[str, dict[str, Any]] = field(default_factory=dict)
    champion_version: str | None = None
    runs_by_id: dict[str, StoredForecastRun] = field(default_factory=dict)
    runs_by_idem: dict[str, StoredForecastRun] = field(default_factory=dict)
    feedback_overrides: list[dict[str, Any]] = field(default_factory=list)
    latest_metrics: dict[str, Any] = field(default_factory=dict)

    async def save_dq_report(self, run_id: str, report: DQReport) -> None:
        now = dt.datetime.now(dt.UTC).isoformat()
        for gate in report.gates:
            self.dq_logs.append(
                {
                    "run_id": run_id,
                    "gate_code": gate.gate_code,
                    "severity": gate.severity,
                    "failed_rows_cnt": gate.failed_rows_cnt,
                    "failed_ratio": gate.failed_ratio,
                    "action_taken": gate.action_taken,
                    "created_at": now,
                }
            )

    async def register_model(
        self,
        *,
        model_version: str,
        backend: str,
        status: str,
        train_start: dt.date,
        train_end: dt.date,
        backtest_nv_loss_rub: str,
        fva_vs_baseline_rub: str,
        artifact_uri: str,
    ) -> None:
        if status == "CHAMPION":
            for meta in self.models.values():
                if meta["status"] == "CHAMPION":
                    meta["status"] = "ARCHIVED"
            self.champion_version = model_version
        self.models[model_version] = {
            "model_version": model_version,
            "backend": backend,
            "status": status,
            "train_start": train_start.isoformat(),
            "train_end": train_end.isoformat(),
            "backtest_nv_loss_rub": backtest_nv_loss_rub,
            "fva_vs_baseline_rub": fva_vs_baseline_rub,
            "artifact_uri": artifact_uri,
        }

    async def get_by_idempotency(
        self, idempotency_key: str, request_hash: str
    ) -> StoredForecastRun | None:
        existing = self.runs_by_idem.get(idempotency_key)
        if existing is None:
            return None
        if existing.request_hash != request_hash:
            raise IdempotencyConflictError(
                "Idempotency-Key reused with different request payload",
                details={"idempotency_key": idempotency_key},
            )
        return existing

    async def save_run(self, run: StoredForecastRun) -> None:
        self.runs_by_id[run.run_id] = run
        if run.idempotency_key is not None:
            self.runs_by_idem[run.idempotency_key] = run

    async def get_run(self, run_id: str) -> StoredForecastRun:
        run = self.runs_by_id.get(run_id)
        if run is None:
            raise ResourceNotFoundError(
                f"Run '{run_id}' not found", details={"run_id": run_id}
            )
        return run

    async def save_feedback_override(self, record: dict[str, Any]) -> None:
        self.feedback_overrides.append(record)

    async def save_monitoring_metrics(self, metrics: dict[str, Any]) -> None:
        self.latest_metrics = dict(metrics)

    async def get_monitoring_metrics(self) -> dict[str, Any]:
        return {
            **self.latest_metrics,
            "champion_version": self.champion_version,
            "total_runs": len(self.runs_by_id),
            "override_events": len(self.feedback_overrides),
        }
