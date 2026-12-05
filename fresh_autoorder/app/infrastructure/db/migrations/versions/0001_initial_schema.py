"""Initial schema for fresh-autoorder-service (7 MVP + 1 Post-MVP tables).

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "dq_audit_log",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("run_id", sa.String(length=64), nullable=False),
        sa.Column("gate_code", sa.String(length=16), nullable=False),
        sa.Column("severity", sa.String(length=32), nullable=False),
        sa.Column("failed_rows_cnt", sa.Integer(), nullable=False),
        sa.Column("failed_ratio", sa.Float(), nullable=False),
        sa.Column("action_taken", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "hourly_profile_wh",
        sa.Column("profile_version", sa.String(length=64), primary_key=True),
        sa.Column("estimator_type", sa.String(length=32), primary_key=True),
        sa.Column("hierarchy_level", sa.String(length=32), primary_key=True),
        sa.Column("group_key", sa.String(length=128), primary_key=True),
        sa.Column("hour", sa.Integer(), primary_key=True),
        sa.Column("cum_share_w", sa.Float(), nullable=False),
        sa.Column("sample_size", sa.Integer(), nullable=False),
        sa.Column("window_start", sa.Date(), nullable=False),
        sa.Column("window_end", sa.Date(), nullable=False),
    )
    op.create_table(
        "model_registry_meta",
        sa.Column("model_version", sa.String(length=64), primary_key=True),
        sa.Column("backend", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("train_start", sa.Date(), nullable=False),
        sa.Column("train_end", sa.Date(), nullable=False),
        sa.Column("backtest_nv_loss_rub", sa.Numeric(12, 2), nullable=False),
        sa.Column("fva_vs_baseline_rub", sa.Numeric(12, 2), nullable=False),
        sa.Column("artifact_uri", sa.String(length=256), nullable=False),
        sa.Column("promoted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "cqr_calibration_state",
        sa.Column("cal_date", sa.Date(), primary_key=True),
        sa.Column("model_version", sa.String(length=64), primary_key=True),
        sa.Column("stratum_key", sa.String(length=64), primary_key=True),
        sa.Column("quantile_tau", sa.Float(), primary_key=True),
        sa.Column("delta_cqr_log", sa.Float(), nullable=False),
        sa.Column("n_cal_samples", sa.Integer(), nullable=False),
        sa.Column("empirical_coverage", sa.Float(), nullable=False),
    )
    op.create_table(
        "forecast_runs",
        sa.Column("run_id", sa.String(length=64), primary_key=True),
        sa.Column("idempotency_key", sa.String(length=128), unique=True, nullable=True),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("branch_id", sa.String(length=64), nullable=False),
        sa.Column("order_date", sa.Date(), nullable=False),
        sa.Column("delivery_date", sa.Date(), nullable=False),
        sa.Column("mode", sa.String(length=32), nullable=False),
        sa.Column("dry_run", sa.Boolean(), nullable=False),
        sa.Column("model_version", sa.String(length=64), nullable=False),
        sa.Column("cal_date", sa.Date(), nullable=False),
        sa.Column("snapshot_hash", sa.String(length=64), nullable=False),
        sa.Column("solver_status", sa.String(length=32), nullable=False),
        sa.Column("fallback_level", sa.Integer(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("response_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "forecast_items",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "run_id",
            sa.String(length=64),
            sa.ForeignKey("forecast_runs.run_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("variant_id", sa.String(length=32), nullable=False),
        sa.Column("workshop_id", sa.String(length=32), nullable=False),
        sa.Column("sku_id", sa.String(length=64), nullable=False),
        sa.Column("order_qty_units", sa.Integer(), nullable=False),
        sa.Column("price_kopecks", sa.BigInteger(), nullable=False),
        sa.Column("cost_kopecks", sa.BigInteger(), nullable=False),
        sa.Column("cu_kopecks", sa.BigInteger(), nullable=False),
        sa.Column("co_kopecks", sa.BigInteger(), nullable=False),
        sa.Column("target_quantile_q", sa.Float(), nullable=False),
        sa.Column("quantiles_json", sa.Text(), nullable=False),
        sa.Column("guardrail_flag", sa.String(length=32), nullable=False),
        sa.Column("availability_known", sa.Boolean(), nullable=False),
        sa.Column("shap_top3_json", sa.Text(), nullable=False),
    )
    op.create_table(
        "feedback_override_log",
        sa.Column("override_id", sa.String(length=64), primary_key=True),
        sa.Column("branch_id", sa.String(length=64), nullable=False),
        sa.Column("delivery_date", sa.Date(), nullable=False),
        sa.Column("sku_id", sa.String(length=64), nullable=False),
        sa.Column("order_version", sa.Integer(), nullable=False),
        sa.Column("system_qty", sa.Integer(), nullable=False),
        sa.Column("manual_qty", sa.Integer(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "committed_shelf_reservations",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("branch_id", sa.String(length=64), nullable=False),
        sa.Column("delivery_date", sa.Date(), nullable=False),
        sa.Column("workshop_id", sa.String(length=32), nullable=False),
        sa.Column("lead_time_days", sa.Integer(), nullable=False),
        sa.Column("reserved_volume", sa.Float(), nullable=False),
        sa.Column("run_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.UniqueConstraint(
            "branch_id",
            "delivery_date",
            "workshop_id",
            "run_id",
            name="uq_shelf_res_branch_date_ws_run",
        ),
    )


def downgrade() -> None:
    op.drop_table("committed_shelf_reservations")
    op.drop_table("feedback_override_log")
    op.drop_table("forecast_items")
    op.drop_table("forecast_runs")
    op.drop_table("cqr_calibration_state")
    op.drop_table("model_registry_meta")
    op.drop_table("hourly_profile_wh")
    op.drop_table("dq_audit_log")
