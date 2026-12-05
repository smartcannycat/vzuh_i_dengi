"""Business rules for local T+1 delivery dates and idempotent daily plan creation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.utils import timezone as django_timezone

from backend.catalog.models import Branch

from .models import DailyPlan


def resolve_order_and_delivery_dates(
    as_of: datetime,
    timezone_name: str,
) -> tuple[date, date]:
    """Return local (order_date, delivery_date) where delivery is T+1 calendar day."""
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("as_of must be timezone-aware")

    branch_tz = ZoneInfo(timezone_name)
    local_order_date = as_of.astimezone(branch_tz).date()
    delivery_date = local_order_date + timedelta(days=1)
    return local_order_date, delivery_date


@dataclass(frozen=True)
class EnsureDailyPlanResult:
    """Outcome of idempotent daily plan creation for one branch."""

    plan: DailyPlan
    created: bool


def ensure_daily_plan(
    branch: Branch,
    *,
    as_of: datetime | None = None,
) -> EnsureDailyPlanResult:
    """Create a draft daily plan for branch T+1 if it does not already exist."""
    cutoff = as_of if as_of is not None else django_timezone.now()
    order_date, delivery_date = resolve_order_and_delivery_dates(
        cutoff, branch.timezone
    )

    try:
        with transaction.atomic():
            plan, created = DailyPlan.objects.get_or_create(
                branch=branch,
                delivery_date=delivery_date,
                defaults={
                    "order_date": order_date,
                    "as_of": cutoff,
                },
            )
    except IntegrityError:
        # Concurrent workers racing on (branch, delivery_date) resolve to one row.
        plan = DailyPlan.objects.get(branch=branch, delivery_date=delivery_date)
        created = False

    return EnsureDailyPlanResult(plan=plan, created=created)


def prepare_daily_plans(
    *,
    as_of: datetime | None = None,
    branch_code: str | None = None,
) -> list[EnsureDailyPlanResult]:
    """Prepare T+1 daily plans for all active branches (or one specified branch)."""
    cutoff = as_of if as_of is not None else django_timezone.now()
    queryset = Branch.objects.filter(is_active=True).order_by("code")
    if branch_code is not None:
        queryset = queryset.filter(code=branch_code)

    return [ensure_daily_plan(branch, as_of=cutoff) for branch in queryset]
