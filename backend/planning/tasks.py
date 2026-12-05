"""Celery tasks for scheduled daily plan preparation."""

from __future__ import annotations

from datetime import datetime

from celery import shared_task

from .services import prepare_daily_plans


@shared_task(name="backend.planning.tasks.prepare_daily_plans_for_all_branches")
def prepare_daily_plans_for_all_branches(
    as_of_iso: str | None = None,
    branch_code: str | None = None,
) -> dict[str, int]:
    """Idempotently prepare T+1 daily plans for active branches."""
    as_of = datetime.fromisoformat(as_of_iso) if as_of_iso is not None else None
    results = prepare_daily_plans(as_of=as_of, branch_code=branch_code)
    created_count = sum(1 for item in results if item.created)
    return {
        "processed": len(results),
        "created": created_count,
        "existing": len(results) - created_count,
    }
