"""Django admin registrations for order workflow and reconciliation storage."""

from django.contrib import admin

from backend.storage.models import (
    BranchManager,
    DeliveryAttempt,
    DeliveryRouting,
    DraftCalculation,
    ForecastPublication,
    ManagerDemandFactor,
    MovementClose,
    MovementFact,
    Order,
    ReconciliationDay,
    TradingFact,
    TransferJob,
)


@admin.register(BranchManager)
class BranchManagerAdmin(admin.ModelAdmin):
    list_display = ("user", "branch_id")
    list_filter = ("branch_id",)
    search_fields = ("user__username", "branch_id")


@admin.register(DeliveryRouting)
class DeliveryRoutingAdmin(admin.ModelAdmin):
    list_display = ("branch_id", "delivery_date")
    list_filter = ("branch_id",)


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "branch_id",
        "order_date",
        "delivery_date",
        "version",
        "confirmed_at",
        "confirmed_by",
    )
    list_filter = ("branch_id",)
    search_fields = ("id", "branch_id")
    readonly_fields = ("id",)


@admin.register(TransferJob)
class TransferJobAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "order",
        "workshop_id",
        "version",
        "status",
        "document_number",
    )
    list_filter = ("status", "workshop_id")
    search_fields = ("id", "order__id", "document_number", "document_ref")
    readonly_fields = ("id", "attempt_token")


@admin.register(DeliveryAttempt)
class DeliveryAttemptAdmin(admin.ModelAdmin):
    list_display = ("id", "job", "recovery", "status", "started_at", "finished_at")
    list_filter = ("status", "recovery")
    readonly_fields = ("id",)


@admin.register(DraftCalculation)
class DraftCalculationAdmin(admin.ModelAdmin):
    list_display = ("id", "order", "version", "option_id", "edited_by")
    list_filter = ("option_id",)
    readonly_fields = ("id",)


@admin.register(ManagerDemandFactor)
class ManagerDemandFactorAdmin(admin.ModelAdmin):
    list_display = ("order", "request_version", "author", "created_at")
    readonly_fields = ("request_id", "created_at")


@admin.register(ForecastPublication)
class ForecastPublicationAdmin(admin.ModelAdmin):
    list_display = ("order", "calculation_id", "issued_at", "as_of", "sold_units")


@admin.register(ReconciliationDay)
class ReconciliationDayAdmin(admin.ModelAdmin):
    list_display = ("branch", "date", "revision", "is_open", "is_final", "recorded_at")
    list_filter = ("branch", "is_open", "is_final")


@admin.register(TradingFact)
class TradingFactAdmin(admin.ModelAdmin):
    list_display = (
        "occurred_at",
        "day",
        "dish",
        "stream",
        "category",
        "quantity",
        "amount_kopecks",
        "voided",
    )
    list_filter = ("stream", "basis", "category", "voided")
    search_fields = ("external_id", "dish__sku_code", "dish__name")


@admin.register(MovementFact)
class MovementFactAdmin(admin.ModelAdmin):
    list_display = ("occurred_at", "submission", "sku", "kind", "quantity", "voided")
    list_filter = ("kind", "voided")
    search_fields = ("sku", "external_id")


@admin.register(MovementClose)
class MovementCloseAdmin(admin.ModelAdmin):
    list_display = (
        "submission",
        "revision",
        "recorded_at",
        "shipment_closed_at",
        "receipt_closed_at",
    )
