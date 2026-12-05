"""Add missing PostgreSQL indexes declared in ORM models.

Revision ID: 0002_add_indexes
Revises: 0001_initial_schema
Create Date: 2026-12-06
"""

from __future__ import annotations

from alembic import op

revision = "0002_add_indexes"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None

_INDEXES: tuple[tuple[str, str, list[str]], ...] = (
    ("ix_dq_audit_log_run_id", "dq_audit_log", ["run_id"]),
    ("ix_dq_audit_log_gate_code", "dq_audit_log", ["gate_code"]),
    ("ix_model_registry_meta_status", "model_registry_meta", ["status"]),
    ("ix_forecast_runs_branch_id", "forecast_runs", ["branch_id"]),
    ("ix_forecast_runs_delivery_date", "forecast_runs", ["delivery_date"]),
    ("ix_forecast_items_run_id", "forecast_items", ["run_id"]),
    ("ix_forecast_items_sku_id", "forecast_items", ["sku_id"]),
    ("ix_feedback_override_log_branch_id", "feedback_override_log", ["branch_id"]),
    (
        "ix_feedback_override_log_delivery_date",
        "feedback_override_log",
        ["delivery_date"],
    ),
    (
        "ix_committed_shelf_reservations_branch_id",
        "committed_shelf_reservations",
        ["branch_id"],
    ),
    (
        "ix_committed_shelf_reservations_delivery_date",
        "committed_shelf_reservations",
        ["delivery_date"],
    ),
)


def upgrade() -> None:
    for name, table, cols in _INDEXES:
        op.create_index(name, table, cols, unique=False, if_not_exists=True)


def downgrade() -> None:
    for name, table, _ in reversed(_INDEXES):
        op.drop_index(name, table_name=table, if_exists=True)
