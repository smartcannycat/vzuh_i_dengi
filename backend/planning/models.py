"""Core models for branches and daily order plans."""

from __future__ import annotations

import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.core.exceptions import ValidationError
from django.db import models


class Branch(models.Model):
    """Store branch with its local IANA timezone."""

    code = models.SlugField(max_length=64, unique=True)
    name = models.CharField(max_length=255)
    timezone = models.CharField(max_length=64, default="Asia/Vladivostok")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("code",)

    def clean(self) -> None:
        super().clean()
        try:
            ZoneInfo(self.timezone)
        except ZoneInfoNotFoundError as exc:
            raise ValidationError(
                {"timezone": f"Unknown IANA timezone: {self.timezone}"}
            ) from exc

    def __str__(self) -> str:
        return f"{self.code} ({self.timezone})"


class DailyPlan(models.Model):
    """One daily order plan per branch and local delivery date (T+1)."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Черновик"
        CONFIRMED = "confirmed", "Подтверждён"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey(
        Branch,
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
