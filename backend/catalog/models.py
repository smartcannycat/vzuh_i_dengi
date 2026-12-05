"""Catalog models: branches, workshops, dishes, and dated 1C routing."""

from __future__ import annotations

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateRangeField, RangeBoundary, RangeOperators
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Func, Q


class DateRange(Func):
    """PostgreSQL daterange(effective_from, effective_to, '[]') expression."""

    function = "daterange"
    output_field = DateRangeField()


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


class Workshop(models.Model):
    """Production workshop and its default 1C sender warehouse."""

    code = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=255)
    default_warehouse_1c = models.CharField(max_length=255)
    menu_type_1c = models.CharField(max_length=255, blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("code",)

    def __str__(self) -> str:
        return f"{self.code} ({self.default_warehouse_1c})"


class Dish(models.Model):
    """Catalog dish with integer kopeck pricing and markdown discount in bps."""

    sku_code = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=255, unique=True)
    subcat = models.CharField(max_length=128)
    price_kopecks = models.PositiveIntegerField(null=True, blank=True)
    cost_kopecks = models.PositiveIntegerField(null=True, blank=True)
    cost_is_estimated = models.BooleanField(default=False)
    markdown_discount_bps = models.PositiveSmallIntegerField(default=5000)
    popular = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("sku_code",)
        constraints = (
            models.CheckConstraint(
                condition=Q(markdown_discount_bps__lte=10000),
                name="chk_dish_markdown_discount_bps_range",
            ),
        )

    @property
    def discountable(self) -> bool:
        return self.markdown_discount_bps > 0

    def __str__(self) -> str:
        return f"{self.sku_code} {self.name}"


class DishRoute(models.Model):
    """Dated assignment of a dish to a workshop, 1C warehouse, and 1C code."""

    branch = models.ForeignKey(
        Branch,
        on_delete=models.PROTECT,
        related_name="dish_routes",
    )
    dish = models.ForeignKey(
        Dish,
        on_delete=models.PROTECT,
        related_name="routes",
    )
    workshop = models.ForeignKey(
        Workshop,
        on_delete=models.PROTECT,
        related_name="dish_routes",
    )
    warehouse_1c = models.CharField(max_length=255)
    onec_nomenclature_code = models.CharField(max_length=64)
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("branch__code", "dish__sku_code", "effective_from")
        constraints = (
            models.CheckConstraint(
                condition=Q(effective_to__isnull=True)
                | Q(effective_to__gte=F("effective_from")),
                name="chk_dish_route_valid_date_range",
            ),
            models.UniqueConstraint(
                fields=("branch", "dish", "effective_from"),
                name="uniq_dish_route_branch_dish_from",
            ),
            ExclusionConstraint(
                name="excl_dish_route_no_overlapping_dates",
                expressions=(
                    (F("branch"), RangeOperators.EQUAL),
                    (F("dish"), RangeOperators.EQUAL),
                    (
                        DateRange(
                            F("effective_from"),
                            F("effective_to"),
                            RangeBoundary(inclusive_upper=True),
                        ),
                        RangeOperators.OVERLAPS,
                    ),
                ),
            ),
        )

    def clean(self) -> None:
        super().clean()
        if (
            self.effective_to is not None
            and self.effective_from is not None
            and self.effective_to < self.effective_from
        ):
            raise ValidationError(
                {"effective_to": "effective_to must be on or after effective_from"}
            )
        if not (self.branch_id and self.dish_id and self.effective_from):
            return
        overlap = DishRoute.objects.filter(
            branch_id=self.branch_id,
            dish_id=self.dish_id,
        ).exclude(pk=self.pk)
        overlap = overlap.filter(
            Q(effective_to__isnull=True) | Q(effective_to__gte=self.effective_from)
        )
        if self.effective_to is not None:
            overlap = overlap.filter(effective_from__lte=self.effective_to)
        if overlap.exists():
            raise ValidationError(
                "Overlapping route dates for the same branch and dish."
            )

    def __str__(self) -> str:
        end = self.effective_to.isoformat() if self.effective_to else "open"
        return (
            f"{self.branch.code}:{self.dish.sku_code}->{self.workshop.code}"
            f"[{self.effective_from.isoformat()}..{end}]"
        )
