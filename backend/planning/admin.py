"""Django admin registrations for planning models."""

from django.contrib import admin

from backend.planning.models import (
    BranchOrderProfile,
    DailyPlan,
    DailySalesFact,
    PlanCalculation,
    PlanningEvent,
)


@admin.register(DailyPlan)
class DailyPlanAdmin(admin.ModelAdmin):
    list_display = (
        "branch",
        "order_date",
        "delivery_date",
        "version",
        "status",
        "as_of",
    )
    list_filter = ("branch", "status")
    search_fields = ("id", "branch__code")
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(DailySalesFact)
class DailySalesFactAdmin(admin.ModelAdmin):
    list_display = (
        "sale_date",
        "branch",
        "dish",
        "qty_full_price",
        "qty_markdown",
        "qty_writeoff",
        "is_stockout",
    )
    list_filter = ("branch", "is_stockout", "is_store_closed")
    search_fields = ("dish__sku_code", "dish__name", "branch__code")
    readonly_fields = ("created_at", "updated_at")


@admin.register(BranchOrderProfile)
class BranchOrderProfileAdmin(admin.ModelAdmin):
    list_display = ("branch", "opens_at", "closes_at", "default_expires_at")


@admin.register(PlanningEvent)
class PlanningEventAdmin(admin.ModelAdmin):
    list_display = ("branch", "delivery_date", "kind", "event_key", "known_at")
    list_filter = ("branch", "kind")
    search_fields = ("event_key",)


@admin.register(PlanCalculation)
class PlanCalculationAdmin(admin.ModelAdmin):
    list_display = ("id", "plan", "created_at")
    readonly_fields = ("id", "created_at")
