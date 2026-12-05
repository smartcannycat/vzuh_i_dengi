"""Publish prepared daily calculations as editable manager drafts."""

from dataclasses import dataclass
from datetime import datetime

from backend.planning.calculations import (
    DailyCalculationResult,
    prepare_daily_calculations,
)
from backend.service.confirmation import OrderRejection
from backend.service.drafts import publish_daily_calculation
from backend.storage.models import Order


@dataclass(frozen=True)
class DailyDraftResult:
    calculation_result: DailyCalculationResult
    order: Order | None = None
    issue: str | None = None


def prepare_daily_drafts(
    *, as_of: datetime | None = None, branch_code: str | None = None
) -> list[DailyDraftResult]:
    """Isolate an unavailable draft from calculations and drafts of other branches."""
    results = []
    for result in prepare_daily_calculations(as_of=as_of, branch_code=branch_code):
        if result.calculation is None:
            results.append(DailyDraftResult(result, issue=result.issue))
            continue
        try:
            order = publish_daily_calculation(result.calculation)
        except OrderRejection as exc:
            results.append(DailyDraftResult(result, issue=exc.code))
        else:
            results.append(DailyDraftResult(result, order))
    return results
