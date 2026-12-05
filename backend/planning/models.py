"""Planning models for daily T+1 order plans and closed-day sales history."""

from __future__ import annotations

import uuid
from decimal import Decimal

from django.db import models
from django.db.models import Q


class DailyPlan(models.Model):
    """One daily order plan per branch and local delivery date (T+1)."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Черновик"
        CONFIRMED = "confirmed", "Подтверждён"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey(
        "catalog.Branch",
        on_delete=models.PROTECT,
        related_name="daily_plans",
    )
    order_date = models.DateField()
    delivery_date = models.DateField()
    as_of = models.DateTimeField()
    version = models.PositiveIntegerField(default=1)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-delivery_date", "branch__code")
        constraints = (
            models.UniqueConstraint(
                fields=("branch", "delivery_date"),
                name="uniq_daily_plan_branch_delivery_date",
            ),
            models.CheckConstraint(
                condition=models.Q(delivery_date__gt=models.F("order_date")),
                name="chk_daily_plan_delivery_after_order",
            ),
        )

    def __str__(self) -> str:
        return f"{self.branch.code}:{self.delivery_date.isoformat()}:v{self.version}"


class DailySalesFact(models.Model):
    """Closed-day sales and availability fact per branch, dish, and local date."""

    branch = models.ForeignKey(
        "catalog.Branch",
        on_delete=models.PROTECT,
        related_name="sales_facts",
    )
    dish = models.ForeignKey(
        "catalog.Dish",
        on_delete=models.PROTECT,
        related_name="sales_facts",
    )
    sale_date = models.DateField()
    closed_at = models.DateTimeField()
    is_store_closed = models.BooleanField(default=False)
    qty_received = models.PositiveIntegerField(default=0)
    qty_full_price = models.PositiveIntegerField(default=0)
    qty_promo = models.PositiveIntegerField(default=0)
    qty_markdown = models.PositiveIntegerField(default=0)
    qty_writeoff = models.PositiveIntegerField(default=0)
    promo_type = models.CharField(max_length=64, default="none")
    is_stockout = models.BooleanField(default=False)
    unavailable_from_hour = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        null=True,
        blank=True,
    )
    availability_known = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-sale_date", "branch__code", "dish__sku_code")
        constraints = (
            models.UniqueConstraint(
                fields=("branch", "dish", "sale_date"),
                name="uniq_daily_sales_fact_branch_dish_date",
            ),
            models.CheckConstraint(
                condition=Q(unavailable_from_hour__isnull=True)
                | (
                    Q(unavailable_from_hour__gte=Decimal("0.00"))
                    & Q(unavailable_from_hour__lte=Decimal("24.00"))
                ),
                name="chk_daily_sales_fact_unavailable_hour_range",
            ),
        )
        indexes = (
            models.Index(
                fields=("branch", "sale_date"),
                name="idx_sales_fact_branch_date",
            ),
            models.Index(
                fields=("branch", "dish", "-sale_date"),
                name="idx_sales_fact_branch_dish_dt",
            ),
        )

    def __str__(self) -> str:
        return (
            f"{self.branch.code}:{self.dish.sku_code}:{self.sale_date.isoformat()} "
            f"(full={self.qty_full_price}, promo={self.qty_promo}, "
            f"md={self.qty_markdown})"
        )


class BranchOrderProfile(models.Model):
    """Explicit local selling hours and batch expiry for one branch."""

    branch = models.OneToOneField(
        "catalog.Branch", on_delete=models.CASCADE, related_name="order_profile"
    )
    opens_at = models.TimeField()
    closes_at = models.TimeField()
    default_expires_at = models.TimeField()
    expiry_by_sku = models.JSONField(default=dict, blank=True)


class PlanningEvent(models.Model):
    """One revision of an event or forecast as it became available."""

    class Kind(models.TextChoices):
        WEATHER = "weather"
        HOLIDAY = "holiday"
        PAYDAY = "payday"
        PROMOTION = "promotion"

    branch = models.ForeignKey("catalog.Branch", on_delete=models.PROTECT)
    delivery_date = models.DateField()
    kind = models.CharField(max_length=12, choices=Kind)
    event_key = models.CharField(max_length=128)
    known_at = models.DateTimeField()
    details = models.JSONField()

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("branch", "delivery_date", "kind", "event_key", "known_at"),
                name="unique_planning_event_revision",
            ),
        )


class PlanCalculation(models.Model):
    """The first saved daily calculation, independent of any order revision."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    plan = models.OneToOneField(
        DailyPlan, on_delete=models.PROTECT, related_name="calculation"
    )
    inputs = models.JSONField()
    evaluation = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)
