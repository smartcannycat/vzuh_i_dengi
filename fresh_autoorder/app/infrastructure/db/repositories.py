"""State repository implementations (InMemory + async SQLAlchemy PostgreSQL)."""

from __future__ import annotations

import asyncio
import datetime as dt
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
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
    dry_run: bool = False
    snapshot_hash: str = ""
    latency_ms: int = 0


@dataclass
class InMemoryStateRepository:
    """Async-safe in-memory StateRepositoryPort implementation."""

    dq_logs: list[dict[str, Any]] = field(default_factory=list)
    profile_wh_rows: list[dict[str, Any]] = field(default_factory=list)
    cqr_rows: list[dict[str, Any]] = field(default_factory=list)
    models: dict[str, dict[str, Any]] = field(default_factory=dict)
    _champion_version: str | None = None
    runs_by_id: dict[str, StoredForecastRun] = field(default_factory=dict)
    runs_by_idem: dict[str, StoredForecastRun] = field(default_factory=dict)
    items_by_run: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    feedback_overrides: list[dict[str, Any]] = field(default_factory=list)
    latest_metrics: dict[str, Any] = field(default_factory=dict)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    @property
    def champion_version(self) -> str | None:
        return self._champion_version

    @champion_version.setter
    def champion_version(self, value: str | None) -> None:
        self._champion_version = value

    async def ping(self) -> bool:
        return True

    async def save_dq_report(self, run_id: str, report: DQReport) -> None:
        now = dt.datetime.now(dt.UTC).isoformat()
        async with self._lock:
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
        async with self._lock:
            if status == "CHAMPION":
                for meta in self.models.values():
                    if meta["status"] == "CHAMPION":
                        meta["status"] = "ARCHIVED"
                self._champion_version = model_version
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

    async def save_profile_wh(self, rows: Sequence[dict[str, Any]]) -> None:
        async with self._lock:
            self.profile_wh_rows.extend(rows)

    async def save_cqr_state(
        self,
        *,
        cal_date: dt.date,
        model_version: str,
        rows: Sequence[dict[str, Any]],
    ) -> None:
        async with self._lock:
            self.cqr_rows = [
                r
                for r in self.cqr_rows
                if not (
                    r.get("cal_date") == cal_date
                    and r.get("model_version") == model_version
                )
            ]
            self.cqr_rows.extend(
                {**r, "cal_date": cal_date, "model_version": model_version}
                for r in rows
            )

    async def get_by_idempotency(
        self, idempotency_key: str, request_hash: str
    ) -> StoredForecastRun | None:
        async with self._lock:
            existing = self.runs_by_idem.get(idempotency_key)
            if existing is None:
                return None
            if existing.request_hash != request_hash:
                raise IdempotencyConflictError(
                    "Idempotency-Key reused with different request payload",
                    details={"idempotency_key": idempotency_key},
                )
            return existing

    async def save_run(
        self, run: StoredForecastRun, items: Sequence[dict[str, Any]] = ()
    ) -> None:
        async with self._lock:
            if (
                run.idempotency_key is not None
                and run.idempotency_key in self.runs_by_idem
            ):
                raise IdempotencyConflictError(
                    "Idempotency-Key already exists; supply a new key to recalculate",
                    details={"idempotency_key": run.idempotency_key},
                )
            self.runs_by_id[run.run_id] = run
            if items:
                self.items_by_run[run.run_id] = list(items)
            if run.idempotency_key is not None:
                self.runs_by_idem[run.idempotency_key] = run

    async def get_run(self, run_id: str) -> StoredForecastRun:
        async with self._lock:
            run = self.runs_by_id.get(run_id)
            if run is None:
                raise ResourceNotFoundError(
                    f"Run '{run_id}' not found", details={"run_id": run_id}
                )
            return run

    async def save_feedback_override(self, record: dict[str, Any]) -> None:
        async with self._lock:
            self.feedback_overrides.append(record)

    async def save_monitoring_metrics(self, metrics: dict[str, Any]) -> None:
        async with self._lock:
            self.latest_metrics = dict(metrics)

    async def get_monitoring_metrics(self) -> dict[str, Any]:
        async with self._lock:
            n_runs = len(self.runs_by_id)
            n_ov = len(self.feedback_overrides)
            n_items = sum(len(v) for v in self.items_by_run.values())
            ov_rate = round(n_ov / max(1, n_items), 4) if n_items else 0.0
            meta = (
                self.models.get(self._champion_version, {})
                if self._champion_version
                else {}
            )
            return {
                **self.latest_metrics,
                "champion_version": self._champion_version,
                "champion_nv_loss_rub": meta.get("backtest_nv_loss_rub"),
                "champion_fva_vs_baseline_rub": meta.get("fva_vs_baseline_rub"),
                "total_runs": n_runs,
                "total_forecast_items": n_items,
                "override_events": n_ov,
                "override_rate": ov_rate,
            }


