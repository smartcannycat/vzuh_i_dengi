"""SQLAlchemy 2.0 ORM models for fresh-autoorder-service PostgreSQL schema."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Declarative base for fresh-autoorder-service tables."""


class DqAuditLogRow(Base):
    __tablename__ = "dq_audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True)
    gate_code: Mapped[str] = mapped_column(String(16), index=True)
    severity: Mapped[str] = mapped_column(String(32))
    failed_rows_cnt: Mapped[int] = mapped_column(Integer)
    failed_ratio: Mapped[float] = mapped_column(Float)
    action_taken: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))


class HourlyProfileWhRow(Base):
    __tablename__ = "hourly_profile_wh"

    profile_version: Mapped[str] = mapped_column(String(64), primary_key=True)
    estimator_type: Mapped[str] = mapped_column(String(32), primary_key=True)
    hierarchy_level: Mapped[str] = mapped_column(String(32), primary_key=True)
    group_key: Mapped[str] = mapped_column(String(128), primary_key=True)
    hour: Mapped[int] = mapped_column(Integer, primary_key=True)
    cum_share_w: Mapped[float] = mapped_column(Float)
    sample_size: Mapped[int] = mapped_column(Integer)
    window_start: Mapped[dt.date] = mapped_column(Date)
    window_end: Mapped[dt.date] = mapped_column(Date)


class ModelRegistryMetaRow(Base):
    __tablename__ = "model_registry_meta"

    model_version: Mapped[str] = mapped_column(String(64), primary_key=True)
    backend: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(24), index=True)
    train_start: Mapped[dt.date] = mapped_column(Date)
    train_end: Mapped[dt.date] = mapped_column(Date)
    backtest_nv_loss_rub: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    fva_vs_baseline_rub: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    artifact_uri: Mapped[str] = mapped_column(String(256))
    promoted_at: Mapped[dt.datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class CqrCalibrationStateRow(Base):
    __tablename__ = "cqr_calibration_state"

    cal_date: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    model_version: Mapped[str] = mapped_column(String(64), primary_key=True)
    stratum_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    quantile_tau: Mapped[float] = mapped_column(Float, primary_key=True)
    delta_cqr_log: Mapped[float] = mapped_column(Float)
    n_cal_samples: Mapped[int] = mapped_column(Integer)
    empirical_coverage: Mapped[float] = mapped_column(Float)


class ForecastRunRow(Base):
    __tablename__ = "forecast_runs"

    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    idempotency_key: Mapped[str | None] = mapped_column(
        String(128), unique=True, nullable=True
    )
    request_hash: Mapped[str] = mapped_column(String(64))
    branch_id: Mapped[str] = mapped_column(String(64), index=True)
    order_date: Mapped[dt.date] = mapped_column(Date)
    delivery_date: Mapped[dt.date] = mapped_column(Date, index=True)
    mode: Mapped[str] = mapped_column(String(32))
    dry_run: Mapped[bool] = mapped_column(Boolean, default=False)
    model_version: Mapped[str] = mapped_column(String(64))
    cal_date: Mapped[dt.date] = mapped_column(Date)
    snapshot_hash: Mapped[str] = mapped_column(String(64))
    solver_status: Mapped[str] = mapped_column(String(32))
    fallback_level: Mapped[int] = mapped_column(Integer)
    latency_ms: Mapped[int] = mapped_column(Integer)
    response_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))


class ForecastItemRow(Base):
    __tablename__ = "forecast_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("forecast_runs.run_id", ondelete="CASCADE"), index=True
    )
    variant_id: Mapped[str] = mapped_column(String(32))
    workshop_id: Mapped[str] = mapped_column(String(32))
    sku_id: Mapped[str] = mapped_column(String(64), index=True)
    order_qty_units: Mapped[int] = mapped_column(Integer)
    price_kopecks: Mapped[int] = mapped_column(BigInteger)
    cost_kopecks: Mapped[int] = mapped_column(BigInteger)
    cu_kopecks: Mapped[int] = mapped_column(BigInteger)
    co_kopecks: Mapped[int] = mapped_column(BigInteger)
    target_quantile_q: Mapped[float] = mapped_column(Float)
    quantiles_json: Mapped[str] = mapped_column(Text)
    guardrail_flag: Mapped[str] = mapped_column(String(32))
    availability_known: Mapped[bool] = mapped_column(Boolean)
    shap_top3_json: Mapped[str] = mapped_column(Text)


class FeedbackOverrideLogRow(Base):
    __tablename__ = "feedback_override_log"

    override_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    branch_id: Mapped[str] = mapped_column(String(64), index=True)
    delivery_date: Mapped[dt.date] = mapped_column(Date, index=True)
    sku_id: Mapped[str] = mapped_column(String(64))
    order_version: Mapped[int] = mapped_column(Integer)
    system_qty: Mapped[int] = mapped_column(Integer)
    manual_qty: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))


class CommittedShelfReservationRow(Base):
    """Post-MVP / Standalone reservation table for asynchronous LT >= 2."""

    __tablename__ = "committed_shelf_reservations"
    __table_args__ = (
        UniqueConstraint(
            "branch_id",
            "delivery_date",
            "workshop_id",
            "run_id",
            name="uq_shelf_res_branch_date_ws_run",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    branch_id: Mapped[str] = mapped_column(String(64), index=True)
    delivery_date: Mapped[dt.date] = mapped_column(Date, index=True)
    workshop_id: Mapped[str] = mapped_column(String(32))
    lead_time_days: Mapped[int] = mapped_column(Integer)
    reserved_volume: Mapped[float] = mapped_column(Float)
    run_id: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(24))
