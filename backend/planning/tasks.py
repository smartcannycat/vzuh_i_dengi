"""Celery tasks for scheduled daily plan preparation."""

from __future__ import annotations

from datetime import datetime
from typing import TypedDict

from celery import shared_task

from backend.jobs.daily_plans import prepare_daily_drafts


class DailyPlanTaskResult(TypedDict):
    processed: int
    created: int
    existing: int
    calculated: int
    drafts_ready: int
    unavailable: dict[str, str]
    unpublished: dict[str, str]


@shared_task(name="backend.planning.tasks.prepare_daily_plans_for_all_branches")
def prepare_daily_plans_for_all_branches(
    as_of_iso: str | None = None,
    branch_code: str | None = None,
) -> DailyPlanTaskResult:
    """Prepare T+1 plans and their saved calculations for active branches."""
    as_of = datetime.fromisoformat(as_of_iso) if as_of_iso is not None else None
    drafts = prepare_daily_drafts(as_of=as_of, branch_code=branch_code)
    results = [draft.calculation_result for draft in drafts]
    created_count = sum(item.daily_plan.created for item in results)
    return {
        "processed": len(results),
        "created": created_count,
        "existing": len(results) - created_count,
        "calculated": sum(item.calculation is not None for item in results),
        "drafts_ready": sum(draft.order is not None for draft in drafts),
        "unavailable": {
            item.daily_plan.plan.branch.code: item.issue
            for item in results
            if item.issue is not None
        },
        "unpublished": {
            draft.calculation_result.daily_plan.plan.branch.code: draft.issue
            for draft in drafts
            if draft.calculation_result.calculation is not None
            and draft.issue is not None
        },
    }