class PostgresStateRepository:
    """Async SQLAlchemy 2.0 StateRepositoryPort backed by PostgreSQL 17."""

    def __init__(self, database_url: str) -> None:
        from sqlalchemy.ext.asyncio import (  # type: ignore[import-not-found]
            async_sessionmaker,
            create_async_engine,
        )

        self._engine = create_async_engine(database_url, pool_pre_ping=True)
        self._session_factory = async_sessionmaker(
            self._engine, expire_on_commit=False
        )
        self._champion_version: str | None = None

    @property
    def champion_version(self) -> str | None:
        return self._champion_version

    @champion_version.setter
    def champion_version(self, value: str | None) -> None:
        self._champion_version = value

    async def ping(self) -> bool:
        from sqlalchemy import text  # type: ignore[import-not-found]

        try:
            async with self._engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return True
        except Exception:
            return False

    async def close(self) -> None:
        """Dispose async SQLAlchemy engine pool on shutdown."""
        await self._engine.dispose()

    async def sync_champion_cache(self) -> str | None:
        from sqlalchemy import select  # type: ignore[import-not-found]

        from app.infrastructure.db.models import ModelRegistryMetaRow

        async with self._session_factory() as session:
            stmt = (
                select(ModelRegistryMetaRow.model_version)
                .where(ModelRegistryMetaRow.status == "CHAMPION")
                .order_by(ModelRegistryMetaRow.promoted_at.desc())
                .limit(1)
            )
            ver = await session.scalar(stmt)
            self._champion_version = str(ver) if ver is not None else None
            return self._champion_version

    async def save_dq_report(self, run_id: str, report: DQReport) -> None:
        from app.infrastructure.db.models import DqAuditLogRow

        now = dt.datetime.now(dt.UTC)
        async with self._session_factory() as session:
            for gate in report.gates:
                session.add(
                    DqAuditLogRow(
                        run_id=run_id,
                        gate_code=gate.gate_code,
                        severity=gate.severity,
                        failed_rows_cnt=gate.failed_rows_cnt,
                        failed_ratio=gate.failed_ratio,
                        action_taken=gate.action_taken,
                        created_at=now,
                    )
                )
            await session.commit()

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
        from sqlalchemy import update  # type: ignore[import-not-found]

        from app.infrastructure.db.models import ModelRegistryMetaRow

        now = dt.datetime.now(dt.UTC)
        async with self._session_factory() as session:
            if status == "CHAMPION":
                await session.execute(
                    update(ModelRegistryMetaRow)
                    .where(ModelRegistryMetaRow.status == "CHAMPION")
                    .values(status="ARCHIVED")
                )
                self._champion_version = model_version
            existing = await session.get(ModelRegistryMetaRow, model_version)
            if existing is None:
                session.add(
                    ModelRegistryMetaRow(
                        model_version=model_version,
                        backend=backend,
                        status=status,
                        train_start=train_start,
                        train_end=train_end,
                        backtest_nv_loss_rub=Decimal(backtest_nv_loss_rub),
                        fva_vs_baseline_rub=Decimal(fva_vs_baseline_rub),
                        artifact_uri=artifact_uri,
                        promoted_at=now if status == "CHAMPION" else None,
                    )
                )
            else:
                existing.status = status
                existing.backtest_nv_loss_rub = Decimal(backtest_nv_loss_rub)
                existing.fva_vs_baseline_rub = Decimal(fva_vs_baseline_rub)
                existing.artifact_uri = artifact_uri
                if status == "CHAMPION":
                    existing.promoted_at = now
            await session.commit()

    async def save_profile_wh(self, rows: Sequence[dict[str, Any]]) -> None:
        from app.infrastructure.db.models import HourlyProfileWhRow

        if not rows:
            return
        async with self._session_factory() as session:
            for r in rows:
                await session.merge(HourlyProfileWhRow(**r))
            await session.commit()

    async def save_cqr_state(
        self,
        *,
        cal_date: dt.date,
        model_version: str,
        rows: Sequence[dict[str, Any]],
    ) -> None:
        from app.infrastructure.db.models import CqrCalibrationStateRow

        if not rows:
            return
        async with self._session_factory() as session:
            for r in rows:
                await session.merge(
                    CqrCalibrationStateRow(
                        cal_date=cal_date,
                        model_version=model_version,
                        stratum_key=str(r["stratum_key"]),
                        quantile_tau=float(r["quantile_tau"]),
                        delta_cqr_log=float(r["delta_cqr_log"]),
                        n_cal_samples=int(r["n_cal_samples"]),
                        empirical_coverage=float(r["empirical_coverage"]),
                    )
                )
            await session.commit()

    async def get_by_idempotency(
        self, idempotency_key: str, request_hash: str
    ) -> StoredForecastRun | None:
        from sqlalchemy import select  # type: ignore[import-not-found]

        from app.infrastructure.db.models import ForecastRunRow

        async with self._session_factory() as session:
            stmt = select(ForecastRunRow).where(
                ForecastRunRow.idempotency_key == idempotency_key
            )
            row = await session.scalar(stmt)
            if row is None:
                return None
            if row.request_hash != request_hash:
                raise IdempotencyConflictError(
                    "Idempotency-Key reused with different request payload",
                    details={"idempotency_key": idempotency_key},
                )
            return StoredForecastRun(
                run_id=row.run_id,
                idempotency_key=row.idempotency_key,
                request_hash=row.request_hash,
                branch_id=row.branch_id,
                order_date=row.order_date,
                delivery_date=row.delivery_date,
                mode=row.mode,
                model_version=row.model_version,
                cal_date=row.cal_date,
                solver_status=row.solver_status,
                fallback_level=row.fallback_level,
                response=json.loads(row.response_json),
                dry_run=row.dry_run,
                snapshot_hash=row.snapshot_hash,
                latency_ms=row.latency_ms,
            )

    async def save_run(
        self, run: StoredForecastRun, items: Sequence[dict[str, Any]] = ()
    ) -> None:
        from sqlalchemy.exc import IntegrityError  # type: ignore[import-not-found]

        from app.infrastructure.db.models import ForecastItemRow, ForecastRunRow

        now = dt.datetime.now(dt.UTC)
        async with self._session_factory() as session:
            try:
                session.add(
                    ForecastRunRow(
                        run_id=run.run_id,
                        idempotency_key=run.idempotency_key,
                        request_hash=run.request_hash,
                        branch_id=run.branch_id,
                        order_date=run.order_date,
                        delivery_date=run.delivery_date,
                        mode=run.mode,
                        dry_run=run.dry_run,
                        model_version=run.model_version,
                        cal_date=run.cal_date,
                        snapshot_hash=run.snapshot_hash,
                        solver_status=run.solver_status,
                        fallback_level=run.fallback_level,
                        latency_ms=run.latency_ms,
                        response_json=json.dumps(run.response, ensure_ascii=False),
                        created_at=now,
                    )
                )
                await session.flush()
                for item in items:
                    session.add(ForecastItemRow(run_id=run.run_id, **item))
                await session.commit()
            except IntegrityError as exc:
                await session.rollback()
                if "idempotency_key" in str(exc):
                    raise IdempotencyConflictError(
                        "Duplicate Idempotency-Key conflict in PostgreSQL",
                        details={"idempotency_key": run.idempotency_key},
                    ) from exc
                raise

    async def get_run(self, run_id: str) -> StoredForecastRun:
        from app.infrastructure.db.models import ForecastRunRow

        async with self._session_factory() as session:
            row = await session.get(ForecastRunRow, run_id)
            if row is None:
                raise ResourceNotFoundError(
                    f"Run '{run_id}' not found", details={"run_id": run_id}
                )
            return StoredForecastRun(
                run_id=row.run_id,
                idempotency_key=row.idempotency_key,
                request_hash=row.request_hash,
                branch_id=row.branch_id,
                order_date=row.order_date,
                delivery_date=row.delivery_date,
                mode=row.mode,
                model_version=row.model_version,
                cal_date=row.cal_date,
                solver_status=row.solver_status,
                fallback_level=row.fallback_level,
                response=json.loads(row.response_json),
                dry_run=row.dry_run,
                snapshot_hash=row.snapshot_hash,
                latency_ms=row.latency_ms,
            )

    async def save_feedback_override(self, record: dict[str, Any]) -> None:
        from app.infrastructure.db.models import FeedbackOverrideLogRow

        async with self._session_factory() as session:
            session.add(
                FeedbackOverrideLogRow(
                    override_id=str(record["override_id"]),
                    branch_id=str(record["branch_id"]),
                    delivery_date=dt.date.fromisoformat(str(record["delivery_date"])),
                    sku_id=str(record["sku_id"]),
                    order_version=int(record["order_version"]),
                    system_qty=int(record["system_qty"]),
                    manual_qty=int(record["manual_qty"]),
                    reason=str(record["reason"]),
                    created_at=dt.datetime.fromisoformat(str(record["created_at"])),
                )
            )
            await session.commit()

    async def save_monitoring_metrics(self, metrics: dict[str, Any]) -> None:
        # Persisted via ModelRegistryMetaRow / CqrCalibrationStateRow; kept for API.
        _ = metrics

    async def get_monitoring_metrics(self) -> dict[str, Any]:
        from sqlalchemy import func, select  # type: ignore[import-not-found]

        from app.infrastructure.db.models import (
            CqrCalibrationStateRow,
            FeedbackOverrideLogRow,
            ForecastItemRow,
            ForecastRunRow,
            ModelRegistryMetaRow,
        )

        async with self._session_factory() as session:
            n_runs = int(
                await session.scalar(select(func.count()).select_from(ForecastRunRow))
                or 0
            )
            n_items = int(
                await session.scalar(select(func.count()).select_from(ForecastItemRow))
                or 0
            )
            n_ov = int(
                await session.scalar(
                    select(func.count()).select_from(FeedbackOverrideLogRow)
                )
                or 0
            )
            champ = await session.scalar(
                select(ModelRegistryMetaRow)
                .where(ModelRegistryMetaRow.status == "CHAMPION")
                .order_by(ModelRegistryMetaRow.promoted_at.desc())
                .limit(1)
            )
            if champ is not None:
                self._champion_version = champ.model_version
            cqr_rows = (
                await session.scalars(
                    select(CqrCalibrationStateRow).where(
                        CqrCalibrationStateRow.model_version
                        == (self._champion_version or "")
                    )
                )
            ).all()
            mean_cov = (
                round(
                    sum(r.empirical_coverage for r in cqr_rows) / len(cqr_rows), 4
                )
                if cqr_rows
                else None
            )
            return {
                "champion_version": self._champion_version,
                "champion_nv_loss_rub": (
                    str(champ.backtest_nv_loss_rub) if champ else None
                ),
                "champion_fva_vs_baseline_rub": (
                    str(champ.fva_vs_baseline_rub) if champ else None
                ),
                "mean_cqr_coverage": mean_cov,
                "total_runs": n_runs,
                "total_forecast_items": n_items,
                "override_events": n_ov,
                "override_rate": round(n_ov / max(1, n_items), 4) if n_items else 0.0,
            }
